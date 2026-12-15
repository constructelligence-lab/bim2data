"""Command line: bim2data demo | convert | apply | set | query | tables | info | qc | takeoff | ids | estimate | diff | label | detect | doctor | mcp."""

from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__


def _formats(s: str):
    from .core import ALL_FORMATS, DEFAULT_FORMATS

    if s == "default":
        return list(DEFAULT_FORMATS)  # everything that needs no optional dependency
    if s == "all":
        return list(ALL_FORMATS)
    return [x.strip() for x in s.split(",") if x.strip()]


def cmd_convert(a) -> int:
    from .core import UnsupportedFormat, convert, find_inputs

    inputs = find_inputs(a.paths, recursive=not a.no_recursive)
    if not inputs:
        print("No IFC, DXF or DWG files found.", file=sys.stderr)
        return 2
    failures, results = 0, []
    for p in inputs:
        out = a.out
        if out and len(inputs) > 1:
            out = os.path.join(a.out, os.path.basename(p) + ".bim2data")
        try:
            res = convert(p, out_dir=out, formats=_formats(a.to), force=a.force, qc=not a.no_qc,
                          paperspace=a.paperspace, threads=a.threads, rules=a.rules, geometry=not a.no_geometry,
                          prices=a.prices, currency=a.currency, ids=a.ids, layers=a.layer)
        except (UnsupportedFormat, FileExistsError, ValueError, RuntimeError, OSError) as exc:
            failures += 1
            results.append({"source": p, "error": str(exc)})
            if not a.json:
                print(f"✗ {p}\n  {exc}", file=sys.stderr)
            continue
        m = res.manifest
        results.append({"source": p, "out_dir": res.out_dir, "files": m["files"], "warnings": m["warnings"]})
        if not a.json:
            count = m.get("element_count", m.get("entity_count"))
            what = "elements" if m["kind"] == "ifc" else "entities"
            print(f"✓ {p} → {res.out_dir}  ({count:,} {what}, {m['seconds']}s)")
            print("  " + ", ".join(m["files"]))
            for w in m["warnings"]:
                print(f"  ! {w}")
    if a.json:
        print(json.dumps(results, indent=2))
    return 1 if failures else 0


def cmd_info(a) -> int:
    from .core import read

    ds = read(a.path, geometry=not a.fast, svg=False, layers=a.layer)
    out = {"kind": ds.kind, **ds.meta, "warnings": ds.warnings}
    tables = ("classes", "qc_summary") if ds.kind == "ifc" else ("layers", "blocks", "qc_summary")
    if a.json:
        print(json.dumps({**out, **{t: ds.tables.get(t) for t in tables}}, indent=2, default=str))
        return 0
    for k, v in out.items():
        if k != "warnings":
            print(f"{k:42} {v}")
    for t in tables:
        rows = ds.tables.get(t) or []
        if not rows:
            continue
        print(f"\n{t}")
        _print_table(rows[: a.top], keep=("ifc_class", "count", "layer", "entities", "total_length", "block",
                                          "check", "severity", "failing", "percent_failing"))
    for w in ds.warnings:
        print(f"! {w}")
    return 0


def _print_table(rows, keep):
    cols = [c for c in rows[0] if c in keep]
    widths = {c: max(len(c), *(len(str(r.get(c, ""))) for r in rows)) for c in cols}
    print("  " + "  ".join(c.ljust(widths[c]) for c in cols))
    for r in rows:
        print("  " + "  ".join(str(r.get(c, "")).ljust(widths[c]) for c in cols))


def cmd_qc(a) -> int:
    from .core import read

    ds = read(a.path, geometry=not a.fast, svg=False, rules=a.rules)
    summary = ds.tables["qc_summary"]
    if a.bcf:
        if ds.kind != "ifc":
            print("BCF needs an IFC model (BCF selects elements by IFC GlobalId).", file=sys.stderr)
            return 2
        from .bcf import qc_to_bcf

        n = qc_to_bcf(ds, a.bcf, min_severity=a.bcf_min)
        if not a.json:
            print(f"{n} BCF topics written to {a.bcf}\n")
    if a.json:
        print(json.dumps({"summary": summary, "issues": ds.tables["qc_issues"][: a.limit],
                          "records_total": ds.meta.get("qc_records_total"),
                          "records_without_errors_or_warnings": ds.meta.get("qc_records_without_errors_or_warnings")},
                         indent=2, default=str))
    else:
        total = ds.meta.get("qc_records_total") or 0
        clean = ds.meta.get("qc_records_without_errors_or_warnings") or 0
        pct = 100.0 * clean / total if total else 100.0
        print(f"{clean:,} of {total:,} records ({pct:.1f}%) pass every error and warning check.\n")
        _print_table(summary, keep=("severity", "check", "failing", "percent_failing", "description"))
    rank = {"error": 0, "warning": 1, "info": 2}
    if a.fail_on:
        worst = [c for c in summary if c["failing"] and rank[c["severity"]] <= rank[a.fail_on]]
        return 1 if worst else 0
    return 0


