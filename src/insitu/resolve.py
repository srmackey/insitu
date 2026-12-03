"""Compose a project protocol from disk (DESIGN.md §8)."""

from __future__ import annotations

import re
from pathlib import Path

from insitu.identity import (
    GLOBAL_PROJECT,
    InvalidIdentity,
    project_dirname,
    validate_project_key,
    validate_role_id,
    validate_skill_id,
    validate_article_id,
)
from insitu.library import concrete_version, newer_than_pin, record_member_ids, sync_latest
from insitu.models import ImportRecord, PackVersion, Project, Role, Skill, Article, Vault
from insitu.operators import load_operators
from insitu.provisions import conflicts_within, resolve_article
from insitu.size import size_fields, total_size
from insitu.store import both_keys_present, load_vault


def _as_vault(vault_or_root: Vault | Path | str) -> Vault:
    if isinstance(vault_or_root, Vault):
        return vault_or_root
    return load_vault(vault_or_root)


def first_wins(*sequences: list[str]) -> list[str]:
    ids: list[str] = []
    seen: set[str] = set()
    for sequence in sequences:
        for article_id in sequence:
            if article_id in seen:
                continue
            seen.add(article_id)
            ids.append(article_id)
    return ids


def compose_core_ids(global_core: list[str], project_core: list[str]) -> list[str]:
    return first_wins(global_core, project_core)


def expand_role_groups(
    vault: Vault, role_ids: list[str], field: str
) -> list[list[str]] | dict:
    """Per-role lists for one-level expand. Returns groups or an error dict."""
    groups: list[list[str]] = []
    for raw_id in role_ids:
        try:
            rid = validate_role_id(raw_id)
        except InvalidIdentity as exc:
            return _identity_error(raw_id, exc)
        role = vault.roles.get(rid)
        if role is None:
            return {"ok": False, "error": "missing_role", "id": rid}
        groups.append(list(getattr(role, field)))
    return groups


def expand_role_field(
    vault: Vault, role_ids: list[str], field: str
) -> list[str] | dict:
    """One-level expand of role core/on_demand. Returns ids or an error dict."""
    groups = expand_role_groups(vault, role_ids, field)
    if isinstance(groups, dict):
        return groups
    return first_wins(*groups)


def composed_global_segments(
    vault: Vault,
) -> tuple[list[str], list[tuple[str, PackVersion]], list[str]] | dict:
    """Injection order for `_global`: role core, imported core, native core.

    Import on-demand and skills stay on `_global`. A chair receives the core
    members only, and only when it includes global.
    """
    if GLOBAL_PROJECT not in vault.projects:
        return [], [], []
    global_proj = vault.projects[GLOBAL_PROJECT]
    expanded = expand_role_field(vault, global_proj.roles, "core")
    if isinstance(expanded, dict):
        return expanded
    imported = expand_import_field(vault, global_proj.imports, "core")
    if isinstance(imported, dict):
        return imported
    return expanded, imported, list(global_proj.core)


def composed_global_core(vault: Vault) -> list[str] | dict:
    segments = composed_global_segments(vault)
    if isinstance(segments, dict):
        return segments
    roles, imported, native = segments
    return first_wins(roles, [article_id for article_id, _pack in imported], native)


def _identity_error(value: str, exc: InvalidIdentity) -> dict:
    return {
        "ok": False,
        "error": "invalid_identity",
        "value": value,
        "reason": str(exc),
    }


_LEADING_H1 = re.compile(r"\A\s*#[ \t]+[^\n]*\n?")


def composed_body(article: Article) -> str:
    """The article body as it appears in a composed protocol, always headed.

    The heading comes from frontmatter `title`, and a leading H1 already in
    the body is replaced rather than doubled. Composition joins bodies with a
    blank line, so a body that opened without a heading used to read as more
    prose under the article before it. There is no way to author that now.
    """
    body = _LEADING_H1.sub("", article.content or "", count=1).strip()
    heading = "# " + article.title.rstrip()
    if not body:
        return heading
    return heading + "\n\n" + body


