"""5D cost estimate: price the model's quantities from a unit-price book (CSV or JSON).

Price book columns (blank = matches anything):
  ifc_class, masterformat, type_name (substring), material (substring), predefined_type,
  unit (m3, m2, m, ea), rate, description, code
The most specific matching line wins; ties go to the first line in the file.
"""

from __future__ import annotations

import csv
import json
import os
from collections import defaultdict
from typing import Any, Dict, List, Optional

from .model import Dataset

UNITS = {"m3": "m3", "m³": "m3", "cum": "m3", "m2": "m2", "m²": "m2", "sqm": "m2", "m": "m", "lm": "m",
         "ea": "ea", "each": "ea", "no": "ea", "nr": "ea", "item": "ea", "count": "ea"}
AREA_NAMES = ("NetArea", "GrossArea", "NetSideArea", "GrossSideArea", "NetFloorArea", "GrossFloorArea",
              "NetFootprintArea", "GrossFootprintArea", "NetSurfaceArea", "GrossSurfaceArea")
HORIZONTAL = ("IfcSlab", "IfcRoof", "IfcCovering", "IfcFooting", "IfcPavement", "IfcStair", "IfcRamp")
LINEAR = ("IfcBeam", "IfcMember", "IfcPipeSegment", "IfcDuctSegment", "IfcCableCarrierSegment", "IfcRailing",
          "IfcRail", "IfcPile")


class PriceBookError(ValueError):
    pass


def load_prices(path: str) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        raise PriceBookError(f"Price book not found: {path}")
    if path.lower().endswith(".json"):
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
        raw = raw.get("prices", raw) if isinstance(raw, dict) else raw
    else:
        with open(path, encoding="utf-8-sig", newline="") as f:
            raw = list(csv.DictReader(f))
    lines = []
    for i, row in enumerate(raw, start=1):
        row = {str(k).strip().lower(): (v.strip() if isinstance(v, str) else v) for k, v in row.items()}
        unit = UNITS.get(str(row.get("unit", "")).lower())
        try:
            rate = float(str(row.get("rate", "")).replace(",", ""))
        except ValueError:
            rate = None
        if unit is None or rate is None:
            raise PriceBookError(f"Price line {i}: needs a unit (m3, m2, m, ea) and a numeric rate, got {row}")
        crit = {k: str(row[k]) for k in ("ifc_class", "masterformat", "type_name", "material", "predefined_type")
                if row.get(k) not in (None, "")}
        for k in ("type_name", "material", "predefined_type"):
            if k in crit:
                crit[k] = crit[k].lower()
        lines.append({"line": i, "code": row.get("code") or "", "description": row.get("description") or "",
                      "unit": unit, "rate": rate, "criteria": crit})
    if not lines:
        raise PriceBookError("The price book has no lines.")
    return lines


def _match(rec: Dict[str, Any], line: Dict[str, Any]) -> Optional[int]:
    score = 0
    for k, want in line["criteria"].items():
        if k == "ifc_class":
            if rec["ifc_class"] != want:
                return None
        elif k == "masterformat":
            if str(rec.get("masterformat") or "") != want:
                return None
        elif k == "type_name":
            if want not in str(rec.get("type_name") or "").lower():
                return None
        elif k == "predefined_type":
            if want != str(rec.get("predefined_type") or "").lower():
                return None
        elif k == "material":
            if not any(want in m.lower() for m in rec.get("materials") or []):
                return None
        score += 1
    return score


def _qto(rec: Dict[str, Any], names) -> Optional[float]:
    for qset in (rec.get("quantities") or {}).values():
        for n in names:
            v = qset.get(n)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0:
                return float(v)
    return None


