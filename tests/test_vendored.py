"""Vendored files stay exactly as recorded in vendored.json.

Each copy is checked where the package is imported from, so the test also covers the built wheel.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from conftest import PACKAGE_DIR, REPO_ROOT

RECORD = REPO_ROOT / "vendored.json"


def records() -> list[dict]:
    return json.loads(RECORD.read_text(encoding="utf-8"))["components"]


def installed(to: str) -> Path:
    package, _, rest = to.partition("/")
    assert package == "stratarc", f"{to}: a vendored file must live in the stratarc package"
    return PACKAGE_DIR / rest


def test_every_vendored_file_matches_its_recorded_hash():
    problems = []
    for component in records():
        for entry in component["files"]:
            path = installed(entry["to"])
            if not path.is_file():
                problems.append(f"{entry['to']}: missing")
                continue
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest != entry["sha256"]:
                problems.append(f"{entry['to']}: was edited; copy the release over it and record its hash")
    assert not problems, "\n".join(problems)


def test_every_vendored_component_is_mit_licensed_like_this_package():
    text = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("MIT License")
    for component in records():
        assert component["license"] == "MIT", component["name"]
        assert component["license_file"] == "LICENSE", component["name"]