def _core_item(article: Article) -> dict:
    content = composed_body(article)
    item = {
        "id": article.id,
        "title": article.title,
        "description": article.description,
        "tags": list(article.tags),
        "content": content,
    }
    item.update(size_fields(content))
    return item


def _on_demand_item(article: Article) -> dict:
    item = {
        "id": article.id,
        "title": article.title,
        "description": article.description,
    }
    item.update(size_fields(article.content))
    return item


def _lookup_article(
    vault: Vault, raw_id: str, pack: PackVersion | None = None
) -> dict | Article:
    try:
        article_id = validate_article_id(raw_id)
    except InvalidIdentity as exc:
        return _identity_error(raw_id, exc)
    if pack is not None:
        article = pack.articles.get(article_id)
        if article is None:
            return {
                "ok": False,
                "error": "missing_article",
                "id": article_id,
                "pack": pack.pack_id,
                "version": pack.version,
            }
        return article
    article = vault.articles.get(article_id)
    if article is None:
        return {"ok": False, "error": "missing_article", "id": article_id}
    return article


def role_import_packs(vault: Vault, role: Role) -> list[PackVersion] | dict:
    """The shelf packs a role's `imports:` names, in the order listed."""
    packs: list[PackVersion] = []
    for record in role.imports:
        resolved = concrete_version(vault, record)
        if isinstance(resolved, dict):
            return {**resolved, "role": role.id}
        pack = vault.library.get(record.pack, {}).get(resolved)
        if pack is None:
            return {
                "ok": False,
                "error": "broken_pin",
                "role": role.id,
                "pack": record.pack,
                "version": resolved,
            }
        packs.append(pack)
    return packs


def _role_ids_in_play(vault: Vault, proj: Project) -> list[str]:
    """This map's roles, plus `_global`'s when the map includes global."""
    ids: list[str] = []
    include_global = False if proj.key == GLOBAL_PROJECT else proj.include_global
    if include_global and GLOBAL_PROJECT in vault.projects:
        ids.extend(vault.projects[GLOBAL_PROJECT].roles)
    ids.extend(proj.roles)
    return ids


def _roles_in_play(vault: Vault, role_ids: list[str]) -> list[Role]:
    roles: list[Role] = []
    seen: set[str] = set()
    for raw_id in role_ids:
        role = vault.roles.get(raw_id)
        if role is None or role.id in seen:
            continue
        seen.add(role.id)
        roles.append(role)
    return roles


def role_shelf(vault: Vault, role_ids: list[str]) -> dict:
    """What the named roles take from the shelf instead of from native.

    A role member with a native copy resolves natively, as it always has. A
    member with none resolves from the first pack in that role's `imports:`
    that carries it. That is what lets an article graduate into a pack and
    lose its native copy without breaking every chair that wears the role.

    Returns `{"articles": {id: Article}, "skills": {id: Skill}, "shadowed":
    [...]}`, or an error dict. `shadowed` names native copies that a role's
    imported pack also carries: native wins, and the duplicate is the drift
    that a graduated article left behind.
    """
    articles: dict[str, Article] = {}
    skills: dict[str, Skill] = {}
    shadowed: list[dict] = []
    for role in _roles_in_play(vault, role_ids):
        if not role.imports:
            continue
        packs = role_import_packs(vault, role)
        if isinstance(packs, dict):
            return packs
        for raw_id in first_wins(list(role.core), list(role.on_demand)):
            try:
                article_id = validate_article_id(raw_id)
            except InvalidIdentity:
                continue
            holder = next((p for p in packs if article_id in p.articles), None)
            if holder is None:
                continue
            if article_id in vault.articles:
                shadowed.append(
                    {
                        "id": article_id,
                        "kind": "article",
                        "role": role.id,
                        "pack": holder.pack_id,
                        "version": holder.version,
                    }
                )
            elif article_id not in articles:
                articles[article_id] = holder.articles[article_id]
        for raw_id in role.skills:
            try:
                skill_id = validate_skill_id(raw_id)
            except InvalidIdentity:
                continue
            holder = next((p for p in packs if skill_id in p.skills), None)
            if holder is None:
                continue
            if skill_id in vault.skills:
                shadowed.append(
                    {
                        "id": skill_id,
                        "kind": "skill",
                        "role": role.id,
                        "pack": holder.pack_id,
                        "version": holder.version,
                    }
                )
            elif skill_id not in skills:
                skills[skill_id] = holder.skills[skill_id]
    return {"articles": articles, "skills": skills, "shadowed": shadowed}


