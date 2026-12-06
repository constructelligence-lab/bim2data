"""Data-quality checks. Each check is a plain rule with a severity; the report counts how
many elements pass every check, rather than inventing a weighted score."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List

from .model import Dataset

# elements that should normally have a type, material and storey
BUILT_CLASSES_PREFIX = ("IfcWall", "IfcSlab", "IfcColumn", "IfcBeam", "IfcDoor", "IfcWindow", "IfcRoof",
                        "IfcStair", "IfcRailing", "IfcCovering", "IfcCurtainWall", "IfcFooting", "IfcMember",
                        "IfcPlate", "IfcRamp")
SOLID_PREFIX = ("IfcWall", "IfcSlab", "IfcColumn", "IfcBeam", "IfcFooting", "IfcRoof", "IfcStair", "IfcRamp")


def run_qc(ds: Dataset) -> None:
    issues: List[Dict[str, Any]] = []
    checks: Dict[str, Dict[str, Any]] = {}

    def check(name: str, severity: str, description: str):
        checks[name] = {"check": name, "severity": severity, "description": description, "failing": 0}

    def fail(name: str, rec: Dict[str, Any], detail: str = "") -> None:
        checks[name]["failing"] += 1
        issues.append({
            "severity": checks[name]["severity"], "check": name, "id": rec.get("id"),
            "class_or_layer": rec.get("ifc_class") or rec.get("layer"),
            "name": rec.get("name") or rec.get("block") or rec.get("text"), "detail": detail,
        })

    if ds.kind == "ifc":
        _ifc_checks(ds, check, fail)
    else:
        _dxf_checks(ds, check, fail)

    failing_ids = {i["id"] for i in issues if i["severity"] in ("error", "warning")}
    total = len(ds.records)
    rows = []
    for c in checks.values():
        c["percent_failing"] = round(100.0 * c["failing"] / total, 1) if total else 0.0
        rows.append(c)
    rows.sort(key=lambda c: ({"error": 0, "warning": 1, "info": 2}[c["severity"]], -c["failing"]))
    ds.tables["qc_summary"] = rows
    ds.tables["qc_issues"] = issues
    ds.meta["qc_records_without_errors_or_warnings"] = total - len(failing_ids & {r.get("id") for r in ds.records})
    ds.meta["qc_records_total"] = total


def _ifc_checks(ds: Dataset, check, fail) -> None:
    check("duplicate_globalid", "error", "Two or more elements share a GlobalId; links to other tools will break.")
    check("no_location", "warning", "Element is not placed in any spatial structure (site, building, storey or facility part).")
    check("no_name", "warning", "Element has no Name.")
    check("proxy_element", "warning", "IfcBuildingElementProxy: the author's tool could not say what this is.")
    check("no_type", "info", "Built element has no type object; type-based schedules will miss it.")
    check("no_material", "warning", "Built element has no material assigned.")
    check("no_properties", "info", "Element has no property sets at all.")
    check("unclassified", "info", "Element did not map to a MasterFormat division or Uniformat code.")
    check("possible_duplicate", "warning", "Same class, type and bounding box as another element: probably modelled twice.")
    if any("geometry" in r for r in ds.records) or ds.meshes:
        check("no_geometry", "warning", "No 3D geometry was generated for this element (aggregates with parts are exempt).")
        check("zero_volume", "warning", "Solid element with no measurable volume (open or degenerate geometry).")
    check("space_no_number", "warning", "IfcSpace has no Name (room number).")

    ids = defaultdict(int)
    for r in ds.records:
        ids[r["id"]] += 1
    boxes = defaultdict(list)
    geometry_ran = any("geometry" in r for r in ds.records)

    for r in ds.records:
        cls = r["ifc_class"]
        built = cls.startswith(BUILT_CLASSES_PREFIX)
        if ids[r["id"]] > 1:
            fail("duplicate_globalid", r, f"{ids[r['id']]} elements")
        if cls == "IfcSpace":
            if not r.get("name"):
                fail("space_no_number", r)
        else:
            if not r.get("container"):
                fail("no_location", r)
            if not r.get("name"):
                fail("no_name", r)
        if cls == "IfcBuildingElementProxy":
            fail("proxy_element", r)
        if built and not r.get("type_name"):
            fail("no_type", r)
        if built and not r.get("materials"):
            fail("no_material", r)
        if not r.get("psets") and not r.get("type_psets") and not r.get("quantities"):
            fail("no_properties", r)
        if r.get("classification_basis") == "unmapped":
            fail("unclassified", r)
        g = r.get("geometry")
        if geometry_ran:
            if g is None and not r.get("parts_count"):  # aggregates: the parts carry the shapes
                fail("no_geometry", r)
            elif g is not None and cls.startswith(SOLID_PREFIX) and (g.get("volume_m3") or 0) < 1e-9:
                fail("zero_volume", r)
        if g and "bbox_min" in g:
            key = (cls, r.get("type_name"), r.get("location"), tuple(round(x, 3) for x in g["bbox_min"] + g["bbox_max"]))
            boxes[key].append(r)
    for group in boxes.values():
        if len(group) > 1:
            for r in group[1:]:
                fail("possible_duplicate", r, f"same box as {group[0]['id']}")


def _dxf_checks(ds: Dataset, check, fail) -> None:
    check("drawing_units_missing", "warning", "The drawing does not declare units; lengths are in drawing units.")
    check("layer_zero", "info", "Entity is on layer 0, so layer-based take-offs will miss it.")
    check("zero_length", "warning", "Line or polyline of zero length.")
    check("duplicate_entity", "warning", "Exact copy on top of another entity; double-counts in take-offs.")
    check("hidden_layer_content", "info", "Entity is on a layer that is off or frozen; it is exported but not visible.")
    check("block_without_attributes", "info", "Block insert carries no attribute values (no tag data to schedule).")

    hidden = {lay["layer"] for lay in ds.tables.get("layers", []) if not lay.get("on") or lay.get("frozen")}
    if ds.meta.get("unit_in_metres") is None and ds.records:
        fail("drawing_units_missing", {"id": None, "layer": "-", "name": "drawing"})
    seen = {}
    for r in ds.records:
        if r["layer"] == "0" and r["type"] not in ("ATTDEF",):
            fail("layer_zero", r)
        if r["type"] in ("LINE", "LWPOLYLINE", "POLYLINE") and (r.get("length") or 0) <= 1e-12:
            fail("zero_length", r)
        if r["layer"] in hidden:
            fail("hidden_layer_content", r)
        if r["type"] == "INSERT" and not r.get("attributes"):
            fail("block_without_attributes", r)
        sig = _signature(r)
        if sig is not None:
            if sig in seen:
                fail("duplicate_entity", r, f"same as {seen[sig]}")
            else:
                seen[sig] = r["id"]


def _signature(r: Dict[str, Any]):
    t = r["type"]
    if t == "LINE" and "start" in r:
        a, b = tuple(round(x, 6) for x in r["start"]), tuple(round(x, 6) for x in r["end"])
        return (t, r["layer"], min(a, b), max(a, b))
    if t in ("CIRCLE", "ARC") and "x" in r:
        return (t, r["layer"], round(r["x"], 6), round(r["y"], 6), round(r.get("radius") or 0, 6), r.get("length"))
    if t == "INSERT" and "x" in r:
        return (t, r["layer"], r.get("block"), round(r["x"], 6), round(r["y"], 6), r.get("rotation"))
    if t in ("TEXT", "MTEXT") and "x" in r:
        return (t, r["layer"], r.get("text"), round(r["x"], 6), round(r["y"], 6))
    return None
