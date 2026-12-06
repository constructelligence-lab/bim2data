"""Door, window and room schedules built from an IFC dataset (the tables an architect hands over)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Optional

from .model import Dataset


def _find(rec: Dict[str, Any], *names: str) -> Any:
    """First property or quantity called one of `names`, in element then type property sets."""
    for group in ("psets", "type_psets", "quantities"):
        for qset in (rec.get(group) or {}).values():
            for n in names:
                if n in qset and qset[n] not in (None, ""):
                    return qset[n]
    return None


def _dims(rec: Dict[str, Any]) -> Optional[List[float]]:
    g = rec.get("geometry") or {}
    if g.get("bbox_min") and g.get("bbox_max"):
        return [b - a for a, b in zip(g["bbox_min"], g["bbox_max"])]
    return None


def _round(v: Any, n: int = 3) -> Any:
    return round(float(v), n) if isinstance(v, (int, float)) and not isinstance(v, bool) else v


def build_schedules(ds: Dataset) -> None:
    doors, windows, rooms = [], [], []
    for r in ds.records:
        c = r["ifc_class"]
        if c in ("IfcDoor", "IfcWindow"):
            width, height = _find(r, "OverallWidth", "Width"), _find(r, "OverallHeight", "Height")
            if (width is None or height is None) and _dims(r):
                d = _dims(r)
                width = width if width is not None else max(d[0], d[1])
                height = height if height is not None else d[2]
            row = {
                "mark": r.get("tag") or r.get("name"), "name": r.get("name"), "type": r.get("type_name"),
                "storey": r.get("storey"), "location": r.get("location"),
                "width_m": _round(width), "height_m": _round(height),
                "external": _find(r, "IsExternal"), "fire_rating": _find(r, "FireRating"),
                "acoustic_rating": _find(r, "AcousticRating"), "material": ", ".join(r.get("materials") or []) or None,
                "id": r["id"],
            }
            (doors if c == "IfcDoor" else windows).append(row)
        elif c == "IfcSpace":
            g = r.get("geometry") or {}
            area = _find(r, "NetFloorArea", "GrossFloorArea")
            area = area if area is not None else g.get("footprint_area_m2")
            vol = _find(r, "NetVolume", "GrossVolume")
            vol = vol if vol is not None else g.get("volume_m3")
            d = _dims(r)
            rooms.append({
                "number": _find(r, "Number") or r.get("name"), "name": r.get("description") or _long_name(r) or r.get("name"),
                "storey": r.get("storey"), "area_m2": _round(area, 2), "volume_m3": _round(vol, 2),
                "height_m": _round(_find(r, "FinishCeilingHeight", "Height") or (d[2] if d else None), 2),
                "id": r["id"],
            })
    key = lambda x: (str(x.get("storey") or ""), str(x.get("mark") or x.get("number") or ""))
    for name, rows in (("schedule_doors", doors), ("schedule_windows", windows), ("schedule_rooms", rooms)):
        if rows:
            ds.tables[name] = sorted(rows, key=key)
    if rooms:
        by = defaultdict(lambda: [0, 0.0])
        for x in rooms:
            by[x["storey"]][0] += 1
            by[x["storey"]][1] += x["area_m2"] or 0.0
        ds.tables["schedule_area_by_storey"] = [
            {"storey": s, "rooms": n, "area_m2": round(a, 2)} for s, (n, a) in sorted(by.items(), key=lambda kv: str(kv[0]))
        ]


def _long_name(r: Dict[str, Any]) -> Optional[str]:
    return r.get("long_name")