def cmd_takeoff(a) -> int:
    from .mcp import ToolError, quantity_takeoff

    try:
        res = quantity_takeoff({"path": a.path, "group_by": [x.strip() for x in a.by.split(",")] if a.by else None})
    except ToolError as exc:
        print(exc, file=sys.stderr)
        return 2
    rows = res["rows"]
    if a.csv:
        from . import writers as W

        W.write_csv_rows(rows or [{"group": None}], a.csv)
    if a.json:
        print(json.dumps(res, indent=2, default=str))
        return 0
    if not rows:
        print("Nothing to take off.")
        return 0
    cols = list(rows[0])
    for r in rows:
        for c in r:
            if c not in cols:
                cols.append(c)
    shown = [{c: (round(v, 3) if isinstance(v, float) else v) for c, v in r.items()} for r in rows[: a.top]]
    for r in shown:
        for c in cols:
            r.setdefault(c, "")
    _print_table(shown, keep=tuple(cols))
    print(f"\n{res['groups']} groups. Units: {res['units']}. Quantities from the model's quantity sets where present, "
          "otherwise geometry; check before pricing.")
    if a.csv:
        print(f"written to {a.csv}")
    return 0


def cmd_ids(a) -> int:
    from .core import read

    ds = read(a.path, svg=False, qc=False, ids=a.ids_file)
    summary, fails = ds.tables["ids_summary"], ds.tables["ids_failures"]
    if a.json:
        print(json.dumps({"summary": summary, "failures": fails[: a.limit]}, indent=2, default=str))
    else:
        _print_table(summary, keep=("specification", "requirement", "status", "applicable", "passed", "failed"))
        if fails:
            print("\nfailing elements")
            _print_table(fails[: a.limit], keep=("specification", "ifc_class", "name", "storey", "reason"))
    return 1 if any(s["status"] == "FAIL" and not s["optional"] for s in summary) else 0


def cmd_estimate(a) -> int:
    from .core import read

    ds = read(a.path, svg=False, qc=False, prices=a.prices, currency=a.currency)
    rows = ds.tables.get("estimate") or []
    if a.json:
        print(json.dumps({"summary": {k: v for k, v in ds.meta.items() if k.startswith("estimate_")},
                          "lines": rows, "unpriced": ds.tables.get("estimate_unpriced", []),
                          "warnings": ds.warnings}, indent=2, default=str))
    else:
        if rows:
            _print_table(rows, keep=("code", "description", "unit", "quantity", "rate", "amount", "elements"))
        else:
            print("Nothing priced.")
        print(f"\n{ds.meta.get('estimate_coverage_percent', 0)}% of elements priced.")
        if ds.tables.get("estimate_unpriced"):
            print("\nnot priced")
            _print_table(ds.tables["estimate_unpriced"][:15], keep=("ifc_class", "elements", "reason"))
    return 0


