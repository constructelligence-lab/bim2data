"""DXF reader (and DWG through a free external converter): entities, layers, blocks, text."""

from __future__ import annotations

import math
import os
import re
import shutil
import subprocess
import tempfile
from collections import defaultdict
from typing import Any, Dict, Optional

from .model import Dataset

# $INSUNITS codes -> (name, metres per unit)
INSUNITS = {
    0: ("unitless", None), 1: ("inches", 0.0254), 2: ("feet", 0.3048), 3: ("miles", 1609.344),
    4: ("millimetres", 0.001), 5: ("centimetres", 0.01), 6: ("metres", 1.0),
    7: ("kilometres", 1000.0), 8: ("microinches", 2.54e-8), 9: ("mils", 2.54e-5),
    10: ("yards", 0.9144), 14: ("decimetres", 0.1), 21: ("US survey feet", 1200 / 3937),
}


class DwgConverterMissing(RuntimeError):
    pass


DWG_HELP = (
    "DWG is a closed format: bim2data converts it to DXF with a free converter first, and "
    "found none. Install one of:\n"
    "  - ODA File Converter (free, closed source): https://www.opendesign.com/guestfiles/oda_file_converter\n"
    "  - LibreDWG (GPL-3.0, open source), which provides dwg2dxf: `brew install libredwg` or your "
    "package manager\n"
    "or set BIM2DATA_DWG2DXF to the path of a dwg2dxf executable. You can also save as DXF from your CAD tool."
)


def dwg_converters() -> Dict[str, Optional[str]]:
    found: Dict[str, Optional[str]] = {"oda": None, "libredwg": None}
    try:
        from ezdxf.addons import odafc

        if odafc.is_installed():
            found["oda"] = "ODA File Converter"
    except Exception:
        pass
    found["libredwg"] = os.environ.get("BIM2DATA_DWG2DXF") or shutil.which("dwg2dxf")
    return found


def dwg_to_doc(path: str, ds: Dataset):
    """Return an ezdxf document for a DWG file, via ODA or LibreDWG."""
    from ezdxf import recover

    conv = dwg_converters()
    if conv["oda"]:
        from ezdxf.addons import odafc

        ds.meta["dwg_converter"] = "ODA File Converter"
        return odafc.readfile(path)
    if conv["libredwg"]:
        tmp = tempfile.mkdtemp(prefix="bim2data-")
        out = os.path.join(tmp, "converted.dxf")
        try:
            proc = subprocess.run(
                [conv["libredwg"], "-y", "-o", out, path], capture_output=True, text=True, timeout=600
            )
            if not os.path.exists(out):
                raise RuntimeError(f"dwg2dxf failed: {proc.stderr.strip()[-500:]}")
            ds.meta["dwg_converter"] = "LibreDWG dwg2dxf"
            # LibreDWG output is not always tidy DXF; recover mode tolerates it
            doc, auditor = recover.readfile(out)
            if auditor.has_errors:
                ds.warn(f"The DWG→DXF conversion had {len(auditor.errors)} structural errors that were repaired.")
            return doc
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    raise DwgConverterMissing(DWG_HELP)


def read_dxf(path: str, svg: bool = True, doc=None, paperspace: bool = False) -> Dataset:
    import ezdxf
    from ezdxf import bbox, recover

    ds = Dataset(kind="dxf")
    if doc is None:
        try:
            doc = ezdxf.readfile(path)
        except ezdxf.DXFStructureError:
            doc, auditor = recover.readfile(path)
            ds.warn(f"The DXF was damaged; {len(auditor.fixes)} problems were repaired while reading.")
        except UnicodeDecodeError:
            doc, _ = recover.readfile(path)
            ds.warn("The DXF had text-encoding problems; it was read in recover mode.")
    return _read_doc(doc, ds, svg=svg, paperspace=paperspace, bbox=bbox)


def read_dwg(path: str, svg: bool = True, paperspace: bool = False) -> Dataset:
    ds = Dataset(kind="dxf")
    doc = dwg_to_doc(path, ds)
    from ezdxf import bbox

    return _read_doc(doc, ds, svg=svg, paperspace=paperspace, bbox=bbox)


