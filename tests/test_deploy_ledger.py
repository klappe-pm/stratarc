"""How the deploy ledger file is written: privately, and through a link a dotfile manager made."""

from __future__ import annotations

import json
import stat
from pathlib import Path

import pytest

from stratarc import deploy_ledger
from stratarc._safe_files import SafeFileError


def test_a_new_ledger_is_private(stratarc_home: Path) -> None:
    deploy_ledger.record("claude", {"/x/a"})
    path = deploy_ledger.ledger_path()
    assert not path.is_symlink()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert deploy_ledger.load() == {"claude": {"/x/a"}}


def test_a_linked_ledger_keeps_its_link_and_the_file_it_leads_to_is_written(stratarc_home: Path) -> None:
    real = stratarc_home / "dotfiles" / "deployed.json"
    real.parent.mkdir()
    real.write_text(json.dumps({"schema_version": 1, "runtimes": {"codex": ["/x/b"]}}), encoding="utf-8")
    path = deploy_ledger.ledger_path()
    path.parent.mkdir(parents=True)
    path.symlink_to(real)

    deploy_ledger.record("claude", {"/x/a"})
    deploy_ledger.forget("codex", {"/x/b"})

    assert path.is_symlink() and path.readlink() == real
    assert deploy_ledger.load() == {"claude": {"/x/a"}}
    assert json.loads(real.read_text(encoding="utf-8"))["runtimes"] == {"claude": ["/x/a"]}
    assert stat.S_IMODE(real.stat().st_mode) == 0o600
    assert sorted(p.name for p in path.parent.iterdir()) == ["deployed.json"]


def test_a_ledger_link_that_leads_nowhere_is_refused_and_left_alone(stratarc_home: Path) -> None:
    missing = stratarc_home / "missing.json"
    path = deploy_ledger.ledger_path()
    path.parent.mkdir(parents=True)
    path.symlink_to(missing)

    with pytest.raises(SafeFileError):
        deploy_ledger.record("claude", {"/x/a"})

    assert path.is_symlink() and path.readlink() == missing
    assert not missing.exists()
