"""A building model as a graph: elements, spaces, storeys, types, materials and systems, joined by the
relationships the model states (containment, aggregation, type, material, group/system, connections,
hosting, space boundaries).

Readers fill `Dataset.nodes` (everything that is not an element record) and `Dataset.relations`
(source, relation, target). This module turns that into a `relationships` table and into files for
graph tools and retrieval: node-link JSON, GraphML, Neo4j import CSVs and one context document per
element (JSONL) that an AI agent can search.
"""

from __future__ import annotations

import csv
import json
import os
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Tuple
from xml.sax.saxutils import escape

from .model import Dataset

# relation -> (reads as, inverse reads as), for context text
RELATIONS = {
    "contained_in": ("is in", "contains"),
    "part_of": ("is part of", "has part"),
    "instance_of": ("is of type", "is the type of"),
    "made_of": ("is made of", "is the material of"),
    "in_system": ("is in system", "has member"),
    "in_zone": ("is in zone", "has member"),
    "in_group": ("is in group", "has member"),
    "serves": ("serves", "is served by"),
    "connected_to": ("is connected to", "is connected to"),
    "flows_to": ("flows to", "receives flow from"),
    "hosted_by": ("is hosted in", "hosts"),
    "bounds": ("bounds space", "is bounded by"),
    "covers": ("covers", "is covered by"),
}

SPATIAL_CLASSES = ("IfcProject", "IfcSite", "IfcBuilding", "IfcBuildingStorey", "IfcFacility", "IfcFacilityPart",
                   "IfcBridge", "IfcBridgePart", "IfcRoad", "IfcRoadPart", "IfcRailway", "IfcRailwayPart",
                   "IfcMarineFacility", "IfcMarinePart", "IfcSpatialZone", "IfcExternalSpatialElement", "IfcSpace")


def node_kind(ifc_class: Optional[str]) -> str:
    c = ifc_class or ""
    if c in SPATIAL_CLASSES:
        return "spatial"
    if c.endswith("Type") or c.endswith("Style"):
        return "type"
    if c == "IfcZone":
        return "zone"
    if c.endswith("System"):
        return "system"
    if c in ("IfcGroup", "IfcAsset", "IfcInventory", "IfcStructuralAnalysisModel"):
        return "group"
    return "element"


class Builder:
    """Collects nodes and relations while a reader walks a model."""

    def __init__(self, ds: Dataset):
        self.ds = ds
        self.seen: set = set()

    def node(self, ident: str, ifc_class: Optional[str], name: Optional[str], kind: Optional[str] = None, **extra) -> str:
        if ident not in self.ds.nodes:
            self.ds.nodes[ident] = {"id": ident, "kind": kind or node_kind(ifc_class), "ifc_class": ifc_class,
                                    "name": name, **{k: v for k, v in extra.items() if v is not None}}
        return ident

    def edge(self, source: str, relation: str, target: str, **attrs) -> None:
        if not source or not target or source == target:
            return
        key = (source, relation, target)
        if key in self.seen:
            return
        self.seen.add(key)
        self.ds.relations.append({"source": source, "relation": relation, "target": target,
                                  **{k: v for k, v in attrs.items() if v is not None}})


def material_id(name: str) -> str:
    return f"material:{name}"


def add_materials(ds: Dataset, b: Builder) -> None:
    for r in ds.records:
        for m in r.get("materials") or []:
            b.node(material_id(m), None, m, kind="material")
            b.edge(r["id"], "made_of", material_id(m))


# --- IFC (STEP) -----------------------------------------------------------------------------------

def _label(e) -> Optional[str]:
    return getattr(e, "Name", None) or getattr(e, "LongName", None)