def _lookup_role_member(vault: Vault, raw_id: str, shelf: dict) -> dict | Article:
    """Native first, then what a role imports. Anything else is not a role's."""
    found = _lookup_article(vault, raw_id)
    if isinstance(found, dict) and found.get("error") == "missing_article":
        from_shelf = shelf["articles"].get(found["id"])
        if from_shelf is not None:
            return from_shelf
    return found


def expand_import_groups(
    vault: Vault, records: list[ImportRecord], field: str
) -> list[tuple[list[str], PackVersion]] | dict:
    groups: list[tuple[list[str], PackVersion]] = []
    seen: dict[str, str] = {}
    for record in records:
        resolved = concrete_version(vault, record)
        if isinstance(resolved, dict):
            if record.version != "latest":
                return {
                    "ok": False,
                    "error": "broken_pin",
                    "pack": record.pack,
                    "version": record.version,
                }
            return resolved
        pack = vault.library.get(record.pack, {}).get(resolved)
        if pack is None:
            return {
                "ok": False,
                "error": "broken_pin",
                "pack": record.pack,
                "version": resolved,
            }
        ids = record_member_ids(record, pack, field)
        for sid in ids:
            origin = f"{record.pack}@{resolved}"
            if sid in seen:
                return {
                    "ok": False,
                    "error": "duplicate_import_article",
                    "id": sid,
                    "pack": record.pack,
                    "version": resolved,
                }
            seen[sid] = origin
        groups.append((ids, pack))
    return groups


def expand_import_skills(
    vault: Vault, records: list[ImportRecord]
) -> list[tuple[str, PackVersion]] | dict:
    out: list[tuple[str, PackVersion]] = []
    seen: dict[str, str] = {}
    for record in records:
        resolved = concrete_version(vault, record)
        if isinstance(resolved, dict):
            if not record.is_capability() and not record.skills:
                continue
            if record.version != "latest":
                return {
                    "ok": False,
                    "error": "broken_pin",
                    "pack": record.pack,
                    "version": record.version,
                }
            return resolved
        pack = vault.library.get(record.pack, {}).get(resolved)
        if pack is None:
            if not record.is_capability() and not record.skills:
                continue
            return {
                "ok": False,
                "error": "broken_pin",
                "pack": record.pack,
                "version": resolved,
            }
        if record.is_capability():
            ids = list(pack.role.skills) if pack.role is not None else []
        elif record.skills:
            ids = list(record.skills)
        else:
            continue
        for sid in ids:
            origin = f"{record.pack}@{resolved}"
            if sid in seen:
                return {
                    "ok": False,
                    "error": "duplicate_import_skill",
                    "id": sid,
                    "pack": record.pack,
                    "version": resolved,
                }
            seen[sid] = origin
            out.append((sid, pack))
    return out


