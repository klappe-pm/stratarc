"""What counts as drift: one file, `drift.json`, beside the control plane file in the source root.

It holds three things, each optional: the severity of a rule or `off`, the waivers, and the tiers. `stratarc drift` applies the first two. The tiers say when drift has gone on long enough to matter; this tool only checks and reports them, for a program that watches drift over time.

A source root without `drift.json` is read as before: the waivers come from `drift-waivers.json` beside the control plane file, and the tiers from `workbench/control-plane/drift-policy.json`. Once `drift.json` exists those two are not read, and the report names any that are still there.

`problems` is the standard library equivalent of data/schema/drift.schema.json, plus the three checks a schema cannot express: a real date, tiers whose days never go down, and a known rule. The tests hold the two in agreement.
"""

from __future__ import annotations

import dataclasses
import datetime
import json
import pathlib
import re

from stratarc import paths

FILE_NAME = "drift.json"
OLD_WAIVERS = "drift-waivers.json"
OLD_TIERS = "workbench/control-plane/drift-policy.json"
SCHEMA_VERSION = 1
SEVERITIES = ("error", "warn", "info")
OFF = "off"
TIERS = ("warn", "decide", "block")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")

# Every rule: what it means, and the severities it reports when the definition does not set one.
RULES: dict[str, tuple[str, tuple[str, ...]]] = {
    "cp-missing": ("a file the control plane delivers is absent from the checkout", ("error",)),
    "cp-stale": ("a delivered file differs from what a sync would write now", ("error",)),
    "cp-unregistered": ("a checkout under the projects root that no manifest row claims", ("warn",)),
    "cp-layout": ("a checkout under the wrong status folder, more than one checkout for a project, or a source root with no projects folder", ("error", "warn", "info")),
    "lv-undeclared-nested": ("an instruction file below the checkout root that the project root does not declare", ("warn",)),
    "lv-surface-split": ("sibling surfaces in a nested folder that differ where one should be a copy of the other", ("error",)),
    "lv-fact-conflict": ("a nested file and an ancestor give different commands for the same job", ("error",)),
    "lv-restated": ("a nested file repeats a paragraph of an ancestor word for word", ("warn",)),
    "lv-dead-reference": ("a link or path in an instruction file that does not resolve", ("warn", "info")),
    "dc-pointer-dangling": ("a .pointer file whose target is missing, or that names no path or more than one", ("error",)),
    "dc-dated-reference": ("an instruction file, hook or script cites a dated file name that a pointer already names", ("warn",)),
    "dc-superseded-cited": ("a record marked superseded is still cited as current by an instruction file", ("warn",)),
    "dc-supersede-unpaired": ("record A supersedes B but B does not name A, or the reverse", ("warn",)),
    "dc-two-homes": ("the same plan or decision sits in the project root and in the checkout with different content", ("error",)),
    "dc-plan-stale": ("a plan with status INPRG or REVIEW that has not been revised for a set number of days", ("info",)),
    "dc-waiver": ("a drift waiver that has expired or is missing its rule, reason or expiry date", ("warn",)),
    "in-dangling": ("a reference inside the source root that does not resolve", ("error", "warn", "info")),
    "in-retired-name": ("text naming a retired rule", ("error", "warn", "info")),
}

Problem = tuple[str, str]


class DefinitionError(Exception):
    """The definition cannot be used. The message names the file and every entry that is wrong."""


@dataclasses.dataclass(frozen=True)
class Definition:
    rules: dict[str, str] = dataclasses.field(default_factory=dict)
    waivers: list[dict] = dataclasses.field(default_factory=list)
    tiers: dict[str, dict] | None = None
    files: list[str] = dataclasses.field(default_factory=list)
    ignored: list[str] = dataclasses.field(default_factory=list)


def definition_file(root: pathlib.Path) -> pathlib.Path:
    return paths.control_plane_file(root).parent / FILE_NAME


def _unknown(entry: dict, known: tuple[str, ...], at: str) -> list[Problem]:
    return [(f"{at}{key}", "is not a known key") for key in entry if key not in known]


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _tier_problems(tiers: object) -> list[Problem]:
    if not isinstance(tiers, dict):
        return [("tiers", "must be an object")]
    found = _unknown(tiers, TIERS, "tiers.")
    days: list[tuple[str, float]] = []
    for name in TIERS:
        at = f"tiers.{name}"
        if name not in tiers:
            found.append((at, "is missing"))
            continue
        tier = tiers[name]
        if not isinstance(tier, dict):
            found.append((at, "must be an object"))
            continue
        found += _unknown(tier, ("minItems", "minAgeDays"), f"{at}.")
        items, age = tier.get("minItems"), tier.get("minAgeDays")
        if not _number(items) or items != int(items) or items < 1:
            found.append((f"{at}.minItems", "must be a whole number of 1 or more"))
        if not _number(age) or age < 0:
            found.append((f"{at}.minAgeDays", "must be a number of 0 or more"))
        else:
            days.append((name, age))
    for (before, low), (after, high) in zip(days, days[1:]):
        if high < low:
            found.append((f"tiers.{after}.minAgeDays", f"must not be lower than {before}, which has {low}"))
    return found