def ifc_relations(model, ds: Dataset) -> None:
    """Read relationships from an ifcopenshell model into ds.nodes / ds.relations."""
    b = Builder(ds)
    records = {r["id"] for r in ds.records}

    def ref(e) -> Optional[str]:
        """The node id for an entity, adding a node for anything that is not an element record."""
        if e is None or not hasattr(e, "GlobalId"):
            return None
        if e.is_a("IfcOpeningElement"):
            return None
        gid = e.GlobalId
        if gid not in records:
            extra = {}
            if e.is_a("IfcBuildingStorey"):
                extra["elevation"] = getattr(e, "Elevation", None)
            pt = getattr(e, "PredefinedType", None)
            b.node(gid, e.is_a(), _label(e), predefined_type=pt if isinstance(pt, str) else None, **extra)
        return gid

    def each(cls):
        try:
            return model.by_type(cls)
        except RuntimeError:  # not in this schema
            return []

    for rel in each("IfcRelAggregates"):
        whole = ref(rel.RelatingObject)
        for part in rel.RelatedObjects or []:
            b.edge(ref(part), "part_of", whole)
    for rel in each("IfcRelNests"):  # IFC4: ports and nested parts; ports are resolved below
        whole = rel.RelatingObject
        if whole is None or not hasattr(whole, "GlobalId"):
            continue
        for part in rel.RelatedObjects or []:
            if not part.is_a("IfcPort") and part.GlobalId in records:
                b.edge(ref(part), "part_of", ref(whole))
    for rel in each("IfcRelContainedInSpatialStructure"):
        place = ref(rel.RelatingStructure)
        for el in rel.RelatedElements or []:
            b.edge(ref(el), "contained_in", place)
    for rel in each("IfcRelReferencedInSpatialStructure"):
        place = ref(rel.RelatingStructure)
        for el in rel.RelatedElements or []:
            b.edge(ref(el), "contained_in", place, referenced=True)
    for rel in each("IfcRelDefinesByType"):
        t = ref(rel.RelatingType)
        for o in rel.RelatedObjects or []:
            if o.GlobalId in records:
                b.edge(o.GlobalId, "instance_of", t)
    for rel in each("IfcRelAssignsToGroup"):
        g = rel.RelatingGroup
        if g is None:
            continue
        relation = "in_zone" if g.is_a("IfcZone") else "in_system" if g.is_a("IfcSystem") else "in_group"
        gid = ref(g)
        for o in rel.RelatedObjects or []:
            b.edge(ref(o), relation, gid)
    for rel in each("IfcRelServicesBuildings"):
        s = ref(rel.RelatingSystem)
        for place in rel.RelatedBuildings or []:
            b.edge(s, "serves", ref(place))
    for rel in each("IfcRelConnectsElements"):  # includes IfcRelConnectsPathElements
        b.edge(ref(rel.RelatingElement), "connected_to", ref(rel.RelatedElement),
               via=rel.is_a()[len("IfcRelConnects"):] or None)

    port_owner: Dict[int, Any] = {}
    for rel in each("IfcRelConnectsPortToElement"):
        port_owner[rel.RelatingPort.id()] = rel.RelatedElement
    for rel in each("IfcRelNests"):
        for part in rel.RelatedObjects or []:
            if part.is_a("IfcPort"):
                port_owner[part.id()] = rel.RelatingObject
    for rel in each("IfcRelConnectsPorts"):
        a, c = rel.RelatingPort, rel.RelatedPort
        ea, ec = port_owner.get(a.id()), port_owner.get(c.id())
        if ea is None or ec is None:
            continue
        fa, fc = getattr(a, "FlowDirection", None), getattr(c, "FlowDirection", None)
        if fa == "SOURCE" or fc == "SINK":
            b.edge(ref(ea), "flows_to", ref(ec), via="port")
        elif fa == "SINK" or fc == "SOURCE":
            b.edge(ref(ec), "flows_to", ref(ea), via="port")
        else:
            b.edge(ref(ea), "connected_to", ref(ec), via="port")

    opening_host: Dict[int, Any] = {}
    for rel in each("IfcRelVoidsElement"):
        opening_host[rel.RelatedOpeningElement.id()] = rel.RelatingBuildingElement
    for rel in each("IfcRelFillsElement"):
        host = opening_host.get(rel.RelatingOpeningElement.id())
        if host is not None:
            b.edge(ref(rel.RelatedBuildingElement), "hosted_by", ref(host))
    for rel in each("IfcRelSpaceBoundary"):
        el = getattr(rel, "RelatedBuildingElement", None)
        if el is not None and not el.is_a("IfcOpeningElement"):
            b.edge(ref(el), "bounds", ref(rel.RelatingSpace),
                   side=getattr(rel, "InternalOrExternalBoundary", None))
    for rel in each("IfcRelCoversBldgElements"):
        host = ref(rel.RelatingBuildingElement)
        for cov in rel.RelatedCoverings or []:
            b.edge(ref(cov), "covers", host)
    for rel in each("IfcRelCoversSpaces"):
        space = ref(rel.RelatingSpace if hasattr(rel, "RelatingSpace") else rel.RelatedSpace)
        for cov in rel.RelatedCoverings or []:
            b.edge(ref(cov), "covers", space)
    add_materials(ds, b)
    finish(ds)


