"""Writers: JSONL, CSV, Excel, SQLite, GLB and SVG from a Dataset."""

from __future__ import annotations

import csv
import json
import os
import sqlite3
import struct
from typing import Any, Dict, Iterable, List

from .model import Dataset

EXCEL_MAX_ROWS = 1_048_575
EXCEL_MAX_COLS = 16_000
EXCEL_MAX_CELL = 32_767


# ---------------------------------------------------------------- flattening

def flatten(rec: Dict[str, Any]) -> Dict[str, Any]:
    """One flat row per record: nested sets become 'Set.Property' columns."""
    out: Dict[str, Any] = {}
    for k, v in rec.items():
        if k in ("psets", "quantities"):
            for set_name, props in (v or {}).items():
                for pn, pv in props.items():
                    out[f"{set_name}.{pn}"] = _scalar(pv)
        elif k == "type_psets":
            for set_name, props in (v or {}).items():
                for pn, pv in props.items():
                    out[f"type:{set_name}.{pn}"] = _scalar(pv)
        elif k == "attributes" and isinstance(v, dict):
            for tag, val in v.items():
                out[f"attr.{tag}"] = val
        elif k == "geometry" and isinstance(v, dict):
            for gk, gv in v.items():
                out[f"geometry.{gk}"] = _scalar(gv)
        elif k == "classifications":
            out[k] = "; ".join(
                ":".join(str(x) for x in (c.get("system"), c.get("code"), c.get("name")) if x) for c in v or []
            ) or None
        else:
            out[k] = _scalar(v)
    return out


def _scalar(v: Any) -> Any:
    if isinstance(v, (list, tuple)):
        if all(isinstance(x, (int, float, str, bool)) or x is None for x in v):
            return "; ".join("" if x is None else str(x) for x in v) if v else None
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, dict):
        return json.dumps(v, ensure_ascii=False)
    return v


def long_properties(ds: Dataset) -> Iterable[Dict[str, Any]]:
    """Long-form properties: one row per element, set and property. Never too wide."""
    for r in ds.records:
        for source, kind in (("psets", "property"), ("type_psets", "type property"), ("quantities", "quantity")):
            for set_name, props in (r.get(source) or {}).items():
                for pn, pv in props.items():
                    yield {"id": r["id"], "kind": kind, "set_name": set_name, "name": pn, "value": _scalar(pv)}
        for tag, val in (r.get("attributes") or {}).items():
            yield {"id": r["id"], "kind": "attribute", "set_name": r.get("block"), "name": tag, "value": val}


def _columns(rows: List[Dict[str, Any]]) -> List[str]:
    seen: Dict[str, None] = {}
    for row in rows:
        for k in row:
            if k not in seen:
                seen[k] = None
    return list(seen)


# ---------------------------------------------------------------- simple formats

