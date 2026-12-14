"""Write property values back into an IFC model, as a new file.

Two ways in:

* a long table with one edit per row: id, set, name, value (the shape of the Properties sheet);
* a spreadsheet: the Elements sheet (or elements CSV) that `convert` writes, edited by a person. Rows are matched
  by `id` (the GlobalId); a cell becomes an edit only when it differs from the model, so untouched columns and
  derived columns (storey, masterformat, geometry...) are ignored;
* a list of edits from code or an AI agent: {"id": GlobalId, "set": "Pset_WallCommon", "name": "FireRating",
  "value": "2HR"}, with "set" omitted for the element attributes Name, Description, ObjectType and Tag.

The source file is never changed. A property that only exists on the element's type is written to the element
as an occurrence override, which IFC allows and which the change log flags. Values keep the type of the value they
replace (a number stays a number); new properties are typed from the text ("true" is a boolean, "2.5" a number).
"""

from __future__ import annotations

import csv
import os
from typing import Any, Dict, Iterable, List, Optional, Tuple

ATTRIBUTES = {"name": "Name", "description": "Description", "object_type": "ObjectType", "tag": "Tag"}
READ_ONLY_PREFIXES = ("Qto_", "geometry.", "type:", "attr.")


class EditError(ValueError):
    pass


def _cast(value: Any, like: Any = None) -> Any:
    """Turn spreadsheet or JSON input into the Python type IFC needs."""
    if value is None:
        return None
    if isinstance(like, bool) or (like is None and isinstance(value, str) and value.strip().lower() in ("true", "false")):
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in ("true", "yes", "1"):
            return True
        if text in ("false", "no", "0"):
            return False
        raise EditError(f"{value!r} is not true or false")
    if isinstance(like, int) and not isinstance(like, bool):
        try:
            f = float(value)
        except (TypeError, ValueError):
            raise EditError(f"{value!r} is not a number")
        return int(f) if f.is_integer() else f
    if isinstance(like, float):
        try:
            return float(value)
        except (TypeError, ValueError):
            raise EditError(f"{value!r} is not a number")
    if like is None and isinstance(value, str):
        text = value.strip()
        try:
            return int(text) if text.lstrip("-").isdigit() else float(text) if _floaty(text) else text
        except ValueError:
            return text
    return value if like is None else str(value)