def _read_doc(doc, ds: Dataset, svg: bool, paperspace: bool, bbox) -> Dataset:
    msp = doc.modelspace()
    code = int(doc.header.get("$INSUNITS", 0) or 0)
    unit_name, unit_m = INSUNITS.get(code, (f"code {code}", None))
    ds.meta.update(
        dxf_version=doc.dxfversion,
        acad_release=getattr(doc, "acad_release", None),
        units=unit_name,
        unit_in_metres=unit_m,
    )
    if unit_m is None:
        ds.warn("The drawing does not declare units ($INSUNITS); lengths and areas are in drawing units.")

    try:
        ext = bbox.extents(msp, fast=True)
        size = max(ext.size.x, ext.size.y) if ext.has_data else 1.0
        if ext.has_data:
            ds.meta["extents_min"] = [round(ext.extmin.x, 4), round(ext.extmin.y, 4)]
            ds.meta["extents_max"] = [round(ext.extmax.x, 4), round(ext.extmax.y, 4)]
    except Exception:
        size = 1.0
    tolerance = max(size * 1e-5, 1e-9)

    layouts = [msp]
    if paperspace:
        layouts += [lay for lay in doc.layouts if lay.name != "Model"]
    for layout in layouts:
        for e in layout:
            ds.records.append(_entity_record(e, layout.name, tolerance))

    _layer_table(doc, ds)
    _block_table(ds)
    _text_table(ds)
    ds.meta["entity_count"] = len(ds.records)

    if svg:
        ds.svg = _render_svg(doc, msp, ds)
    return ds


def _entity_record(e, layout_name: str, tol: float) -> Dict[str, Any]:
    from ezdxf import path as ezpath
    from ezdxf.math import area as poly_area

    t = e.dxftype()
    dx = e.dxf
    rec: Dict[str, Any] = {
        "id": dx.get("handle"),
        "layout": layout_name,
        "type": t,
        "layer": dx.get("layer", "0"),
        "color": dx.get("color", 256),
        "linetype": dx.get("linetype", "BYLAYER"),
    }

    if t == "INSERT":
        rec["block"] = dx.get("name")
        ins = dx.get("insert")
        if ins is not None:
            rec["x"], rec["y"], rec["z"] = round(ins.x, 6), round(ins.y, 6), round(ins.z, 6)
        rec["rotation"] = dx.get("rotation", 0.0)
        rec["scale"] = [dx.get("xscale", 1.0), dx.get("yscale", 1.0), dx.get("zscale", 1.0)]
        try:
            attribs = {a.dxf.tag: a.dxf.text for a in e.attribs}
        except Exception:
            attribs = {}
        if attribs:
            rec["attributes"] = attribs
        # dynamic-block names are anonymous (*U12); report the real block definition name
        real = _dynamic_block_name(e) if str(rec["block"] or "").startswith("*") else None
        if real:
            rec["block_definition"] = real
    elif t in ("TEXT", "ATTDEF", "ATTRIB"):
        rec["text"] = dx.get("text")
        _point(rec, dx.get("insert"))
        rec["height"] = dx.get("height")
        if t == "ATTDEF":
            rec["tag"] = dx.get("tag")
    elif t == "MTEXT":
        try:
            rec["text"] = e.plain_text()
        except Exception:
            rec["text"] = e.text
        _point(rec, dx.get("insert"))
        rec["height"] = dx.get("char_height")
    elif t == "DIMENSION":
        try:
            rec["measurement"] = round(float(e.get_measurement()), 6)
        except Exception:
            pass
        rec["text_override"] = dx.get("text") or None
    elif t == "CIRCLE":
        _point(rec, dx.get("center"))
        rec["radius"] = dx.get("radius")
    elif t == "ARC":
        _point(rec, dx.get("center"))
        rec["radius"] = dx.get("radius")
    elif t == "LINE":
        s, en = dx.get("start"), dx.get("end")
        if s is not None and en is not None:
            rec["start"] = [round(s.x, 6), round(s.y, 6), round(s.z, 6)]
            rec["end"] = [round(en.x, 6), round(en.y, 6), round(en.z, 6)]
    elif t == "HATCH":
        rec["pattern"] = dx.get("pattern_name")
        rec["solid_fill"] = bool(dx.get("solid_fill", 0))
    elif t in ("LWPOLYLINE", "POLYLINE"):
        try:
            rec["closed"] = bool(e.closed if t == "LWPOLYLINE" else e.is_closed)
            rec["vertex_count"] = len(e) if t == "LWPOLYLINE" else len(list(e.vertices))
        except Exception:
            pass

    # length and area from the entity's true outline: circles and arcs analytically,
    # polyline bulges as true arcs (Bezier-based paths are ~0.01% off on arcs)
    if t in ("LINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE", "LWPOLYLINE", "POLYLINE"):
        try:
            length, pts, closed = _outline(e, t, tol, rec)
            if length is not None:
                rec["length"] = round(length, 6)
            if closed:
                rec["area"] = round(math.pi * dx.radius ** 2, 6) if t == "CIRCLE" else (
                    round(float(abs(poly_area(pts))), 6) if len(pts) > 2 else None)
        except Exception:
            pass
    elif t == "HATCH":
        try:
            total = 0.0
            for i, p in enumerate(ezpath.from_hatch(e)):
                a = abs(poly_area(list(p.flattening(distance=tol))))
                # the first boundary is the outer one; later ones are holes (good enough for
                # the common case of one outer boundary with islands)
                total += float(a) if i == 0 else -float(a)
            rec["area"] = round(float(abs(total)), 6)
        except Exception:
            pass
    return rec


