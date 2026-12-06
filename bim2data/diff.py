"""Compare two versions of a model or drawing: what was added, removed, moved or changed.

IFC elements are matched by GlobalId, which survives re-export from the same authoring
model. DXF entities are matched by handle, which survives saves in the same DWG but not a
copy-paste into a new drawing; the summary says how many matched so that is visible.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Optional

from .model import Dataset
from .writers import flatten

IGNORE = {"step_id", "geometry.bbox_min", "geometry.bbox_max", "geometry.surface_area_m2",
          "geometry.volume_m3", "geometry.footprint_area_m2", "x", "y", "z", "start", "end"}


def _num(v) -> Optional[float]:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def diff_datasets(old: Dataset, new: Dataset, move_tolerance: float = 0.001,
                  quantity_tolerance: float = 0.001) -> Dataset:
    """Return a Dataset whose records are changes and whose tables summarise them."""
    a = {r["id"]: r for r in old.records}
    b = {r["id"]: r for r in new.records}
    label = "ifc_class" if new.kind == "ifc" else "type"
    out = Dataset(kind="diff")
    changes: List[Dict[str, Any]] = []

    for rid in b.keys() - a.keys():
        r = b[rid]
        out.records.append({"id": rid, "change": "added", label: r.get(label), "name": r.get("name") or r.get("block") or r.get("text"),
                            "location_or_layer": r.get("location") or r.get("layer")})
    for rid in a.keys() - b.keys():
        r = a[rid]
        out.records.append({"id": rid, "change": "removed", label: r.get(label), "name": r.get("name") or r.get("block") or r.get("text"),
                            "location_or_layer": r.get("location") or r.get("layer")})

    for rid in sorted(a.keys() & b.keys(), key=str):
        ra, rb = a[rid], b[rid]
        fa, fb = flatten(ra), flatten(rb)
        fields = []
        for k in sorted(set(fa) | set(fb)):
            if k in IGNORE:
                continue
            va, vb = fa.get(k), fb.get(k)
            if va == vb:
                continue
            na, nb = _num(va), _num(vb)
            if na is not None and nb is not None and abs(na - nb) <= quantity_tolerance * max(1.0, abs(na)):
                continue
            fields.append(k)
            changes.append({"id": rid, label: rb.get(label), "field": k, "old": va, "new": vb,
                            "delta": (nb - na) if na is not None and nb is not None else None})
        moved = _moved(ra, rb, move_tolerance)
        if moved is not None:
            fields.append("centre_shift")
            changes.append({"id": rid, label: rb.get(label), "field": "centre_shift", "old": None, "new": None, "delta": round(moved, 6)})
        vol_a = (ra.get("geometry") or {}).get("volume_m3")
        vol_b = (rb.get("geometry") or {}).get("volume_m3")
        if vol_a is not None and vol_b is not None and abs(vol_a - vol_b) > quantity_tolerance * max(1e-6, abs(vol_a)):
            fields.append("geometry.volume_m3")
            changes.append({"id": rid, label: rb.get(label), "field": "geometry.volume_m3", "old": vol_a, "new": vol_b,
                            "delta": round(vol_b - vol_a, 6)})
        if fields:
            out.records.append({"id": rid, "change": "modified", label: rb.get(label),
                                "name": rb.get("name") or rb.get("block") or rb.get("text"),
                                "location_or_layer": rb.get("location") or rb.get("layer"),
                                "fields": fields})

    out.tables["field_changes"] = changes
    summary = defaultdict(lambda: {"added": 0, "removed": 0, "modified": 0})
    for r in out.records:
        summary[r.get(label) or "?"][r["change"]] += 1
    out.tables["by_class" if new.kind == "ifc" else "by_type"] = [
        {label: k, **v} for k, v in sorted(summary.items(), key=lambda kv: -sum(kv[1].values()))
    ]
    if new.kind == "ifc":
        out.tables["quantity_change"] = _quantity_change(old, new)
    matched = len(a.keys() & b.keys())
    out.meta.update(
        old_count=len(a), new_count=len(b), matched=matched,
        added=sum(1 for r in out.records if r["change"] == "added"),
        removed=sum(1 for r in out.records if r["change"] == "removed"),
        modified=sum(1 for r in out.records if r["change"] == "modified"),
        unchanged=matched - sum(1 for r in out.records if r["change"] == "modified"),
    )
    if a and b and matched < 0.2 * min(len(a), len(b)):
        out.warn("Under 20% of ids matched: these may not be versions of the same model, or the ids were "
                 "regenerated on export (for DXF, handles change when content is pasted into a new drawing).")
    return out


def _moved(ra, rb, tol) -> Optional[float]:
    ga, gb = ra.get("geometry") or {}, rb.get("geometry") or {}
    if "bbox_min" in ga and "bbox_min" in gb:
        pa = [(x + y) / 2 for x, y in zip(ga["bbox_min"], ga["bbox_max"])]
        pb = [(x + y) / 2 for x, y in zip(gb["bbox_min"], gb["bbox_max"])]
    elif "x" in ra and "x" in rb:
        pa, pb = [ra["x"], ra["y"], ra.get("z", 0)], [rb["x"], rb["y"], rb.get("z", 0)]
    elif "start" in ra and "start" in rb:
        pa, pb = ra["start"] + ra["end"], rb["start"] + rb["end"]
    else:
        return None
    d = sum((x - y) ** 2 for x, y in zip(pa, pb)) ** 0.5
    return d if d > tol else None


def _quantity_change(old: Dataset, new: Dataset) -> List[Dict[str, Any]]:
    """Count and computed volume per MasterFormat division and class, old vs new."""
    def roll(ds):
        g = defaultdict(lambda: {"count": 0, "volume_m3": 0.0})
        for r in ds.records:
            k = (r.get("masterformat") or "", r["ifc_class"])
            g[k]["count"] += 1
            g[k]["volume_m3"] += (r.get("geometry") or {}).get("volume_m3") or 0.0
        return g

    ga, gb = roll(old), roll(new)
    rows = []
    for k in sorted(set(ga) | set(gb)):
        a, b = ga.get(k, {"count": 0, "volume_m3": 0.0}), gb.get(k, {"count": 0, "volume_m3": 0.0})
        if a == b:
            continue
        rows.append({"masterformat": k[0] or None, "ifc_class": k[1], "old_count": a["count"], "new_count": b["count"],
                     "count_change": b["count"] - a["count"], "old_volume_m3": round(a["volume_m3"], 4),
                     "new_volume_m3": round(b["volume_m3"], 4), "volume_change_m3": round(b["volume_m3"] - a["volume_m3"], 4)})
    return rows


DIFF_COLOURS = {
    "added": ("added", (0.18, 0.72, 0.29, 1.0)),
    "removed": ("removed", (0.85, 0.2, 0.2, 1.0)),
    "modified": ("modified", (0.96, 0.6, 0.1, 1.0)),
    "unchanged": ("unchanged", (0.75, 0.75, 0.75, 0.25)),
}


def write_diff_glb(old: Dataset, new: Dataset, diff: Dataset, path: str) -> bool:
    """One GLB of both versions: added green, modified orange, removed red (from the old
    model), unchanged translucent grey. Node extras carry the change for each element."""
    from .model import Material, Mesh
    from .writers import write_glb

    change = {r["id"]: r["change"] for r in diff.records}
    out = Dataset(kind="ifc")
    index = {}
    for key, (name, rgba) in DIFF_COLOURS.items():
        index[key] = len(out.materials)
        out.materials.append(Material(name=name, rgba=rgba))
    for m in new.meshes:
        c = change.get(m.element_id, "unchanged")
        if c == "removed":
            continue
        out.meshes.append(Mesh(m.element_id, m.name, m.verts, m.faces, [index[c]] * (len(m.faces) // 3),
                               {**m.extras, "change": c}))
    for m in old.meshes:
        if change.get(m.element_id) == "removed":
            out.meshes.append(Mesh(m.element_id, m.name, m.verts, m.faces, [index["removed"]] * (len(m.faces) // 3),
                                   {**m.extras, "change": "removed"}))
    return write_glb(out, path)