def quantity(rec: Dict[str, Any], unit: str) -> Optional[tuple]:
    """(amount, basis) for one element in the given unit, or None if the model cannot say."""
    g = rec.get("geometry") or {}
    if unit == "ea":
        return 1.0, "count"
    if unit == "m3":
        v = _qto(rec, ("NetVolume", "GrossVolume"))
        if v:
            return v, "IFC quantity"
        if g.get("volume_m3"):
            return float(g["volume_m3"]), "geometry"
    elif unit == "m2":
        v = _qto(rec, AREA_NAMES)
        if v:
            return v, "IFC quantity"
        if rec["ifc_class"] in HORIZONTAL and g.get("footprint_area_m2"):
            return float(g["footprint_area_m2"]), "geometry footprint"
    elif unit == "m":
        v = _qto(rec, ("Length", "NetLength", "GrossLength"))
        if v:
            return v, "IFC quantity"
        if g.get("bbox_min") and g.get("bbox_max"):
            d = [b - a for a, b in zip(g["bbox_min"], g["bbox_max"])]
            if rec["ifc_class"] in LINEAR:
                return max(d), "geometry bounding box"
            if rec["ifc_class"] == "IfcColumn":
                return d[2], "geometry bounding box"
    return None


def build_estimate(ds: Dataset, prices: List[Dict[str, Any]], currency: str = "") -> None:
    groups: Dict[int, Dict[str, Any]] = {}
    unpriced: Dict[tuple, int] = defaultdict(int)
    no_qty: Dict[tuple, int] = defaultdict(int)
    priced = built = 0
    for rec in ds.records:
        if rec["ifc_class"] == "IfcSpace":
            continue
        built += 1
        best, best_score = None, -1
        for line in prices:
            s = _match(rec, line)
            if s is not None and s > best_score:
                best, best_score = line, s
        if best is None:
            unpriced[(rec["ifc_class"], rec.get("masterformat") or "")] += 1
            continue
        q = quantity(rec, best["unit"])
        if q is None:
            no_qty[(rec["ifc_class"], best["unit"])] += 1
            continue
        g = groups.setdefault(best["line"], {"line": best, "qty": 0.0, "n": 0, "bases": set()})
        g["qty"] += q[0]
        g["n"] += 1
        g["bases"].add(q[1])
        priced += 1
    rows, total = [], 0.0
    for ln in sorted(groups):
        g = groups[ln]
        line = g["line"]
        amount = g["qty"] * line["rate"]
        total += amount
        rows.append({"price_line": ln, "code": line["code"], "description": line["description"] or
                     ", ".join(f"{k}={v}" for k, v in line["criteria"].items()) or "(all elements)",
                     "unit": line["unit"], "quantity": round(g["qty"], 3), "rate": line["rate"],
                     "amount": round(amount, 2), "elements": g["n"], "quantity_basis": ", ".join(sorted(g["bases"]))})
    if rows:
        rows.append({"description": "TOTAL" + (f" ({currency})" if currency else ""), "amount": round(total, 2),
                     "elements": priced})
    ds.tables["estimate"] = rows
    ds.tables["estimate_unpriced"] = (
        [{"ifc_class": c, "masterformat": m, "elements": n, "reason": "no matching price line"}
         for (c, m), n in sorted(unpriced.items(), key=lambda kv: -kv[1])]
        + [{"ifc_class": c, "masterformat": "", "elements": n, "reason": f"model has no {u} quantity"}
           for (c, u), n in sorted(no_qty.items(), key=lambda kv: -kv[1])])
    ds.meta["estimate_total"] = round(total, 2)
    ds.meta["estimate_currency"] = currency or None
    ds.meta["estimate_elements_priced"] = priced
    ds.meta["estimate_elements_total"] = built
    ds.meta["estimate_coverage_percent"] = round(100.0 * priced / built, 1) if built else 100.0
    if priced < built:
        ds.warn(f"Estimate prices {priced:,} of {built:,} elements ({ds.meta['estimate_coverage_percent']}%); "
                "the rest are listed in the 'estimate_unpriced' table and are NOT in the total.")
