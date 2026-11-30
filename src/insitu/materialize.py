"""Write host adapters for the composed protocol (DESIGN.md §10)."""

from __future__ import annotations

import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path

import yaml

from insitu.store import SKILL_PAYLOAD_DIRS, VaultReadError, read_yaml, skill_payload_paths

from insitu.address import derive_key, is_within, registry_root, resolve, load_tree
from insitu.claude_excludes import ancestor_globs, merge_excludes
from insitu.identity import InvalidIdentity, validate_project_key
from insitu.models import Skill, Vault
from insitu.resolve import iter_composed_skills, resolve_protocol
from insitu.store import load_vault

# CLAUDE.md is never a write target. AGENTS.md is written only under
# stamp-or-missing, which is applied whenever that file is the destination.
NEVER_WRITE = frozenset({"CLAUDE.md", "CLAUDE.local.md"})
# trigger-rules writes a folder: one rule file per composed article, each
# opening with `trigger: always_on` or `trigger: model_decision`, plus an
# always-on index that carries the header and the on-demand menu.
SPLIT_FORMATS = frozenset({"trigger-rules"})
APPLY_FORMATS = frozenset({"markdown", "mdc"}) | SPLIT_FORMATS
SPLIT_INDEX = "insitu-protocol.md"
SPLIT_ARTICLE_PREFIX = "insitu."
KNOWN_WRITES = frozenset({"stamp-or-missing"})
AGENTS_PLATFORM = "agents"
ADAPTER_WRITE_TIMEOUT_SECONDS = 8


def _as_vault(vault_or_root: Vault | Path | str) -> Vault:
    if isinstance(vault_or_root, Vault):
        return vault_or_root
    return load_vault(vault_or_root)


def parse_header(text: str) -> dict | None:
    """Parse a materialize generated-file header. None if missing or unparseable."""
    start = text.find("<!--")
    end = text.find("-->")
    if start < 0 or end < 0 or end <= start:
        return None
    block = text[start + 4 : end]
    if "insitu-generated:" not in block:
        return None
    data: dict = {"articles": []}
    in_articles = False
    for raw in block.splitlines():
        line = raw.strip()
        if not line:
            continue
        if in_articles:
            if line == "-":
                continue
            if line.startswith("- "):
                data["articles"].append(line[2:].strip())
                continue
            in_articles = False
        if line.startswith("articles:"):
            in_articles = True
            continue
        if ":" in line:
            key, _, value = line.partition(":")
            data[key.strip()] = value.strip()
    if "project" not in data or "timestamp" not in data:
        return None
    return data


def split_frontmatter(text: str) -> tuple[str, str]:
    if not text.startswith("---"):
        return "", text
    rest = text[3:]
    marker = rest.find("\n---")
    if marker < 0:
        return text, ""
    fm_end = 3 + marker + 4
    front = text[:fm_end]
    body = text[fm_end:]
    if body.startswith("\n"):
        body = body[1:]
    return front, body


def render_skill_stamp(vault_root: Path, project: str, skill_id: str) -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return "\n".join(
        [
            "<!--",
            "insitu-generated: true",
            f"vault: {vault_root}",
            f"timestamp: {timestamp}",
            f"project: {project}",
            f"skill: {skill_id}",
            "-->",
        ]
    )


def has_insitu_skill_stamp(text: str) -> bool:
    _front, body = split_frontmatter(text)
    stripped = body.lstrip()
    if not stripped.startswith("<!--"):
        return False
    end = stripped.find("-->")
    if end < 0:
        return False
    block = stripped[:end]
    return "insitu-generated: true" in block and "skill:" in block


def render_skill_copy(vault_text: str, vault_root: Path, project: str, skill_id: str) -> str:
    front, body = split_frontmatter(vault_text)
    stamp = render_skill_stamp(vault_root, project, skill_id)
    if front:
        return front + "\n" + stamp + "\n\n" + body.lstrip("\n")
    return stamp + "\n\n" + body


def _copy_skill_payload(src_dir: Path, dest_dir: Path) -> list[Path]:
    written: list[Path] = []
    for folder_name in SKILL_PAYLOAD_DIRS:
        dest_folder = dest_dir / folder_name
        if dest_folder.exists():
            shutil.rmtree(dest_folder)
        src_folder = src_dir / folder_name
        if not src_folder.is_dir():
            continue
        dest_folder.mkdir(parents=True, exist_ok=True)
        for rel in skill_payload_paths(src_dir):
            if not rel.startswith(folder_name + "/"):
                continue
            src = src_dir / rel
            dest = dest_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            written.append(dest)
    return written