def cmd_diff(a) -> int:
    from . import writers as W
    from .core import read
    from .diff import diff_datasets

    old, new = read(a.old, svg=False, qc=False), read(a.new, svg=False, qc=False)
    if old.kind != new.kind:
        print("Both files must be IFC, or both DXF/DWG.", file=sys.stderr)
        return 2
    d = diff_datasets(old, new, move_tolerance=a.move_tolerance)
    if a.out:
        if os.path.exists(a.out) and os.listdir(a.out) and not a.force:
            print(f"{a.out} already exists; pass --force to overwrite it.", file=sys.stderr)
            return 2
        os.makedirs(a.out, exist_ok=True)
        W.write_jsonl(d, os.path.join(a.out, "changes.jsonl"))
        W.write_csv_rows([W.flatten(r) for r in d.records] or [{"id": None}], os.path.join(a.out, "changes.csv"))
        for name, rows in d.tables.items():
            if rows:
                W.write_csv_rows(rows, os.path.join(a.out, f"{name}.csv"))
        W.write_xlsx(d, os.path.join(a.out, "diff.xlsx"),
                     {"old": os.path.basename(a.old), "new": os.path.basename(a.new), **d.meta})
        if new.kind == "ifc":
            from .bcf import diff_to_bcf
            from .diff import write_diff_glb

            write_diff_glb(old, new, d, os.path.join(a.out, "diff.glb"))
            if d.records:
                diff_to_bcf(d, os.path.join(a.out, "changes.bcf"))
    if a.json:
        print(json.dumps({"summary": d.meta, "warnings": d.warnings, **d.tables, "changes": d.records}, indent=2, default=str))
    else:
        m = d.meta
        print(f"{m['matched']:,} matched · {m['added']:,} added · {m['removed']:,} removed · "
              f"{m['modified']:,} modified · {m['unchanged']:,} unchanged")
        key = "by_class" if "by_class" in d.tables else "by_type"
        if d.tables.get(key):
            print()
            _print_table(d.tables[key][:25], keep=("ifc_class", "type", "added", "removed", "modified"))
        if d.tables.get("quantity_change"):
            print("\nquantity change")
            _print_table(d.tables["quantity_change"][:25], keep=("masterformat", "ifc_class", "count_change", "volume_change_m3"))
        for w in d.warnings:
            print(f"! {w}")
        if a.out:
            print(f"\nwritten to {a.out}")
    return 0


SAMPLES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "samples")


def _shown(path: str) -> str:
    """A short path for messages; relpath fails across Windows drives, so fall back to the full path."""
    try:
        rel = os.path.relpath(path)
    except ValueError:
        return path
    return path if rel.startswith("..") else rel


def cmd_demo(a) -> int:
    """Run the whole pipeline on the bundled samples, so there is something to look at without a model."""
    import shutil

    from .core import convert

    out = os.path.abspath(a.out)
    if os.path.exists(out) and os.listdir(out) and not a.force:
        print(f"{out} already exists; pass --force to overwrite it.", file=sys.stderr)
        return 2
    inputs = os.path.join(out, "inputs")
    os.makedirs(inputs, exist_ok=True)
    for name in sorted(os.listdir(SAMPLES)):
        shutil.copy2(os.path.join(SAMPLES, name), inputs)
    house, house2 = os.path.join(inputs, "sample-house.ifc"), os.path.join(inputs, "sample-house-v2.ifc")
    plan = os.path.join(inputs, "sample-plan.dxf")

    print("bim2data demo: a two-storey house (IFC4), a changed version of it and a DXF floor plan.\n")
    steps = [
        ("convert the IFC model, check project rules, price it", house, os.path.join(out, "house"),
         {"rules": os.path.join(inputs, "rules.json"), "prices": os.path.join(inputs, "prices.csv")}),
        ("convert the DXF floor plan", plan, os.path.join(out, "plan"), {}),
    ]
    for label, src, dst, extra in steps:
        res = convert(src, out_dir=dst, force=True, **extra)
        m = res.manifest
        count = m.get("element_count", m.get("entity_count"))
        print(f"✓ {label}: {count:,} {'elements' if m['kind'] == 'ifc' else 'entities'} → {_shown(dst)}")
        for w in m["warnings"]:
            print(f"  ! {w}")
    import io

    captured, stdout = io.StringIO(), sys.stdout
    sys.stdout = captured
    try:
        rc = cmd_diff(argparse.Namespace(old=house, new=house2, out=os.path.join(out, "diff"), force=True,
                                         move_tolerance=0.001, json=False))
    finally:
        sys.stdout = stdout
    print("✓ compare it with the changed version → " + _shown(os.path.join(out, "diff")))
    print("  " + (captured.getvalue().splitlines() or [""])[0])

    from . import writers as W
    from .core import read
    from .edit import apply_edits, edits_for

    edit_dir = os.path.join(out, "edit")
    os.makedirs(edit_dir, exist_ok=True)
    where, values = {"ifc_class": "IfcWall", "Pset_WallCommon.IsExternal": True}, {"Pset_WallCommon.FireRating": "2HR"}
    edits = edits_for(read(house, geometry=False, svg=False, qc=False).records, where, values)
    res = apply_edits(house, edits, out_path=os.path.join(edit_dir, "sample-house.rated.ifc"), force=True)
    W.write_csv_rows([{k: v for k, v in c.items()} for c in res["changes"]] or [{"id": None}],
                     os.path.join(edit_dir, "changes.csv"))
    print(f"✓ set FireRating 2HR on every external wall → {_shown(edit_dir)}")
    print(f"  {res['changed']} value(s) changed in a new IFC file; the sample model is untouched")
    report = os.path.join(out, "house", "sample-house.report.html")
    print(f"\nOpen the report:   {report}")
    print(f"Open the workbook: {os.path.join(out, 'house', 'sample-house.xlsx')}")
    print("Then try your own: bim2data convert your-model.ifc")
    if a.open:
        import webbrowser

        webbrowser.open("file://" + report)
    return rc