# --- shared ---------------------------------------------------------------------------------------

def finish(ds: Dataset) -> None:
    """Add the relationships table every tabular output carries."""
    if not ds.relations:
        return
    ds.tables["relationships"] = relationship_rows(ds)
    ds.meta["relationship_count"] = len(ds.relations)


def _index(ds: Dataset) -> Dict[str, Dict[str, Any]]:
    idx = {k: dict(v) for k, v in ds.nodes.items()}
    for r in ds.records:
        idx[r["id"]] = {"id": r["id"], "kind": "element", "ifc_class": r.get("ifc_class"), "name": r.get("name")}
    return idx


def relationship_rows(ds: Dataset) -> List[Dict[str, Any]]:
    idx = _index(ds)
    rows = []
    for e in ds.relations:
        s, t = idx.get(e["source"], {}), idx.get(e["target"], {})
        rows.append({"source_id": e["source"], "source_class": s.get("ifc_class"), "source_name": s.get("name"),
                     "relation": e["relation"], "target_id": e["target"], "target_kind": t.get("kind"),
                     "target_class": t.get("ifc_class"), "target_name": t.get("name"),
                     "detail": ", ".join(f"{k}={v}" for k, v in e.items() if k not in ("source", "relation", "target")) or None})
    return rows


def graph(ds: Dataset) -> Dict[str, Any]:
    """Node-link form: {"directed", "nodes", "edges"} (networkx.node_link_graph(data, edges="edges") reads it)."""
    nodes = []
    for r in ds.records:
        n = {"id": r["id"], "kind": "element", "ifc_class": r.get("ifc_class"), "name": r.get("name")}
        for k in ("predefined_type", "type_name", "storey", "location", "masterformat", "uniformat"):
            if r.get(k) not in (None, ""):
                n[k] = r[k]
        g = r.get("geometry") or {}
        for k in ("volume_m3", "surface_area_m2", "footprint_area_m2"):
            if g.get(k) is not None:
                n[k] = g[k]
        nodes.append(n)
    nodes += list(ds.nodes.values())
    return {"directed": True, "multigraph": False, "graph": {"source": ds.meta.get("project")},
            "nodes": nodes, "edges": [dict(e) for e in ds.relations]}


def neighbours(ds: Dataset, ident: str, depth: int = 1, relation: Optional[str] = None,
               limit: int = 200) -> Dict[str, Any]:
    """Everything within `depth` steps of a node, both directions."""
    idx = _index(ds)
    out_e, in_e = defaultdict(list), defaultdict(list)
    for e in ds.relations:
        if relation and e["relation"] != relation:
            continue
        out_e[e["source"]].append(e)
        in_e[e["target"]].append(e)
    seen, frontier, edges = {ident}, [ident], []
    for _ in range(max(1, depth)):
        nxt = []
        for n in frontier:
            for e in out_e[n] + in_e[n]:
                other = e["target"] if e["source"] == n else e["source"]
                if len(edges) < limit:
                    edges.append(e)
                if other not in seen:
                    seen.add(other)
                    nxt.append(other)
        frontier = nxt
    edges = list({(e["source"], e["relation"], e["target"]): e for e in edges}.values())
    return {"node": idx.get(ident), "nodes": [idx[n] for n in seen if n in idx], "edges": edges,
            "truncated": len(edges) >= limit}


def summary(ds: Dataset) -> Dict[str, Any]:
    idx = _index(ds)
    return {"nodes": len(idx), "nodes_by_kind": dict(Counter(n["kind"] for n in idx.values())),
            "edges": len(ds.relations), "edges_by_relation": dict(Counter(e["relation"] for e in ds.relations))}


def resolve(ds: Dataset, key: str) -> List[str]:
    """Node ids for an id, or for a name or tag that matches exactly (case-insensitive). More than one means the
    name is ambiguous: ask for the GlobalId."""
    idx = _index(ds)
    if key in idx:
        return [key]
    k = key.strip().lower()
    hits = [n["id"] for n in idx.values() if (n.get("name") or "").lower() == k]
    hits += [r["id"] for r in ds.records if (r.get("tag") or "").lower() == k and r["id"] not in hits]
    return hits


# --- context documents ----------------------------------------------------------------------------

def _fmt(v: Any) -> str:
    if isinstance(v, float):
        return f"{v:.3f}".rstrip("0").rstrip(".")
    return str(v)