def _outline(e, t: str, tol: float, rec: Dict[str, Any]):
    """(length, outline points, closed) for a curve entity."""
    from ezdxf import path as ezpath
    from ezdxf.math import Vec3

    if t == "LINE":
        return Vec3(e.dxf.start).distance(Vec3(e.dxf.end)), [], False
    if t == "CIRCLE":
        return 2 * math.pi * e.dxf.radius, [], True
    if t == "ARC":
        sweep = (e.dxf.end_angle - e.dxf.start_angle) % 360 or 360.0
        return math.radians(sweep) * e.dxf.radius, [], False
    if t in ("LWPOLYLINE", "POLYLINE"):
        length, pts = 0.0, []
        for v in e.virtual_entities():
            vt = v.dxftype()
            if vt == "LINE":
                a, b = Vec3(v.dxf.start), Vec3(v.dxf.end)
                length += a.distance(b)
                seg = [a, b]
            elif vt == "ARC":
                sweep = (v.dxf.end_angle - v.dxf.start_angle) % 360 or 360.0
                length += math.radians(sweep) * v.dxf.radius
                seg = list(v.flattening(sagitta=tol))
                # virtual arcs always run counter-clockwise; keep the polyline's direction
                if pts and not seg[0].isclose(pts[-1], abs_tol=tol * 10) and seg[-1].isclose(pts[-1], abs_tol=tol * 10):
                    seg.reverse()
            else:
                continue
            if pts and seg and seg[0].isclose(pts[-1], abs_tol=tol * 10):
                seg = seg[1:]
            pts.extend(seg)
        return length, pts, bool(rec.get("closed"))
    # ELLIPSE, SPLINE: flatten finely
    pts = list(ezpath.make_path(e).flattening(distance=tol))
    if len(pts) < 2:
        return None, [], False
    length = sum(a.distance(b) for a, b in zip(pts, pts[1:]))
    return length, pts, pts[0].isclose(pts[-1])


def _dynamic_block_name(insert) -> Optional[str]:
    """AutoCAD stores each variant of a dynamic block as an anonymous *U block; its block
    record carries XDATA AcDbBlockRepBTag pointing at the original block record."""
    try:
        block = insert.block()
        record = block.block_record if block is not None else None
        if record is None or not record.has_xdata("AcDbBlockRepBTag"):
            return None
        for tag in record.get_xdata("AcDbBlockRepBTag"):
            if tag.code == 1005:
                original = insert.doc.entitydb.get(tag.value)
                return original.dxf.name if original is not None else None
    except Exception:
        return None
    return None


def _point(rec, p) -> None:
    if p is not None:
        rec["x"], rec["y"], rec["z"] = round(p.x, 6), round(p.y, 6), round(getattr(p, "z", 0.0), 6)


