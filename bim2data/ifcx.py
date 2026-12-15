"""IFC5 / IFCX (alpha): read, write, and edit as a layer.

IFCX is JSON: a list of nodes, each with a path (a UUID), `children` (named links that build the spatial tree),
`inherits` (links whose attributes and children the node takes on: types, materials) and namespaced `attributes`
(`bsi::ifc::class`, `bsi::ifc::prop::IsExternal`, `usd::usdgeom::mesh`, ...). Files stack as layers: a later layer
overrides attributes of the same path and `null` removes a child or an inherit. The format is still an alpha
(https://github.com/buildingSMART/IFC5-development); this module follows the composition rules published there
and keeps to the attributes the examples use.

* read_ifcx(path): compose the file and every local file it imports (lower layers), and return the same Dataset an
  IFC4 model gives, so every bim2data output, check, take-off, diff and MCP tool works on IFC5.
* write_ifcx(ifc_path, out_path): an IFC2x3/IFC4/IFC4.3 model as one IFCX file, with spatial tree, types,
  properties, materials, colours and triangulated geometry in world coordinates.
* write_overlay(...): property edits as a small layer that imports the base file, which is how IFC5 expects
  changes from another author to travel.

Identity: IFC5 paths are UUIDs and IFC4 GlobalIds are the same 128 bits in a compressed form. bim2data converts
between them, so an element keeps its id across formats and a diff between an IFC4 model and its IFCX conversion
matches every element.
"""

from __future__ import annotations

import functools
import json
import os
import re
import sys
import uuid as _uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from .model import Dataset, Material, Mesh

PROP = "bsi::ifc::prop::"
MAT_PROP = "bsi::ifc-mat::prop::"
OUR_PSET = "bim2data::pset::"
SET_IFC5 = "IFC5"  # the property-set name IFC5 core properties get in bim2data records
SET_IFC5_MAT = "IFC5-material"
IMPORTS = [
    "https://ifcx.dev/@standards.buildingsmart.org/ifc/core/ifc@v5a.ifcx",
    "https://ifcx.dev/@standards.buildingsmart.org/ifc/core/prop@v5a.ifcx",
    "https://ifcx.dev/@openusd.org/usd@v1.ifcx",
]
# bsi::ifc::prop names defined by the IFC5 alpha core schema (prop@v5a), with their data types
CORE_PROPS = {
    "Name": "String", "Description": "String", "UsageType": "String", "RefElevation": "Real",
    "ElevationOfRefHeight": "Real", "ElevationOfTerrain": "Real", "NumberOfStoreys": "Integer",
    "IsExternal": "Boolean", "Volume": "Real", "NetVolume": "Real", "Height": "Real", "Width": "Real",
    "Length": "Real", "Depth": "Real", "NetArea": "Real", "NetSideArea": "Real", "CrossSectionArea": "Real",
    "Station": "Real", "TypeName": "String",
}
# core properties that are measured quantities; they feed the take-off like Qto_* values do
QUANTITY_PROPS = {"Volume", "NetVolume", "Height", "Width", "Length", "Depth", "NetArea", "NetSideArea",
                  "CrossSectionArea"}
SPATIAL = {"IfcProject", "IfcSite", "IfcBuilding", "IfcBuildingStorey", "IfcFacility", "IfcFacilityPart",
           "IfcBridge", "IfcBridgePart", "IfcRoad", "IfcRoadPart", "IfcRailway", "IfcRailwayPart", "IfcMarineFacility",
           "IfcMarinePart", "IfcSpatialZone", "IfcExternalSpatialElement"}
STOREY_LIKE = {"IfcBuildingStorey"}
PART_LIKE = {"IfcFacilityPart", "IfcBridgePart", "IfcRoadPart", "IfcRailwayPart", "IfcMarinePart"}
FACILITY_LIKE = {"IfcBuilding", "IfcFacility", "IfcBridge", "IfcRoad", "IfcRailway", "IfcMarineFacility"}
GROUPS = {"IfcZone", "IfcGroup"}
NOT_ELEMENTS = {"IfcOpeningElement", "IfcVirtualElement", "IfcAlignment"} | SPATIAL


class IfcxError(ValueError):
    pass


# ---- identity ---------------------------------------------------------------------------------------------------

def guid_to_uuid(guid: str) -> str:
    import ifcopenshell.guid

    return str(_uuid.UUID(ifcopenshell.guid.expand(guid)))


def uuid_to_guid(value: str) -> Optional[str]:
    try:
        u = _uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        return None
    import ifcopenshell.guid

    return ifcopenshell.guid.compress(u.hex)


# ---- reading: layers and composition ----------------------------------------------------------------------------