def _write_mapped_skills(
    vault,
    work: Path,
    key: str,
    roots: list[tuple[str, Path]],
    skills: list[Skill],
) -> tuple[list[dict], list[dict]]:
    written_paths: dict[str, list[str]] = {skill.id: [] for skill in skills}
    removed: list[dict] = []
    composed = {skill.id for skill in skills}
    for name, rel in roots:
        root = work / rel
        if root.is_dir():
            for child in list(root.iterdir()):
                if not child.is_dir():
                    continue
                skill_md = child / "SKILL.md"
                if not skill_md.is_file():
                    continue
                text = skill_md.read_text(encoding="utf-8")
                if has_insitu_skill_stamp(text) and child.name not in composed:
                    shutil.rmtree(child)
                    removed.append(
                        {"surface": name, "id": child.name, "path": str(child)}
                    )
        for skill in skills:
            dest_dir = root / skill.id
            dest_dir.mkdir(parents=True, exist_ok=True)
            vault_text = skill.path.read_text(encoding="utf-8")
            dest_md = dest_dir / "SKILL.md"
            dest_md.write_text(
                render_skill_copy(vault_text, vault.root, key, skill.id),
                encoding="utf-8",
            )
            written_paths[skill.id].append(str(dest_md))
            for copied in _copy_skill_payload(skill.path.parent, dest_dir):
                written_paths[skill.id].append(str(copied))
    written = [{"id": skill_id, "paths": paths} for skill_id, paths in written_paths.items()]
    return written, removed


def render_header(
    vault_root: Path,
    project: str,
    article_ids: list[str],
    classes: list[str] | None = None,
) -> str:
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [
        "<!--",
        "insitu-generated: true",
        f"vault: {vault_root}",
        f"timestamp: {timestamp}",
        f"project: {project}",
    ]
    # The article list alone no longer explains this file: with obligations in
    # play, two chairs on the same map.yaml can compose differently. The classes
    # are what account for the difference, so they belong in the same header.
    if classes:
        lines.append(f"classes: {', '.join(classes)}")
    lines.append("articles:")
    if article_ids:
        lines.extend(f"- {sid}" for sid in article_ids)
    else:
        lines.append("-")
    lines.append("-->")
    return "\n".join(lines)


def render_on_demand(items: list[dict]) -> str:
    """The menu of what this chair may pull but is not carrying.

    DESIGN 9 has always said the resolved protocol carries an index of the
    on-demand set so an agent knows what it can request. That index reached
    `resolve_protocol`'s result and stopped there, and a result is not what a
    session loads: the host loads the generated file. So the articles were
    stored, associated, and unreachable, because knowing when the work calls
    for one requires knowing the set exists, and nothing put it in front of
    anybody.

    Id, description and cost, and no bodies. The description is the trigger
    surface, the same way it is for a skill, and the estimate is what holding
    it would cost. That is the trade on-demand was supposed to buy.
    """
    if not items:
        return ""
    lines = [
        "# On demand",
        "",
        "Associated with this chair and deliberately not composed. Pull one with "
        "`get_article` when the work calls for it. The estimate is what holding "
        "it costs.",
        "",
    ]
    for item in items:
        tokens = item.get("estimated_tokens")
        description = str(item.get("description") or "").strip()
        entry = f"- `{item['id']}`"
        if tokens:
            entry += f" ({tokens} tokens)"
        if description:
            entry += f". {description}"
        lines.append(entry)
    return "\n".join(lines)


def _write_text_bounded(path: Path, text: str, *, timeout: float) -> str | None:
    """Write text. None on success. Error code if the write fails or does not finish."""
    error: list[str] = []

    def worker() -> None:
        try:
            path.write_text(text, encoding="utf-8")
        except OSError:
            error.append("adapter_write_failed")

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        return "adapter_locked"
    if error:
        return error[0]
    return None