def iter_composed_skills(vault: Vault, proj: Project) -> list[Skill] | dict:
    items: list[Skill] = []
    seen: set[str] = set()
    from_import: set[str] = set()
    role_ids = expand_role_field(vault, proj.roles, "skills")
    if isinstance(role_ids, dict):
        return role_ids
    shelf = role_shelf(vault, list(proj.roles))
    if "error" in shelf:
        return shelf
    for raw_id in role_ids:
        try:
            skill_id = validate_skill_id(raw_id)
        except InvalidIdentity as exc:
            return _identity_error(raw_id, exc)
        if skill_id in seen:
            continue
        skill = vault.skills.get(skill_id) or shelf["skills"].get(skill_id)
        if skill is None:
            return {"ok": False, "error": "missing_skill", "id": skill_id}
        seen.add(skill_id)
        items.append(skill)
    imported = expand_import_skills(vault, proj.imports)
    if isinstance(imported, dict):
        return imported
    for raw_id, pack in imported:
        try:
            skill_id = validate_skill_id(raw_id)
        except InvalidIdentity as exc:
            return _identity_error(raw_id, exc)
        if skill_id in seen:
            return {
                "ok": False,
                "error": "duplicate_import_skill",
                "id": skill_id,
                "pack": pack.pack_id,
                "version": pack.version,
            }
        skill = pack.skills.get(skill_id)
        if skill is None:
            return {
                "ok": False,
                "error": "missing_skill",
                "id": skill_id,
                "pack": pack.pack_id,
                "version": pack.version,
            }
        seen.add(skill_id)
        from_import.add(skill_id)
        items.append(skill)
    for raw_id in proj.skills:
        try:
            skill_id = validate_skill_id(raw_id)
        except InvalidIdentity as exc:
            return _identity_error(raw_id, exc)
        if skill_id in from_import:
            return {
                "ok": False,
                "error": "duplicate_import_skill",
                "id": skill_id,
            }
        if skill_id in seen:
            continue
        skill = vault.skills.get(skill_id)
        if skill is None:
            return {"ok": False, "error": "missing_skill", "id": skill_id}
        seen.add(skill_id)
        items.append(skill)
    return items


def expand_import_field(
    vault: Vault, records: list[ImportRecord], field: str
) -> list[tuple[str, PackVersion]] | dict:
    groups = expand_import_groups(vault, records, field)
    if isinstance(groups, dict):
        return groups
    out: list[tuple[str, PackVersion]] = []
    seen: set[str] = set()
    for ids, pack in groups:
        for sid in ids:
            if sid in seen:
                continue
            seen.add(sid)
            out.append((sid, pack))
    return out


def import_notices(vault: Vault, records: list[ImportRecord]) -> list[dict]:
    notices: list[dict] = []
    for record in records:
        if record.version == "latest":
            continue
        newer = newer_than_pin(vault, record.pack, record.version)
        if newer:
            notices.append(
                {"pack": record.pack, "pinned": record.version, "newer": newer}
            )
    return notices


def attributed_core_sources(vault: Vault, proj: Project) -> list[dict] | dict:
    """Winning core ids grouped by source. First-wins. Empty groups omitted."""
    include_global = False if proj.key == GLOBAL_PROJECT else proj.include_global
    seen: set[str] = set()
    groups: list[dict] = []

    def take(kind: str, ids: list[str], **extra: str) -> None:
        kept: list[str] = []
        for sid in ids:
            if sid in seen:
                continue
            seen.add(sid)
            kept.append(sid)
        if kept:
            row: dict = {"kind": kind, "articles": kept}
            row.update(extra)
            groups.append(row)

    if include_global:
        composed = composed_global_core(vault)
        if isinstance(composed, dict):
            return composed
        take("_global", composed)

    role_groups = expand_role_groups(vault, proj.roles, "core")
    if isinstance(role_groups, dict):
        return role_groups
    for rid, ids in zip(proj.roles, role_groups):
        take("role", first_wins(list(ids)), id=rid)

    import_groups = expand_import_groups(vault, proj.imports, "core")
    if isinstance(import_groups, dict):
        return import_groups
    for ids, pack in import_groups:
        take("import", list(ids), pack=pack.pack_id, version=pack.version)

    take("project", list(proj.core))
    return groups