def _load(path: str, seen: List[str], warnings: List[str]) -> List[Dict[str, Any]]:
    """Nodes of this file with its local imports first (lower layers), in layer order."""
    path = os.path.abspath(path)
    if path in seen:
        return []
    seen.append(path)
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except json.JSONDecodeError as exc:
        raise IfcxError(f"{os.path.basename(path)} is not valid JSON: {exc}")
    if not isinstance(doc, dict) or not isinstance(doc.get("data"), list):
        raise IfcxError(f"{os.path.basename(path)} is not an IFCX file (no 'data' list).")
    nodes: List[Dict[str, Any]] = []
    for imp in doc.get("imports") or []:
        uri = (imp or {}).get("uri", "") if isinstance(imp, dict) else ""
        if not uri or re.match(r"^[a-z]+://", uri):
            continue  # schemas on the web: bim2data runs offline and only needs the data
        local = os.path.join(os.path.dirname(path), uri)
        if os.path.isfile(local):
            nodes += _load(local, seen, warnings)
        else:
            warnings.append(f"Imported layer not found next to the file: {uri}")
    nodes += [n for n in doc["data"] if isinstance(n, dict) and n.get("path")]
    seen.remove(path)
    seen.append(path)  # report layers bottom to top: this file after the ones it imports
    return nodes