class PlatformPlan:
    """What this call will write, and which enabled names it will not.

    ``source`` is ``platforms`` when ``platforms.yaml`` supplied ``enabled``,
    and ``default`` when that file is absent. An empty ``enabled`` list is a
    real list: no writes, and not the default.
    """

    def __init__(
        self,
        source: str,
        writes: list[tuple[str, Path, str, str | None]],
        skills: list[tuple[str, Path]],
        unapplied: list[dict],
        options: dict[tuple[str, str], dict] | None = None,
    ) -> None:
        self.source = source
        self.writes = writes
        self.skills = skills
        self.unapplied = unapplied
        # Per-write settings a split format reads, keyed by (platform, path).
        self.options = options or {}


def header_path(rel: Path, fmt: str) -> Path:
    """The file inside an adapter that carries the generated header."""
    return rel / SPLIT_INDEX if fmt in SPLIT_FORMATS else rel


def _platforms_invalid(path: Path) -> dict:
    return {
        "ok": False,
        "error": "platforms_invalid",
        "path": str(path),
        "detail": "platforms.yaml needs an enabled list of platform names.",
    }


def _agents_definition() -> dict:
    return {
        "instructions": [
            {
                "scope": "project",
                "path": "AGENTS.md",
                "format": "markdown",
                "write": "stamp-or-missing",
            }
        ]
    }


def _remove_legacy_protocol(work: Path, warnings: list[str]) -> str | None:
    """Drop a leftover PROTOCOL.md. The adapters are the copies a host loads."""
    path = work / "PROTOCOL.md"
    if not path.is_file():
        return None
    try:
        path.unlink()
    except OSError:
        warnings.append("protocol_remove_failed")
        return None
    return str(path)


def carries_insitu_stamp(text: str) -> bool:
    """True when the file opens with an Insitu generated-file comment."""
    stripped = text.lstrip("\ufeff").lstrip()
    if not stripped.startswith("<!--"):
        return False
    end = stripped.find("-->")
    if end < 0:
        return False
    return "insitu-generated:" in stripped[:end]


def _project_rel(raw: object) -> tuple[Path | None, str | None]:
    if not isinstance(raw, str) or not raw.strip():
        return None, "missing_path"
    path = Path(raw)
    if path.is_absolute() or ".." in path.parts:
        return None, "path_escapes"
    return path, None


def _instruction_writes(
    platform: str, definition: dict, options: dict[tuple[str, str], dict]
) -> tuple[list[tuple[str, Path, str, str | None]], list[dict]]:
    """Project instruction files this definition can apply, and the ones it cannot."""
    entries = definition.get("instructions") or []
    if not isinstance(entries, list):
        return [], [{"platform": platform, "reason": "instructions_not_a_list"}]
    writes: list[tuple[str, Path, str, str | None]] = []
    problems: list[dict] = []
    saw_project = False
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("scope") != "project":
            continue
        saw_project = True
        raw_path = entry.get("path")
        rel, err = _project_rel(raw_path)
        shown = rel.as_posix() if rel is not None else raw_path
        if err or rel is None:
            item: dict = {"platform": platform, "reason": err or "missing_path"}
            if isinstance(shown, str):
                item["path"] = shown
            problems.append(item)
            continue
        if rel.name in NEVER_WRITE:
            problems.append(
                {"platform": platform, "reason": "constitution", "path": rel.as_posix()}
            )
            continue
        fmt = entry.get("format")
        if not isinstance(fmt, str) or fmt not in APPLY_FORMATS:
            problems.append(
                {
                    "platform": platform,
                    "reason": "unknown_format",
                    "path": rel.as_posix(),
                }
            )
            continue
        mode = entry.get("write")
        if mode is not None and (not isinstance(mode, str) or mode not in KNOWN_WRITES):
            problems.append(
                {
                    "platform": platform,
                    "reason": "unknown_write",
                    "path": rel.as_posix(),
                }
            )
            continue
        if fmt in SPLIT_FORMATS:
            opts, reason = _split_options(entry)
            if reason:
                problems.append(
                    {"platform": platform, "reason": reason, "path": rel.as_posix()}
                )
                continue
            options[(platform, rel.as_posix())] = opts
            writes.append((platform, rel, fmt, None))
            continue
        if rel.name == "AGENTS.md":
            mode = "stamp-or-missing"
        writes.append((platform, rel, fmt, mode if isinstance(mode, str) else None))
    if not saw_project and not problems:
        problems.append({"platform": platform, "reason": "no_project_instruction"})
    return writes, problems