def _kv(pairs, what):
    out = {}
    for p in pairs or []:
        if "=" not in p:
            raise SystemExit(f"{what} must look like KEY=VALUE, got {p!r}")
        k, v = p.split("=", 1)
        out[k.strip()] = v
    return out


def _print_changes(res, as_json: bool) -> int:
    if as_json:
        print(json.dumps(res, indent=2, default=str))
        return 1 if res["problems"] and not res["changed"] else 0
    for c in res["changes"][:200]:
        where = f"{c['set']}.{c['property']}" if c["set"] else c["property"]
        print(f"  {c['element_name'] or c['id']} ({c['ifc_class']})  {where}: {c['old']!r} → {c['new']!r}"
              + ("" if c["how"] in ("updated", "attribute") else f"  [{c['how']}]"))
    if len(res["changes"]) > 200:
        print(f"  ... and {len(res['changes']) - 200} more")
    for p in res["problems"][:50]:
        print(f"! {p.get('id', '')} {p.get('set') or ''}{'.' if p.get('set') else ''}{p.get('name', '')}: {p['problem']}")
    if res.get("ignored_columns"):
        print("ignored (not editable): " + ", ".join(res["ignored_columns"][:12])
              + (" ..." if len(res["ignored_columns"]) > 12 else ""))
    verb = "would change" if res["dry_run"] else "changed"
    print(f"\n{res['changed']} value(s) {verb}, {res['unchanged']} already as given, {len(res['problems'])} problem(s).")
    if res["out_path"]:
        print(f"written to {res['out_path']} (the source is unchanged)")
    elif not res["dry_run"] and not res["changed"]:
        print("nothing to write")
    return 1 if res["problems"] and not res["changed"] else 0


def cmd_apply(a) -> int:
    from .edit import EditError, apply_table

    try:
        res = apply_table(a.model, a.edits, out_path=a.out, sheet=a.sheet, force=a.force, dry_run=a.dry_run)
    except (EditError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return _print_changes(res, a.json)


def cmd_set(a) -> int:
    from .core import read
    from .edit import EditError, apply_edits, edits_for

    where, values = _kv(a.where, "--where"), _kv(a.value, "--value")
    if not values:
        print("Give at least one --value Pset_Name.Property=VALUE", file=sys.stderr)
        return 2
    try:
        ds = read(a.model, geometry=False, svg=False, qc=False)
        if ds.kind != "ifc":
            raise EditError("Only IFC models can be edited.")
        edits = edits_for(ds.records, where, values)
        if not edits:
            print("No element matches " + (", ".join(f"{k}={v}" for k, v in where.items()) or "(everything)"), file=sys.stderr)
            return 1
        res = apply_edits(a.model, edits, out_path=a.out, force=a.force, dry_run=a.dry_run)
    except (EditError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return _print_changes(res, a.json)


def cmd_query(a) -> int:
    from . import mcp

    try:
        res = mcp.sql_query({"path": a.path, "sql": a.sql, "limit": a.limit})
    except mcp.ToolError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(res, indent=2, default=str))
    elif res["rows"]:
        _print_table(res["rows"], keep=res["columns"])
    else:
        print("(no rows)")
    return 0


def cmd_graph(a) -> int:
    from . import mcp

    try:
        res = mcp.get_relationships({"path": a.path, "element": a.element, "depth": a.depth, "relation": a.relation})
    except mcp.ToolError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(res, indent=2, default=str))
        return 0
    if "summary" in res:
        s = res["summary"]
        print(f"{s['nodes']} nodes: " + ", ".join(f"{v} {k}" for k, v in sorted(s["nodes_by_kind"].items(), key=lambda kv: -kv[1])))
        print(f"{s['edges']} relationships: " + ", ".join(f"{v} {k}" for k, v in sorted(s["edges_by_relation"].items(), key=lambda kv: -kv[1])))
        print("\n" + res["note"])
        return 0
    print(res["context"] or res["node"])
    names = {n["id"]: f"{n.get('name') or n['id']} ({n.get('ifc_class') or n['kind']})" for n in res["nodes"]}
    print()
    for e in res["edges"]:
        print(f"  {names.get(e['source'], e['source'])}  --{e['relation']}-->  {names.get(e['target'], e['target'])}")
    return 0


