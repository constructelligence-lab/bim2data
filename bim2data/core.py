"""Read any supported file and write the requested outputs into one folder."""

from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional

from . import __version__
from .model import Dataset

SUPPORTED = {".ifc": "ifc", ".ifczip": "ifc", ".ifcx": "ifcx", ".dxf": "dxf", ".dwg": "dwg"}
CLOSED = {".rvt": "Revit project", ".rfa": "Revit family", ".rte": "Revit template",
          ".nwd": "Navisworks", ".nwc": "Navisworks cache", ".pln": "Archicad", ".dgn": "MicroStation DGN",
          ".skp": "SketchUp"}
ALL_FORMATS = ("xlsx", "csv", "jsonl", "sqlite", "glb", "svg", "bcf", "html", "parquet", "ifcx", "graph")
# parquet needs an optional dependency; ifcx (IFC5 alpha, with geometry) is large and asked for by name
DEFAULT_FORMATS = tuple(f for f in ALL_FORMATS if f not in ("parquet", "ifcx"))


class UnsupportedFormat(ValueError):
    pass


REVIT_HELP = (
    "{name} files are a closed format: no open-source library can read them, and tools that do "
    "use a commercial SDK. To use this file with bim2data, export IFC from the authoring tool "
    "(Revit: File > Export > IFC; choose IFC4 Reference View and tick 'Export base quantities' "
    "for take-off quantities), then run bim2data on the .ifc. With Revit open, revit-mcp "
    "(github.com/constructelligence-lab/revit-mcp) can export IFC for you."
)


@dataclass
class ConversionResult:
    source: str
    out_dir: str
    files: List[str] = field(default_factory=list)
    manifest: Dict[str, Any] = field(default_factory=dict)
    dataset: Optional[Dataset] = None


