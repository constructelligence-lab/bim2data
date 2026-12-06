"""Project rules: your own data requirements, checked alongside the built-in QC.

A rules file is YAML (needs PyYAML) or JSON:

    rules:
      - name: External walls carry a fire rating
        select: {ifc_class: IfcWall, Pset_WallCommon.IsExternal: true}
        require: [Pset_WallCommon.FireRating]
        severity: error
      - name: Door marks are unique
        select: {ifc_class: IfcDoor}
        unique: [tag]
      - name: Door marks follow D-number
        select: {ifc_class: IfcDoor}
        pattern: {name: "^D\\\\d{3}$"}
      - name: Wall thickness is sane
        select: {ifc_class: IfcWall}
        range: {Qto_WallBaseQuantities.Width: [0.05, 1.0]}
      - name: Only approved layers
        select: {type: [LINE, LWPOLYLINE]}
        allowed: {layer: ["A-*", "S-*"]}

Fields are the flat column names of the CSV output (`name`, `ifc_class`, `storey`,
`Pset_WallCommon.FireRating`, `geometry.volume_m3`, `attr.MARK`, `layer`...).
`select` values may be a value, a list of values, or a glob pattern ("IfcWall*").
"""

from __future__ import annotations

import fnmatch
import json
import re
from collections import defaultdict
from typing import Any, Dict, List

from .model import Dataset
from .writers import flatten

SEVERITIES = ("error", "warning", "info")


class RulesError(ValueError):
    pass


def load_rules(path: str) -> List[Dict[str, Any]]:
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if path.lower().endswith((".yaml", ".yml")):
        try:
            import yaml
        except ImportError:
            raise RulesError("YAML rules need PyYAML: pip install pyyaml (or write the rules as JSON).")
        data = yaml.safe_load(text)
    else:
        data = json.loads(text)
    rules = data.get("rules") if isinstance(data, dict) else data
    if not isinstance(rules, list):
        raise RulesError("A rules file needs a top-level `rules:` list.")
    for i, r in enumerate(rules):
        if not isinstance(r, dict) or "name" not in r:
            raise RulesError(f"Rule {i + 1} needs a name.")
        if not any(k in r for k in ("require", "unique", "pattern", "range", "allowed", "forbid")):
            raise RulesError(f"Rule '{r['name']}' has nothing to check (require, unique, pattern, range, allowed or forbid).")
        if r.get("severity", "warning") not in SEVERITIES:
            raise RulesError(f"Rule '{r['name']}': severity must be one of {SEVERITIES}.")
    return rules


def _matches(value: Any, wanted: Any) -> bool:
    if isinstance(wanted, list):
        return any(_matches(value, w) for w in wanted)
    if isinstance(wanted, bool) or isinstance(value, bool):
        return str(value).lower() == str(wanted).lower()
    if isinstance(wanted, str) and any(c in wanted for c in "*?["):
        return value is not None and fnmatch.fnmatchcase(str(value), wanted)
    if isinstance(wanted, (int, float)) and isinstance(value, (int, float)):
        return float(value) == float(wanted)
    return value is not None and str(value) == str(wanted)


def _empty(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def apply_rules(ds: Dataset, rules: List[Dict[str, Any]]) -> None:
    """Add each rule as a check in qc_summary and its failures to qc_issues."""
    flat = [(r, flatten(r)) for r in ds.records]
    summary = ds.tables.setdefault("qc_summary", [])
    issues = ds.tables.setdefault("qc_issues", [])

    for rule in rules:
        name = "rule: " + rule["name"]
        sev = rule.get("severity", "warning")
        select = rule.get("select") or {}
        chosen = [(r, f) for r, f in flat if all(_matches(f.get(k, r.get(k)), v) for k, v in select.items())]
        failing = 0

        def fail(rec, detail):
            nonlocal failing
            failing += 1
            issues.append({"severity": sev, "check": name, "id": rec.get("id"),
                           "class_or_layer": rec.get("ifc_class") or rec.get("layer"),
                           "name": rec.get("name") or rec.get("block") or rec.get("text"), "detail": detail})

        for rec, f in chosen:
            problems = []
            for field in rule.get("require", []) or []:
                if _empty(f.get(field, rec.get(field))):
                    problems.append(f"{field} is missing")
            for field, rx in (rule.get("pattern") or {}).items():
                v = f.get(field, rec.get(field))
                if _empty(v) or not re.search(rx, str(v)):
                    problems.append(f"{field}={v!r} does not match {rx}")
            for field, bounds in (rule.get("range") or {}).items():
                v = f.get(field, rec.get(field))
                lo, hi = (bounds + [None, None])[:2]
                if _empty(v):
                    continue  # missing values are `require`'s job, not range's
                if not isinstance(v, (int, float)) or isinstance(v, bool):
                    problems.append(f"{field} is not a number ({v!r})")
                elif (lo is not None and v < lo) or (hi is not None and v > hi):
                    problems.append(f"{field}={v} outside [{lo}, {hi}]")
            for field, values in (rule.get("allowed") or {}).items():
                v = f.get(field, rec.get(field))
                if not _matches(v, values if isinstance(values, list) else [values]):
                    problems.append(f"{field}={v!r} is not allowed")
            for field, values in (rule.get("forbid") or {}).items():
                v = f.get(field, rec.get(field))
                if _matches(v, values if isinstance(values, list) else [values]):
                    problems.append(f"{field}={v!r} is forbidden")
            if problems:
                fail(rec, "; ".join(problems))

        for field in rule.get("unique", []) or []:
            seen: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
            for rec, f in chosen:
                v = f.get(field, rec.get(field))
                if not _empty(v):
                    seen[str(v)].append(rec)
            for v, recs in seen.items():
                if len(recs) > 1:
                    for rec in recs:
                        fail(rec, f"{field}={v!r} is used by {len(recs)} elements")

        total = len(chosen)
        summary.append({"check": name, "severity": sev, "description": rule.get("description") or rule["name"],
                        "failing": failing, "percent_failing": round(100.0 * failing / total, 1) if total else 0.0,
                        "selected": total})
    if rules:
        failing_ids = {i["id"] for i in issues if i["severity"] in ("error", "warning")}
        ds.meta["qc_records_without_errors_or_warnings"] = len(ds.records) - len(failing_ids & {r.get("id") for r in ds.records})
        ds.meta["rules_applied"] = len(rules)
        rank = {s: i for i, s in enumerate(SEVERITIES)}
        summary.sort(key=lambda c: (rank[c["severity"]], -c["failing"]))
