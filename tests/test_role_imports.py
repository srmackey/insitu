"""A native role names members that live in a shelf pack (role `imports:`)."""

from __future__ import annotations

from pathlib import Path

import yaml

from helpers import seed_pack_repo, write_article, write_pack_repos, write_project, write_role

from insitu.library import consumers_of, fetch_pack, remove_pack
from insitu.mutate import create_role, update_role
from insitu.resolve import iter_composed_skills, resolve_protocol
from insitu.store import load_vault
from insitu.validate import validate

KIT = [{"pack": "harbor-kit", "version": "0.1.0"}]


def _shelf(tmp_path: Path) -> tuple[Path, Path]:
    vault = tmp_path / "vault"
    for name in ("articles", "projects", "config"):
        (vault / name).mkdir(parents=True)
    repo = tmp_path / "repo"
    seed_pack_repo(repo, "harbor-kit", "0.1.0")
    write_pack_repos(vault, [{"name": "fixture", "path": str(repo)}])
    assert fetch_pack(vault, "harbor-kit", "0.1.0", repo="fixture")["ok"] is True
    return vault, repo


def _core(result: dict) -> dict[str, str]:
    return {item["id"]: item["content"] for item in result["core"]}


def test_role_member_with_no_native_copy_composes_from_the_imported_pack(tmp_path: Path) -> None:
    vault, _repo = _shelf(tmp_path)
    write_role(
        vault,
        "dockhand",
        core=["methodology/dock-rule"],
        skills=["close-hatch"],
        extra={"imports": KIT},
    )
    write_project(vault, "alpha", roles=["dockhand"], include_global=False)

    result = resolve_protocol(vault, "alpha")
    assert result["ok"] is True
    assert "methodology/dock-rule" in _core(result)
    assert "shadowed" not in result
    skills = iter_composed_skills(load_vault(vault), load_vault(vault).projects["alpha"])
    assert [skill.id for skill in skills] == ["close-hatch"]


def test_without_imports_the_same_role_is_a_missing_article(tmp_path: Path) -> None:
    vault, _repo = _shelf(tmp_path)
    write_role(vault, "dockhand", core=["methodology/dock-rule"])
    write_project(vault, "alpha", roles=["dockhand"], include_global=False)

    result = resolve_protocol(vault, "alpha")
    assert result["ok"] is False
    assert result["error"] == "missing_article"


def test_native_copy_wins_and_is_named_as_shadowed(tmp_path: Path) -> None:
    vault, _repo = _shelf(tmp_path)
    write_article(vault, "methodology/dock-rule", "The native wording.")
    write_role(vault, "dockhand", core=["methodology/dock-rule"], extra={"imports": KIT})
    write_project(vault, "alpha", roles=["dockhand"], include_global=False)

    result = resolve_protocol(vault, "alpha")
    assert result["ok"] is True
    assert "The native wording." in _core(result)["methodology/dock-rule"]
    assert result["shadowed"] == [
        {
            "id": "methodology/dock-rule",
            "kind": "article",
            "role": "dockhand",
            "pack": "harbor-kit",
            "version": "0.1.0",
        }
    ]
    report = validate(vault)
    assert [row["id"] for row in report["findings"]["shadowed_role_member"]] == [
        "methodology/dock-rule"
    ]


def test_global_role_imports_reach_a_chair_that_includes_global(tmp_path: Path) -> None:
    vault, _repo = _shelf(tmp_path)
    write_role(vault, "dockhand", core=["methodology/dock-rule"], extra={"imports": KIT})
    write_project(vault, "_global", roles=["dockhand"])
    write_project(vault, "alpha", include_global=True)

    result = resolve_protocol(vault, "alpha")
    assert result["ok"] is True
    assert "methodology/dock-rule" in _core(result)


def test_validate_takes_shelf_members_and_reports_a_broken_role_pin(tmp_path: Path) -> None:
    vault, _repo = _shelf(tmp_path)
    write_role(vault, "dockhand", core=["methodology/dock-rule"], extra={"imports": KIT})
    write_role(
        vault,
        "stranded",
        core=["methodology/dock-rule"],
        extra={"imports": [{"pack": "harbor-kit", "version": "9.9.9"}]},
    )
    issues = validate(vault)["issues"]
    assert not any(
        row.get("kind") == "missing_article" and row.get("role") == "dockhand" for row in issues
    )
    assert any(row.get("role") == "stranded" and row.get("list") == "imports" for row in issues)