def _layer_table(doc, ds: Dataset) -> None:
    stats: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"entities": 0, "length": 0.0, "area": 0.0})
    types: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for r in ds.records:
        s = stats[r["layer"]]
        s["entities"] += 1
        s["length"] += r.get("length") or 0.0
        s["area"] += r.get("area") or 0.0
        types[r["layer"]][r["type"]] += 1
    rows = []
    for layer in doc.layers:
        name = layer.dxf.name
        s = stats.get(name, {"entities": 0, "length": 0.0, "area": 0.0})
        rows.append(
            {
                "layer": name,
                "entities": s["entities"],
                "total_length": round(s["length"], 4),
                "closed_area": round(s["area"], 4),
                "types": ", ".join(f"{k} {v}" for k, v in sorted(types.get(name, {}).items(), key=lambda kv: -kv[1])),
                "color": layer.dxf.get("color"),
                "linetype": layer.dxf.get("linetype"),
                "on": layer.is_on(),
                "frozen": layer.is_frozen(),
                "locked": layer.is_locked(),
            }
        )
    unit_m = ds.meta.get("unit_in_metres")
    if unit_m:
        for r in rows:
            r["total_length_m"] = round(r["total_length"] * unit_m, 4)
            r["closed_area_m2"] = round(r["closed_area"] * unit_m * unit_m, 4)
    rows.sort(key=lambda r: -r["entities"])
    ds.tables["layers"] = rows


def _block_table(ds: Dataset) -> None:
    """Block counts: the door, window, fixture and equipment schedule hiding in most drawings."""
    counts: Dict[tuple, Dict[str, Any]] = {}
    for r in ds.records:
        if r["type"] != "INSERT":
            continue
        name = r.get("block_definition") or r.get("block")
        key = (name, r["layer"])
        c = counts.setdefault(key, {"block": name, "layer": r["layer"], "count": 0, "attribute_tags": set()})
        c["count"] += 1
        c["attribute_tags"].update((r.get("attributes") or {}).keys())
    rows = []
    for c in sorted(counts.values(), key=lambda c: (-c["count"], str(c["block"]))):
        c = dict(c)
        c["attribute_tags"] = ", ".join(sorted(c["attribute_tags"]))
        rows.append(c)
    ds.tables["blocks"] = rows


def _text_table(ds: Dataset) -> None:
    rows = [
        {"id": r["id"], "layer": r["layer"], "type": r["type"], "text": r.get("text"), "x": r.get("x"), "y": r.get("y")}
        for r in ds.records
        if r["type"] in ("TEXT", "MTEXT") and r.get("text")
    ]
    for r in ds.records:
        for tag, val in (r.get("attributes") or {}).items():
            rows.append({"id": r["id"], "layer": r["layer"], "type": f"ATTRIB {tag}", "text": val, "x": r.get("x"), "y": r.get("y")})
    ds.tables["text"] = rows


def _render_svg(doc, msp, ds: Dataset) -> Optional[str]:
    try:
        from ezdxf.addons.drawing import Frontend, RenderContext, layout, svg
        from ezdxf.addons.drawing.config import BackgroundPolicy, Configuration

        from ezdxf.addons.drawing.properties import LayoutProperties

        backend = svg.SVGBackend()
        config = Configuration(background_policy=BackgroundPolicy.WHITE)
        # resolve colours against white paper, so ACI 7 ("white") draws black
        props = LayoutProperties.from_layout(msp)
        props.set_colors("#ffffff")
        Frontend(RenderContext(doc), backend, config=config).draw_layout(msp, finalize=True, layout_properties=props)
        # fit the drawing to an A3 sheet (landscape or portrait to match it), so line
        # weights render at paper scale instead of vanishing on a metres-wide page
        lo, hi = ds.meta.get("extents_min"), ds.meta.get("extents_max")
        wide = not lo or (hi[0] - lo[0]) >= (hi[1] - lo[1])
        page = layout.Page(420, 297, layout.Units.mm, margins=layout.Margins.all(10)) if wide else \
            layout.Page(297, 420, layout.Units.mm, margins=layout.Margins.all(10))
        text = backend.get_string(page, settings=layout.Settings(fit_page=True))
        # the page is the drawing at 1 unit = 1 mm, which can be metres wide; let the
        # viewer scale it instead (the viewBox keeps the proportions)
        return re.sub(r'<svg([^>]*?) width="[^"]*" height="[^"]*"', r'<svg\1 width="100%"', text, count=1)
    except Exception as exc:  # rendering is a bonus; never fail the conversion for it
        ds.warn(f"SVG rendering failed: {exc}")
        return None