def _split_options(entry: dict) -> tuple[dict, str | None]:
    """always_on, file_cap, and budget from a trigger-rules entry. All optional.

    No always_on list means every composed article is always on. A list means
    those ids are always on and the rest are written for the model to open.
    The caps are host measurements the environment states; materialize only
    reports against them.
    """
    opts: dict = {}
    always_on = entry.get("always_on")
    if always_on is not None:
        if not isinstance(always_on, list) or not all(
            isinstance(item, str) and item.strip() for item in always_on
        ):
            return {}, "always_on_invalid"
        opts["always_on"] = [item.strip() for item in always_on]
    for key in ("file_cap", "budget"):
        value = entry.get(key)
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            return {}, "cap_invalid"
        opts[key] = value
    return opts, None


def _skill_roots(
    platform: str, definition: dict
) -> tuple[list[tuple[str, Path]], list[dict]]:
    entries = definition.get("skills") or []
    if not isinstance(entries, list):
        return [], [{"platform": platform, "reason": "skills_not_a_list"}]
    roots: list[tuple[str, Path]] = []
    problems: list[dict] = []
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("scope") != "project":
            continue
        raw_path = entry.get("path")
        rel, err = _project_rel(raw_path)
        if err or rel is None:
            item = {"platform": platform, "reason": err or "missing_path"}
            if isinstance(raw_path, str):
                item["path"] = raw_path
            problems.append(item)
            continue
        roots.append((platform, rel))
    return roots, problems


def _plan_definition(
    platform: str, definition: object, options: dict[tuple[str, str], dict]
) -> tuple[
    list[tuple[str, Path, str, str | None]],
    list[tuple[str, Path]],
    list[dict],
]:
    if not isinstance(definition, dict):
        return [], [], [{"platform": platform, "reason": "not_a_definition"}]
    writes, problems = _instruction_writes(platform, definition, options)
    if not writes:
        return [], [], problems
    roots, skill_problems = _skill_roots(platform, definition)
    return writes, roots, problems + skill_problems


def plan_platforms() -> tuple[PlatformPlan | None, dict | None]:
    """The apply plan for this process's install root.

    No environment file, and no ``INSITU_ROOT``, both mean the ``agents``
    default. A present file that is not a usable list is an error. The vault
    ``config/surfaces.yaml`` is not a list.
    """
    reg = registry_root()
    if reg is None or not (reg / "platforms.yaml").is_file():
        writes, roots, problems = _plan_definition(
            AGENTS_PLATFORM, _agents_definition(), {}
        )
        return PlatformPlan("default", writes, roots, problems), None
    path = reg / "platforms.yaml"
    try:
        data = read_yaml(path)
    except VaultReadError:
        return None, _platforms_invalid(path)
    if not isinstance(data, dict) or not isinstance(data.get("enabled"), list):
        return None, _platforms_invalid(path)
    catalog = data.get("platforms")
    if catalog is None:
        catalog = {}
    if not isinstance(catalog, dict):
        return None, _platforms_invalid(path)
    names: list[str] = []
    for name in data["enabled"]:
        if not isinstance(name, str) or not name.strip():
            return None, _platforms_invalid(path)
        names.append(name)
    writes: list[tuple[str, Path, str, str | None]] = []
    roots: list[tuple[str, Path]] = []
    unapplied: list[dict] = []
    options: dict[tuple[str, str], dict] = {}
    for name in names:
        if name not in catalog:
            unapplied.append({"platform": name, "reason": "no_definition"})
            continue
        got, skill_roots, problems = _plan_definition(name, catalog[name], options)
        writes.extend(got)
        roots.extend(skill_roots)
        unapplied.extend(problems)
    return PlatformPlan("platforms", writes, roots, unapplied, options), None


def _render_protocol(vault_root: Path, resolved: dict) -> str:
    header = render_header(
        vault_root,
        resolved["project"],
        [item["id"] for item in resolved["core"]],
        resolved.get("classes"),
    )
    sections = [header]
    menu = render_on_demand(resolved.get("on_demand") or [])
    if menu:
        sections.append(menu)
    sections.extend(item["content"] for item in resolved["core"])
    return "\n\n".join(sections) + "\n"