def _flatten(nodes: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """One node per path; later layers win, null removes a child or an inherit."""
    out: Dict[str, Dict[str, Any]] = {}
    for n in nodes:
        f = out.setdefault(n["path"], {"children": {}, "inherits": {}, "attributes": {}})
        for key in ("children", "inherits"):
            for name, target in (n.get(key) or {}).items():
                if target is None:
                    f[key].pop(name, None)
                else:
                    f[key][name] = target
        f["attributes"].update(n.get("attributes") or {})
    return out


class _Composer:
    def __init__(self, flat: Dict[str, Dict[str, Any]]):
        self.flat = flat
        self.memo: Dict[str, Dict[str, Any]] = {}
        self.active: set = set()

    def compose(self, path: str) -> Dict[str, Any]:
        """{'attributes', 'children': {name: composed}, 'target': path, 'inherited': [composed type nodes]}"""
        if path in self.memo:
            return self.memo[path]
        if path in self.active:
            raise IfcxError(f"Cycle in IFCX composition at {path}")
        self.active.add(path)
        node: Dict[str, Any] = {"attributes": {}, "children": {}, "target": path, "inherited": []}
        pre = self.flat.get(path)
        if pre is not None:
            for name, target in pre["inherits"].items():
                sub = self._resolve(target)
                node["inherited"].append((name, sub))
                node["children"].update(sub["children"])
                node["attributes"].update(sub["attributes"])
            for name, target in pre["children"].items():
                node["children"][name] = self._resolve(target)
            node["attributes"].update(pre["attributes"])
        # a path like <parent>/<child> can override the child it reaches
        for name in list(node["children"]):
            override = f"{path}/{name}"
            if override in self.flat:
                child = dict(node["children"][name])
                ov = self.flat[override]
                child["attributes"] = {**child["attributes"], **ov["attributes"]}
                child["children"] = {**child["children"], **{k: self._resolve(v) for k, v in ov["children"].items()}}
                node["children"][name] = child
        self.active.discard(path)
        self.memo[path] = node
        return node

    def _resolve(self, target: str) -> Dict[str, Any]:
        head, _, tail = target.partition("/")
        node = self.compose(head)
        for part in [p for p in tail.split("/") if p]:
            node = node["children"].get(part)
            if node is None:
                raise IfcxError(f"IFCX link to an unknown node: {target}")
        return node


def _roots(flat: Dict[str, Dict[str, Any]]) -> List[str]:
    referenced = set()
    for n in flat.values():
        for target in list(n["children"].values()) + list(n["inherits"].values()):
            referenced.add(target.split("/")[0])
    return [p for p in flat if "/" not in p and p not in referenced]


_SCHEMA: Any = None


def _decl(name: str):
    """The IFC 4.3 declaration for a class name, from the schema ifcopenshell ships, or None."""
    global _SCHEMA
    if _SCHEMA is None:
        try:
            import ifcopenshell.ifcopenshell_wrapper as W

            _SCHEMA = W.schema_by_name("IFC4X3_ADD2")
        except Exception:  # no ifcopenshell: classes are taken as written
            _SCHEMA = False
    if not _SCHEMA:
        return None
    try:
        return _SCHEMA.declaration_by_name(name)
    except Exception:
        return None


@functools.lru_cache(maxsize=None)
def split_class(code: str) -> Tuple[str, Optional[str]]:
    """'IfcBridgePartPIER' -> ('IfcBridgePart', 'PIER'): some exporters append the predefined type to the class."""
    d = _decl(code)
    if d is not None or _SCHEMA is False:
        return (d.name() if d is not None else code), None
    for i in range(len(code) - 1, 4, -1):
        d = _decl(code[:i])
        if d is not None:
            return d.name(), code[i:].upper()
    return code, None


@functools.lru_cache(maxsize=None)
def class_kind(cls: Optional[str]) -> str:
    """spatial | element | port | system | group | other, from the IFC 4.3 inheritance chain."""
    if not cls:
        return "other"
    d = _decl(cls)
    if d is None:  # unknown to the schema (or no ifcopenshell): fall back to the name
        if cls in SPATIAL:
            return "spatial"
        if cls.endswith("System"):
            return "system"
        if cls in GROUPS:
            return "group"
        return "other" if cls in NOT_ELEMENTS else "element"
    chain = []
    while d is not None:
        chain.append(d.name())
        d = d.supertype()
    if cls == "IfcSpace" or (("IfcElement" in chain) and "IfcOpeningElement" not in chain and "IfcVirtualElement" not in chain
                             and ("IfcFeatureElementSubtraction" not in chain or cls == "IfcEarthworksCut")):
        return "element"
    if "IfcSpatialElement" in chain or cls == "IfcProject":
        return "spatial"
    if "IfcPort" in chain:
        return "port"
    if "IfcSystem" in chain:
        return "system"
    if "IfcGroup" in chain:
        return "group"
    return "other"


def _is(cls: str, base: str) -> bool:
    d = _decl(cls)
    while d is not None:
        if d.name() == base:
            return True
        d = d.supertype()
    return False


def _class_pt(attrs: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    c = attrs.get("bsi::ifc::class")
    code = c.get("code") if isinstance(c, dict) else (c if isinstance(c, str) else None)
    return split_class(code) if code else (None, None)


def _class(attrs: Dict[str, Any]) -> Optional[str]:
    return _class_pt(attrs)[0]


def _matmul(a, b):
    if a is IDENTITY:
        return b
    if b is IDENTITY:
        return a
    return [[a[i][0] * b[0][j] + a[i][1] * b[1][j] + a[i][2] * b[2][j] + a[i][3] * b[3][j] for j in range(4)]
            for i in range(4)]


IDENTITY = [[1.0, 0, 0, 0], [0, 1.0, 0, 0], [0, 0, 1.0, 0], [0, 0, 0, 1.0]]


def _local_transform(attrs) -> List[List[float]]:
    t = (attrs.get("usd::xformop") or {}).get("transform") if isinstance(attrs.get("usd::xformop"), dict) else None
    if isinstance(t, list) and len(t) == 4 and all(isinstance(r, list) and len(r) == 4 for r in t):
        return [[float(x) for x in r] for r in t]
    return IDENTITY


def _mesh_world(mesh: Dict[str, Any], world) -> Tuple[List[float], List[int]]:
    import numpy as np

    pts = mesh.get("points") or []
    idx = np.asarray(mesh.get("faceVertexIndices") or [], dtype=np.int64)
    counts = mesh.get("faceVertexCounts") or []
    if len(counts) and any(int(c) != 3 for c in counts):  # fan-triangulate polygons
        tri, at = [], 0
        for c in counts:
            c = int(c)
            for k in range(1, c - 1):
                tri += [idx[at], idx[at + k], idx[at + k + 1]]
            at += c
        idx = np.asarray(tri, dtype=np.int64)
    if not len(pts) or not len(idx):
        return [], []
    p = np.asarray([q[:3] for q in pts], dtype=np.float64)
    m = np.asarray(world, dtype=np.float64)
    # row-vector convention: [x y z 1] . M, translation in the last row
    v = p @ m[:3, :3] + m[3, :3]
    idx = idx[: len(idx) - len(idx) % 3]
    return v.ravel().tolist(), idx.tolist()


def _mesh_quantities(verts: List[float], faces: List[int]) -> Dict[str, Any]:
    import numpy as np

    v = np.asarray(verts, dtype=np.float64).reshape(-1, 3)
    f = np.asarray(faces, dtype=np.int64).reshape(-1, 3)
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    n = np.cross(b - a, c - a)
    area = float(np.linalg.norm(n, axis=1).sum() / 2)
    norm = np.linalg.norm(n, axis=1)
    up = n[:, 2] > 0.01 * np.where(norm > 0, norm, 1)  # faces seen from above, as IfcOpenShell counts them
    try:  # the union of the faces seen from above, as IfcOpenShell computes it (overlaps counted once)
        import shapely

        tris = v[f[up]][:, :, :2]
        if len(tris) <= 2:  # one face, or a quad split in two: nothing can overlap
            foot = float(n[up, 2].sum() / 2)
        else:
            foot = float(shapely.union_all(shapely.polygons(np.concatenate([tris, tris[:, :1]], axis=1))).area)
    except ImportError:
        foot = float(n[up, 2].sum() / 2)
    vol = float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)
    lo, hi = v.min(axis=0), v.max(axis=0)
    return {"bbox_min": [round(float(x), 4) for x in lo], "bbox_max": [round(float(x), 4) for x in hi],
            "volume_m3": round(abs(vol), 6), "surface_area_m2": round(area, 6),
            "footprint_area_m2": round(foot, 6)}


def _value(v: Any) -> Any:
    if isinstance(v, dict) and set(v) <= {"code", "uri"}:
        return v.get("code")
    return v


def _split_props(attrs: Dict[str, Any]) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    psets: Dict[str, Dict[str, Any]] = {}
    qtos: Dict[str, Dict[str, Any]] = {}
    classes: List[Dict[str, Any]] = []
    # bim2data writes core properties twice: bsi::ifc::prop::X for every IFC5 tool, and bim2data::pset::P::X so
    # the property set survives. When both are there, the qualified copy wins.
    qualified = {k.rsplit("::", 1)[1] for k in attrs if k.startswith(OUR_PSET)}
    for key, v in attrs.items():
        if key.startswith(PROP) and key[len(PROP):] in qualified:
            continue
        if key.startswith(OUR_PSET):
            set_name, _, prop = key[len(OUR_PSET):].partition("::")
            target = qtos if set_name.startswith("Qto_") else psets
            target.setdefault(set_name, {})[prop] = _value(v)
        elif key.startswith(PROP):
            prop = key[len(PROP):]
            if prop in ("Name", "Description", "TypeName", "RefElevation"):
                continue
            target = qtos if prop in QUANTITY_PROPS and isinstance(v, (int, float)) and not isinstance(v, bool) else psets
            target.setdefault(SET_IFC5, {})[prop] = _value(v)
        elif key.startswith(MAT_PROP):
            psets.setdefault(SET_IFC5_MAT, {})[key[len(MAT_PROP):]] = _value(v)
        elif key.endswith("::class") and key != "bsi::ifc::class" and isinstance(v, dict):
            classes.append({"system": key.split("::")[0], "code": v.get("code"), "name": None, "uri": v.get("uri")})
    return psets, qtos, classes


def read_ifcx(path: str, geometry: bool = True, layers: Optional[List[str]] = None) -> Dataset:
    """Compose `path` (and the local files it imports), then each extra layer on top, later layers winning."""
    from .classify import classify_record
    from .ifc import _qto_tables
    from .schedules import build_schedules

    ds = Dataset(kind="ifc")
    warnings: List[str] = []
    extra = list(layers or [])
    loaded: List[str] = []
    nodes = _load(path, loaded, warnings)
    for layer in extra:
        nodes += _load(layer, loaded, warnings)
    layers = loaded
    flat = _flatten(nodes)
    for w in warnings:
        ds.warn(w)
    comp = _Composer(flat)
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 20000))
    roots = _roots(flat)
    ds.meta.update(schema="IFCX (IFC5 alpha)", layers=[os.path.basename(p) for p in layers], project=None,
                   length_unit_in_metres=1.0,
                   quantity_units="as written in the file; IFC5 alpha has no unit declarations yet, read as SI",
                   authoring_application=None)
    ds.warn("IFC5 is an alpha format: classes and properties follow the buildingSMART examples and may change.")

    material_index: Dict[tuple, int] = {}
    used_ids: set = set()

    def material_for(attrs) -> int:
        rgb = attrs.get("bsi::ifc::presentation::diffuseColor")
        alpha = attrs.get("bsi::ifc::presentation::opacity", 1.0)
        mat = _value(attrs.get("bsi::ifc::material")) or "default"
        rgba = tuple(round(float(c), 4) for c in rgb[:3]) + (round(float(alpha), 4),) if isinstance(rgb, list) and len(rgb) >= 3 \
            else (0.8, 0.8, 0.8, float(alpha) if isinstance(alpha, (int, float)) else 1.0)
        key = (str(mat), rgba)
        if key not in material_index:
            material_index[key] = len(ds.materials)
            ds.materials.append(Material(name=str(mat), rgba=rgba))
        return material_index[key]

    from .graph import Builder, add_materials, finish

    gb = Builder(ds)
    id_by_target: Dict[str, str] = {}
    pending: List[tuple] = []  # (source id, relation, target uuid, attrs)

    def walk(node, name: str, tree_path: str, world, ctx: Dict[str, Any], owner: Optional[Dict[str, Any]],
             parent: Optional[str] = None):
        attrs = node["attributes"]
        cls, pt_from_class = _class_pt(attrs)
        kind = class_kind(cls)
        world = _matmul(_local_transform(attrs), world)
        # with no Name property the child key is the name; exporters make keys unique with " (n)"
        label = _value(attrs.get(PROP + "Name")) or re.sub(r" \(\d+\)$", "", name)
        ctx = dict(ctx)
        rec = None
        here = parent
        if kind in ("spatial", "system", "group"):
            target = node["target"].split("/")[0]
            sid = uuid_to_guid(target) or target
            id_by_target[target] = sid
            gb.node(sid, cls, label, elevation=_value(attrs.get(PROP + "RefElevation")) if cls in STOREY_LIKE else None,
                    predefined_type=pt_from_class)
            if kind == "spatial":
                gb.edge(sid, "part_of", parent)
                here = sid
        elif kind == "port" and owner is not None:  # connections between ports join their elements
            id_by_target[node["target"].split("/")[0]] = owner["id"]
        if kind == "spatial":
            if cls == "IfcSite":
                ctx["site"] = label
            elif (cls in FACILITY_LIKE or (_decl(cls) is not None and _is(cls, "IfcFacility"))) and not ctx.get("facility"):
                ctx["facility"] = label
            elif cls in PART_LIKE or (_decl(cls) is not None and _is(cls, "IfcFacilityPart")):
                ctx["facility_part"] = label
            elif cls in STOREY_LIKE:
                ctx["storey"] = label
                ctx["storey_elevation"] = _value(attrs.get(PROP + "RefElevation"))
            if cls != "IfcProject":  # as in IFC4: an element directly under the project has no container
                ctx["container"] = f"{label} ({cls})"
        elif kind == "element":
            target = node["target"].split("/")[0]
            ident = uuid_to_guid(target) or target
            if ident in used_ids:  # a type's sub-part reached twice: use the tree path instead
                ident = tree_path
            used_ids.add(ident)
            id_by_target.setdefault(target, ident)
            psets, qtos, classes = _split_props(attrs)
            type_node = next((sub for _, sub in node["inherited"] if _class(sub["attributes"])), None)
            type_psets: Dict[str, Dict[str, Any]] = {}
            type_name = type_class = None
            if type_node is not None:
                ta = type_node["attributes"]
                type_name = _value(ta.get(PROP + "TypeName")) or _value(ta.get(PROP + "Name"))
                type_class = _value(ta.get("bim2data::type_class")) or _class(ta)
                type_psets = _split_props(ta)[0]
                # type values are inherited; keep only what the occurrence overrides in psets
                for sname, props in list(psets.items()):
                    for pn in list(props):
                        if type_psets.get(sname, {}).get(pn, object()) == props[pn] and _own(flat, node["target"], pn) is False:
                            del props[pn]
                    if not props:
                        del psets[sname]
            mats = [m for m in [_value(attrs.get("bsi::ifc::material"))] if m]
            loc = {k: ctx.get(k) for k in ("site", "facility", "facility_part", "storey", "storey_elevation", "container")}
            rec = {
                "id": ident, "step_id": None, "ifc_class": cls,
                "predefined_type": _value(attrs.get("bim2data::predefined_type")) or pt_from_class, "name": label,
                "description": _value(attrs.get(PROP + "Description")),
                "object_type": _value(attrs.get("bim2data::object_type")), "tag": _value(attrs.get("bim2data::tag")),
                "long_name": _value(attrs.get("bim2data::long_name")), "type_name": type_name, "type_class": type_class, **loc,
                "assembly": ctx.get("assembly"),
                "location": loc["storey"] or loc["facility_part"] or loc["facility"] or loc["site"],
                "materials": mats, "parts_count": 0, "psets": psets, "type_psets": type_psets, "quantities": qtos,
                "classifications": classes,
            }
            rec.update(classify_record(rec))
            ds.records.append(rec)
            if owner is not None:
                hosted = cls in ("IfcDoor", "IfcWindow") and owner["ifc_class"] != "IfcElementAssembly"
                gb.edge(ident, "hosted_by" if hosted else "part_of", owner["id"])
            elif parent:
                gb.edge(ident, "part_of" if cls == "IfcSpace" else "contained_in", parent)
            if type_node is not None:
                tt = type_node["target"].split("/")[0]
                tid = uuid_to_guid(tt) or tt
                gb.node(tid, type_class, type_name, kind="type")
                gb.edge(ident, "instance_of", tid)
            if cls == "IfcElementAssembly":
                ctx["assembly"] = label
            owner = rec
        src = rec["id"] if rec is not None else (owner["id"] if owner is not None else None)
        if src is not None:
            for key, rel in (("connectsto", "connected_to"), ("partofsystem", "in_system"), ("servicesfacility", "serves")):
                for ref in attrs.get("bsi::ifc::system::" + key) or []:
                    if isinstance(ref, dict) and ref.get("ref"):
                        pending.append((src, rel, ref["ref"], {}))
        sb = attrs.get("bsi::ifc::spaceBoundary")
        if isinstance(sb, dict):
            el, sp = (sb.get("relatedelement") or {}).get("ref"), (sb.get("relatingspace") or {}).get("ref")
            if el and sp:
                pending.append((("ref", el), "bounds", sp, {}))
        vis = attrs.get("usd::usdgeom::visibility")
        if isinstance(vis, dict) and vis.get("visibility") == "invisible":
            return  # openings and helper bodies: not part of the built element
        host = rec or owner
        if rec is None and host is not None:  # a sub-part (frame, glazing...) names its material
            m = _value(attrs.get("bsi::ifc::material"))
            if m and m not in host["materials"]:
                host["materials"].append(m)
        if geometry and isinstance(attrs.get("usd::usdgeom::mesh"), dict):
            verts, faces = _mesh_world(attrs["usd::usdgeom::mesh"], world)
            if host is not None and faces:
                m = material_for(attrs)
                ds.meshes.append(Mesh(element_id=host["id"], name=host["name"] or host["id"], verts=verts, faces=faces,
                                      face_materials=[m] * (len(faces) // 3),
                                      extras={"ifc_class": host["ifc_class"], "name": host["name"]}))
        before = len(ds.records)
        for child_name, child in node["children"].items():
            walk(child, child_name, f"{tree_path}/{child_name}", world, ctx, owner if rec is None else rec, here)
        if rec is not None and cls == "IfcElementAssembly":
            rec["parts_count"] = len(ds.records) - before

    project = None
    composed = [(root, comp.compose(root)) for root in roots]
    projects = [(r, c) for r, c in composed if _class(c["attributes"]) == "IfcProject"]
    if projects:  # nodes that a layer removed from the tree are orphans now, not part of the model
        orphans = len(composed) - len(projects)
        composed = projects
        if orphans:
            ds.meta["ifcx_nodes_outside_project"] = orphans
    for root, top in composed:
        stack = [(top, root)]
        while stack and project is None:
            n, _ = stack.pop()
            if _class(n["attributes"]) == "IfcProject":
                project = _value(n["attributes"].get(PROP + "Name"))
            stack += [(c, k) for k, c in n["children"].items()]
        walk(top, root, root, IDENTITY, {}, None)
    ds.meta["project"] = project

    def resolve_ref(uuid: str) -> Optional[str]:
        uuid = uuid.split("/")[0]
        if uuid in id_by_target:
            return id_by_target[uuid]
        if uuid not in flat:
            return None
        n = comp.compose(uuid)
        a = n["attributes"]
        nid = uuid_to_guid(uuid) or uuid
        gb.node(nid, _class(a), _value(a.get(PROP + "Name")) or uuid)
        id_by_target[uuid] = nid
        return nid

    for src, rel, tgt, extra in pending:
        s_id = resolve_ref(src[1]) if isinstance(src, tuple) else src
        t_id = resolve_ref(tgt)
        if s_id and t_id:
            gb.edge(s_id, rel, t_id, **extra)
    add_materials(ds, gb)
    finish(ds)

    if geometry:
        by_id: Dict[str, List[Mesh]] = {}
        for m in ds.meshes:
            by_id.setdefault(m.element_id, []).append(m)
        for r in ds.records:
            ms = by_id.get(r["id"])
            if ms:
                verts, faces = [], []
                for m in ms:
                    base = len(verts) // 3
                    verts += m.verts
                    faces += [f + base for f in m.faces]
                r["geometry"] = _mesh_quantities(verts, faces)
        no_geom = sum(1 for r in ds.records if "geometry" not in r)
        if no_geom:
            ds.meta["elements_without_geometry"] = no_geom
    _qto_tables(ds)
    ds.meta["element_count"] = len(ds.records)
    ds.meta["storey_count"] = len({r["storey"] for r in ds.records if r.get("storey")})
    build_schedules(ds)
    return ds


def _own(flat, target: str, prop: str) -> bool:
    n = flat.get(target.split("/")[0])
    return bool(n and (PROP + prop) in n["attributes"])


# ---- writing ----------------------------------------------------------------------------------------------------

def _key(name: str, used: set) -> str:
    base = re.sub(r"[^A-Za-z0-9_\-]+", "_", (name or "item")).strip("_") or "item"
    key, i = base, 2
    while key in used:
        key, i = f"{base}_{i}", i + 1
    used.add(key)
    return key


def _datatype(v: Any) -> str:
    if isinstance(v, bool):
        return "Boolean"
    if isinstance(v, int):
        return "Integer"
    if isinstance(v, float):
        return "Real"
    return "String"


def _header(name: str) -> Dict[str, Any]:
    return {"id": name, "ifcxVersion": "ifcx_alpha", "dataVersion": "1.0.0", "author": "bim2data",
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def prop_key(set_name: Optional[str], prop: str) -> str:
    """The IFCX attribute a property set value is written to."""
    if set_name in (SET_IFC5, None) or (prop in CORE_PROPS and (set_name or "").startswith(("Pset_", "Qto_"))):
        return PROP + prop
    if set_name == SET_IFC5_MAT:
        return MAT_PROP + prop
    return f"{OUR_PSET}{set_name}::{prop}"


def write_ifcx(ifc_path: str, out_path: str, ds: Optional[Dataset] = None) -> Dict[str, Any]:
    """Write an IFC model (STEP) as IFCX: spatial tree, types, properties, materials, colours and geometry."""
    import ifcopenshell
    import ifcopenshell.util.element as E

    from .core import read

    model = ifcopenshell.open(ifc_path)
    ds = ds if ds is not None else read(ifc_path, geometry=True, svg=False, qc=False)
    by_guid = {r["id"]: r for r in ds.records}
    meshes: Dict[str, List[Mesh]] = {}
    for m in ds.meshes:
        meshes.setdefault(m.element_id, []).append(m)
    nodes: List[Dict[str, Any]] = []
    schemas: Dict[str, Any] = {}
    types_done: Dict[int, str] = {}

    def attrs_for(props_by_set: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for set_name, props in props_by_set.items():
            for pn, pv in props.items():
                if pv is None or isinstance(pv, (list, dict)):
                    continue
                key = prop_key(set_name, pn)
                fits = _datatype(pv) == CORE_PROPS.get(pn) or (CORE_PROPS.get(pn) == "Real" and _datatype(pv) == "Integer")
                if key.startswith(PROP) and fits:
                    out[key] = pv  # the IFC5 core property, for every IFC5 tool
                if set_name not in (SET_IFC5, None):
                    key = f"{OUR_PSET}{set_name}::{pn}"  # and the property set it came from
                elif key.startswith(PROP) and fits:
                    continue
                out[key] = pv
                schemas.setdefault(key, {"value": {"dataType": _datatype(pv)}})
        return out

    def type_node(el) -> Optional[str]:
        t = E.get_type(el)
        if t is None:
            return None
        if t.id() not in types_done:
            path = guid_to_uuid(t.GlobalId)
            occ_class = el.is_a()
            a = {"bsi::ifc::class": {"code": occ_class}, PROP + "TypeName": t.Name or t.is_a(), "bim2data::type_class": t.is_a()}
            a.update(attrs_for({k: v for k, v in by_guid.get(el.GlobalId, {}).get("type_psets", {}).items()}))
            nodes.append({"path": path, "attributes": a})
            types_done[t.id()] = path
        return types_done[t.id()]

    def element_node(el) -> str:
        path = guid_to_uuid(el.GlobalId)
        written.add(el.GlobalId)
        rec = by_guid.get(el.GlobalId, {})
        a: Dict[str, Any] = {"bsi::ifc::class": {"code": el.is_a()}}
        if el.Name:
            a[PROP + "Name"] = el.Name
        if getattr(el, "Description", None):
            a[PROP + "Description"] = el.Description
        for field in ("predefined_type", "object_type", "tag", "long_name"):  # IFC4 attributes IFC5 has no slot for
            if rec.get(field):
                a["bim2data::" + field] = rec[field]
                schemas.setdefault("bim2data::" + field, {"value": {"dataType": "String"}})
        a.update(attrs_for(rec.get("psets") or {}))
        a.update(attrs_for(rec.get("quantities") or {}))
        if rec.get("materials"):
            a["bsi::ifc::material"] = {"code": rec["materials"][0]}
        node: Dict[str, Any] = {"path": path, "attributes": a}
        t = type_node(el)
        if t:
            node["inherits"] = {"type": t}
        children: Dict[str, str] = {}
        used: set = set()
        for i, m in enumerate(meshes.get(el.GlobalId, [])):
            body = f"{path}-body{i}"
            pts = [[round(m.verts[j], 5), round(m.verts[j + 1], 5), round(m.verts[j + 2], 5)] for j in range(0, len(m.verts), 3)]
            ba: Dict[str, Any] = {"usd::usdgeom::mesh": {"points": pts, "faceVertexIndices": list(m.faces)}}
            mi = m.face_materials[0] if m.face_materials else None
            if mi is not None and mi < len(ds.materials):
                rgba = ds.materials[mi].rgba
                ba["bsi::ifc::presentation::diffuseColor"] = [rgba[0], rgba[1], rgba[2]]
                if rgba[3] < 1:
                    ba["bsi::ifc::presentation::opacity"] = rgba[3]
            nodes.append({"path": body, "attributes": ba})
            children[_key("Body", used)] = body
        for part in E.get_decomposition(el) if el.is_a("IfcElementAssembly") else []:
            if part.is_a("IfcElement") and not part.is_a("IfcOpeningElement"):
                children[_key(part.Name or part.is_a(), used)] = element_node(part)
        for rel in getattr(el, "ContainsElements", None) or []:  # elements placed in a space
            for sub in rel.RelatedElements:
                if sub.is_a("IfcElement") and not sub.is_a("IfcOpeningElement") and E.get_aggregate(sub) is None:
                    children[_key(sub.Name or sub.is_a(), used)] = element_node(sub)
        if children:
            node["children"] = children
        nodes.append(node)
        return path

    def spatial_node(s) -> str:
        path = guid_to_uuid(s.GlobalId)
        a: Dict[str, Any] = {"bsi::ifc::class": {"code": s.is_a()}}
        if s.Name:
            a[PROP + "Name"] = s.Name
        if s.is_a("IfcBuildingStorey") and getattr(s, "Elevation", None) is not None:
            a[PROP + "RefElevation"] = float(s.Elevation) * (ds.meta.get("length_unit_in_metres") or 1.0)
        children: Dict[str, str] = {}
        used: set = set()
        for rel in getattr(s, "IsDecomposedBy", None) or []:
            for sub in rel.RelatedObjects:
                if sub.is_a("IfcSpatialElement") or sub.is_a("IfcSpatialStructureElement"):
                    if sub.is_a("IfcSpace"):
                        children[_key(sub.Name or "Space", used)] = element_node(sub)
                    else:
                        children[_key(sub.Name or sub.is_a(), used)] = spatial_node(sub)
        for rel in getattr(s, "ContainsElements", None) or []:
            for el in rel.RelatedElements:
                if el.is_a("IfcElement") and not el.is_a("IfcOpeningElement") and E.get_aggregate(el) is None:
                    children[_key(el.Name or el.is_a(), used)] = element_node(el)
        if children:
            nodes.append({"path": path, "children": children})
        nodes.append({"path": path, "attributes": a})
        return path

    projects = model.by_type("IfcProject")
    if not projects:
        raise IfcxError("The model has no IfcProject.")
    written: set = set()
    root = spatial_node(projects[0])
    unplaced = [el for el in model.by_type("IfcElement")
                if el.GlobalId not in written and not el.is_a("IfcOpeningElement") and not el.is_a("IfcVirtualElement")
                and not el.is_a("IfcFeatureElementSubtraction") and E.get_aggregate(el) is None]
    if unplaced:  # no spatial container: keep them, directly under the project
        used: set = set()
        nodes.append({"path": root, "children": {_key("Unplaced_" + (el.Name or el.is_a()), used): element_node(el)
                                                  for el in unplaced}})
    if types_done:
        schemas["bim2data::type_class"] = {"value": {"dataType": "String"}}
    doc = {"header": _header(os.path.basename(out_path)), "imports": [{"uri": u} for u in IMPORTS],
           "schemas": schemas, "data": nodes}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"), ensure_ascii=False)
    objects = len({n["path"] for n in nodes if "bsi::ifc::class" in (n.get("attributes") or {})})
    return {"out_path": out_path, "nodes": len(nodes), "objects": objects, "unplaced": len(unplaced)}


def write_overlay(base_path: str, changes: List[Dict[str, Any]], out_path: str) -> None:
    """Edits as an IFC5 layer: only the changed attributes, importing the base file by relative path."""
    schemas: Dict[str, Any] = {}
    by_path: Dict[str, Dict[str, Any]] = {}
    for c in changes:
        if c["set"] is None:
            key = c.get("ifcx_attribute") or PROP + c["property"]
        elif c["set"] in (SET_IFC5, SET_IFC5_MAT):
            key = prop_key(c["set"], c["property"])
        else:
            key = f"{OUR_PSET}{c['set']}::{c['property']}"
        by_path.setdefault(c["ifcx_target"], {})[key] = c["new"]
        if not (key.startswith(PROP) and c["property"] in CORE_PROPS):
            schemas.setdefault(key, {"value": {"dataType": _datatype(c["new"])}})
    rel = os.path.relpath(os.path.abspath(base_path), os.path.dirname(os.path.abspath(out_path)))
    doc = {"header": _header(os.path.basename(out_path)), "imports": [{"uri": rel.replace(os.sep, "/")}],
           "schemas": schemas, "data": [{"path": p, "attributes": a} for p, a in by_path.items()]}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