def write_jsonl(ds: Dataset, path: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        for r in ds.records:
            f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")


def write_csv_rows(rows: List[Dict[str, Any]], path: str) -> None:
    cols = _columns(rows)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:  # BOM: Excel opens UTF-8 correctly
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow(row)


def write_csv(ds: Dataset, out_dir: str, stem: str) -> List[str]:
    written = []
    main = "elements" if ds.kind == "ifc" else "entities"
    p = os.path.join(out_dir, f"{stem}.{main}.csv")
    write_csv_rows([flatten(r) for r in ds.records], p)
    written.append(p)
    props = list(long_properties(ds))
    if props:
        p = os.path.join(out_dir, f"{stem}.properties.csv")
        write_csv_rows(props, p)
        written.append(p)
    for name, rows in ds.tables.items():
        if rows:
            p = os.path.join(out_dir, f"{stem}.{name}.csv")
            write_csv_rows(rows, p)
            written.append(p)
    return written


# ---------------------------------------------------------------- Excel

def _cell(v: Any) -> Any:
    if isinstance(v, str) and len(v) > EXCEL_MAX_CELL:
        return v[: EXCEL_MAX_CELL - 20] + "… [truncated]"
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@") and not _is_number(v):
        return "'" + v  # never let model text become a spreadsheet formula
    return v


def _is_number(s: str) -> bool:
    try:
        float(s)
        return True
    except ValueError:
        return False


def _sheet(wb, title: str, rows: List[Dict[str, Any]], ds: Dataset, cols: List[str] = None) -> None:
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.styles import Font, PatternFill

    ws = wb.create_sheet(title[:31])
    cols = cols or _columns(rows)
    if len(cols) > EXCEL_MAX_COLS:
        ds.warn(f"Sheet {title}: {len(cols)} columns is over Excel's limit; see the Properties sheet for all values.")
        cols = cols[:EXCEL_MAX_COLS]
    ws.freeze_panes = "A2"
    for n, c in enumerate(cols, start=1):  # readable column widths from the header and the first rows
        longest = max([len(str(c))] + [len(str(r.get(c))) for r in rows[:200] if r.get(c) is not None])
        ws.column_dimensions[_col_letter(n)].width = max(8, min(longest + 2, 48))
    bold, fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3A5F")
    header = []
    for c in cols:
        cell = WriteOnlyCell(ws, value=c)
        cell.font, cell.fill = bold, fill
        header.append(cell)
    ws.append(header)
    for i, row in enumerate(rows):
        if i >= EXCEL_MAX_ROWS:
            ds.warn(f"Sheet {title}: truncated at Excel's {EXCEL_MAX_ROWS:,} row limit; the CSV and JSONL are complete.")
            break
        ws.append([_cell(row.get(c)) for c in cols])
    if cols:
        ws.auto_filter.ref = f"A1:{_col_letter(len(cols))}{min(len(rows), EXCEL_MAX_ROWS) + 1}"


def _col_letter(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def write_xlsx(ds: Dataset, path: str, manifest: Dict[str, Any]) -> None:
    from openpyxl import Workbook

    wb = Workbook(write_only=True)
    summary = [{"field": k, "value": _scalar(v)} for k, v in manifest.items() if k not in ("files", "warnings")]
    summary += [{"field": "warning", "value": w} for w in ds.warnings]
    _sheet(wb, "Summary", summary, ds, ["field", "value"])

    order = ["qc_summary", "estimate", "estimate_unpriced", "quantities", "classes", "layers", "blocks", "text", "qc_issues"]
    titles = {
        "qc_summary": "QC summary", "quantities": "Quantities", "classes": "Classes",
        "layers": "Layers", "blocks": "Blocks", "text": "Text", "qc_issues": "QC issues",
        "schedule_doors": "Doors", "schedule_windows": "Windows", "schedule_rooms": "Rooms",
        "schedule_area_by_storey": "Area by storey", "ids_summary": "IDS summary", "ids_failures": "IDS failures",
        "estimate": "Estimate", "estimate_unpriced": "Not priced",
    }
    for name in order + [n for n in ds.tables if n not in order]:
        rows = ds.tables.get(name)
        if rows:
            _sheet(wb, titles.get(name, name.replace("_", " ").title()), rows, ds)

    main = "Elements" if ds.kind == "ifc" else "Entities"
    _sheet(wb, main, [flatten(r) for r in ds.records], ds)
    props = list(long_properties(ds))
    if props:
        _sheet(wb, "Properties", props, ds)
    wb.save(path)


# ---------------------------------------------------------------- SQLite

def write_sqlite(ds: Dataset, path: str, manifest: Dict[str, Any]) -> None:
    if os.path.exists(path):
        os.remove(path)
    con = sqlite3.connect(path)
    try:
        main = "elements" if ds.kind == "ifc" else "entities"
        rows = [flatten(r) for r in ds.records]
        core = [c for c in _columns(rows) if "." not in c and ":" not in c]
        _table(con, main, [{**{c: row.get(c) for c in core}, "record_json": json.dumps(r, ensure_ascii=False, default=str)}
                           for row, r in zip(rows, ds.records)])
        props = list(long_properties(ds))
        _table(con, "properties", props)
        for name, trows in ds.tables.items():
            _table(con, name, trows)
        _table(con, "manifest", [{"field": k, "value": json.dumps(v, default=str) if not isinstance(v, (str, int, float)) else v}
                                 for k, v in manifest.items()])
        con.execute(f'CREATE INDEX IF NOT EXISTS idx_{main}_id ON "{main}"(id)')
        if props:
            con.execute("CREATE INDEX IF NOT EXISTS idx_properties ON properties(name, id)")
        con.commit()
    finally:
        con.close()


def _table(con, name: str, rows: List[Dict[str, Any]]) -> None:
    if not rows:
        return
    cols = _columns(rows)
    con.execute(f'CREATE TABLE "{name}" ({", ".join(_q(c) + " " + _affinity(rows, c) for c in cols)})')
    con.executemany(
        f'INSERT INTO "{name}" VALUES ({", ".join("?" for _ in cols)})',
        ([_sql(row.get(c)) for c in cols] for row in rows),
    )


def _q(c: str) -> str:
    return '"' + c.replace('"', '""') + '"'


def _affinity(rows, c) -> str:
    for row in rows:
        v = row.get(c)
        if v is None:
            continue
        if isinstance(v, bool) or isinstance(v, int):
            return "INTEGER"
        if isinstance(v, float):
            return "REAL"
        return "TEXT"
    return "TEXT"


def _sql(v):
    if isinstance(v, (dict, list, tuple)):
        return json.dumps(v, ensure_ascii=False, default=str)
    return v


# ---------------------------------------------------------------- GLB

def write_glb(ds: Dataset, path: str) -> bool:
    """Binary glTF 2.0: one node per element named by its id, colours from IFC styles.

    IFC is Z-up, glTF is Y-up. Coordinates are re-centred on the model so float32 keeps
    millimetre precision for georeferenced models; the root node's translation puts the
    model back in place, so world coordinates are preserved.
    """
    import numpy as np

    if not ds.meshes:
        return False
    allv = np.concatenate([np.asarray(m.verts, dtype=np.float64).reshape(-1, 3) for m in ds.meshes])
    centre = (allv.min(axis=0) + allv.max(axis=0)) / 2.0

    materials = [
        {
            "name": m.name,
            "pbrMetallicRoughness": {"baseColorFactor": list(m.rgba), "metallicFactor": 0.0, "roughnessFactor": 0.9},
            "doubleSided": True,
            **({"alphaMode": "BLEND"} if m.rgba[3] < 0.999 else {}),
        }
        for m in ds.materials
    ] or [{"name": "default"}]

    blob = bytearray()
    views, accessors, meshes, nodes = [], [], [], []

    def add_view(data: bytes, target: int) -> int:
        while len(blob) % 4:
            blob.append(0)
        views.append({"buffer": 0, "byteOffset": len(blob), "byteLength": len(data), "target": target})
        blob.extend(data)
        return len(views) - 1

    for mesh in ds.meshes:
        v = np.asarray(mesh.verts, dtype=np.float64).reshape(-1, 3) - centre
        yup = np.stack([v[:, 0], v[:, 2], -v[:, 1]], axis=1).astype(np.float32)
        pos_view = add_view(yup.tobytes(), 34962)
        accessors.append({
            "bufferView": pos_view, "componentType": 5126, "count": int(len(yup)), "type": "VEC3",
            "min": [float(x) for x in yup.min(axis=0)], "max": [float(x) for x in yup.max(axis=0)],
        })
        pos_acc = len(accessors) - 1
        faces = np.asarray(mesh.faces, dtype=np.uint32).reshape(-1, 3)
        fm = np.asarray(mesh.face_materials or [0] * len(faces), dtype=np.int64)
        if len(fm) != len(faces):
            fm = np.zeros(len(faces), dtype=np.int64)
        prims = []
        for mat in np.unique(fm):
            idx = faces[fm == mat].reshape(-1)
            iv = add_view(idx.astype(np.uint32).tobytes(), 34963)
            accessors.append({"bufferView": iv, "componentType": 5125, "count": int(len(idx)), "type": "SCALAR"})
            prims.append({"attributes": {"POSITION": pos_acc}, "indices": len(accessors) - 1, "material": int(mat)})
        meshes.append({"name": mesh.name, "primitives": prims})
        nodes.append({"name": mesh.element_id, "mesh": len(meshes) - 1,
                      "extras": {k: v for k, v in {"id": mesh.element_id, **mesh.extras}.items() if v is not None}})

    c = centre
    root = {"name": "model", "children": list(range(len(nodes))), "translation": [float(c[0]), float(c[2]), float(-c[1])]}
    nodes.append(root)
    gltf = {
        "asset": {"version": "2.0", "generator": "bim2data"},
        "scene": 0,
        "scenes": [{"nodes": [len(nodes) - 1]}],
        "nodes": nodes,
        "meshes": meshes,
        "materials": materials,
        "accessors": accessors,
        "bufferViews": views,
        "buffers": [{"byteLength": len(blob)}],
    }
    js = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    js += b" " * ((4 - len(js) % 4) % 4)
    while len(blob) % 4:
        blob.append(0)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 12 + 8 + len(js) + 8 + len(blob)))
        f.write(struct.pack("<II", len(js), 0x4E4F534A))
        f.write(js)
        f.write(struct.pack("<II", len(blob), 0x004E4942))
        f.write(bytes(blob))
    return True