def _render_cursor_adapter(project: str, protocol_text: str) -> str:
    return (
        "---\n"
        "alwaysApply: true\n"
        f"description: Insitu composed protocol for {project}\n"
        "---\n\n"
        f"{protocol_text}"
    )


def split_rule_name(article_id: str) -> str:
    """The rule file for one article. Segments never hold a dot, so the name is unique."""
    return SPLIT_ARTICLE_PREFIX + article_id.replace("/", ".") + ".md"


def _yaml_scalar(text: str) -> str:
    """One line, quoted only when YAML needs it."""
    flat = " ".join(text.split())
    out = yaml.safe_dump(flat, width=10**9, allow_unicode=True).strip()
    if out.endswith("\n..."):
        out = out[: -len("\n...")].strip()
    return out


def _trigger_front(always_on: bool, description: str) -> str:
    if always_on or not description.strip():
        return "---\ntrigger: always_on\n---\n"
    return (
        "---\ntrigger: model_decision\n"
        f"description: {_yaml_scalar(description)}\n---\n"
    )


def has_rule_stamp(text: str) -> bool:
    """True when the body after any frontmatter opens with the Insitu stamp."""
    _front, body = split_frontmatter(text.lstrip("﻿"))
    stripped = body.lstrip()
    if not stripped.startswith("<!--"):
        return False
    end = stripped.find("-->")
    return end >= 0 and "insitu-generated:" in stripped[:end]


def _render_split(
    vault_root: Path, resolved: dict, always_on: list[str] | None
) -> tuple[dict[str, str], dict]:
    """File name to text for a trigger-rules folder, and what landed where.

    The index carries the full header and the on-demand menu, always on. Each
    composed article gets its own file, so no single file nears a host's
    per-file cut. An article without a description stays always on: the
    description is what the model reads to decide whether to open it.
    """
    key = resolved["project"]
    composed = [item["id"] for item in resolved["core"]]
    listed = None if always_on is None else set(always_on)
    header = render_header(vault_root, key, composed, resolved.get("classes"))
    index = [_trigger_front(True, ""), header]
    menu = render_on_demand(resolved.get("on_demand") or [])
    if menu:
        index.append(menu)
    files = {SPLIT_INDEX: "\n\n".join(index) + "\n"}
    on: list[str] = []
    off: list[str] = []
    for item in resolved["core"]:
        description = str(item.get("description") or "")
        always = listed is None or item["id"] in listed or not description.strip()
        (on if always else off).append(item["id"])
        stamp = f"<!-- insitu-generated: article {item['id']}, project {key} -->"
        files[split_rule_name(item["id"])] = (
            _trigger_front(always, description) + stamp + "\n\n" + item["content"] + "\n"
        )
    placed = {"always_on": on, "model_decision": off}
    if listed is not None:
        unknown = [aid for aid in always_on or [] if aid not in set(composed)]
        if unknown:
            placed["always_on_unknown"] = unknown
    return files, placed


