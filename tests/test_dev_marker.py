"""A shelf version a refresh changed after it landed is marked dev until a new version lands."""

from __future__ import annotations

from pathlib import Path

import yaml

from helpers import write_project, write_role

from insitu.harvest import harvest_provisions
from insitu.library import get_pack, list_packs
from insitu.validate import validate

ARTICLE = Path("home") / "articles" / "methodology" / "lamp-lighting.md"


def _vault(tmp_path: Path) -> Path:
    root = tmp_path / "vault"
    for name in ("articles", "projects", "config"):
        (root / name).mkdir(parents=True)
    return root


def _product(tmp_path: Path, version: str = "0.1.0") -> Path:
    root = tmp_path / "product"
    (root / ARTICLE).parent.mkdir(parents=True, exist_ok=True)
    if not (root / ARTICLE).exists():
        (root / ARTICLE).write_text("# Lamp lighting\n", encoding="utf-8")
    (root / "provisions").mkdir(exist_ok=True)
    manifest = {
        "id": "lamp-kit",
        "kind": "theme",
        "version": version,
        "articles": [{"id": "methodology/lamp-lighting", "path": ARTICLE.as_posix()}],
    }
    (root / "provisions" / "pack.yaml").write_text(yaml.safe_dump(manifest), encoding="utf-8")
    return root


def _refresh(vault: Path, product: Path) -> dict:
    plan = harvest_provisions(vault, product)
    assert plan["expected"]["refresh"] is True
    return harvest_provisions(vault, product, confirm=True, expected=plan["expected"])


def _lock(vault: Path) -> dict:
    return yaml.safe_load((vault / "library" / "lock.yaml").read_text(encoding="utf-8"))


def _wear(vault: Path) -> None:
    write_role(
        vault,
        "lamplighter",
        core=["methodology/lamp-lighting"],
        extra={"imports": [{"pack": "lamp-kit", "version": "0.1.0"}]},
    )
    write_project(vault, "harbor", roles=["lamplighter"], include_global=False)


def test_first_harvest_is_not_dev(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    out = harvest_provisions(vault, _product(tmp_path))
    assert out["harvested"] is True
    assert "dev" not in out
    assert _lock(vault)["lamp-kit"]["0.1.0"] == {"source": "harvest"}
    assert validate(vault)["findings"]["unreleased_pack"] == []


def test_a_refresh_that_changes_bytes_marks_the_version_dev(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    product = _product(tmp_path)
    harvest_provisions(vault, product)
    _wear(vault)
    (product / ARTICLE).write_text("# Lamp lighting\n\nTrim the wick first.\n", encoding="utf-8")

    done = _refresh(vault, product)
    assert done["dev"] is True
    assert "Bump the provisions version" in done["dev_note"]
    assert _lock(vault)["lamp-kit"]["0.1.0"] == {"source": "harvest", "dev": True}
    assert get_pack(vault, "lamp-kit")["versions"][0]["dev"] is True
    assert list_packs(vault)["packs"][0]["versions"][0]["dev"] is True
    assert validate(vault)["findings"]["unreleased_pack"] == [
        {"pack": "lamp-kit", "version": "0.1.0", "used_by": ["harbor"]}
    ]


def test_dev_holds_until_a_new_version_lands(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    product = _product(tmp_path)
    harvest_provisions(vault, product)
    (product / ARTICLE).write_text("# Lamp lighting\n\nv2\n", encoding="utf-8")
    _refresh(vault, product)
    (product / ARTICLE).write_text("# Lamp lighting\n\nv3\n", encoding="utf-8")
    again = _refresh(vault, product)
    assert again["dev"] is True

    unchanged = harvest_provisions(vault, product)
    assert unchanged["reason"] == "already_present"
    assert unchanged["dev"] is True

    released = harvest_provisions(vault, _product(tmp_path, version="0.2.0"))
    assert released["version"] == "0.2.0"
    assert "dev" not in released
    assert _lock(vault)["lamp-kit"]["0.2.0"] == {"source": "harvest"}
    assert validate(vault)["findings"]["unreleased_pack"] == []


def test_a_fetch_pack_refresh_that_changes_bytes_marks_dev(tmp_path: Path) -> None:
    from helpers import seed_pack_repo, write_pack_repos

    from insitu.library import fetch_pack

    vault = _vault(tmp_path)
    repo = tmp_path / "repo"
    pack_root = seed_pack_repo(repo, "harbor-kit", "0.1.0")
    write_pack_repos(vault, [{"name": "fixture", "path": str(repo)}])
    assert "dev" not in fetch_pack(vault, "harbor-kit", "0.1.0", repo="fixture")

    article = next((pack_root / "articles").rglob("*.md"))
    article.write_text(article.read_text(encoding="utf-8") + "\nA late edit.\n", encoding="utf-8")
    plan = fetch_pack(vault, "harbor-kit", "0.1.0", repo="fixture")
    done = fetch_pack(
        vault, "harbor-kit", "0.1.0", repo="fixture", confirm=True, expected=plan["expected"]
    )
    assert done["dev"] is True
    assert _lock(vault)["harbor-kit"]["0.1.0"]["dev"] is True
