"""Validate an IFC model against a buildingSMART IDS (Information Delivery Specification) file.

IDS is the open standard for "what data must this model carry". The checking is done by the
reference implementation, ifctester (`pip install bim2data[ids]`).
"""

from __future__ import annotations

from typing import Any, Dict

from .model import Dataset


class IdsError(RuntimeError):
    pass


def check_ids(ds: Dataset, ifc_path: str, ids_path: str) -> Dict[str, Any]:
    """Add `ids_summary` and `ids_failures` tables to an IFC dataset; return counts."""
    try:
        import ifcopenshell
        from ifctester import ids
    except ImportError:
        raise IdsError("IDS checking needs ifctester: pip install 'bim2data[ids]'")
    if ds.kind != "ifc":
        raise IdsError("IDS applies to IFC models only.")
    try:
        spec = ids.open(ids_path)
    except Exception as exc:
        raise IdsError(f"Cannot read IDS file {ids_path}: {exc}")
    spec.validate(ifcopenshell.open(ifc_path))
    by_id = {r["id"]: r for r in ds.records}
    summary, failures = [], []
    for sp in spec.specifications:
        applicable = len(sp.applicable_entities)
        for req in sp.requirements:
            fails = list(req.failures)
            summary.append({
                "specification": sp.name, "requirement": req.to_string("requirement"),
                "status": "pass" if req.status else "FAIL", "applicable": applicable,
                "passed": len(req.passed_entities), "failed": len(fails),
                "optional": (getattr(sp, "minOccurs", 1) == 0),
            })
            for f in fails:
                el = f["element"]
                gid = getattr(el, "GlobalId", None)
                rec = by_id.get(gid, {})
                failures.append({"specification": sp.name, "requirement": req.to_string("requirement"),
                                 "reason": f.get("reason"), "ifc_class": el.is_a(), "name": getattr(el, "Name", None),
                                 "storey": rec.get("storey"), "id": gid})
        if not sp.requirements:
            summary.append({"specification": sp.name, "requirement": "(none)", "status": "pass" if sp.status else "FAIL",
                            "applicable": applicable, "passed": applicable, "failed": 0, "optional": False})
    ds.tables["ids_summary"] = summary
    ds.tables["ids_failures"] = failures
    n_fail = sum(1 for s in summary if s["status"] == "FAIL")
    ds.meta["ids_file"] = ids_path
    ds.meta["ids_requirements_failed"] = n_fail
    ds.meta["ids_requirements_total"] = len(summary)
    return {"requirements": len(summary), "failed": n_fail, "failing_elements": len(failures)}