def _write_split(
    work: Path,
    platform: str,
    rel: Path,
    files: dict[str, str],
    placed: dict,
    opts: dict,
    warnings: list[str],
) -> dict:
    """Write the folder, drop stamped rule files no longer composed, and measure.

    Only files this call would name, or stamped files with the Insitu names,
    are touched. Anything else in the folder is someone else's rule.
    """
    folder = work / rel
    folder.mkdir(parents=True, exist_ok=True)
    removed: list[str] = []
    for child in sorted(folder.iterdir()):
        name = child.name
        if not child.is_file() or name in files:
            continue
        if name != SPLIT_INDEX and not (
            name.startswith(SPLIT_ARTICLE_PREFIX) and name.endswith(".md")
        ):
            continue
        try:
            stale = has_rule_stamp(child.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        if stale:
            try:
                child.unlink()
            except OSError:
                warnings.append("adapter_write_failed")
                continue
            removed.append(name)
    written = 0
    for name, text in files.items():
        error = _write_text_bounded(
            folder / name, text, timeout=ADAPTER_WRITE_TIMEOUT_SECONDS
        )
        if error:
            warnings.append(error)
            continue
        written += 1

    # What the host reads is the file on disk, line endings included.
    sizes = {}
    for name, text in files.items():
        path = folder / name
        sizes[name] = path.stat().st_size if path.is_file() else len(text.encode("utf-8"))
    on_names = [SPLIT_INDEX] + [split_rule_name(aid) for aid in placed["always_on"]]
    always_bytes = sum(sizes[name] for name in on_names)
    agents = work / "AGENTS.md"
    agents_bytes = agents.stat().st_size if agents.is_file() else 0
    report: dict = {
        "surface": platform,
        "path": str(folder),
        "files": written,
        "always_on": len(placed["always_on"]),
        "model_decision": len(placed["model_decision"]),
        "always_on_bytes": always_bytes,
        "agents_md_bytes": agents_bytes,
    }
    if "budget" in opts:
        report["budget"] = opts["budget"]
        report["over_budget"] = always_bytes + agents_bytes > opts["budget"]
    if "file_cap" in opts:
        over = sorted(name for name, size in sizes.items() if size > opts["file_cap"])
        if over:
            report["over_file_cap"] = over
    if placed.get("always_on_unknown"):
        report["always_on_unknown"] = placed["always_on_unknown"]
    if removed:
        report["removed"] = removed
    return report


def _folder_key(work: Path) -> str | None:
    """The project key this folder is the checkout for, or None if it is not one.

    Same normalization the key itself gets when no project is named, so the
    comparison is between two keys rather than a key and a raw basename.
    """
    try:
        return validate_project_key(work.name)
    except InvalidIdentity:
        return None


def materialize(
    vault_or_root: Vault | Path | str,
    working_folder: str | Path,
    project: str | None = None,
) -> dict:
    vault = _as_vault(vault_or_root)
    work = Path(working_folder)

    reg = registry_root()
    inside = reg is not None and is_within(reg, work)
    if inside:
        derived = derive_key(reg, work)
        if derived is None:
            return {
                "ok": False,
                "error": "not_in_registry",
                "working_folder": str(work),
                "detail": (
                    "working folder is inside the install tree and is not a "
                    "chair in nexus.md. materialize will not guess a key from "
                    "the folder name."
                ),
            }
        if project is not None:
            try:
                named = validate_project_key(project)
            except InvalidIdentity as exc:
                return {
                    "ok": False,
                    "error": "invalid_identity",
                    "value": project,
                    "reason": str(exc),
                }
            tree = load_tree(reg)
            located = resolve(tree, named) if tree is not None else None
            named_address = located.address if located is not None else named
            if named_address != derived:
                return {
                    "ok": False,
                    "error": "folder_project_mismatch",
                    "project": named_address,
                    "folder": work.name,
                    "working_folder": str(work),
                    "detail": (
                        f"working folder {work.name!r} is the chair {derived!r} "
                        f"in nexus.md, not {named_address!r}."
                    ),
                }
        key = derived
    else:
        raw_key = project if project is not None else work.name
        try:
            key = validate_project_key(raw_key)
        except InvalidIdentity as exc:
            return {
                "ok": False,
                "error": "invalid_identity",
                "value": raw_key,
                "reason": str(exc),
            }
        if "/" in key:
            return {
                "ok": False,
                "error": "registry_required",
                "project": key,
                "detail": (
                    "an address key is derived from nexus.md. Set INSITU_ROOT "
                    "to the install root that holds that file."
                ),
            }

        # A named project must be the project this folder belongs to. Everywhere
        # else working_folder identifies the caller; here it is the destination,
        # and the operator gate only compares the two for a bound chair. An admin
        # is waved past that check, so without this one an admin sweep can write
        # one project's protocol over another project's checkout, and the skill
        # prune below would delete the generated skills it found there. Outside
        # an install tree the project key is the folder basename, so a mismatch
        # is an error for every class, including a pre-init vault.
        if project is not None and _folder_key(work) != key:
            return {
                "ok": False,
                "error": "folder_project_mismatch",
                "project": key,
                "folder": work.name,
                "working_folder": str(work),
                "detail": (
                    f"working folder {work.name!r} is not the checkout for {key!r}. "
                    "materialize writes into the folder it is given, so that "
                    "folder's basename must be the project key. A sweep names each "
                    "project's own checkout."
                ),
            }

    if not work.exists():
        return {
            "ok": False,
            "error": "working_folder_missing",
            "path": str(work),
            "project": key,
            "detail": (
                f"working folder {str(work)!r} does not exist. "
                "materialize writes into an existing checkout; it does not "
                "create one. Stop and ask which folder this project lives in."
            ),
        }
    if not work.is_dir():
        return {
            "ok": False,
            "error": "working_folder_not_directory",
            "path": str(work),
            "project": key,
            "detail": (
                f"working folder {str(work)!r} is not a directory. "
                "Stop and ask which folder this project lives in."
            ),
        }

    resolved = resolve_protocol(vault, key)
    if not resolved["ok"]:
        return resolved

    plan, err = plan_platforms()
    if err is not None:
        return err
    assert plan is not None

    protocol_text = _render_protocol(vault.root, resolved)

    warnings: list[str] = []
    protocol_removed = _remove_legacy_protocol(work, warnings)
    adapters: list[dict] = []
    unchanged: list[dict] = []
    split_reports: list[dict] = []
    for platform, rel, fmt, mode in plan.writes:
        dest = work / rel
        if fmt in SPLIT_FORMATS:
            opts = plan.options.get((platform, rel.as_posix()), {})
            files, placed = _render_split(vault.root, resolved, opts.get("always_on"))
            report = _write_split(work, platform, rel, files, placed, opts, warnings)
            split_reports.append(report)
            if report["files"] == len(files):
                adapters.append({"surface": platform, "path": str(dest)})
            continue
        if mode == "stamp-or-missing" and dest.is_file():
            try:
                existing = dest.read_text(encoding="utf-8")
            except OSError:
                warnings.append("adapter_write_failed")
                continue
            if not carries_insitu_stamp(existing):
                unchanged.append(
                    {
                        "platform": platform,
                        "path": str(dest),
                        "reason": "unstamped",
                    }
                )
                continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        body = (
            _render_cursor_adapter(key, protocol_text)
            if fmt == "mdc"
            else protocol_text
        )
        write_error = _write_text_bounded(
            dest, body, timeout=ADAPTER_WRITE_TIMEOUT_SECONDS
        )
        if write_error:
            warnings.append(write_error)
            continue
        adapters.append({"surface": platform, "path": str(dest)})

    composed = iter_composed_skills(vault, vault.projects[key])
    if isinstance(composed, dict):
        return composed
    skills_written: list[dict] = []
    skills_removed: list[dict] = []
    if plan.skills:
        skills_written, skills_removed = _write_mapped_skills(
            vault, work, key, plan.skills, composed
        )
    elif (
        composed
        and plan.source == "platforms"
        and plan.writes
    ):
        warnings.append("skills_need_surfaces")

    exclude_fields, exclude_warnings = _claude_excludes(
        vault, key, work, plan, inside=inside
    )
    warnings.extend(exclude_warnings)

    result: dict = {
        "ok": True,
        "project": key,
        "adapters": adapters,
        "skills": skills_written,
        "skills_removed": skills_removed,
        "warnings": warnings,
        "platform_source": plan.source,
        "unapplied": plan.unapplied,
    }
    if split_reports:
        result["rules"] = split_reports
    if protocol_removed:
        result["protocol_removed"] = protocol_removed
    if unchanged:
        result["unchanged"] = unchanged
    if plan.source == "default":
        result["platform"] = AGENTS_PLATFORM
    result.update(exclude_fields)
    return result


def _writes_claude(plan: PlatformPlan) -> bool:
    return any(platform == "claude" for platform, *_rest in plan.writes)


def _claude_excludes(vault, key: str, work: Path, plan: PlatformPlan, *, inside: bool):
    """Merge ancestor shim and rule excludes when this chair has its own protocol.

    A map with no role is skipped: that chair still loads an ancestor protocol,
    and an exclude would drop it. The install root has no ancestor inside the
    tree, so it is skipped too.
    """
    if not inside or not _writes_claude(plan):
        return {}, []
    project = vault.projects.get(key)
    if project is None or not project.roles:
        return {"claude_excludes_skipped": "no_role"}, []
    reg = registry_root()
    if reg is None:
        return {}, []
    globs = ancestor_globs(work, reg)
    if not globs:
        return {"claude_excludes_skipped": "no_ancestor"}, []
    path, error = merge_excludes(work, globs)
    if error:
        return {}, [error]
    if path is None:
        return {}, []
    return {"claude_excludes": str(path)}, []

