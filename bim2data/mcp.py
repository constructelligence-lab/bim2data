"""MCP server over stdio: lets Claude, Cursor or any MCP client read IFC, DXF and DWG files.

JSON-RPC 2.0, one message per line. It opens no network port and makes no outbound
connections. It reads the files the client names; only `convert_file` writes anything,
and only into a new output folder next to the source (or the folder given).
Logging goes to stderr because stdout carries the protocol.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
from collections import defaultdict
from typing import Any, Callable, Dict, List, TextIO, Tuple

from . import __version__

SUPPORTED_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]
INSTRUCTIONS = (
    "Reads BIM and CAD files (IFC, IFC5 .ifcx, DXF, and DWG when a converter is installed) on the user's machine. "
    "Start with inspect_file, then query_elements, quantity_takeoff, qc_report, get_schedule, estimate_cost, or "
    "describe_tables + sql_query for anything else. Quantities come from the model's own quantity sets where present "
    "and otherwise from geometry; say which when you report them, and remind the user that a model take-off and any "
    "estimate are starting points to check, not a bid. MasterFormat and Uniformat codes are an indicative mapping "
    "from IFC classes. set_properties edits an IFC model into a new file: preview first (the default), show the user "
    "the changes, and write only when they agree. convert_file writes Excel/CSV/SQLite/GLB outputs."
)


class ToolError(Exception):
    pass


_cache: Dict[Tuple[str, float], Any] = {}
_sqlite_cache: Dict[Tuple[str, float], str] = {}


def _dataset(path: str):
    from .core import read

    path = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(path):
        raise ToolError(f"No such file: {path}")
    key = (path, os.path.getmtime(path))
    if key not in _cache:
        try:
            _cache.clear() if len(_cache) > 4 else None
            _cache[key] = read(path, geometry=True, svg=False)
        except Exception as exc:
            raise ToolError(str(exc))
    return _cache[key]


def _slim(rec: Dict[str, Any], fields: List[str] = None) -> Dict[str, Any]:
    if fields:
        from .writers import flatten

        flat = flatten(rec)
        return {f: flat.get(f, rec.get(f)) for f in ["id", *fields]}
    return rec


def inspect_file(args):
    ds = _dataset(args["path"])
    out = {"kind": ds.kind, "meta": ds.meta, "warnings": ds.warnings}
    for t in ("classes", "layers", "blocks", "qc_summary"):
        if ds.tables.get(t):
            out[t] = ds.tables[t][:60]
    if ds.kind == "ifc":
        locations = defaultdict(int)
        for r in ds.records:
            locations[r.get("location") or "(none)"] += 1
        out["locations"] = dict(locations)
    return out


def query_elements(args):
    ds = _dataset(args["path"])
    limit = min(int(args.get("limit", 50)), 500)
    want = {k: args[k] for k in ("ifc_class", "storey", "location", "assembly", "type_name", "masterformat", "uniformat", "layer", "type", "block")
            if args.get(k) not in (None, "")}
    contains = (args.get("name_contains") or "").lower()
    prop, value = args.get("property"), args.get("property_value")
    hits = []
    for r in ds.records:
        if any(str(r.get(k, "")).lower() != str(v).lower() for k, v in want.items()):
            continue
        if contains and contains not in " ".join(str(r.get(k) or "") for k in ("name", "type_name", "text", "block", "tag")).lower():
            continue
        if prop:
            found = [pv for src in ("psets", "type_psets", "quantities") for s in (r.get(src) or {}).values()
                     for pn, pv in s.items() if pn == prop or pn.endswith("." + prop)]
            found += [v for t, v in (r.get("attributes") or {}).items() if t == prop]
            if not found or (value is not None and not any(str(f).lower() == str(value).lower() for f in found)):
                continue
        hits.append(r)
    return {"matched": len(hits), "returned": min(limit, len(hits)),
            "elements": [_slim(r, args.get("fields")) for r in hits[:limit]]}


def estimate_cost(args):
    import copy

    from .estimate import PriceBookError, build_estimate, load_prices

    ds = _dataset(args["path"])
    if ds.kind != "ifc":
        raise ToolError("Cost estimates need an IFC model.")
    work = copy.copy(ds)
    work.tables, work.meta, work.warnings = dict(ds.tables), dict(ds.meta), list(ds.warnings)
    try:
        build_estimate(work, load_prices(os.path.abspath(os.path.expanduser(args["prices_path"]))), args.get("currency", ""))
    except PriceBookError as exc:
        raise ToolError(str(exc))
    return {"summary": {k: v for k, v in work.meta.items() if k.startswith("estimate_")},
            "lines": work.tables["estimate"], "not_priced": work.tables["estimate_unpriced"],
            "warnings": [w for w in work.warnings if w not in ds.warnings]}


def get_schedule(args):
    ds = _dataset(args["path"])
    name = "schedule_" + args["schedule"]
    rows = ds.tables.get(name)
    if rows is None:
        raise ToolError(f"No {args['schedule']} schedule in this file (IFC models with doors, windows or spaces have one).")
    return {"schedule": args["schedule"], "rows": rows[: int(args.get("limit", 200))], "total": len(rows)}


def quantity_takeoff(args):
    ds = _dataset(args["path"])
    by = args.get("group_by") or (["masterformat", "ifc_class", "type_name"] if ds.kind == "ifc" else ["layer", "type"])
    if isinstance(by, str):
        by = [by]
    groups: Dict[tuple, Dict[str, Any]] = {}
    for r in ds.records:
        key = tuple(r.get(k) for k in by)
        g = groups.setdefault(key, {**dict(zip(by, key)), "count": 0})
        g["count"] += 1
        nums = {}
        from .ifc import _extensive

        for qs in (r.get("quantities") or {}).values():
            # sum only quantities that add up; never width, height, thickness...
            nums.update({k: v for k, v in qs.items() if isinstance(v, (int, float)) and not isinstance(v, bool)
                         and _extensive(k)})
        for gk in ("volume_m3", "footprint_area_m2"):
            v = (r.get("geometry") or {}).get(gk)
            if v is not None:
                nums["geometry_" + gk] = v
        for k in ("length", "area"):
            if isinstance(r.get(k), (int, float)):
                nums[k] = r[k]
        for k, v in nums.items():
            g[k] = round(g.get(k, 0.0) + v, 6)
    rows = sorted(groups.values(), key=lambda g: -g["count"])
    units = ({"geometry_*": "metres", "Qto values": "SI: m, m2, m3, kg"}
             if ds.kind == "ifc" else {"length/area": ds.meta.get("units")})
    return {"group_by": by, "units": units, "rows": rows[:500], "groups": len(rows)}


def qc_report(args):
    ds = _dataset(args["path"])
    if args.get("rules_path"):
        import copy

        from .rules import RulesError, apply_rules, load_rules

        ds = copy.copy(ds)
        ds.tables = {k: list(v) for k, v in ds.tables.items()}
        ds.meta = dict(ds.meta)
        try:
            apply_rules(ds, load_rules(os.path.expanduser(args["rules_path"])))
        except (RulesError, OSError, ValueError) as exc:
            raise ToolError(str(exc))
    sev = args.get("severity")
    issues = [i for i in ds.tables.get("qc_issues", []) if not sev or i["severity"] == sev]
    return {"summary": ds.tables.get("qc_summary", []),
            "records_without_errors_or_warnings": ds.meta.get("qc_records_without_errors_or_warnings"),
            "records_total": ds.meta.get("qc_records_total"),
            "issues": issues[: min(int(args.get("limit", 100)), 1000)], "issue_count": len(issues)}


def sql_query(args):
    from . import writers as W

    ds = _dataset(args["path"])
    path = os.path.abspath(os.path.expanduser(args["path"]))
    key = (path, os.path.getmtime(path))
    if key not in _sqlite_cache:
        fd, db = tempfile.mkstemp(suffix=".sqlite", prefix="bim2data-")
        os.close(fd)
        W.write_sqlite(ds, db, {"source": os.path.basename(path)})
        _sqlite_cache[key] = db
    sql = args["sql"].strip().rstrip(";")
    if not sql.lower().startswith(("select", "with")):
        raise ToolError("Only SELECT (or WITH ... SELECT) queries are allowed.")
    con = sqlite3.connect(f"file:{_sqlite_cache[key]}?mode=ro", uri=True)
    try:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description or []]
        rows = cur.fetchmany(min(int(args.get("limit", 200)), 2000))
    except sqlite3.Error as exc:
        raise ToolError(f"SQL error: {exc}")
    finally:
        con.close()
    return {"columns": cols, "rows": [dict(zip(cols, r)) for r in rows], "returned": len(rows)}


def describe_tables(args):
    ds = _dataset(args["path"])
    main = "elements" if ds.kind == "ifc" else "entities"
    from .writers import flatten

    sample = flatten(ds.records[0]) if ds.records else {}
    core = [c for c in sample if "." not in c and ":" not in c]
    tables = {main: core + ["record_json"], "properties": ["id", "kind", "set_name", "name", "value"]}
    for name, rows in ds.tables.items():
        if rows:
            tables[name] = list(rows[0].keys())
    return {"tables": tables, "note": "record_json holds the full nested record; use json_extract() on it."}


def convert_file(args):
    from .core import DEFAULT_FORMATS, convert

    try:
        res = convert(os.path.expanduser(args["path"]), out_dir=args.get("out_dir"),
                      formats=args.get("formats") or DEFAULT_FORMATS, force=bool(args.get("force")))
    except (FileExistsError, ValueError) as exc:
        raise ToolError(str(exc))
    return {"out_dir": res.out_dir, "files": res.files, "warnings": res.manifest.get("warnings")}


def diff_files(args):
    from .diff import diff_datasets

    d = diff_datasets(_dataset(args["old_path"]), _dataset(args["new_path"]))
    limit = min(int(args.get("limit", 100)), 1000)
    return {"summary": d.meta, "warnings": d.warnings,
            **{k: v[:limit] for k, v in d.tables.items()}, "changes": d.records[:limit]}


def set_properties(args):
    from .edit import EditError, apply_edits, edits_for

    path = os.path.abspath(os.path.expanduser(args["path"]))
    edits = list(args.get("edits") or [])
    if args.get("values"):
        ds = _dataset(path)
        if ds.kind != "ifc":
            raise ToolError("Only IFC models can be edited.")
        try:
            edits += edits_for(ds.records, args.get("where") or {}, args["values"])
        except EditError as exc:
            raise ToolError(str(exc))
    if not edits:
        raise ToolError("Nothing to change: give edits, or values (with where to choose the elements).")
    try:
        res = apply_edits(path, edits, out_path=args.get("out_path"), force=bool(args.get("force")),
                          dry_run=args.get("dry_run", True) is not False)
    except (EditError, OSError) as exc:
        raise ToolError(str(exc))
    res["changes"] = res["changes"][:500]
    if res["dry_run"]:
        res["next_step"] = ("Preview only: nothing was written. Show the user these changes; if they agree, call again "
                            "with dry_run false to write a new IFC file (the source is never changed).")
    return res


def get_relationships(args):
    """The model as a graph: without `element`, a summary of nodes and relationships; with it, that node's
    neighbourhood (both directions) and a plain-text context document for it."""
    from . import graph as G

    ds = _dataset(args["path"])
    if ds.kind != "ifc":
        raise ToolError("Relationships are read from IFC and IFC5 (.ifcx) models.")
    key = args.get("element")
    if not key:
        return {"summary": G.summary(ds), "relations": sorted(G.RELATIONS),
                "note": "Pass element (a GlobalId, or a name that matches one element, space, storey, type or system) "
                        "to see what it connects to."}
    hits = G.resolve(ds, str(key))
    if not hits:
        raise ToolError(f"No element, space, storey, type or system with id or name {key!r}; "
                        "use query_elements to find its GlobalId.")
    if len(hits) > 1:
        idx = G._index(ds)
        raise ToolError(f"{key!r} matches {len(hits)} nodes: " + ", ".join(
            f"{h} ({idx[h].get('ifc_class') or idx[h]['kind']})" for h in hits[:10]) + ". Pass one GlobalId.")
    ident = hits[0]
    out = G.neighbours(ds, ident, depth=int(args.get("depth") or 1), relation=args.get("relation"),
                       limit=int(args.get("limit") or 200))
    doc = next((d for d in G.context_documents(ds) if d["id"] == ident), None)
    out["context"] = doc["text"] if doc else None
    return out


def _p(desc):
    return {"type": "string", "description": desc}


PATH = _p("Absolute path to an .ifc, .ifczip, .ifcx (IFC5), .dxf or .dwg file.")
TOOLS = [
    ("inspect_file", "Summary of a model or drawing: schema/version, units, element classes or layers, "
     "locations (storeys or facility parts), blocks, data-quality summary and warnings. Call this first.",
     {"path": PATH}, ["path"], inspect_file),
    ("query_elements", "Find elements (IFC) or entities (DXF) by class, storey, type, MasterFormat division, layer, "
     "block, name text or a property value. Returns full records unless `fields` limits them.",
     {"path": PATH, "ifc_class": _p("e.g. IfcWall"), "storey": _p("storey name"), "location": _p("storey, facility part, facility or site name"),
      "assembly": _p("parent element assembly name"), "uniformat": _p("Uniformat II code, e.g. B2010"), "type_name": _p("type name"),
      "masterformat": _p("two-digit division, e.g. 03"), "layer": _p("DXF layer"), "type": _p("DXF entity type, e.g. INSERT"),
      "block": _p("DXF block name"), "name_contains": _p("case-insensitive text in name/type/text"),
      "property": _p("property, quantity or attribute name, e.g. FireRating or NetVolume"),
      "property_value": _p("required value of that property"),
      "fields": {"type": "array", "items": {"type": "string"}, "description": "flat column names to return, e.g. Pset_WallCommon.FireRating"},
      "limit": {"type": "integer", "default": 50}}, ["path"], query_elements),
    ("quantity_takeoff", "Counts and summed quantities grouped by any fields (default MasterFormat, class, type "
     "for IFC; layer and type for DXF). Includes Qto_* quantities and geometry-computed volume/area.",
     {"path": PATH, "group_by": {"type": "array", "items": {"type": "string"},
      "description": "fields such as masterformat, uniformat, ifc_class, type_name, storey, location, assembly, layer, block"}},
     ["path"], quantity_takeoff),
    ("estimate_cost", "Price an IFC model's quantities from a unit-price book (CSV/JSON: ifc_class, masterformat, "
     "type_name, material, unit m3/m2/m/ea, rate). Returns priced lines, the total and what could not be priced. "
     "A first-pass check against the model, not a bid.",
     {"path": PATH, "prices_path": _p("CSV or JSON unit-price book"), "currency": _p("label for the totals, e.g. USD")},
     ["path", "prices_path"], estimate_cost),
    ("get_schedule", "Door, window or room schedule for an IFC model, sizes in metres and areas in m2.",
     {"path": PATH, "schedule": {"type": "string", "enum": ["doors", "windows", "rooms", "area_by_storey"]},
      "limit": {"type": "integer", "default": 200}}, ["path", "schedule"], get_schedule),
    ("qc_report", "Data-quality checks: missing locations, types, materials, proxies, duplicates, zero volumes "
     "(IFC); layer 0, duplicates, zero-length lines, missing units (DXF); plus project rules from a YAML/JSON file.",
     {"path": PATH, "severity": {"type": "string", "enum": ["error", "warning", "info"]},
      "rules_path": _p("optional YAML or JSON rules file (required properties, unique, pattern, range, allowed)"),
      "limit": {"type": "integer", "default": 100}}, ["path"], qc_report),
    ("describe_tables", "Tables and columns available to sql_query for this file.", {"path": PATH}, ["path"], describe_tables),
    ("sql_query", "Run a read-only SQLite SELECT over the file's data (tables from describe_tables).",
     {"path": PATH, "sql": _p("a SELECT statement"), "limit": {"type": "integer", "default": 200}},
     ["path", "sql"], sql_query),
    ("get_relationships", "The model as a graph (IFC and IFC5): what an element, space, storey, type or system is "
     "connected to. Relationships: contained_in, part_of, instance_of (type), made_of (material), in_system, in_zone, "
     "serves, connected_to, flows_to, hosted_by (door/window in a wall), bounds (element bounding a space), covers. "
     "Without element: counts of nodes and relationships. With element: its neighbours and a text summary of it.",
     {"path": PATH, "element": _p("GlobalId or exact name of an element, space, storey, type or system"),
      "depth": {"type": "integer", "default": 1, "description": "steps out from the element (1-3)"},
      "relation": _p("only this relationship, e.g. hosted_by"),
      "limit": {"type": "integer", "default": 200}}, ["path"], get_relationships),
    ("diff_files", "Compare two versions of the same model or drawing: added, removed, moved and changed elements, "
     "and quantity change by division.",
     {"old_path": PATH, "new_path": PATH, "limit": {"type": "integer", "default": 100}}, ["old_path", "new_path"], diff_files),
    ("convert_file", "Write Excel, CSV, JSONL, SQLite, GLB (IFC), graph (IFC: JSON, GraphML, Neo4j CSV and per-element context JSONL for search) and SVG (DXF) outputs into <file>.bim2data/ "
     "or out_dir. Writes files; never overwrites unless force is true.",
     {"path": PATH, "out_dir": _p("output folder (optional)"),
      "formats": {"type": "array", "items": {"type": "string", "enum": ["xlsx", "csv", "jsonl", "sqlite", "glb", "svg", "bcf", "html", "parquet", "ifcx", "graph"]}},
      "force": {"type": "boolean", "default": False}}, ["path"], convert_file),
    ("set_properties", "Change property values or Name/Description/ObjectType/Tag in an IFC model, written to a NEW "
     ".ifc file (the source is never changed). Choose elements with `where` (the same fields as query_elements, or "
     "flat columns like Pset_WallCommon.IsExternal; '*' = has any value, '' = has none) and give `values` such as "
     "{\"Pset_WallCommon.FireRating\": \"2HR\"}, or give explicit `edits`. Previews by default (dry_run true): show the "
     "user the change list and only write after they agree. Quantity sets (Qto_*) cannot be edited.",
     {"path": _p("Absolute path to the source .ifc or .ifcx file (an .ifcx gets an overlay layer)."),
      "where": {"type": "object", "description": "filter, e.g. {\"ifc_class\": \"IfcWall\", \"Pset_WallCommon.IsExternal\": true}"},
      "values": {"type": "object", "description": "what to set on every matching element, keyed Pset_Name.Property or Name/Tag"},
      "edits": {"type": "array", "description": "explicit edits: [{id: GlobalId, set: Pset name or null for attributes, name, value}]",
                "items": {"type": "object", "properties": {"id": {"type": "string"}, "set": {"type": ["string", "null"]},
                                                           "name": {"type": "string"}, "value": {}}}},
      "out_path": _p("output .ifc (default: <model>.edited.ifc)"),
      "dry_run": {"type": "boolean", "default": True, "description": "true: list changes only. false: write the new file."},
      "force": {"type": "boolean", "default": False, "description": "overwrite an existing output file"}},
     ["path"], set_properties),
]
HANDLERS: Dict[str, Callable] = {t[0]: t[4] for t in TOOLS}
TOOL_LIST = [
    {"name": n, "description": d, "inputSchema": {"type": "object", "properties": props, "required": req},
     "annotations": {"readOnlyHint": n not in ("convert_file", "set_properties"), "destructiveHint": False,
                     "openWorldHint": False}}
    for n, d, props, req, _ in TOOLS
]


PROMPTS = [
    ("audit_model", "Check an IFC model's data quality and say what to fix before it is used for take-off or handover.",
     [("path", "Absolute path to the .ifc file", True), ("rules_path", "Optional YAML/JSON project rules", False)],
     "Audit the model at {path}. Call inspect_file, then qc_report{rules}. Group the findings by what they break "
     "(quantities, coordination, handover data), name the worst elements by GlobalId and name, and end with a short "
     "fix list in priority order. If properties are missing, offer to fill them with set_properties (preview first)."),
    ("takeoff_report", "Quantity take-off of an IFC model by MasterFormat and storey, with sources and caveats.",
     [("path", "Absolute path to the .ifc file", True), ("group_by", "Optional fields, e.g. masterformat,location", False)],
     "Produce a quantity take-off for {path}. Call inspect_file, then quantity_takeoff grouped by {group_by}. Give a "
     "table with counts, volumes, areas and lengths in SI units, say whether each figure comes from the model's Qto "
     "sets or from geometry, and list QC issues that would change the totals (duplicates, proxies, missing locations). "
     "It is a take-off to check, not a bid."),
    ("compare_versions", "What changed between two versions of a model or drawing, and what it does to quantities.",
     [("old_path", "Absolute path to the earlier file", True), ("new_path", "Absolute path to the later file", True)],
     "Compare {old_path} with {new_path} using diff_files. Summarise added, removed, moved and modified elements by "
     "class and storey, give the quantity change by MasterFormat division, and point out the changes most likely to "
     "matter on site or in cost."),
    ("fill_properties", "Find elements missing a property and fill it in, into a new IFC file, after a preview.",
     [("path", "Absolute path to the .ifc file", True),
      ("property", "The property as Pset_Name.Property, e.g. Pset_WallCommon.FireRating", True)],
     "In {path}, find the elements that should carry {property} but do not: use query_elements or sql_query, and "
     "inspect_file for the classes. Show them grouped by class and type and ask the user for the values. Then call "
     "set_properties with dry_run true, show the change list, and only after the user agrees call it again with "
     "dry_run false. Report the new file's path; the source model is not changed."),
]


def _prompt_list():
    return [{"name": n, "description": d,
             "arguments": [{"name": a, "description": ad, "required": req} for a, ad, req in args]}
            for n, d, args, _ in PROMPTS]


def _prompt_get(name: str, arguments: Dict[str, Any]):
    for n, d, args, template in PROMPTS:
        if n == name:
            missing = [a for a, _, req in args if req and not arguments.get(a)]
            if missing:
                raise ToolError(f"missing argument(s): {', '.join(missing)}")
            values = {a: arguments.get(a) or "" for a, _, _ in args}
            values["rules"] = f" with rules_path {arguments['rules_path']}" if arguments.get("rules_path") else ""
            values["group_by"] = arguments.get("group_by") or "masterformat and location"
            return {"description": d, "messages": [{"role": "user", "content": {"type": "text", "text": template.format(**values)}}]}
    raise ToolError(f"unknown prompt: {name}")


def handle(message: Any) -> Any:
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or "method" not in message:
        if isinstance(message, dict) and ("result" in message or "error" in message):
            return None
        return _err(message.get("id") if isinstance(message, dict) else None, -32600, "invalid JSON-RPC request")
    if "id" not in message:
        return None
    rid, method, params = message["id"], message["method"], message.get("params") or {}
    try:
        if method == "initialize":
            v = params.get("protocolVersion")
            return _ok(rid, {"protocolVersion": v if v in SUPPORTED_VERSIONS else SUPPORTED_VERSIONS[0],
                             "capabilities": {"tools": {"listChanged": False}, "prompts": {"listChanged": False}},
                             "serverInfo": {"name": "bim2data", "title": "bim2data: IFC, DXF and DWG data", "version": __version__},
                             "instructions": INSTRUCTIONS})
        if method == "ping":
            return _ok(rid, {})
        if method == "prompts/list":
            return _ok(rid, {"prompts": _prompt_list()})
        if method == "prompts/get":
            try:
                return _ok(rid, _prompt_get(params.get("name"), params.get("arguments") or {}))
            except ToolError as exc:
                return _err(rid, -32602, str(exc))
        if method == "tools/list":
            return _ok(rid, {"tools": TOOL_LIST})
        if method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            if name not in HANDLERS:
                return _err(rid, -32602, f"unknown tool: {name}")
            try:
                data = HANDLERS[name](args)
            except (ToolError, KeyError) as exc:
                msg = f"missing argument {exc}" if isinstance(exc, KeyError) else str(exc)
                return _ok(rid, {"content": [{"type": "text", "text": msg}], "isError": True})
            text = json.dumps(data, indent=1, ensure_ascii=False, default=str)
            return _ok(rid, {"content": [{"type": "text", "text": text}],
                             "structuredContent": json.loads(json.dumps(data, default=str)), "isError": False})
        return _err(rid, -32601, f"method not found: {method}")
    except Exception as exc:
        print(f"bim2data: internal error on {method}: {exc!r}", file=sys.stderr)
        return _err(rid, -32603, f"internal error: {exc}")


def serve(stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> None:
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            reply = handle(json.loads(line))
        except json.JSONDecodeError:
            reply = _err(None, -32700, "parse error")
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False, default=str) + "\n")
            stdout.flush()


def _ok(rid, result):
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def _err(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}