def file_kind(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext in SUPPORTED:
        return SUPPORTED[ext]
    if ext in CLOSED:
        raise UnsupportedFormat(REVIT_HELP.format(name=CLOSED[ext]))
    raise UnsupportedFormat(f"Unsupported file type {ext or '(none)'}. Supported: {', '.join(sorted(SUPPORTED))}.")


def read(path: str, geometry: bool = True, svg: bool = True, qc: bool = True, paperspace: bool = False,
         threads: Optional[int] = None, rules: Optional[str] = None,
         prices: Optional[str] = None, currency: str = "",
         ids: Optional[str] = None, layers: Optional[List[str]] = None) -> Dataset:
    """Read one file into a Dataset (records, tables, meshes) without writing anything."""
    kind = file_kind(path)
    if layers and kind != "ifcx":
        raise ValueError("--layer stacks IFC5 (.ifcx) layers on an .ifcx model.")
    if kind == "ifc":
        from .ifc import read_ifc

        ds = read_ifc(path, geometry=geometry, threads=threads)
    elif kind == "ifcx":
        from .ifcx import read_ifcx

        ds = read_ifcx(path, geometry=geometry, layers=layers)
    elif kind == "dxf":
        from .dxf import read_dxf

        ds = read_dxf(path, svg=svg, paperspace=paperspace)
    else:
        from .dxf import read_dwg

        ds = read_dwg(path, svg=svg, paperspace=paperspace)
    if qc:
        from .qc import run_qc

        run_qc(ds)
    if rules:
        from .rules import apply_rules, load_rules

        apply_rules(ds, load_rules(rules))
    if ids:
        from .idscheck import check_ids

        check_ids(ds, path, ids)
    if prices:
        if ds.kind != "ifc":
            ds.warn("Cost estimates need an IFC model; the price book was ignored.")
        else:
            from .estimate import build_estimate, load_prices

            build_estimate(ds, load_prices(prices), currency)
    return ds


def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def default_out_dir(path: str) -> str:
    return path + ".bim2data"


def convert(path: str, out_dir: Optional[str] = None, formats: Iterable[str] = DEFAULT_FORMATS,
            force: bool = False, qc: bool = True, paperspace: bool = False,
            threads: Optional[int] = None, rules: Optional[str] = None,
            geometry: bool = True, prices: Optional[str] = None, currency: str = "",
            ids: Optional[str] = None, layers: Optional[List[str]] = None) -> ConversionResult:
    """Convert one file. Outputs go to `<file>.bim2data/` unless out_dir is given.

    An existing output folder is never overwritten unless force=True.
    """
    formats = [f.lower() for f in formats]
    bad = [f for f in formats if f not in ALL_FORMATS]
    if bad:
        raise ValueError(f"Unknown output format(s) {bad}; choose from {list(ALL_FORMATS)}.")
    out_dir = out_dir or default_out_dir(path)
    if os.path.exists(out_dir) and os.listdir(out_dir) and not force:
        raise FileExistsError(f"{out_dir} already exists; pass --force to overwrite it.")

    started = time.time()
    ds = read(path, geometry=geometry, svg="svg" in formats, qc=qc,
              paperspace=paperspace, threads=threads, rules=rules, prices=prices, currency=currency, ids=ids,
              layers=layers)
    files, manifest = write_outputs(ds, path, out_dir, formats, started)
    return ConversionResult(source=path, out_dir=out_dir, files=files, manifest=manifest, dataset=ds)


def write_outputs(ds: Dataset, path: str, out_dir: str, formats: Iterable[str], started: float):
    """Write a Dataset read from `path` into out_dir in the given formats; returns (files, manifest)."""
    formats = list(formats)
    stem = os.path.splitext(os.path.basename(path))[0]
    os.makedirs(out_dir, exist_ok=True)

    from . import writers as W

    manifest: Dict[str, Any] = {
        "tool": f"bim2data {__version__}",
        "source": os.path.basename(path),
        "source_sha256": _sha256(path),
        "source_bytes": os.path.getsize(path),
        "kind": ds.kind,
        **ds.meta,
    }
    files: List[str] = []
    if "jsonl" in formats:
        p = os.path.join(out_dir, f"{stem}.jsonl")
        W.write_jsonl(ds, p)
        files.append(p)
    if "csv" in formats:
        files += W.write_csv(ds, out_dir, stem)
    if "parquet" in formats:
        files += W.write_parquet(ds, out_dir, stem)
    if "glb" in formats and ds.kind == "ifc":
        p = os.path.join(out_dir, f"{stem}.glb")
        if W.write_glb(ds, p):
            files.append(p)
    if "ifcx" in formats:
        if ds.kind == "ifc" and os.path.splitext(path)[1].lower() == ".ifc":
            from .ifcx import write_ifcx

            p = os.path.join(out_dir, f"{stem}.ifcx")
            write_ifcx(path, p, ds=ds)
            files.append(p)
        elif os.path.splitext(path)[1].lower() != ".ifcx":
            ds.warn("IFCX output needs an .ifc (STEP) model.")
    if "graph" in formats and ds.kind == "ifc" and (ds.relations or ds.records):
        from .graph import write_graph

        files += write_graph(ds, out_dir, stem)
    if "svg" in formats and ds.kind == "dxf":
        p = os.path.join(out_dir, f"{stem}.svg")
        if W.write_svg(ds, p):
            files.append(p)
    if "bcf" in formats and ds.kind == "ifc" and ds.tables.get("qc_issues"):
        from .bcf import qc_to_bcf

        p = os.path.join(out_dir, f"{stem}.qc.bcf")
        if qc_to_bcf(ds, p):
            files.append(p)
        else:
            os.remove(p)
    manifest["seconds"] = round(time.time() - started, 2)
    if "html" in formats:
        from .report import build_report

        p = os.path.join(out_dir, f"{stem}.report.html")
        with open(p, "w", encoding="utf-8") as f:
            f.write(build_report(ds, manifest))
        files.append(p)
    if "sqlite" in formats:
        p = os.path.join(out_dir, f"{stem}.sqlite")
        W.write_sqlite(ds, p, manifest)
        files.append(p)
    if "xlsx" in formats:  # last, so its Summary sheet carries every warning
        p = os.path.join(out_dir, f"{stem}.xlsx")
        W.write_xlsx(ds, p, manifest)
        files.append(p)

    manifest["warnings"] = ds.warnings
    manifest["files"] = [os.path.basename(f) for f in files]
    mp = os.path.join(out_dir, "manifest.json")
    with open(mp, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, default=str)
    files.append(mp)
    return files, manifest


def find_inputs(paths: Iterable[str], recursive: bool = True) -> List[str]:
    """Expand folders into the supported files inside them."""
    out = []
    for p in paths:
        if os.path.isdir(p):
            for root, dirs, names in os.walk(p):
                dirs[:] = [d for d in dirs if not d.endswith(".bim2data") and not d.startswith(".")]
                for n in sorted(names):
                    if os.path.splitext(n)[1].lower() in SUPPORTED:
                        out.append(os.path.join(root, n))
                if not recursive:
                    break
        else:
            out.append(p)
    return out