def _floaty(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return any(c.isdigit() for c in text) and text.lower() not in ("nan", "inf", "-inf", "infinity")


def _same(a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool):
        try:
            return _cast(a, True) == _cast(b, True)
        except EditError:
            return False
    try:
        return abs(float(a) - float(b)) <= 1e-9 * max(1.0, abs(float(a)))
    except (TypeError, ValueError):
        return str(a).strip() == str(b).strip()


def _blank(v: Any) -> bool:
    return v is None or (isinstance(v, str) and v.strip() == "")


def read_table(path: str, sheet: Optional[str] = None) -> List[Dict[str, Any]]:
    """Rows from a CSV or an .xlsx sheet (default: 'Elements', else the first sheet with an 'id' column)."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".csv":
        with open(path, newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))
    if ext in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook

        wb = load_workbook(path, read_only=True, data_only=True)
        names = [sheet] if sheet else (["Elements"] if "Elements" in wb.sheetnames else wb.sheetnames)
        for name in names:
            if name not in wb.sheetnames:
                raise EditError(f"No sheet named {name!r}; sheets: {', '.join(wb.sheetnames)}")
            rows = list(wb[name].iter_rows(values_only=True))
            if rows and "id" in [str(h) for h in rows[0]]:
                header = [str(h) if h is not None else "" for h in rows[0]]
                return [dict(zip(header, r)) for r in rows[1:] if any(c is not None for c in r)]
        raise EditError("No sheet with an 'id' column (the GlobalId). Edit the Elements sheet that convert writes.")
    raise EditError("Edits must be a .csv or .xlsx file.")


def edits_from_rows(rows: Iterable[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Every non-empty editable cell as an edit; whether it changes anything is decided against the model."""
    edits, ignored = [], set()
    for row in rows:
        guid = row.get("id") or row.get("GlobalId")
        if _blank(guid):
            continue
        # long format, one edit per row: id, set (or set_name), name (or property), value
        if "value" in row and ("set" in row or "set_name" in row or "property" in row):
            set_name = row.get("set", row.get("set_name"))
            prop = row.get("property", row.get("name"))
            kind = str(row.get("kind") or "").lower()
            if kind and kind not in ("pset", "property", "attribute"):
                ignored.add(f"{kind} rows")  # quantities and type properties are exported too, but not edited
                continue
            if _blank(row["value"]):
                continue  # blank means "no change", as in the wide format
            if not _blank(prop):
                edits.append({"id": str(guid), "set": None if _blank(set_name) else str(set_name),
                              "name": str(prop), "value": None if _blank(row["value"]) else row["value"]})
            continue
        for col, value in row.items():
            if col in ("id", "GlobalId") or _blank(value) or not col:
                continue
            if col in ATTRIBUTES:
                edits.append({"id": str(guid), "set": None, "name": ATTRIBUTES[col], "value": value})
            elif "." in col and not col.startswith(READ_ONLY_PREFIXES):
                set_name, prop = col.split(".", 1)
                edits.append({"id": str(guid), "set": set_name, "name": prop, "value": value})
            else:
                ignored.add(col)
    return edits, sorted(ignored)


def _psets(element) -> Dict[str, Dict[str, Any]]:
    import ifcopenshell.util.element as E

    return E.get_psets(element, psets_only=True)


def apply_edits(path: str, edits: List[Dict[str, Any]], out_path: Optional[str] = None, force: bool = False,
                dry_run: bool = False) -> Dict[str, Any]:
    """Apply edits to a copy of the IFC model. Returns the change log; writes out_path unless dry_run."""
    import ifcopenshell
    import ifcopenshell.api.pset as P
    import ifcopenshell.util.element as E

    path = os.path.abspath(os.path.expanduser(path))
    if os.path.splitext(path)[1].lower() == ".ifcx":
        return _apply_ifcx(path, edits, out_path, force, dry_run)
    if os.path.splitext(path)[1].lower() != ".ifc":
        raise EditError("Only .ifc and .ifcx files can be edited (not .ifczip, DXF or DWG).")
    if out_path is None:
        out_path = os.path.splitext(path)[0] + ".edited.ifc"
    out_path = os.path.abspath(os.path.expanduser(out_path))
    if out_path == path:
        raise EditError("Write the edited model to a new file; the source is never overwritten.")
    if not dry_run and os.path.exists(out_path) and not force:
        raise EditError(f"{out_path} already exists; pass force to overwrite it.")

    model = ifcopenshell.open(path)
    changes, unchanged, problems = [], 0, []
    pending: Dict[Tuple[int, str], Dict[str, Any]] = {}
    seen = set()
    for e in edits:
        guid, set_name, prop = str(e.get("id") or ""), e.get("set"), e.get("name")
        if not guid or not prop:
            problems.append({"edit": e, "problem": "an edit needs id and name"})
            continue
        try:
            el = model.by_guid(guid)
        except RuntimeError:
            problems.append({"id": guid, "name": prop, "problem": "no element with this GlobalId"})
            continue
        key = (guid, set_name, prop)
        if key in seen:
            problems.append({"id": guid, "set": set_name, "name": prop, "problem": "edited twice; the first value was kept"})
            continue
        seen.add(key)
        try:
            if not set_name:
                if prop not in ATTRIBUTES.values() or not hasattr(el, prop):
                    raise EditError(f"{prop} is not an editable attribute of {el.is_a()} "
                                    f"(editable: {', '.join(a for a in ATTRIBUTES.values() if hasattr(el, a))})")
                element_name = el.Name
                old = getattr(el, prop)
                new = None if e.get("value") is None else str(e["value"])
                if _same(old, new):
                    unchanged += 1
                    continue
                if not dry_run:
                    setattr(el, prop, new)
                changes.append({"id": guid, "element_name": element_name, "ifc_class": el.is_a(), "set": None,
                                "property": prop, "old": old, "new": new, "how": "attribute"})
                continue
            if set_name.startswith("Qto_"):
                raise EditError("quantity sets are measured from the model; edit the geometry instead")
            own = _psets(el).get(set_name, {})
            etype = E.get_type(el)
            inherited = (_psets(etype).get(set_name, {}) if etype is not None else {})
            old = own.get(prop, inherited.get(prop))
            new = _cast(e.get("value"), old)
            if _same(old, new):
                unchanged += 1
                continue
            how = "updated" if prop in own else ("override of type value" if prop in inherited else "added")
            pending.setdefault((el.id(), set_name), {})[prop] = new
            changes.append({"id": guid, "element_name": el.Name, "ifc_class": el.is_a(), "set": set_name,
                            "property": prop, "old": old, "new": new, "how": how})
        except EditError as exc:
            problems.append({"id": guid, "set": set_name, "name": prop, "problem": str(exc)})

    if not dry_run:
        for (step_id, set_name), props in pending.items():
            el = model.by_id(step_id)
            pset = None
            for rel in getattr(el, "IsDefinedBy", None) or []:
                if rel.is_a("IfcRelDefinesByProperties") and rel.RelatingPropertyDefinition.is_a("IfcPropertySet") \
                        and rel.RelatingPropertyDefinition.Name == set_name:
                    pset = rel.RelatingPropertyDefinition
            if pset is not None and len(_shared_with(pset)) > 1:
                # shared with other elements: give this one its own copy rather than edit them all
                if hasattr(P, "unshare_pset"):
                    pset = P.unshare_pset(model, products=[el], pset=pset)[0]
                else:
                    keep = {k: v for k, v in _psets(el).get(set_name, {}).items() if k != "id"}
                    P.unassign_pset(model, products=[el], pset=pset)
                    pset = P.add_pset(model, product=el, name=set_name)
                    props = {**keep, **props}
            if pset is None:
                pset = P.add_pset(model, product=el, name=set_name)
            P.edit_pset(model, pset=pset, properties=props)
        if changes:
            model.write(out_path)
    return {"source": path, "out_path": None if dry_run or not changes else out_path, "dry_run": dry_run,
            "changed": len(changes), "unchanged": unchanged, "problems": problems, "changes": changes}


def _shared_with(pset) -> List[Any]:
    out = []
    for rel in getattr(pset, "PropertyDefinitionOf", None) or getattr(pset, "DefinesOccurrence", None) or []:
        out.extend(rel.RelatedObjects)
    return out


def apply_table(path: str, table_path: str, out_path: Optional[str] = None, sheet: Optional[str] = None,
                force: bool = False, dry_run: bool = False) -> Dict[str, Any]:
    edits, ignored = edits_from_rows(read_table(table_path, sheet))
    result = apply_edits(path, edits, out_path=out_path, force=force, dry_run=dry_run)
    result["ignored_columns"] = ignored
    return result


def select(records: Iterable[Dict[str, Any]], where: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Records matching every condition. Keys are record fields (ifc_class, storey, location, type_name,
    masterformat, name...) or flat property columns as the Elements sheet names them (Pset_WallCommon.IsExternal,
    type:Pset_WallCommon.FireRating). A property also matches through the element's type, as IFC inherits it.
    A value of "*" means "has any value"; "" or None means "has no value"."""
    from .writers import flatten

    out = []
    for r in records:
        flat = None
        ok = True
        for key, want in where.items():
            if key in r and "." not in key:
                have = r.get(key)
            else:
                flat = flat if flat is not None else flatten(r)
                have = flat.get(key)
                if have is None and "." in key and not key.startswith("type:"):
                    have = flat.get("type:" + key)
            if want == "*":
                ok = not _blank(have)
            elif _blank(want):
                ok = _blank(have)
            elif isinstance(have, str) and isinstance(want, str):
                ok = have.strip().lower() == want.strip().lower()
            else:
                ok = _same(have, want)
            if not ok:
                break
        if ok:
            out.append(r)
    return out


def edits_for(records: Iterable[Dict[str, Any]], where: Dict[str, Any], values: Dict[str, Any]) -> List[Dict[str, Any]]:
    """One edit per matching element and value; values are keyed 'Pset.Property' or an attribute (Name, Tag...)."""
    edits = []
    for r in select(records, where):
        for key, value in values.items():
            if key.lower() in ATTRIBUTES or key in ATTRIBUTES.values():
                edits.append({"id": r["id"], "set": None, "name": ATTRIBUTES.get(key.lower(), key), "value": value})
            elif "." in key:
                set_name, prop = key.split(".", 1)
                edits.append({"id": r["id"], "set": set_name, "name": prop, "value": value})
            else:
                raise EditError(f"{key!r}: give a property as Pset_Name.Property, or one of Name, Description, ObjectType, Tag")
    return edits


IFCX_ATTRIBUTES = {"Name": "bsi::ifc::prop::Name", "Description": "bsi::ifc::prop::Description",
                   "ObjectType": "bim2data::object_type", "Tag": "bim2data::tag"}


def _apply_ifcx(path: str, edits: List[Dict[str, Any]], out_path: Optional[str], force: bool,
                dry_run: bool) -> Dict[str, Any]:
    """IFC5: the edits become a layer that imports the model, holding only the changed attributes."""
    from .ifcx import guid_to_uuid, read_ifcx, write_overlay

    if out_path is None:
        out_path = os.path.splitext(path)[0] + ".edited.ifcx"
    out_path = os.path.abspath(os.path.expanduser(out_path))
    if out_path == path:
        raise EditError("Write the edits to a new layer file; the source is never overwritten.")
    if not dry_run and os.path.exists(out_path) and not force:
        raise EditError(f"{out_path} already exists; pass force to overwrite it.")
    ds = read_ifcx(path, geometry=False)
    by_id = {r["id"]: r for r in ds.records}
    changes, unchanged, problems, seen = [], 0, [], set()
    for e in edits:
        guid, set_name, prop = str(e.get("id") or ""), e.get("set"), e.get("name")
        rec = by_id.get(guid)
        if rec is None or not prop:
            problems.append({"id": guid, "name": prop, "problem": "no element with this id" if prop else "an edit needs id and name"})
            continue
        key = (guid, set_name, prop)
        if key in seen:
            problems.append({"id": guid, "set": set_name, "name": prop, "problem": "edited twice; the first value was kept"})
            continue
        seen.add(key)
        try:
            if not set_name:
                if prop not in IFCX_ATTRIBUTES:
                    raise EditError(f"{prop} is not an editable attribute (editable: {', '.join(IFCX_ATTRIBUTES)})")
                old = rec.get({"Name": "name", "Description": "description", "ObjectType": "object_type", "Tag": "tag"}[prop])
                new = None if e.get("value") is None else str(e["value"])
                how = "attribute"
            else:
                if set_name.startswith("Qto_") or (set_name == "IFC5" and prop in ("Volume", "NetVolume", "NetArea",
                                                                                      "NetSideArea", "CrossSectionArea")):
                    raise EditError("quantities are measured from the model; edit the geometry instead")
                own = (rec.get("psets") or {}).get(set_name, {})
                inherited = (rec.get("type_psets") or {}).get(set_name, {})
                old = own.get(prop, inherited.get(prop))
                new = _cast(e.get("value"), old)
                how = "updated" if prop in own else ("override of type value" if prop in inherited else "added")
            if _same(old, new):
                unchanged += 1
                continue
            try:
                target = guid_to_uuid(guid)
            except Exception:
                target = guid  # a part reached through a type: its tree path
            changes.append({"id": guid, "element_name": rec.get("name"), "ifc_class": rec.get("ifc_class"),
                            "set": set_name, "property": prop, "old": old, "new": new, "how": how,
                            "ifcx_target": target, "ifcx_attribute": IFCX_ATTRIBUTES.get(prop) if not set_name else None})
        except EditError as exc:
            problems.append({"id": guid, "set": set_name, "name": prop, "problem": str(exc)})
    if changes and not dry_run:
        write_overlay(path, changes, out_path)
    for c in changes:
        c.pop("ifcx_target", None)
        c.pop("ifcx_attribute", None)
    return {"source": path, "out_path": None if dry_run or not changes else out_path, "dry_run": dry_run,
            "changed": len(changes), "unchanged": unchanged, "problems": problems, "changes": changes,
            "note": "IFC5: the edits are a layer that imports the model; open the layer to see the edited model."}
