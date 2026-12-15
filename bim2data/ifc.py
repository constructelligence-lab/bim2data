"""IFC reader: elements, property sets, quantities, materials, spatial structure, geometry."""

from __future__ import annotations

import multiprocessing
from collections import defaultdict
from typing import Any, Dict, List, Optional

from .classify import classify_record
from .model import Dataset, Material, Mesh

# Classes read by default. Openings and virtual elements are left out: they are holes and
# helpers, not things anyone builds or prices.
DEFAULT_CLASSES = ("IfcElement", "IfcSpace")
SKIP_CLASSES = ("IfcOpeningElement", "IfcVirtualElement", "IfcFeatureElementSubtraction")


def _clean(value: Any) -> Any:
    """Make IFC values JSON-safe."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if hasattr(value, "is_a"):
        # an entity reference: name it rather than dump it
        name = getattr(value, "Name", None)
        return name if name else f"#{value.id()}={value.is_a()}"
    return str(value)


QTY_UNIT = {
    "IfcQuantityLength": ("LENGTHUNIT", 1.0), "IfcQuantityArea": ("AREAUNIT", 1.0),
    "IfcQuantityVolume": ("VOLUMEUNIT", 1.0), "IfcQuantityWeight": ("MASSUNIT", 0.001),  # grams -> kg
}


def _quantities(model, element, scales: Dict[str, float]) -> Dict[str, Dict[str, Any]]:
    """Quantity sets with every value converted to SI: m, m2, m3 and kg.

    Exporters mix units (Revit often writes lengths in mm but areas in m2), so each quantity
    is scaled by its own type's project unit, or by its own Unit when it has one.
    """
    import ifcopenshell.util.element as E
    import ifcopenshell.util.unit as U

    out: Dict[str, Dict[str, Any]] = {}
    for set_name, props in E.get_psets(element, qtos_only=True).items():
        qset = model.by_id(props["id"]) if "id" in props else None
        values: Dict[str, Any] = {}
        for q in getattr(qset, "Quantities", None) or []:
            if not q.is_a("IfcPhysicalSimpleQuantity"):
                continue
            v = q[3]
            if isinstance(v, (int, float)) and q.is_a() in QTY_UNIT:
                unit_type, factor = QTY_UNIT[q.is_a()]
                try:
                    scale = U.get_unit_scale(q.Unit) if q.Unit is not None else scales[unit_type]
                except Exception:
                    scale = scales[unit_type]
                v = round(v * scale * factor, 9)
            values[q.Name] = _clean(v)
        if values:
            out[set_name] = values
    return out


def _sets(element, qtos: bool) -> Dict[str, Dict[str, Any]]:
    import ifcopenshell.util.element as E

    raw = E.get_psets(element, qtos_only=qtos, psets_only=not qtos)
    out = {}
    for set_name, props in raw.items():
        props = {k: _clean(v) for k, v in props.items() if k != "id"}
        if props:
            out[set_name] = props
    return out


def _materials(element) -> List[str]:
    import ifcopenshell.util.element as E

    try:
        mats = E.get_materials(element)
    except Exception:  # some exporters write material structures the util cannot walk
        return []
    names = []
    for m in mats or []:
        n = getattr(m, "Name", None)
        if n and n not in names:
            names.append(n)
    return names


def _classifications(element) -> List[Dict[str, Any]]:
    """Classification references the author wrote into the model (Uniclass, OmniClass...)."""
    try:
        import ifcopenshell.util.classification as C

        refs = C.get_references(element)
    except Exception:
        return []
    out = []
    for ref in refs or []:
        system = None
        try:
            system = C.get_classification(ref).Name
        except Exception:
            pass
        code = getattr(ref, "Identification", None) or getattr(ref, "ItemReference", None)
        out.append({"system": system, "code": code, "name": getattr(ref, "Name", None)})
    return out


FACILITY_CLASSES = ("IfcBuilding", "IfcBridge", "IfcRoad", "IfcRailway", "IfcMarineFacility", "IfcFacility")
PART_CLASSES = ("IfcBridgePart", "IfcRoadPart", "IfcRailwayPart", "IfcMarineFacilityPart", "IfcFacilityPart")


def _label(node) -> str:
    return node.Name or getattr(node, "LongName", None) or f"#{node.id()}"


def _location(element) -> Dict[str, Any]:
    """Where an element sits: storey for buildings, facility part for bridges, roads and
    railways, and the site; plus the assembly it belongs to, if any."""
    import ifcopenshell.util.element as E

    out: Dict[str, Any] = {"site": None, "facility": None, "facility_part": None, "storey": None,
                           "storey_elevation": None, "container": None, "assembly": None}
    parent = E.get_aggregate(element)
    if parent is not None and parent.is_a("IfcElementAssembly"):
        out["assembly"] = _label(parent)
    node = E.get_container(element)
    if node is None and parent is not None:
        # spaces are aggregated under their storey; parts of an assembly inherit its container
        node = parent if parent.is_a("IfcSpatialStructureElement") else E.get_container(parent)
        while node is None and parent is not None and not parent.is_a("IfcSpatialStructureElement"):
            parent = E.get_aggregate(parent)
            node = E.get_container(parent) if parent is not None else None
    if node is not None:
        out["container"] = f"{_label(node)} ({node.is_a()})"
    while node is not None:
        if node.is_a("IfcBuildingStorey") and out["storey"] is None:
            out["storey"] = _label(node)
            out["storey_elevation"] = _clean(getattr(node, "Elevation", None))
        elif any(node.is_a(c) for c in PART_CLASSES) and out["facility_part"] is None:
            out["facility_part"] = _label(node)
        elif any(node.is_a(c) for c in FACILITY_CLASSES) and out["facility"] is None:
            out["facility"] = _label(node)
        elif node.is_a("IfcSite") and out["site"] is None:
            out["site"] = _label(node)
        node = E.get_aggregate(node)
    out["location"] = out["storey"] or out["facility_part"] or out["facility"] or out["site"]
    return out


def read_ifc(path: str, geometry: bool = True, classes=DEFAULT_CLASSES, threads: Optional[int] = None) -> Dataset:
    import ifcopenshell
    import ifcopenshell.util.element as E
    import ifcopenshell.util.unit as U

    model = ifcopenshell.open(path)
    ds = Dataset(kind="ifc")

    try:
        unit_scale = U.calculate_unit_scale(model)  # metres per project length unit
    except Exception:
        unit_scale = 1.0
        ds.warn("Could not read the project length unit; assumed metres.")
    scales = {}
    for unit_type in ("LENGTHUNIT", "AREAUNIT", "VOLUMEUNIT", "MASSUNIT"):
        try:
            scales[unit_type] = U.calculate_unit_scale(model, unit_type)
        except Exception:
            scales[unit_type] = 1000.0 if unit_type == "MASSUNIT" else 1.0
    project = (model.by_type("IfcProject") or [None])[0]
    ds.meta.update(
        schema=model.schema,
        project=getattr(project, "Name", None),
        length_unit_in_metres=unit_scale,
        quantity_units="SI: m, m2, m3, kg (converted from the model's units)",
        authoring_application=_application(model),
    )

    elements = []
    seen = set()
    for cls in classes:
        try:
            found = model.by_type(cls)
        except RuntimeError:  # class not in this schema
            continue
        for el in found:
            # subtractions (openings, voids) are not built elements; an earthworks cut is excavation, so it stays
            if el.id() in seen or (any(el.is_a(s) for s in SKIP_CLASSES) and not el.is_a("IfcEarthworksCut")):
                continue
            seen.add(el.id())
            elements.append(el)

    by_guid: Dict[str, Dict[str, Any]] = {}
    for el in elements:
        etype = E.get_type(el)
        loc = _location(el)
        psets = _sets(el, qtos=False)
        qtos = _quantities(model, el, scales)
        # type properties apply to every occurrence unless the occurrence overrides them
        type_psets = _sets(etype, qtos=False) if etype is not None else {}
        rec: Dict[str, Any] = {
            "id": el.GlobalId,
            "step_id": el.id(),
            "ifc_class": el.is_a(),
            "predefined_type": _clean(E.get_predefined_type(el)),
            "name": el.Name,
            "description": getattr(el, "Description", None),
            "object_type": getattr(el, "ObjectType", None),
            "tag": getattr(el, "Tag", None),
            "long_name": getattr(el, "LongName", None),
            "type_name": getattr(etype, "Name", None) if etype is not None else None,
            "type_class": etype.is_a() if etype is not None else None,
            **loc,
            "materials": _materials(el),
            "parts_count": sum(len(rel.RelatedObjects) for rel in getattr(el, "IsDecomposedBy", None) or []),
            "psets": psets,
            "type_psets": type_psets,
            "quantities": qtos,
        }
        rec["classifications"] = _classifications(el)
        rec.update(classify_record(rec))
        by_guid[el.GlobalId] = rec
        ds.records.append(rec)

    if len(by_guid) != len(elements):
        ds.warn(f"{len(elements) - len(by_guid)} elements share a GlobalId with another element.")

    if geometry and elements:
        _read_geometry(model, elements, ds, by_guid, threads)

    try:
        from .graph import ifc_relations

        ifc_relations(model, ds)
    except Exception as e:  # relationships are extra: never lose the tables over them
        ds.warn(f"Could not read relationships for the graph: {e}")
    _qto_tables(ds)
    ds.meta["element_count"] = len(ds.records)
    ds.meta["storey_count"] = len({r["storey"] for r in ds.records if r.get("storey")})
    from .schedules import build_schedules

    build_schedules(ds)
    return ds


def _application(model) -> Optional[str]:
    apps = model.by_type("IfcApplication")
    if not apps:
        return None
    a = apps[0]
    return " ".join(str(x) for x in (a.ApplicationFullName, a.Version) if x)


def _read_geometry(model, elements, ds: Dataset, by_guid, threads) -> None:
    import ifcopenshell.geom
    import ifcopenshell.util.shape as S

    settings = ifcopenshell.geom.settings()
    settings.set("use-world-coords", True)
    settings.set("weld-vertices", True)
    iterator = ifcopenshell.geom.iterator(
        settings, model, threads or max(1, multiprocessing.cpu_count() - 1), include=elements
    )
    if not iterator.initialize():
        ds.warn("No element geometry could be generated.")
        return

    material_index: Dict[tuple, int] = {}
    failed = 0
    while True:
        shape = iterator.get()
        geom = shape.geometry
        rec = by_guid.get(shape.guid)
        try:
            verts = list(geom.verts)
            faces = list(geom.faces)
            if rec is not None and faces:
                rec["geometry"] = _geometry_quantities(S, geom, verts)
            mat_ids = list(geom.material_ids)
            remap = []
            for m in geom.materials:
                key = (m.name, _rgba(m))
                if key not in material_index:
                    material_index[key] = len(ds.materials)
                    ds.materials.append(Material(name=m.name or "default", rgba=key[1]))
                remap.append(material_index[key])
            if not remap:
                key = ("default", (0.8, 0.8, 0.8, 1.0))
                if key not in material_index:
                    material_index[key] = len(ds.materials)
                    ds.materials.append(Material(name="default"))
                remap = [material_index[key]]
            face_mats = [remap[i] if 0 <= i < len(remap) else remap[0] for i in mat_ids] or [remap[0]] * (len(faces) // 3)
            if faces:
                ds.meshes.append(
                    Mesh(
                        element_id=shape.guid,
                        name=shape.name or shape.guid,
                        verts=verts,
                        faces=faces,
                        face_materials=face_mats,
                        extras={"ifc_class": shape.type, "name": shape.name},
                    )
                )
        except Exception:
            failed += 1
        if not iterator.next():
            break
    if failed:
        ds.warn(f"Geometry failed for {failed} elements; their data rows are still exported.")
    no_geom = sum(1 for r in ds.records if "geometry" not in r)
    if no_geom:
        ds.meta["elements_without_geometry"] = no_geom


def _rgba(m) -> tuple:
    try:
        d = m.diffuse
        rgb = (float(d.r()), float(d.g()), float(d.b()))
    except Exception:
        rgb = (0.8, 0.8, 0.8)
    try:
        t = float(m.transparency)
        if t != t:  # NaN means not set
            t = 0.0
    except Exception:
        t = 0.0
    return (round(rgb[0], 4), round(rgb[1], 4), round(rgb[2], 4), round(1.0 - t, 4))


def _geometry_quantities(S, geom, verts) -> Dict[str, Any]:
    xs, ys, zs = verts[0::3], verts[1::3], verts[2::3]
    out: Dict[str, Any] = {
        "bbox_min": [round(min(xs), 4), round(min(ys), 4), round(min(zs), 4)],
        "bbox_max": [round(max(xs), 4), round(max(ys), 4), round(max(zs), 4)],
    }
    for key, fn in (
        ("volume_m3", "get_volume"),
        ("surface_area_m2", "get_area"),
        ("footprint_area_m2", "get_footprint_area"),
    ):
        try:
            v = float(getattr(S, fn)(geom))
            if v == v:  # not NaN
                out[key] = round(abs(v), 6)
        except Exception:
            pass
    return out


# Quantity names worth summing in the take-off table, in the order estimators read them.
QTO_PRIORITY = (
    "NetVolume", "GrossVolume", "NetArea", "GrossArea", "NetSideArea", "GrossSideArea",
    "NetFootprintArea", "GrossFootprintArea", "NetFloorArea", "GrossFloorArea",
    "Length", "Perimeter", "NetWeight", "GrossWeight",
)
# Dimensions of one element (width, height, depth...) do not add up across elements.
NOT_SUMMABLE = ("width", "height", "depth", "thickness", "angle", "slope", "radius", "diameter")


def _extensive(name: str) -> bool:
    n = name.lower()
    return not any(w in n for w in NOT_SUMMABLE)


def _qto_tables(ds: Dataset) -> None:
    groups: Dict[tuple, Dict[str, Any]] = {}
    sums: Dict[tuple, Dict[str, float]] = defaultdict(lambda: defaultdict(float))
    names_seen = set()
    for r in ds.records:
        key = (r.get("masterformat"), r["ifc_class"], r.get("type_name") or "", r.get("location") or "")
        g = groups.setdefault(
            key,
            {
                "masterformat": r.get("masterformat"),
                "masterformat_title": r.get("masterformat_title"),
                "uniformat": r.get("uniformat"),
                "ifc_class": r["ifc_class"],
                "type_name": r.get("type_name"),
                "location": r.get("location"),
                "count": 0,
                "elements_with_qto": 0,
            },
        )
        g["count"] += 1
        if r.get("quantities"):
            g["elements_with_qto"] = g.get("elements_with_qto", 0) + 1
        for qset in r.get("quantities", {}).values():
            for qn, qv in qset.items():
                if _extensive(qn) and isinstance(qv, (int, float)) and not isinstance(qv, bool):
                    sums[key][qn] += qv
                    names_seen.add(qn)
        geo = r.get("geometry") or {}
        for gk in ("volume_m3", "footprint_area_m2"):
            if isinstance(geo.get(gk), (int, float)):
                sums[key]["geometry_" + gk] += geo[gk]
                names_seen.add("geometry_" + gk)

    ordered = [q for q in QTO_PRIORITY if q in names_seen]
    ordered += sorted(q for q in names_seen if q not in QTO_PRIORITY and not q.startswith("geometry_"))
    ordered += [q for q in ("geometry_volume_m3", "geometry_footprint_area_m2") if q in names_seen]

    rows = []
    for key in sorted(groups, key=lambda k: tuple(str(x) for x in k)):
        row = dict(groups[key])
        for q in ordered:
            v = sums[key].get(q)
            row[q] = round(v, 4) if v is not None else None
        rows.append(row)
    ds.tables["quantities"] = rows

    by_class: Dict[str, int] = defaultdict(int)
    for r in ds.records:
        by_class[r["ifc_class"]] += 1
    ds.tables["classes"] = [
        {"ifc_class": c, "count": n} for c, n in sorted(by_class.items(), key=lambda kv: -kv[1])
    ]
    if not any(r.get("quantities") for r in ds.records):
        ds.warn(
            "The model has no IFC quantity sets (Qto_*). Take-off totals use volumes and areas "
            "computed from geometry; check them before pricing."
        )