def _names(ids: List[str], idx, cap: int = 12) -> str:
    parts = []
    for i in ids[:cap]:
        n = idx.get(i, {})
        nm = n.get("name") or i
        parts.append(f"{nm} ({n.get('ifc_class')})" if n.get("ifc_class") else str(nm))
    more = f" and {len(ids) - cap} more" if len(ids) > cap else ""
    return ", ".join(parts) + more


def context_documents(ds: Dataset) -> Iterable[Dict[str, Any]]:
    """One self-contained text per element, space, storey, system and type: what it is, where it is, what it
    relates to, its properties and quantities. Meant for search indexes and retrieval (RAG)."""
    idx = _index(ds)
    out_e, in_e = defaultdict(lambda: defaultdict(list)), defaultdict(lambda: defaultdict(list))
    for e in ds.relations:
        out_e[e["source"]][e["relation"]].append(e["target"])
        in_e[e["target"]][e["relation"]].append(e["source"])
    project = ds.meta.get("project")

    def rel_lines(ident: str, said=("made_of",)) -> List[str]:
        lines = []
        for rel, targets in out_e[ident].items():
            if rel in said:
                continue
            lines.append(f"{RELATIONS.get(rel, (rel,))[0].capitalize()} {_names(targets, idx)}.")
        for rel, sources in in_e[ident].items():
            if rel in ("made_of", "instance_of") and idx.get(ident, {}).get("kind") in ("material", "type"):
                counts = Counter(idx.get(s, {}).get("ifc_class") for s in sources)
                lines.append(f"{RELATIONS[rel][1].capitalize()} {len(sources)} elements: "
                             + ", ".join(f"{c} {k}" for k, c in counts.most_common()) + ".")
                continue
            if rel == "contained_in" and len(sources) > 12:
                counts = Counter(idx.get(s, {}).get("ifc_class") for s in sources)
                lines.append(f"Contains {len(sources)} elements: " + ", ".join(f"{c} {k}" for k, c in counts.most_common()) + ".")
                continue
            lines.append(f"{RELATIONS.get(rel, (rel, rel))[1].capitalize()} {_names(sources, idx)}.")
        return lines

    for r in ds.records:
        ident = r["id"]
        head = f'{r.get("ifc_class")} "{r.get("name") or ident}"'
        if r.get("predefined_type") and r["predefined_type"] not in ("NOTDEFINED", "USERDEFINED"):
            head += f" ({r['predefined_type']})"
        lines = [f"{head}, id {ident}" + (f", in project {project}" if project else "") + "."]
        if r.get("type_name"):
            lines.append(f"Type: {r['type_name']} ({r.get('type_class')}).")
        where = [f"{k} {r[k]}" for k in ("storey", "facility_part", "facility", "site") if r.get(k)]
        if where:
            lines.append("Location: " + ", ".join(where) + ".")
        if r.get("materials"):
            lines.append("Materials: " + ", ".join(r["materials"]) + ".")
        # where it is and its type are already said above, from the record
        lines += rel_lines(ident, said=("made_of", "instance_of") + (("contained_in",) if r.get("container") else ()))
        props = []
        for src, sets in (("", r.get("psets") or {}), (" (from type)", r.get("type_psets") or {})):
            for sname, vals in sets.items():
                if (r.get("psets") or {}).get(sname) and src:
                    vals = {k: v for k, v in vals.items() if k not in r["psets"][sname]}
                if vals:
                    props.append(f"{sname}{src}: " + "; ".join(f"{k}={_fmt(v)}" for k, v in vals.items() if v not in (None, "")))
        if props:
            lines.append("Properties: " + " | ".join(p for p in props if not p.endswith(": ")) + ".")
        q = []
        for sname, vals in (r.get("quantities") or {}).items():
            for k, v in (vals or {}).items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    q.append(f"{sname}.{k}={_fmt(v)}")
        g = r.get("geometry") or {}
        q += [f"geometry.{k}={_fmt(g[k])}" for k in ("volume_m3", "surface_area_m2", "footprint_area_m2") if g.get(k) is not None]
        if q:
            lines.append("Quantities (SI): " + ", ".join(q[:24]) + ".")
        if r.get("masterformat"):
            lines.append(f"MasterFormat {r['masterformat']} {r.get('masterformat_title') or ''} (mapped from "
                         f"{r.get('classification_basis')})".rstrip() + ".")
        for c in r.get("classifications") or []:
            if c.get("code") or c.get("identification"):
                lines.append(f"Classified {c.get('system') or ''} {c.get('code') or c.get('identification')} "
                             f"{c.get('name') or ''}".strip() + ".")
        meta = {k: r.get(k) for k in ("ifc_class", "name", "type_name", "storey", "location", "masterformat")}
        yield {"id": ident, "kind": "element", "text": "\n".join(lines), "metadata": meta,
               "neighbours": [{"relation": rel, "id": t} for rel, ts in out_e[ident].items() for t in ts]}

    for n in ds.nodes.values():
        lines = [f'{n.get("ifc_class") or n["kind"].capitalize()} "{n.get("name") or n["id"]}", id {n["id"]}'
                 + (f", in project {project}" if project else "") + "."]
        if n.get("elevation") is not None:
            lines.append(f"Elevation: {_fmt(n['elevation'])}.")
        lines += rel_lines(n["id"])
        yield {"id": n["id"], "kind": n["kind"], "text": "\n".join(lines),
               "metadata": {"ifc_class": n.get("ifc_class"), "name": n.get("name")},
               "neighbours": [{"relation": rel, "id": t} for rel, ts in out_e[n["id"]].items() for t in ts]}