def resolve_protocol(vault_or_root: Vault | Path | str, project: str) -> dict:
    """Compose core + on-demand index for a project key."""
    try:
        key = validate_project_key(project)
    except InvalidIdentity as exc:
        return _identity_error(project, exc)

    vault = _as_vault(vault_or_root)
    if key not in vault.projects:
        return {
            "ok": False,
            "error": "project_missing",
            "project": key,
            "missing_path": str(vault.root / "projects" / project_dirname(key)),
        }

    proj = vault.projects[key]
    both = _both_keys_error(vault, key)
    if both is not None:
        return both
    pulled = False
    for record in proj.imports:
        if record.version == "latest" and sync_latest(vault, record.pack):
            pulled = True
    role_records = [
        record
        for role in _roles_in_play(vault, _role_ids_in_play(vault, proj))
        for record in role.imports
    ]
    for record in role_records:
        if record.version == "latest" and sync_latest(vault, record.pack):
            pulled = True
    if pulled:
        vault = load_vault(vault.root)
        proj = vault.projects[key]
    include_global = False if key == GLOBAL_PROJECT else proj.include_global
    global_roles: list[str] = []
    global_imports: list[tuple[str, PackVersion]] = []
    global_native: list[str] = []
    if include_global:
        segments = composed_global_segments(vault)
        if isinstance(segments, dict):
            return segments
        global_roles, global_imports, global_native = segments

    # Imposed sets run broadest to narrowest, and both run ahead of anything
    # the map chose. `_global` is the universal imposition and can be opted
    # out of; a class obligation is narrower and cannot, so it sits after
    # `_global` and before the first thing this project asked for.
    operators = load_operators(vault.root)
    obligation_core, obligation_on_demand = operators.obligations_for(key)
    prohibited = set(operators.prohibitions_for(key))

    shelf = role_shelf(vault, _role_ids_in_play(vault, proj))
    if "error" in shelf:
        return shelf

    role_core = expand_role_field(vault, proj.roles, "core")
    if isinstance(role_core, dict):
        return role_core
    role_on_demand = expand_role_field(vault, proj.roles, "on_demand")
    if isinstance(role_on_demand, dict):
        return role_on_demand
    import_core = expand_import_field(vault, proj.imports, "core")
    if isinstance(import_core, dict):
        return import_core
    import_on_demand = expand_import_field(vault, proj.imports, "on_demand")
    if isinstance(import_on_demand, dict):
        return import_on_demand

    excluded: list[dict] = []

    def _drop(article_id: str, list_name: str) -> bool:
        """A prohibited article is excluded from the composition and named.

        Refusing the whole resolve would be enforcement bought at the price of
        the chair's protocol, on a map its own occupant may never have edited.
        Excluding the article enforces the prohibition exactly, and reporting
        it means nobody has to guess why their map and their protocol differ.
        """
        if article_id not in prohibited:
            return False
        entry = {
            "id": article_id,
            "list": list_name,
            "prohibited_by": operators.prohibiting_class(key, article_id),
        }
        if entry not in excluded:
            excluded.append(entry)
        return True

    core_items: list[dict] = []
    seen_core: set[str] = set()
    for raw_id in global_roles:
        if raw_id in seen_core or _drop(raw_id, "core"):
            continue
        found = _lookup_role_member(vault, raw_id, shelf)
        if isinstance(found, dict):
            return found
        core_items.append(_core_item(found))
        seen_core.add(found.id)
    for raw_id, pack in global_imports:
        if raw_id in seen_core or _drop(raw_id, "core"):
            continue
        found = _lookup_article(vault, raw_id, pack=pack)
        if isinstance(found, dict):
            return found
        core_items.append(_core_item(found))
        seen_core.add(found.id)
    for raw_id in first_wins(global_native, obligation_core, role_core):
        if raw_id in seen_core or _drop(raw_id, "core"):
            continue
        found = _lookup_role_member(vault, raw_id, shelf)
        if isinstance(found, dict):
            return found
        core_items.append(_core_item(found))
        seen_core.add(found.id)
    for raw_id, pack in import_core:
        if raw_id in seen_core or _drop(raw_id, "core"):
            continue
        found = _lookup_article(vault, raw_id, pack=pack)
        if isinstance(found, dict):
            return found
        core_items.append(_core_item(found))
        seen_core.add(found.id)
    for raw_id in first_wins(list(proj.core)):
        if raw_id in seen_core or _drop(raw_id, "core"):
            continue
        found = _lookup_article(vault, raw_id)
        if isinstance(found, dict):
            return found
        core_items.append(_core_item(found))
        seen_core.add(found.id)

    composed_skills = iter_composed_skills(vault, proj)
    if isinstance(composed_skills, dict):
        return composed_skills
    skill_items: list[dict] = []
    for skill in composed_skills:
        item = {
            "id": skill.id,
            "name": skill.name,
            "description": skill.description,
        }
        item.update(size_fields(skill.content))
        skill_items.append(item)

    on_demand_items: list[dict] = []
    seen_on_demand: set[str] = set()
    for raw_id in first_wins(obligation_on_demand, role_on_demand):
        if raw_id in seen_core or _drop(raw_id, "on_demand"):
            continue
        found = _lookup_role_member(vault, raw_id, shelf)
        if isinstance(found, dict):
            return found
        on_demand_items.append(_on_demand_item(found))
        seen_on_demand.add(found.id)
    for raw_id, pack in import_on_demand:
        if raw_id in seen_on_demand or _drop(raw_id, "on_demand"):
            continue
        found = _lookup_article(vault, raw_id, pack=pack)
        if isinstance(found, dict):
            return found
        on_demand_items.append(_on_demand_item(found))
        seen_on_demand.add(found.id)
    for raw_id in first_wins(list(proj.on_demand)):
        if raw_id in seen_on_demand or _drop(raw_id, "on_demand"):
            continue
        found = _lookup_article(vault, raw_id)
        if isinstance(found, dict):
            return found
        on_demand_items.append(_on_demand_item(found))
        seen_on_demand.add(found.id)

    skills_size = total_size([skill.content for skill in composed_skills])
    skills_size["count"] = skills_size.pop("article_count")

    notices = import_notices(vault, proj.imports)
    if include_global and GLOBAL_PROJECT in vault.projects:
        seen_pins = {(item["pack"], item["pinned"]) for item in notices}
        for item in import_notices(vault, vault.projects[GLOBAL_PROJECT].imports):
            pin = (item["pack"], item["pinned"])
            if pin in seen_pins:
                continue
            notices.append(item)
            seen_pins.add(pin)

    result = {
        "ok": True,
        "project": key,
        "include_global": include_global,
        "roles": list(proj.roles),
        "classes": operators.classes_for(key),
        "size": total_size([item["content"] for item in core_items]),
        "core": core_items,
        "on_demand": on_demand_items,
        "skills": skill_items,
        "skills_size": skills_size,
        "newer_available": notices,
    }
    # Warn, never refuse. A write is refused where someone chose it; by the time
    # a conflict reaches resolution it may have arrived from an upstream pack on
    # a `latest` pin, and failing here would leave a chair that changed nothing
    # unable to open a session at all.
    here = [
        found
        for found in (
            resolve_article(vault, item["id"]) for item in core_items + on_demand_items
        )
        if found is not None
    ]
    clashes = conflicts_within(here)
    if clashes:
        result["conflicts"] = clashes
    # Without this, the same map.yaml composes differently depending on a file
    # the reader cannot see from here, and nothing in the result says so.
    if obligation_core or obligation_on_demand:
        result["imposed"] = [
            {
                "id": article_id,
                "list": list_name,
                "imposed_by": operators.imposing_class(key, article_id),
            }
            for list_name, ids in (
                ("core", obligation_core),
                ("on_demand", obligation_on_demand),
            )
            for article_id in ids
        ]
    if excluded:
        result["excluded"] = excluded
    # Native wins over a role's imported copy, which is right while an article
    # is graduating and wrong once it has: the two drift. Say so every time.
    if shelf["shadowed"]:
        result["shadowed"] = shelf["shadowed"]
    return result


def _both_keys_error(vault: Vault, project: str) -> dict | None:
    if GLOBAL_PROJECT in vault.projects:
        global_proj = vault.projects[GLOBAL_PROJECT]
        if both_keys_present(global_proj.raw):
            return {
                "ok": False,
                "error": "both_keys_present",
                "project": GLOBAL_PROJECT,
            }
        for raw_role in global_proj.roles:
            role = vault.roles.get(raw_role)
            if role is not None and both_keys_present(role.raw):
                return {"ok": False, "error": "both_keys_present", "role": role.id}
    proj = vault.projects[project]
    if both_keys_present(proj.raw):
        return {"ok": False, "error": "both_keys_present", "project": project}
    for raw_role in proj.roles:
        role = vault.roles.get(raw_role)
        if role is not None and both_keys_present(role.raw):
            return {"ok": False, "error": "both_keys_present", "role": role.id}
    return None