def cmd_tables(a) -> int:
    from . import mcp

    try:
        res = mcp.describe_tables({"path": a.path})
    except mcp.ToolError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        for name, cols in res["tables"].items():
            print(f"{name}: {', '.join(cols[:40])}{' ...' if len(cols) > 40 else ''}")
        print("\n" + res["note"])
    return 0


def cmd_label(a) -> int:
    from .plans import label_drawing

    from .core import find_inputs

    inputs = [p for p in find_inputs(a.paths, recursive=not a.no_recursive) if not p.lower().endswith((".ifc", ".ifczip"))]
    if not inputs:
        print("No DXF or DWG drawings found.", file=sys.stderr)
        return 2
    if os.path.exists(a.out) and os.listdir(a.out) and not a.force:
        print(f"{a.out} already exists; pass --force to add to it.", file=sys.stderr)
        return 2
    reports, failures = [], 0
    for p in inputs:
        try:
            r = label_drawing(p, a.out, rules_path=a.rules, px_per_m=a.px_per_m, units=a.units,
                              keep_empty=a.keep_empty)
        except (ValueError, RuntimeError, OSError, ImportError) as exc:
            failures += 1
            reports.append({"source": p, "error": str(exc)})
            if not a.json:
                print(f"✗ {p}\n  {exc}", file=sys.stderr)
            continue
        reports.append(r)
        if not a.json:
            inst = ", ".join(f"{k} {v}" for k, v in r["instances"].items()) or "nothing labelled"
            cov = f", {100 * r['block_coverage']:.0f}% of block inserts labelled" if r["block_coverage"] is not None else ""
            print(f"✓ {p} → {r['tiles']} tiles{cov}\n  {inst}")
            if r["unmatched_blocks"]:
                top = ", ".join(f"{k} ({v})" for k, v in list(r["unmatched_blocks"].items())[:8])
                print(f"  unlabelled blocks: {top}  (add rules with --rules if any are real elements)")
            for w in r["warnings"]:
                print(f"  ! {w}")
    if a.json:
        print(json.dumps(reports, indent=2, ensure_ascii=False))
    return 1 if failures else 0


def cmd_detect(a) -> int:
    import time

    from .core import write_outputs
    from .plans import detect_image

    started = time.time()
    if a.path.lower().endswith((".dxf", ".dwg")):
        from .plans import detect_drawing

        ds = detect_drawing(a.path, a.model, conf=a.conf, imgsz=a.imgsz, device=a.device, tta=a.tta,
                            rules_path=a.rules, units=a.units)
    else:
        ds = detect_image(a.path, a.model, px_per_m=a.px_per_m, scale=a.scale, dpi=a.dpi, conf=a.conf, page=a.page,
                          imgsz=a.imgsz, device=a.device, tta=a.tta)
    out = a.out or a.path + ".bim2data"
    if os.path.exists(out) and os.listdir(out) and not a.force:
        print(f"{out} already exists; pass --force to overwrite it.", file=sys.stderr)
        return 2
    formats = [f for f in _formats(a.to) if f in ("xlsx", "csv", "jsonl", "sqlite", "html", "parquet")]
    files, m = write_outputs(ds, a.path, out, formats, started)
    if a.json:
        print(json.dumps({"out_dir": out, "files": m["files"], "element_counts": ds.tables["element_counts"],
                          "warnings": m["warnings"]}, indent=2))
        return 0
    print(f"✓ {a.path} → {out}  ({len(ds.records)} detections, {m['seconds']}s)")
    for r in ds.tables["element_counts"]:
        extra = f", {r['length_m_approx']} m long" if r.get("length_m_approx") else ""
        how = (f"mean confidence {r['mean_confidence']:.2f}" if "mean_confidence" in r else
               f"{r['from_block_names']} by name, {r['from_model_votes']} by model vote, {r['from_model_only']} model only")
        print(f"  {r['class']:20} {r['count']:5}  ({how}{extra})")
    for w in m["warnings"]:
        print(f"  ! {w}")
    return 0