def _waiver_problems(waivers: object) -> list[Problem]:
    if not isinstance(waivers, list):
        return [("waivers", "must be a list")]
    found: list[Problem] = []
    for index, waiver in enumerate(waivers):
        at = f"waivers[{index}]"
        if not isinstance(waiver, dict):
            found.append((at, "must be an object"))
            continue
        found += _unknown(waiver, ("rule", "project", "path", "reason", "expires"), f"{at}.")
        if waiver.get("rule") not in list(RULES):
            found.append((f"{at}.rule", f"{waiver.get('rule')!r} is not a drift rule" if "rule" in waiver else "is missing"))
        for key in ("project", "path"):
            if key in waiver and not isinstance(waiver[key], str):
                found.append((f"{at}.{key}", "must be text"))
        reason = waiver.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            found.append((f"{at}.reason", "is missing"))
        expires = waiver.get("expires")
        if not isinstance(expires, str) or not DATE.fullmatch(expires):
            found.append((f"{at}.expires", "must be a date such as 2027-01-31"))
        else:
            try:
                datetime.date.fromisoformat(expires)
            except ValueError:
                found.append((f"{at}.expires", f"{expires} is not a real date"))
    return found


def problems(document: object) -> list[Problem]:
    """Every way a definition is wrong, as where it is and what is wrong. Empty when it can be used."""
    if not isinstance(document, dict):
        return [("(file)", "must hold one JSON object")]
    found = _unknown(document, ("$schema", "schemaVersion", "rules", "waivers", "tiers"), "")
    version = document.get("schemaVersion")
    if not _number(version) or version != SCHEMA_VERSION:
        found.append(("schemaVersion", f"must be {SCHEMA_VERSION}"))
    if "$schema" in document and not isinstance(document["$schema"], str):
        found.append(("$schema", "must be text"))
    rules = document.get("rules", {})
    if not isinstance(rules, dict):
        found.append(("rules", "must be an object"))
    else:
        for rule, setting in rules.items():
            if rule not in RULES:
                found.append((f"rules.{rule}", "is not a drift rule"))
            if setting not in [*SEVERITIES, OFF]:
                found.append((f"rules.{rule}", f"must be one of {', '.join([*SEVERITIES, OFF])}"))
    found += _waiver_problems(document.get("waivers", []))
    if "tiers" in document:
        found += _tier_problems(document["tiers"])
    return found


def read(path: pathlib.Path) -> tuple[dict, list[Problem]]:
    """The document in a definition file and its problems. A file that cannot be read is a problem, not an exception."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        return {}, [("(file)", f"cannot be read: {error.strerror}")]
    except ValueError as error:
        return {}, [("(file)", f"is not JSON: {error}")]
    found = problems(document)
    return (document if isinstance(document, dict) else {}), found


def _shown(path: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


def load_waivers(root: pathlib.Path) -> list[dict]:
    """The waivers in drift-waivers.json beside the control plane file, or none."""
    file = paths.control_plane_file(root).parent / OLD_WAIVERS
    if not file.is_file():
        return []
    return list(json.loads(file.read_text(encoding="utf-8")).get("waivers", []))


def _old_tiers(file: pathlib.Path) -> dict | None:
    """The tiers of the old policy file, or None when it is absent or does not hold three usable tiers."""
    try:
        tiers = json.loads(file.read_text(encoding="utf-8")).get("tiers")
        kept = {name: {key: tiers[name][key] for key in ("minItems", "minAgeDays")} for name in TIERS}
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return None
    return None if _tier_problems(kept) else kept


def load(root: pathlib.Path) -> Definition:
    """The definition in force for a source root. Raises DefinitionError when `drift.json` is there and cannot be used."""
    file = definition_file(root)
    old_waivers = file.parent / OLD_WAIVERS
    old_tiers = root / OLD_TIERS
    if file.is_file():
        document, found = read(file)
        if found:
            raise DefinitionError(f"{_shown(file, root)} cannot be used: " + "; ".join(f"{at} {message}" for at, message in found))
        ignored = [_shown(old, root) for old in (old_waivers, old_tiers) if old.is_file()]
        return Definition(document.get("rules", {}), document.get("waivers", []), document.get("tiers"), [_shown(file, root)], ignored)
    tiers = _old_tiers(old_tiers)
    files = [_shown(old, root) for old, used in ((old_waivers, old_waivers.is_file()), (old_tiers, tiers is not None)) if used]
    return Definition({}, load_waivers(root), tiers, files, [])
