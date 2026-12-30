"""The drift contract: the definition file, the JSON report, the rule list and the check."""

from __future__ import annotations

import datetime
import json
import re
from pathlib import Path

import pytest

from conftest import tree_snapshot
from stratarc import cli, drift, drift_definition, drift_records
from tests.test_schemas import FIXTURES, describe, validator

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "notes-cli" / "source"
PLAN = "---\ntype: plan\nstatus: INPRG\ndate-revised: 2026-01-01\n---\n\n# Plan\n"
TIERS = {"warn": {"minItems": 1, "minAgeDays": 0}, "decide": {"minItems": 3, "minAgeDays": 2}, "block": {"minItems": 6, "minAgeDays": 7}}


@pytest.fixture(autouse=True)
def scratch(tmp_path, monkeypatch):
    for name in ("home", "projects"):
        (tmp_path / name).mkdir()
    monkeypatch.setenv("STRATARC_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("STRATARC_PROJECTS_DIR", str(tmp_path / "projects"))


@pytest.fixture
def root(tmp_path) -> Path:
    """A made-up source root with one error (a pointer to nothing) and one info finding (a stale plan)."""
    source = tmp_path / "source"
    (source / "projects-root").mkdir(parents=True)
    (source / "stratarc.toml").write_text("", encoding="utf-8")
    (source / "plan.md").write_text(PLAN, encoding="utf-8")
    (source / "latest.pointer").write_text("gone.md\n", encoding="utf-8")
    return source


def define(root: Path, **document) -> None:
    (root / "drift.json").write_text(json.dumps({"schemaVersion": 1, **document}), encoding="utf-8")


def run(root: Path, capsys, *argv: str) -> tuple[int, dict]:
    code = cli.main(["--root", str(root), "drift", "--format", "json", *argv])
    return code, json.loads(capsys.readouterr().out)


def severities(report: dict) -> dict[str, str]:
    return {f["rule"]: f["severity"] for f in report["findings"]}


def test_the_report_matches_its_schema_and_the_same_drift_keeps_its_id(root, capsys):
    define(root, tiers=TIERS, waivers=[{"rule": "dc-plan-stale", "reason": "paused", "expires": "2999-01-01"}])
    before = tree_snapshot(root)
    code, first = run(root, capsys)
    errors = list(validator("drift-report").iter_errors(first))
    assert not errors, describe(errors)
    assert code == 6
    assert first["definition"] == {"files": ["drift.json"], "ignored": [], "tiers": TIERS}
    assert first["counts"] == {"error": 1, "warn": 0, "info": 0, "waived": 1}
    assert first["waived"][0]["waiver"] == {"reason": "paused", "expires": "2999-01-01"}
    _code, second = run(root, capsys)
    assert [f["id"] for f in second["findings"] + second["waived"]] == [f["id"] for f in first["findings"] + first["waived"]]
    assert tree_snapshot(root) == before


def test_an_id_survives_another_day_and_another_severity_and_differs_between_findings(root):
    def ids(day):
        return {f.rule: f.id() for f in drift.from_levels("", drift_records.check(root, None, day))}

    first = ids(datetime.date(2026, 3, 1))
    assert first == ids(datetime.date(2026, 3, 2))
    assert len(set(first.values())) == len(first) == 2
    finding = drift.Finding("cp-stale", "error", "a", "AGENTS.md", "m", "h")
    assert drift.apply_rules([finding], {"cp-stale": "info"})[0].id() == finding.id()


def test_a_rule_set_to_off_gives_no_finding_and_another_severity_moves_the_exit_status(root, capsys):
    assert run(root, capsys)[0] == 6
    define(root, rules={"dc-pointer-dangling": "off"})
    code, report = run(root, capsys)
    assert (code, severities(report)) == (0, {"dc-plan-stale": "info"})
    define(root, rules={"dc-pointer-dangling": "warn"})
    code, report = run(root, capsys)
    assert (code, severities(report)["dc-pointer-dangling"]) == (0, "warn")
    define(root, rules={"dc-pointer-dangling": "off", "dc-plan-stale": "error"})
    code, report = run(root, capsys)
    assert (code, severities(report)) == (6, {"dc-plan-stale": "error"})


def test_an_expired_waiver_covers_nothing_and_is_a_finding(root, capsys):
    define(root, waivers=[{"rule": "dc-pointer-dangling", "reason": "r", "expires": "2020-01-01"}])
    code, report = run(root, capsys)
    assert code == 6
    assert set(severities(report)) == {"dc-pointer-dangling", "dc-plan-stale", "dc-waiver"}
    assert report["waived"] == []


@pytest.mark.parametrize(
    ("document", "at"),
    [
        ({"rules": {"cp-lost": "off"}}, "rules.cp-lost"),
        ({"tiers": {**TIERS, "block": {"minItems": 6, "minAgeDays": 1}}}, "tiers.block.minAgeDays"),
        ({"waivers": [{"rule": "cp-stale", "expires": "2027-01-01"}]}, "waivers[0].reason"),
        ({"waivers": [{"rule": "cp-stale", "reason": "r"}]}, "waivers[0].expires"),
        ({"waivers": [{"rule": "cp-stale", "reason": "r", "expires": "2027-02-30"}]}, "waivers[0].expires"),
    ],
)
def test_a_wrong_definition_is_refused_by_name_and_never_reported_as_clean(root, capsys, document, at):
    define(root, **document)
    code, report = run(root, capsys, "check")
    assert (code, report["ok"], [p["at"] for p in report["problems"]]) == (2, False, [at])
    for argv in ([], ["--source"], ["rules"]):
        assert cli.main(["--root", str(root), "drift", *argv]) == 2
        assert at in capsys.readouterr().err


def test_the_check_accepts_a_good_file_a_missing_one_and_a_candidate_elsewhere(root, tmp_path, capsys):
    assert run(root, capsys, "check")[0] == 0
    define(root, tiers=TIERS)
    assert run(root, capsys, "check")[0] == 0
    candidate = tmp_path / "candidate.json"
    candidate.write_text("{", encoding="utf-8")
    code, report = run(root, capsys, "check", str(candidate))
    assert (code, report["file"], report["problems"][0]["at"]) == (2, "candidate.json", "(file)")
    assert run(root, capsys, "check", str(tmp_path / "absent.json"))[0] == 2


@pytest.mark.parametrize("kind", ["valid", "invalid"])
def test_the_code_and_the_schema_agree_over_every_fixture(kind):
    cases = sorted((FIXTURES / "drift" / kind).glob("*.json"))
    assert cases
    for path in cases:
        document = json.loads(path.read_text(encoding="utf-8"))
        assert (not drift_definition.problems(document)) == validator("drift").is_valid(document) == (kind == "valid"), path.name


def test_the_two_old_files_still_work_until_the_new_one_is_there(root, capsys):
    (root / "drift-waivers.json").write_text(json.dumps({"waivers": [{"rule": "dc-pointer-dangling", "reason": "r", "expires": "2999-01-01"}]}), encoding="utf-8")
    policy = root / "workbench" / "control-plane" / "drift-policy.json"
    policy.parent.mkdir(parents=True)
    policy.write_text(json.dumps({"tiers": TIERS, "other": True}), encoding="utf-8")
    old = ["drift-waivers.json", "workbench/control-plane/drift-policy.json"]
    code, report = run(root, capsys)
    assert (code, severities(report)) == (0, {"dc-plan-stale": "info"})
    assert report["definition"] == {"files": old, "ignored": [], "tiers": TIERS}
    define(root)
    code, report = run(root, capsys)
    assert code == 6
    assert report["definition"] == {"files": ["drift.json"], "ignored": old, "tiers": None}


def test_a_source_root_with_no_projects_folder_reports_it_and_does_not_crash(root, capsys):
    (root / "projects-root").rmdir()
    code, report = run(root, capsys)
    found = next(f for f in report["findings"] if f["rule"] == "cp-layout")
    assert (code, found["severity"], found["path"]) == (6, "info", "projects-root")


def test_the_worked_example_reports_without_an_error(capsys):
    code, report = run(EXAMPLE, capsys)
    assert (code, report["counts"]["error"]) == (0, 0)


def test_the_envelope_gives_the_report_as_data(root, capsys):
    assert cli.main(["--json", "--root", str(root), "drift", "--format", "json"]) == 6
    data = json.loads(capsys.readouterr().out)["data"]
    assert data["report"]["schema"] == "stratarc-drift/1"
    assert cli.main(["--json", "--root", str(root), "drift"]) == 6
    assert "report" not in json.loads(capsys.readouterr().out)["data"]


def test_every_rule_is_listed_with_its_meaning_its_own_severities_and_its_setting(root, capsys):
    define(root, rules={"cp-stale": "warn"})
    code, listed = run(root, capsys, "rules")
    assert code == 0
    assert [r["id"] for r in listed["rules"]] == list(drift.RULES)
    assert {r["id"]: r["setting"] for r in listed["rules"] if r["setting"]} == {"cp-stale": "warn"}
    assert all(r["meaning"] and r["severities"] for r in listed["rules"])


def test_the_listed_severities_hold_every_one_the_checks_give():
    given = set()
    for module in (drift, __import__("stratarc.drift_levels", fromlist=["x"]), drift_records):
        text = Path(module.__file__).read_text(encoding="utf-8")
        given |= set(re.findall(r'(?:add|Finding)\("([a-z-]+)", "(error|warn|info)"', text))
        given |= {(rule, level) for rule, level in re.findall(r'rule, severity, hint = "([a-z-]+)", "(error|warn|info)"', text)}
    assert len(given) > 15
    for rule, level in given:
        assert level in drift_definition.RULES[rule][1], (rule, level)


def test_the_session_line_follows_the_definition_and_never_fails(root, tmp_path, monkeypatch, capsys):
    checkout = tmp_path / "projects" / "demo"
    (checkout / ".git").mkdir(parents=True)
    (checkout / "AGENTS.md").write_text("See [the guide](docs/gone.md).\n", encoding="utf-8")
    monkeypatch.chdir(checkout)
    assert drift.main(["--root", str(root), "--here"]) == 0
    assert "1 drift findings" in capsys.readouterr().out
    define(root, rules={"lv-dead-reference": "off"})
    assert drift.main(["--root", str(root), "--here"]) == 0
    assert capsys.readouterr().out == ""
    define(root, rules={"nope": "off"})
    assert drift.main(["--root", str(root), "--here"]) == 0
    assert "stratarc drift check" in capsys.readouterr().out