def test_a_role_pin_keeps_its_version_on_the_shelf_and_names_wearers(tmp_path: Path) -> None:
    vault, repo = _shelf(tmp_path)
    write_role(vault, "dockhand", core=["methodology/dock-rule"], extra={"imports": KIT})
    write_project(vault, "alpha", roles=["dockhand"], include_global=False)

    assert consumers_of(load_vault(vault), "harbor-kit", "0.1.0") == [
        {"project": "alpha", "kind": "role", "role": "dockhand"}
    ]
    seed_pack_repo(repo, "harbor-kit", "0.1.1")
    seeded = fetch_pack(vault, "harbor-kit", "0.1.1", repo="fixture")
    assert seeded["ok"] is True
    assert seeded["removed"] == []
    assert (vault / "library" / "harbor-kit" / "0.1.0").is_dir()

    refused = remove_pack(vault, "harbor-kit", "0.1.0")
    assert refused["ok"] is False
    assert refused["error"] == "pack_cited_by_role"
    assert refused["roles"] == ["dockhand"]


def test_create_and_update_role_accept_members_the_imports_carry(tmp_path: Path) -> None:
    vault, _repo = _shelf(tmp_path)
    refused = create_role(vault, "dockhand", core=["methodology/dock-rule"])
    assert refused["error"] == "missing_article"

    made = create_role(vault, "dockhand", core=["methodology/dock-rule"], imports=KIT)
    assert made["ok"] is True
    raw = yaml.safe_load((vault / "roles" / "dockhand.yaml").read_text(encoding="utf-8"))
    assert raw["imports"] == KIT

    write_role(vault, "deckhand", core=[])
    preview = update_role(vault, "deckhand", add_skills=["close-hatch"], imports=KIT)
    assert preview["ok"] is True and preview.get("written") is not True
    done = update_role(
        vault,
        "deckhand",
        add_skills=["close-hatch"],
        imports=KIT,
        confirm=True,
        expected=preview["expected"],
    )
    assert done["written"] is True

    stranding = update_role(vault, "dockhand", imports=[])
    assert stranding["ok"] is False
    assert stranding["error"] == "missing_article"


def test_role_import_of_a_version_not_on_the_shelf_is_refused(tmp_path: Path) -> None:
    vault, _repo = _shelf(tmp_path)
    result = create_role(
        vault,
        "dockhand",
        core=[],
        imports=[{"pack": "harbor-kit", "version": "9.9.9"}],
    )
    assert result["ok"] is False
    assert result["error"] == "version_missing"


def test_deleting_a_graduated_native_copy_keeps_the_role_member(tmp_path: Path) -> None:
    from insitu.mutate import delete_article

    vault, _repo = _shelf(tmp_path)
    write_article(vault, "methodology/dock-rule", "The native wording.")
    write_role(vault, "dockhand", core=["methodology/dock-rule"], extra={"imports": KIT})
    write_role(vault, "deckhand", core=["methodology/dock-rule"])
    write_project(vault, "alpha", roles=["dockhand"], include_global=False)

    plan = delete_article(vault, "methodology/dock-rule", why="graduated")
    assert plan["expected"]["roles"] == ["deckhand"]
    assert plan["from_shelf"] == [
        {"role": "dockhand", "pack": "harbor-kit", "version": "0.1.0"}
    ]
    done = delete_article(
        vault, "methodology/dock-rule", why="graduated", confirm=True, expected=plan["expected"]
    )
    assert done["written"] is True

    kept = yaml.safe_load((vault / "roles" / "dockhand.yaml").read_text(encoding="utf-8"))
    stripped = yaml.safe_load((vault / "roles" / "deckhand.yaml").read_text(encoding="utf-8"))
    assert kept["core"] == ["methodology/dock-rule"]
    assert stripped["core"] == []
    result = resolve_protocol(vault, "alpha")
    assert result["ok"] is True
    assert "The native wording." not in _core(result)["methodology/dock-rule"]
    assert "shadowed" not in result


def test_deleting_a_graduated_native_skill_keeps_the_role_skill(tmp_path: Path) -> None:
    from helpers import write_skill

    from insitu.mutate import delete_skill

    vault, _repo = _shelf(tmp_path)
    write_skill(vault, "close-hatch", "# close-hatch\n")
    write_role(vault, "dockhand", core=[], skills=["close-hatch"], extra={"imports": KIT})
    write_project(vault, "alpha", roles=["dockhand"], include_global=False)

    plan = delete_skill(vault, "close-hatch")
    assert plan["expected"]["roles"] == []
    assert plan["from_shelf"][0]["role"] == "dockhand"
    delete_skill(vault, "close-hatch", confirm=True, expected=plan["expected"])
    kept = yaml.safe_load((vault / "roles" / "dockhand.yaml").read_text(encoding="utf-8"))
    assert kept["skills"] == ["close-hatch"]
    skills = iter_composed_skills(load_vault(vault), load_vault(vault).projects["alpha"])
    assert [skill.id for skill in skills] == ["close-hatch"]