def write_svg(ds: Dataset, path: str) -> bool:
    if not ds.svg:
        return False
    with open(path, "w", encoding="utf-8") as f:
        f.write(ds.svg)
    return True


# ---------------------------------------------------------------- Parquet

def write_parquet(ds: Dataset, out_dir: str, stem: str) -> List[str]:
    """Elements and every table as Parquet (needs pyarrow: pip install bim2data[parquet])."""
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError:
        raise RuntimeError("Parquet output needs pyarrow: pip install 'bim2data[parquet]'")
    main = "elements" if ds.kind == "ifc" else "entities"
    tables = {main: [flatten(r) for r in ds.records], "properties": list(long_properties(ds))}
    tables.update({k: v for k, v in ds.tables.items() if v})
    written = []
    for name, rows in tables.items():
        if not rows:
            continue
        cols = _columns(rows)
        data = {}
        for c in cols:
            vals = [r.get(c) for r in rows]
            if any(isinstance(v, (list, dict, tuple)) for v in vals):
                vals = [json.dumps(v, default=str) if isinstance(v, (list, dict, tuple)) else v for v in vals]
            kinds = {type(v) for v in vals if v is not None}
            if len(kinds) > 1 and not kinds <= {int, float}:
                vals = [None if v is None else str(v) for v in vals]
            data[str(c)] = vals
        path = os.path.join(out_dir, f"{stem}.{name}.parquet")
        pq.write_table(pa.table(data), path)
        written.append(path)
    return written