def cmd_doctor(a) -> int:
    from .dxf import dwg_converters

    rows = {}
    for mod in ("ifcopenshell", "ezdxf", "openpyxl", "numpy"):
        try:
            from importlib.metadata import version

            __import__(mod)
            rows[mod] = version(mod)
        except ImportError:
            rows[mod] = "MISSING"
    conv = dwg_converters()
    rows["DWG via ODA File Converter"] = "found" if conv["oda"] else "not found"
    rows["DWG via LibreDWG dwg2dxf"] = conv["libredwg"] or "not found"
    print(f"bim2data {__version__}")
    for k, v in rows.items():
        print(f"  {k:30} {v}")
    print("\nReads: .ifc .ifczip .dxf" + (" .dwg" if conv["oda"] or conv["libredwg"] else "  (.dwg: install a converter, see README)"))
    print("Writes: xlsx csv jsonl sqlite glb (IFC) bcf (IFC) svg (DXF/DWG)")
    print("Revit .rvt/.rfa: export IFC from Revit first (closed format).")
    return 0


def cmd_mcp(a) -> int:
    from .mcp import serve

    serve()
    return 0


def _safe_console() -> None:
    """Windows consoles often use cp1252, which cannot print the check mark or arrows; never crash on output."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass


def main(argv=None) -> int:
    _safe_console()
    ap = argparse.ArgumentParser(prog="bim2data", description="Open converters for BIM and CAD data: "
                                 "IFC, DXF and DWG to Excel, CSV, JSONL, SQLite, GLB and SVG.")
    ap.add_argument("--version", action="version", version=f"bim2data {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)

    dm = sub.add_parser("demo", help="try it now: convert, check, price and diff the bundled sample models")
    dm.add_argument("-o", "--out", default="bim2data-demo", help="output folder (default: ./bim2data-demo)")
    dm.add_argument("--force", action="store_true", help="overwrite an existing output folder")
    dm.add_argument("--open", action="store_true", help="open the HTML report in a browser")
    dm.set_defaults(fn=cmd_demo)

    c = sub.add_parser("convert", help="convert files or whole folders")
    c.add_argument("paths", nargs="+", help="files or folders")
    c.add_argument("--to", default="default", help="comma list of xlsx,csv,jsonl,sqlite,glb,svg,bcf,html,parquet,ifcx (default: all but parquet and ifcx)")
    c.add_argument("-o", "--out", help="output folder (default: <file>.bim2data next to the file)")
    c.add_argument("--force", action="store_true", help="overwrite an existing output folder")
    c.add_argument("--no-qc", action="store_true", help="skip data-quality checks")
    c.add_argument("--rules", help="YAML or JSON file of project rules to check as well")
    c.add_argument("--prices", help="IFC: unit-price book (CSV or JSON) to price the quantities")
    c.add_argument("--ids", help="IFC: check the model against a buildingSMART IDS file")
    c.add_argument("--currency", default="", help="label for estimate totals, e.g. USD")
    c.add_argument("--no-geometry", action="store_true", help="IFC: skip geometry (faster; no GLB or computed quantities)")
    c.add_argument("--paperspace", action="store_true", help="DXF/DWG: also export paper-space layouts")
    c.add_argument("--no-recursive", action="store_true", help="do not descend into sub-folders")
    c.add_argument("--threads", type=int, help="geometry threads (default: CPUs - 1)")
    c.add_argument("--layer", action="append", metavar="FILE.ifcx",
                   help="IFC5: stack another .ifcx layer on top (repeatable; later layers win)")
    c.add_argument("--json", action="store_true", help="machine-readable result on stdout")
    c.set_defaults(fn=cmd_convert)

    i = sub.add_parser("info", help="summarise a file without writing anything")
    i.add_argument("path")
    i.add_argument("--fast", action="store_true", help="skip geometry (IFC)")
    i.add_argument("--top", type=int, default=20)
    i.add_argument("--layer", action="append", metavar="FILE.ifcx", help="IFC5: stack another .ifcx layer on top")
    i.add_argument("--json", action="store_true")
    i.set_defaults(fn=cmd_info)

    q = sub.add_parser("qc", help="data-quality checks; --fail-on makes it a CI gate")
    q.add_argument("path")
    q.add_argument("--fail-on", choices=("error", "warning", "info"), help="exit 1 if any check at this level fails")
    q.add_argument("--fast", action="store_true", help="skip geometry checks (IFC)")
    q.add_argument("--rules", help="YAML or JSON file of project rules to check as well")
    q.add_argument("--bcf", help="IFC: write the issues to this .bcf file, one topic per check")
    q.add_argument("--bcf-min", choices=("error", "warning", "info"), default="warning", help="lowest severity in the BCF")
    q.add_argument("--limit", type=int, default=1000)
    q.add_argument("--json", action="store_true")
    q.set_defaults(fn=cmd_qc)

    t = sub.add_parser("takeoff", help="quantity take-off grouped by any fields, printed or written to CSV")
    t.add_argument("path")
    t.add_argument("--by", help="comma list, e.g. masterformat,ifc_class or storey,ifc_class (default: division, class, type)")
    t.add_argument("--csv", help="also write the table to this CSV file")
    t.add_argument("--top", type=int, default=40)
    t.add_argument("--json", action="store_true")
    t.set_defaults(fn=cmd_takeoff)

    ii = sub.add_parser("ids", help="check an IFC model against a buildingSMART IDS file (exit 1 on failure)")
    ii.add_argument("path")
    ii.add_argument("ids_file")
    ii.add_argument("--limit", type=int, default=50)
    ii.add_argument("--json", action="store_true")
    ii.set_defaults(fn=cmd_ids)

    e = sub.add_parser("estimate", help="price an IFC model's quantities from a unit-price book")
    e.add_argument("path")
    e.add_argument("--prices", required=True, help="CSV or JSON price book (see examples/prices.csv)")
    e.add_argument("--currency", default="")
    e.add_argument("--json", action="store_true")
    e.set_defaults(fn=cmd_estimate)

    d = sub.add_parser("diff", help="compare two versions of a model or drawing")
    d.add_argument("old")
    d.add_argument("new")
    d.add_argument("-o", "--out", help="write changes.csv, diff.xlsx, diff.glb and changes.bcf (IFC) to this folder")
    d.add_argument("--force", action="store_true")
    d.add_argument("--move-tolerance", type=float, default=0.001, help="metres (IFC) or drawing units (DXF)")
    d.add_argument("--json", action="store_true")
    d.set_defaults(fn=cmd_diff)

    ap_ = sub.add_parser("apply", help="IFC: write property values edited in Excel/CSV back into a NEW IFC file")
    ap_.add_argument("model", help="the source .ifc (never changed)")
    ap_.add_argument("edits", help="the Elements sheet/CSV that convert wrote, edited; or a CSV of id,set,name,value")
    ap_.add_argument("-o", "--out", help="output .ifc (default: <model>.edited.ifc)")
    ap_.add_argument("--sheet", help="xlsx sheet to read (default: Elements)")
    ap_.add_argument("--dry-run", action="store_true", help="list the changes without writing anything")
    ap_.add_argument("--force", action="store_true", help="overwrite an existing output file")
    ap_.add_argument("--json", action="store_true")
    ap_.set_defaults(fn=cmd_apply)

    st = sub.add_parser("set", help="IFC: set properties on every element that matches, into a NEW IFC file")
    st.add_argument("model", help="the source .ifc (never changed)")
    st.add_argument("--where", action="append", metavar="FIELD=VALUE",
                    help="filter, repeatable: ifc_class=IfcWall, storey=Level 1, Pset_WallCommon.IsExternal=true ('*' = any value)")
    st.add_argument("--value", action="append", metavar="PSET.PROP=VALUE",
                    help="value to set, repeatable: Pset_WallCommon.FireRating=2HR, or Name=..., Tag=...")
    st.add_argument("-o", "--out", help="output .ifc (default: <model>.edited.ifc)")
    st.add_argument("--dry-run", action="store_true", help="list the changes without writing anything")
    st.add_argument("--force", action="store_true", help="overwrite an existing output file")
    st.add_argument("--json", action="store_true")
    st.set_defaults(fn=cmd_set)

    qy = sub.add_parser("query", help="run a read-only SQL SELECT over a model or drawing (see: bim2data tables)")
    qy.add_argument("path")
    qy.add_argument("sql")
    qy.add_argument("--limit", type=int, default=200)
    qy.add_argument("--json", action="store_true")
    qy.set_defaults(fn=cmd_query)

    gr = sub.add_parser("graph", help="IFC/IFC5: what an element is connected to (spaces, storeys, types, systems, hosts)")
    gr.add_argument("path")
    gr.add_argument("element", nargs="?", help="GlobalId or exact name; leave out for a summary")
    gr.add_argument("--depth", type=int, default=1)
    gr.add_argument("--relation", help="only this relationship, e.g. hosted_by")
    gr.add_argument("--json", action="store_true")
    gr.set_defaults(fn=cmd_graph)

    tb = sub.add_parser("tables", help="list the tables and columns that query can use for a file")
    tb.add_argument("path")
    tb.add_argument("--json", action="store_true")
    tb.set_defaults(fn=cmd_tables)

    lb = sub.add_parser("label", help="DXF/DWG floor plans to labelled training images for a vision model (YOLO-seg)")
    lb.add_argument("paths", nargs="+", help="drawings or folders")
    lb.add_argument("-o", "--out", required=True, help="dataset folder (images/, labels/, dataset.yaml)")
    lb.add_argument("--rules", help="JSON {\"block\": [[regex, class]], \"layer\": [...]} tried before the defaults")
    lb.add_argument("--px-per-m", type=float, default=50.0, help="render scale (default 50, the FloorPlanCAD scale)")
    lb.add_argument("--units", type=float, help="metres per drawing unit, when the drawing does not say")
    lb.add_argument("--keep-empty", action="store_true", help="also write tiles with nothing labelled")
    lb.add_argument("--no-recursive", action="store_true")
    lb.add_argument("--force", action="store_true", help="write into an existing folder")
    lb.add_argument("--json", action="store_true")
    lb.set_defaults(fn=cmd_label)

    dt = sub.add_parser("detect", help="read a plan image (PNG/JPG/PDF) or a DXF/DWG with a floor-plan model into tables")
    dt.add_argument("path")
    dt.add_argument("--model", required=True, help="YOLO-seg weights (.pt or .onnx) trained on the floor-plan classes")
    dt.add_argument("--scale", type=float, help="drawing scale denominator, e.g. 100 for 1:100 (needs a dpi)")
    dt.add_argument("--dpi", type=float, help="image dpi, if the file does not record it")
    dt.add_argument("--px-per-m", type=float, help="pixels per metre, instead of --scale and --dpi")
    dt.add_argument("--conf", type=float, default=0.25)
    dt.add_argument("--page", type=int, default=0, help="PDF page (0-based)")
    dt.add_argument("--imgsz", type=int, default=1024)
    dt.add_argument("--device", help="e.g. cpu, mps, 0")
    dt.add_argument("--tta", action="store_true", help="also read each tile mirrored and merge (slower, steadier)")
    dt.add_argument("--rules", help="DXF/DWG: extra block/layer naming rules (JSON, as for label)")
    dt.add_argument("--units", type=float, help="DXF/DWG: metres per drawing unit, when the drawing does not say")
    dt.add_argument("--to", default="xlsx,csv,html,jsonl", help="comma list of xlsx,csv,jsonl,sqlite,html,parquet")
    dt.add_argument("-o", "--out", help="output folder (default: <file>.bim2data)")
    dt.add_argument("--force", action="store_true")
    dt.add_argument("--json", action="store_true")
    dt.set_defaults(fn=cmd_detect)

    sub.add_parser("doctor", help="show installed readers and DWG converters").set_defaults(fn=cmd_doctor)
    sub.add_parser("mcp", help="run the MCP server over stdio").set_defaults(fn=cmd_mcp)

    a = ap.parse_args(argv)
    try:
        return a.fn(a)
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # show the message, not a traceback, for expected problems
        from .core import UnsupportedFormat
        from .dxf import DwgConverterMissing

        from .estimate import PriceBookError
        from .idscheck import IdsError
        from .rules import RulesError

        if isinstance(exc, (UnsupportedFormat, DwgConverterMissing, FileNotFoundError, RulesError, PriceBookError, IdsError)):
            print(str(exc), file=sys.stderr)
            return 2
        raise


if __name__ == "__main__":
    sys.exit(main())
