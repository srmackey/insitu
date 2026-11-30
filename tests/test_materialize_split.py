"""trigger-rules: one rule file per composed article, plus an always-on index."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from helpers import write_article, write_platforms, write_project

from insitu.materialize import materialize, parse_header, split_rule_name
from insitu.status import project_status


def _seed(vault: Path) -> None:
    write_article(
        vault,
        "interaction/summary-first",
        "GLOBAL-CORE-BODY",
        description="Lead with the answer: then the reasons.",
    )
    write_article(
        vault,
        "interaction/how-i-work-with-ai",
        "PROJECT-CORE-BODY",
        description="How this person pairs with an agent.",
    )
    write_article(vault, "methodology/quiet", "QUIET-BODY", description=None)
    write_article(vault, "methodology/later", "LATER-BODY", description="Pull for later work.")
    write_project(vault, "_global", core=["interaction/summary-first"])
    write_project(
        vault,
        "river-ledger",
        core=["interaction/how-i-work-with-ai", "methodology/quiet"],
        on_demand=["methodology/later"],
    )


def _rules(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **entry) -> None:
    write_platforms(
        monkeypatch,
        tmp_path,
        ["ledger"],
        extra={
            "ledger": {
                "instructions": [
                    {"scope": "project", "path": "kit/rules", "format": "trigger-rules", **entry}
                ]
            }
        },
    )


def _front(text: str) -> dict:
    assert text.startswith("---\n")
    return yaml.safe_load(text[4 : text.index("\n---\n", 4)])


def _work(tmp_path: Path) -> Path:
    work = tmp_path / "river-ledger"
    work.mkdir()
    return work


def test_every_article_is_always_on_until_a_list_is_set(
    vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed(vault)
    _rules(monkeypatch, tmp_path)
    work = _work(tmp_path)

    result = materialize(vault, work, project="river-ledger")

    assert result["ok"] is True
    assert result["unapplied"] == []
    folder = work / "kit" / "rules"
    assert result["adapters"] == [{"surface": "ledger", "path": str(folder)}]
    names = sorted(p.name for p in folder.iterdir())
    assert names == sorted(
        [
            "insitu-protocol.md",
            split_rule_name("interaction/summary-first"),
            split_rule_name("interaction/how-i-work-with-ai"),
            split_rule_name("methodology/quiet"),
        ]
    )
    for name in names:
        assert _front((folder / name).read_text(encoding="utf-8")) == {"trigger": "always_on"}
    body = (folder / split_rule_name("interaction/summary-first")).read_text(encoding="utf-8")
    assert "GLOBAL-CORE-BODY" in body
    assert "PROJECT-CORE-BODY" not in body
    [report] = result["rules"]
    assert report["always_on"] == 3
    assert report["model_decision"] == 0


def test_the_index_carries_the_header_and_the_on_demand_menu_and_no_bodies(
    vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed(vault)
    _rules(monkeypatch, tmp_path)
    work = _work(tmp_path)
    materialize(vault, work, project="river-ledger")

    index = (work / "kit" / "rules" / "insitu-protocol.md").read_text(encoding="utf-8")
    header = parse_header(index)
    assert header is not None
    assert header["project"] == "river-ledger"
    assert header["articles"] == [
        "interaction/summary-first",
        "interaction/how-i-work-with-ai",
        "methodology/quiet",
    ]
    assert "# On demand" in index
    assert "`methodology/later`" in index
    assert "CORE-BODY" not in index
    assert "LATER-BODY" not in index


def test_a_list_makes_the_rest_model_decision_with_their_description(
    vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed(vault)
    _rules(monkeypatch, tmp_path, always_on=["interaction/how-i-work-with-ai"])
    work = _work(tmp_path)

    result = materialize(vault, work, project="river-ledger")

    folder = work / "kit" / "rules"
    listed = _front((folder / split_rule_name("interaction/how-i-work-with-ai")).read_text(encoding="utf-8"))
    assert listed == {"trigger": "always_on"}
    other = _front((folder / split_rule_name("interaction/summary-first")).read_text(encoding="utf-8"))
    # The colon in the description survives as YAML, not as a broken key.
    assert other == {
        "trigger": "model_decision",
        "description": "Lead with the answer: then the reasons.",
    }
    # No description means the model has nothing to decide on, so it stays on.
    quiet = _front((folder / split_rule_name("methodology/quiet")).read_text(encoding="utf-8"))
    assert quiet == {"trigger": "always_on"}
    [report] = result["rules"]
    assert report["always_on"] == 2
    assert report["model_decision"] == 1


def test_an_id_on_the_list_that_is_not_composed_is_named(
    vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed(vault)
    _rules(monkeypatch, tmp_path, always_on=["methodology/later", "methodology/quiet"])
    work = _work(tmp_path)
    result = materialize(vault, work, project="river-ledger")
    assert result["rules"][0]["always_on_unknown"] == ["methodology/later"]


def test_bytes_are_reported_against_the_stated_caps(
    vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed(vault)
    write_article(vault, "methodology/quiet", "Q" * 3000, description=None)
    _rules(monkeypatch, tmp_path, file_cap=2000, budget=1000)
    work = _work(tmp_path)
    (work / "AGENTS.md").write_text("A" * 300, encoding="utf-8")

    result = materialize(vault, work, project="river-ledger")

    [report] = result["rules"]
    folder = work / "kit" / "rules"
    on_bytes = sum(p.stat().st_size for p in folder.iterdir())
    assert report["always_on_bytes"] == on_bytes
    assert report["agents_md_bytes"] == 300
    assert report["budget"] == 1000
    assert report["over_budget"] is True
    assert report["over_file_cap"] == [split_rule_name("methodology/quiet")]


def test_no_caps_means_no_cap_fields(
    vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed(vault)
    _rules(monkeypatch, tmp_path)
    work = _work(tmp_path)
    [report] = materialize(vault, work, project="river-ledger")["rules"]
    assert "budget" not in report
    assert "over_budget" not in report
    assert "over_file_cap" not in report


def test_a_dropped_article_loses_its_file_and_other_rules_stay(
    vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed(vault)
    _rules(monkeypatch, tmp_path)
    work = _work(tmp_path)
    folder = work / "kit" / "rules"
    folder.mkdir(parents=True)
    (folder / "team-style.md").write_text("---\ntrigger: always_on\n---\nOURS\n", encoding="utf-8")
    # Same prefix, no stamp: not ours to delete.
    (folder / "insitu.hand-written.md").write_text("HAND\n", encoding="utf-8")
    materialize(vault, work, project="river-ledger")
    dropped = folder / split_rule_name("methodology/quiet")
    assert dropped.is_file()

    write_project(vault, "river-ledger", core=["interaction/how-i-work-with-ai"])
    result = materialize(vault, work, project="river-ledger")

    assert not dropped.exists()
    assert result["rules"][0]["removed"] == [split_rule_name("methodology/quiet")]
    assert (folder / "team-style.md").read_text(encoding="utf-8").endswith("OURS\n")
    assert (folder / "insitu.hand-written.md").read_text(encoding="utf-8") == "HAND\n"


def test_a_bad_always_on_list_is_unapplied_and_a_sibling_still_writes(
    vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed(vault)
    write_platforms(
        monkeypatch,
        tmp_path,
        ["grok", "ledger"],
        extra={
            "ledger": {
                "instructions": [
                    {
                        "scope": "project",
                        "path": "kit/rules",
                        "format": "trigger-rules",
                        "always_on": "interaction/summary-first",
                    }
                ]
            }
        },
    )
    work = _work(tmp_path)
    result = materialize(vault, work, project="river-ledger")
    assert result["unapplied"] == [
        {"platform": "ledger", "reason": "always_on_invalid", "path": "kit/rules"}
    ]
    assert not (work / "kit").exists()
    assert (work / ".grok" / "rules" / "insitu-protocol.md").is_file()


@pytest.mark.parametrize("value", [0, -5, True, "60000"])
def test_a_bad_cap_is_unapplied(
    vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: object
) -> None:
    _seed(vault)
    _rules(monkeypatch, tmp_path, budget=value)
    work = _work(tmp_path)
    result = materialize(vault, work, project="river-ledger")
    assert result["unapplied"][0]["reason"] == "cap_invalid"
    assert "rules" not in result


def test_project_status_reads_the_index(
    vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _seed(vault)
    _rules(monkeypatch, tmp_path)
    work = _work(tmp_path)
    materialize(vault, work, project="river-ledger")

    status = project_status(vault, work, project="river-ledger")

    assert status["ok"] is True
    assert status["disk"]["protocol"]["path"].endswith("insitu-protocol.md")
    assert status["disk"]["current"] is True
    assert status["disk"]["adapters"] == [
        {"surface": "ledger", "path": "kit/rules", "present": True}
    ]