# --- writers --------------------------------------------------------------------------------------

def write_graph(ds: Dataset, out_dir: str, stem: str) -> List[str]:
    """graph/<stem>.graph.json, .graphml, .context.jsonl, and neo4j/ nodes.csv + relationships.csv."""
    if not ds.relations and not ds.records:
        return []
    d = os.path.join(out_dir, "graph")
    os.makedirs(os.path.join(d, "neo4j"), exist_ok=True)
    g = graph(ds)
    files = []

    p = os.path.join(d, f"{stem}.graph.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(g, f, indent=1, default=str)
    files.append(p)

    p = os.path.join(d, f"{stem}.graphml")
    _write_graphml(g, p)
    files.append(p)

    p = os.path.join(d, f"{stem}.context.jsonl")
    with open(p, "w", encoding="utf-8") as f:
        for doc in context_documents(ds):
            f.write(json.dumps(doc, ensure_ascii=False, default=str) + "\n")
    files.append(p)

    # neo4j-admin database import full --nodes=nodes.csv --relationships=relationships.csv
    p = os.path.join(d, "neo4j", "nodes.csv")
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id:ID", "name", "ifc_class", "storey", "type_name", "masterformat", ":LABEL"])
        for n in g["nodes"]:
            labels = [n["kind"].capitalize()] + ([n["ifc_class"]] if n.get("ifc_class") else [])
            w.writerow([n["id"], n.get("name") or "", n.get("ifc_class") or "", n.get("storey") or "",
                        n.get("type_name") or "", n.get("masterformat") or "", ";".join(labels)])
    files.append(p)
    p = os.path.join(d, "neo4j", "relationships.csv")
    with open(p, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([":START_ID", ":END_ID", ":TYPE", "detail"])
        for e in g["edges"]:
            w.writerow([e["source"], e["target"], e["relation"].upper(),
                        ", ".join(f"{k}={v}" for k, v in e.items() if k not in ("source", "relation", "target"))])
    files.append(p)
    return files


def _write_graphml(g: Dict[str, Any], path: str) -> None:
    nkeys: List[Tuple[str, str]] = [("kind", "string"), ("ifc_class", "string"), ("name", "string"),
                                     ("type_name", "string"), ("storey", "string"), ("masterformat", "string"),
                                     ("volume_m3", "double"), ("surface_area_m2", "double"), ("footprint_area_m2", "double")]

    def a(v) -> str:
        return escape(str(v), {'"': "&quot;"})

    with open(path, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">\n')
        for k, t in nkeys:
            f.write(f'  <key id="{k}" for="node" attr.name="{k}" attr.type="{t}"/>\n')
        f.write('  <key id="relation" for="edge" attr.name="relation" attr.type="string"/>\n'
                '  <graph id="G" edgedefault="directed">\n')
        for n in g["nodes"]:
            f.write(f'    <node id="{a(n["id"])}">')
            for k, _ in nkeys:
                if n.get(k) not in (None, ""):
                    f.write(f'<data key="{k}">{a(n[k])}</data>')
            f.write("</node>\n")
        for i, e in enumerate(g["edges"]):
            f.write(f'    <edge id="e{i}" source="{a(e["source"])}" target="{a(e["target"])}">'
                    f'<data key="relation">{a(e["relation"])}</data></edge>\n')
        f.write("  </graph>\n</graphml>\n")
