"""Floor plans as pictures: label CAD drawings for vision models, and read plan images back into data.

Two directions, one class list:

* ``label_drawing``: a DXF or DWG becomes training tiles for an instance-segmentation model (Ultralytics YOLO-seg
  format). The drawing labels itself: block names and layer names say what each element is (DOOR-900 on A-DOOR is a
  door, lines on A-WALL are walls), so the labels cost nothing and are exact. Tiles are 20 m x 20 m at 50 px per metre,
  the same scale and mask rules as FloorPlanCAD tiles, so the two sources can train one model.
* ``detect_image``: a raster plan (PNG, JPG, or a PDF page) goes through a trained model and comes back as a Dataset,
  so every bim2data writer (Excel, CSV, SQLite, HTML report) works on a scanned or exported plan.

Optional dependencies: ``opencv-python-headless`` for both directions, ``ultralytics`` (AGPL-3.0, installed by the
user, not bundled) for ``detect_image``, ``pymupdf`` for PDF input. bim2data itself stays MIT.
"""

from __future__ import annotations

import json
import math
import os
import re
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import numpy as np

from .model import Dataset

# The class list of the floor-plan model (constructelligence floorplans kit). Order = model class ids.
CLASSES = [
    "wall", "curtain_wall", "railing", "window", "opening_symbol", "door_single", "door_double", "door_folding",
    "stair", "elevator", "escalator", "parking_space", "row_seats", "toilet", "squat_toilet", "urinal", "sink",
    "shower", "bathtub", "gas_stove", "refrigerator", "washing_machine", "air_conditioner", "bed", "sofa", "chair",
    "table", "tv_cabinet", "wardrobe", "cabinet", "room",
]
COARSE = {
    "wall": "wall", "curtain_wall": "wall", "railing": "railing", "window": "window", "opening_symbol": "opening",
    "stair": "stair", "elevator": "elevator", "escalator": "escalator", "parking_space": "parking",
    **{c: "door" for c in ("door_single", "door_double", "door_folding")},
    **{c: "sanitary" for c in ("toilet", "squat_toilet", "urinal", "sink", "shower", "bathtub")},
    **{c: "appliance" for c in ("gas_stove", "refrigerator", "washing_machine", "air_conditioner")},
    **{c: "furniture" for c in ("bed", "sofa", "chair", "table", "tv_cabinet", "wardrobe", "cabinet", "row_seats")},
}
COARSE["room"] = "room"
PIECES = {"wall", "curtain_wall", "railing"}  # long, bent: one instance per connected piece, not one hull
SHAPES = {"room"}   # each closed outline is its own polygon, concave as drawn (no hull)
DOOR_M = 0.85       # door leaf + frame, for estimating a plan's scale from its doors

PX_PER_M = 50.0     # FloorPlanCAD scale: a 1000 px tile is 20 m
TILE_PX = 1000
CLOSE_PX = 9        # closes the gap between a wall's two faces (~0.2 m)
MIN_AREA_PX = 30

# First match wins; block names are tried before layer names. Patterns are case-insensitive and cover US (AIA/NCS),
# UK and common Chinese CAD naming. Extend with --rules (JSON: {"block": [[regex, class]], "layer": [...]}).
DEFAULT_RULES: Dict[str, List[Tuple[str, str]]] = {
    "block": [
        (r"curtain|幕墙", "curtain_wall"),
        (r"(dbl|double|pair|双开|子母).*(door|dr|门)|(door|门).*(dbl|double|pair|双)", "door_double"),
        (r"bi-?fold|folding|折叠", "door_folding"),
        (r"door|^dr[-_ \d]|门", "door_single"),
        (r"window|glaz|^win[-_ \d]|窗", "window"),
        (r"escal|扶梯", "escalator"),
        (r"elev|lift|电梯", "elevator"),
        (r"stair|楼梯|梯段", "stair"),
        (r"squat|蹲便|蹲坑", "squat_toilet"),
        (r"urinal|小便", "urinal"),
        (r"\bwc\b|toilet|water.?closet|坐便|马桶", "toilet"),
        (r"shower|淋浴", "shower"),
        (r"bath.?tub|^tub|浴缸|bath(?!room)", "bathtub"),
        (r"sink|basin|lav(atory)?\b|洗手|洗菜|水槽|台盆", "sink"),
        (r"stove|cooktop|hob\b|range\b|灶", "gas_stove"),
        (r"fridge|refrig|冰箱", "refrigerator"),
        (r"washing|washer|洗衣", "washing_machine"),
        (r"\ba/?c\b|aircon|air.?cond|split.?unit|空调", "air_conditioner"),
        (r"parking|car.?space|stall|车位", "parking_space"),
        (r"\btv\b|television|电视", "tv_cabinet"),
        (r"wardrobe|closet|衣柜", "wardrobe"),
        (r"bed(?!room)|床", "bed"),
        (r"sofa|couch|settee|沙发", "sofa"),
        (r"chair|stool|椅", "chair"),
        (r"table|desk|桌", "table"),
        (r"cabinet|cupboard|casework|counter|柜", "cabinet"),
    ],
    "layer": [
        (r"curt|幕墙", "curtain_wall"),
        (r"rail|guard|栏杆", "railing"),
        (r"wall|墙|^[as]-?wal", "wall"),
        (r"glaz|window|窗", "window"),
        (r"door|门", "door_single"),
        (r"strs|stair|楼梯", "stair"),
        (r"evtr|elev|lift|电梯", "elevator"),
        (r"area|room|space|zone|房间|面积", "room"),
    ],
}


def _need_cv2():
    try:
        import cv2  # noqa: F401
    except ImportError as exc:
        raise ImportError("Floor-plan labelling and detection need OpenCV: pip install opencv-python-headless") from exc
    import cv2

    return cv2


# ---------------------------------------------------------------- rules


def load_rules(path: Optional[str]) -> Dict[str, List[Tuple["re.Pattern", str]]]:
    """Default rules, with a user file's rules tried first."""
    rules = {k: list(v) for k, v in DEFAULT_RULES.items()}
    if path:
        with open(path, encoding="utf-8") as f:
            user = json.load(f)
        for k in ("block", "layer"):
            extra = [tuple(r) for r in user.get(k, [])]
            bad = [c for _, c in extra if c is not None and c not in CLASSES]
            if bad:
                raise ValueError(f"Unknown class(es) {bad} in {path}; choose from {CLASSES} (or null to ignore).")
            rules[k] = extra + rules[k]
    return {k: [(re.compile(p, re.I), c) for p, c in v] for k, v in rules.items()}


def classify(block: Optional[str], layer: str, rules) -> Tuple[Optional[str], str]:
    """(class or None, what matched) for one top-level entity."""
    if block:
        for rx, cls in rules["block"]:
            if rx.search(block):
                return cls, f"block {block}"
    for rx, cls in rules["layer"]:
        if rx.search(layer or ""):
            return cls, f"layer {layer}"
    return None, ""


# ---------------------------------------------------------------- geometry


def _strokes(entity) -> Tuple[List[np.ndarray], List[np.ndarray], List[np.ndarray]]:
    """Flattened (lines, filled areas, text) of one top-level entity in drawing units, blocks expanded."""
    from ezdxf import disassemble

    lines, fills, text = [], [], []
    try:
        parts = list(disassemble.recursive_decompose([entity]))
    except Exception:
        parts = [entity]
    for p in parts:
        t = p.dxftype()
        if t in ("ATTDEF",):
            continue
        if t in ("TEXT", "MTEXT", "ATTRIB"):
            try:
                from ezdxf.addons import text2path

                for path in text2path.make_paths_from_entity(p):
                    for sub in path.sub_paths():
                        v = np.array([(q.x, q.y) for q in sub.flattening(distance=0.01 * (p.dxf.get("height", 1) or 1))])
                        if len(v) >= 2:
                            text.append(v)
            except Exception:
                pass
            continue
        try:
            prims = list(disassemble.to_primitives([p]))
        except Exception:
            continue
        solid = t in ("SOLID", "TRACE") or (t == "HATCH" and bool(p.dxf.get("solid_fill", 0)))
        for prim in prims:
            try:
                v = np.array([(q.x, q.y) for q in prim.vertices()])
            except Exception:
                continue
            if len(v) >= 2:
                (fills if solid else lines).append(v)
    return lines, fills, text


def _units(ds_meta: Dict[str, Any], extents: Tuple[float, float, float, float], warn) -> float:
    unit_m = ds_meta.get("unit_in_metres")
    if unit_m:
        return float(unit_m)
    size = max(extents[2] - extents[0], extents[3] - extents[1])
    guess = 0.001 if size > 2000 else 1.0
    warn(f"The drawing does not declare units; assumed {'millimetres' if guess == 0.001 else 'metres'} "
         f"from its size ({size:.0f} units across). Pass --units to override.")
    return guess


def _clip(poly: np.ndarray, x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    """Sutherland-Hodgman clip of a polygon to a rectangle."""
    def cut(pts, inside, inter):
        out = []
        for i in range(len(pts)):
            a, b = pts[i - 1], pts[i]
            if inside(b):
                if not inside(a):
                    out.append(inter(a, b))
                out.append(b)
            elif inside(a):
                out.append(inter(a, b))
        return out

    def ix(a, b, x):
        t = (x - a[0]) / (b[0] - a[0])
        return (x, a[1] + t * (b[1] - a[1]))

    def iy(a, b, y):
        t = (y - a[1]) / (b[1] - a[1])
        return (a[0] + t * (b[0] - a[0]), y)

    pts = [tuple(p) for p in poly]
    for inside, inter in ((lambda p: p[0] >= x0, lambda a, b: ix(a, b, x0)),
                          (lambda p: p[0] <= x1, lambda a, b: ix(a, b, x1)),
                          (lambda p: p[1] >= y0, lambda a, b: iy(a, b, y0)),
                          (lambda p: p[1] <= y1, lambda a, b: iy(a, b, y1))):
        if not pts:
            break
        pts = cut(pts, inside, inter)
    return np.array(pts, dtype=np.float32).reshape(-1, 2)


def _bridge(outer: np.ndarray, holes: List[np.ndarray]) -> np.ndarray:
    """One polygon for a shape with holes: each hole is joined to the outline by a zero-width cut, so filling the
    polygon (cv2.fillPoly, as YOLO-seg does) leaves the hole empty. A wall ring around a room stays a ring."""
    poly = outer
    for h in sorted(holes, key=lambda h: -len(h)):
        d = ((poly[:, None, :] - h[None, :, :]) ** 2).sum(-1)
        i, j = np.unravel_index(int(d.argmin()), d.shape)
        poly = np.concatenate([poly[:i + 1], h[j:], h[:j + 1], poly[i:]])
    return poly


def piece_polygons(mask: np.ndarray) -> List[np.ndarray]:
    """Wall-like strokes -> one filled polygon per connected piece, holes kept (same rule as the FloorPlanCAD
    conversion in the floorplans kit)."""
    cv2 = _need_cv2()
    m = (mask > 0).astype(np.uint8)
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (CLOSE_PX, CLOSE_PX))
    m = cv2.morphologyEx(np.pad(m, CLOSE_PX), cv2.MORPH_CLOSE, k)[CLOSE_PX:-CLOSE_PX, CLOSE_PX:-CLOSE_PX]
    m = cv2.dilate(m, np.ones((3, 3), np.uint8))
    cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    out = []
    if hier is None:
        return out
    hier = hier[0]
    for i, c in enumerate(cs):
        if hier[i][3] != -1 or cv2.contourArea(c) < MIN_AREA_PX:  # holes are handled with their outline
            continue
        holes = []
        j = hier[i][2]
        while j != -1:
            if cv2.contourArea(cs[j]) >= MIN_AREA_PX:
                holes.append(cv2.approxPolyDP(cs[j], 1.0, True).reshape(-1, 2).astype(np.float32))
            j = hier[j][0]
        o = cv2.approxPolyDP(c, 1.0, True).reshape(-1, 2).astype(np.float32)
        if len(o) >= 3:
            out.append(_bridge(o, [h for h in holes if len(h) >= 3]))
    return out


def _cluster(boxes: List[Tuple[float, float, float, float]], gap: float) -> List[List[int]]:
    """Group boxes that touch (within gap): loose lines and arcs of one door drawn without a block."""
    parent = list(range(len(boxes)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    order = sorted(range(len(boxes)), key=lambda i: boxes[i][0])
    for n, i in enumerate(order):
        a = boxes[i]
        for j in order[n + 1:]:
            b = boxes[j]
            if b[0] > a[2] + gap:
                break
            if b[1] <= a[3] + gap and a[1] <= b[3] + gap:
                parent[find(i)] = find(j)
    groups: Dict[int, List[int]] = defaultdict(list)
    for i in range(len(boxes)):
        groups[find(i)].append(i)
    return list(groups.values())


# ---------------------------------------------------------------- label a drawing


def _load_drawing(path: str, rules_path: Optional[str], px_per_m: float, units: Optional[float]) -> Dict[str, Any]:
    """Read a DXF/DWG, classify every top-level entity by rules, and flatten it to sheet pixels at px_per_m."""
    from .core import file_kind

    kind = file_kind(path)
    ds = Dataset(kind="dxf")
    if kind == "dwg":
        from .dxf import dwg_to_doc

        doc = dwg_to_doc(path, ds)
    elif kind == "dxf":
        import ezdxf
        from ezdxf import recover

        try:
            doc = ezdxf.readfile(path)
        except Exception:
            doc, _ = recover.readfile(path)
    else:
        raise ValueError("label works on DXF and DWG drawings (an IFC model has no drawn plan to label).")
    from .dxf import INSUNITS

    code = int(doc.header.get("$INSUNITS", 0) or 0)
    ds.meta["unit_in_metres"] = INSUNITS.get(code, (None, None))[1]
    rules = load_rules(rules_path)
    msp = doc.modelspace()
    hidden = {layer.dxf.name for layer in doc.layers if not layer.is_on() or layer.is_frozen()}

    items = []  # (cls or None, lines, fills, text, why)
    matched: Dict[str, Counter] = defaultdict(Counter)
    unmatched_blocks: Counter = Counter()
    for e in msp:
        layer = e.dxf.get("layer", "0")
        if layer in hidden or e.dxftype() in ("VIEWPORT", "POINT", "ATTDEF"):
            continue
        block = None
        if e.dxftype() == "INSERT":
            from .dxf import _dynamic_block_name

            block = e.dxf.get("name")
            if str(block).startswith("*"):
                block = _dynamic_block_name(e) or block
        cls, why = classify(block, layer, rules)
        lines, fills, text = _strokes(e)
        if not (lines or fills or text):
            continue
        if cls:
            matched[cls][why] += 1
        elif block:
            unmatched_blocks[block] += 1
        items.append((cls, lines, fills, text, why, block, e.dxf.get("handle"), layer))

    allpts = [v for it in items for group in it[1:4] for v in group]
    if not allpts:
        raise ValueError(f"{path} has nothing drawn in model space.")
    stack = np.concatenate(allpts)
    ext = (float(stack[:, 0].min()), float(stack[:, 1].min()), float(stack[:, 0].max()), float(stack[:, 1].max()))
    unit_m = units or _units(ds.meta, ext, ds.warn)
    s = px_per_m * unit_m  # px per drawing unit
    W, H = int(math.ceil((ext[2] - ext[0]) * s)) + 2, int(math.ceil((ext[3] - ext[1]) * s)) + 2
    if W * H > 60000 * 60000:
        raise ValueError(f"The drawing is {W} x {H} px at {px_per_m} px/m; check its units (--units).")

    def to_px(v: np.ndarray) -> np.ndarray:
        return np.stack([(v[:, 0] - ext[0]) * s + 1, (ext[3] - v[:, 1]) * s + 1], 1)

    px_items = [dict(cls=cls, lines=[to_px(v) for v in lines], fills=[to_px(v) for v in fills],
                     text=[to_px(v) for v in text], why=why, block=block, handle=handle, layer=layer)
                for cls, lines, fills, text, why, block, handle, layer in items]
    return dict(ds=ds, items=px_items, W=W, H=H, unit_m=unit_m, matched=matched, unmatched_blocks=unmatched_blocks)


def _render(items: List[Dict[str, Any]], x0: int, y0: int, w: int, h: int, ss: int = 2) -> Tuple[np.ndarray, int]:
    """Grey-ink raster of the sheet region (x0, y0, w, h), anti-aliased by supersampling. Returns (image, strokes)."""
    from PIL import Image, ImageDraw

    img = Image.new("L", (w * ss, h * ss), 255)
    dr = ImageDraw.Draw(img)
    drawn = 0
    x1, y1 = x0 + w, y0 + h

    def hits(arrs):
        return [a for a in arrs if a[:, 0].max() >= x0 and a[:, 0].min() <= x1 and a[:, 1].max() >= y0
                and a[:, 1].min() <= y1]

    for it in items:
        for a in hits(it["fills"]):
            dr.polygon([tuple(p) for p in (a - (x0, y0)) * ss], fill=0)
            drawn += 1
        for a in hits(it["lines"]) + hits(it["text"]):
            dr.line([tuple(p) for p in (a - (x0, y0)) * ss], fill=0, width=ss)
            drawn += 1
    if ss > 1:
        img = img.resize((w, h), Image.LANCZOS)
    return np.array(img), drawn




def label_drawing(path: str, out_dir: str, rules_path: Optional[str] = None, px_per_m: float = PX_PER_M,
                  tile_px: int = TILE_PX, units: Optional[float] = None, keep_empty: bool = False,
                  supersample: int = 2) -> Dict[str, Any]:
    """Render a DXF/DWG floor plan into labelled YOLO-seg tiles under out_dir/{images,labels}.

    Returns a report: tiles written, instances per class, which blocks and layers matched which class, and the most
    common blocks that matched nothing (unlabelled symbols are drawn but not labelled, which teaches the model that
    they are background: extend the rules until the unmatched list holds no real elements).
    """
    cv2 = _need_cv2()
    from PIL import Image, ImageDraw

    d = _load_drawing(path, rules_path, px_per_m, units)
    ds, W, H, unit_m = d["ds"], d["W"], d["H"], d["unit_m"]
    matched, unmatched_blocks = d["matched"], d["unmatched_blocks"]
    items = [(it["cls"], it["lines"], it["fills"], it["text"], it["why"]) for it in d["items"]]

    # instances in sheet pixels: (cls, [line arrays px], [fill arrays px])
    inst: List[Tuple[Optional[str], List[np.ndarray], List[np.ndarray], List[np.ndarray]]] = []
    loose: Dict[str, List[int]] = defaultdict(list)
    for cls, lines, fills, text, why in items:
        rec = (cls, lines, fills, text)
        inst.append(rec)
        if cls and cls not in PIECES and cls not in SHAPES and why.startswith("layer"):
            loose[cls].append(len(inst) - 1)
    # loose entities on a door/window/stair layer: one instance per touching cluster
    groups: List[Tuple[str, List[int]]] = []
    grouped = set()
    for cls, idx in loose.items():
        boxes = []
        for i in idx:
            pts = np.concatenate(inst[i][1] + inst[i][2]) if (inst[i][1] or inst[i][2]) else np.zeros((1, 2))
            boxes.append((pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max()))
        for g in _cluster(boxes, gap=2.0):
            groups.append((cls, [idx[k] for k in g]))
            grouped.update(idx[k] for k in g)
    things = [(c, [i]) for i, (c, *_rest) in enumerate(inst)
              if c and c not in PIECES and c not in SHAPES and i not in grouped] + groups
    shapes = []  # (cls, closed outline in sheet px)
    for c, lines, fills, _t in inst:
        if c in SHAPES:
            for a in lines + fills:
                if len(a) >= 4 and np.hypot(*(a[0] - a[-1])) <= 2.0:
                    shapes.append((c, a))

    names = {c: i for i, c in enumerate(CLASSES)}
    stem = os.path.splitext(os.path.basename(path))[0]
    os.makedirs(os.path.join(out_dir, "images"), exist_ok=True)
    os.makedirs(os.path.join(out_dir, "labels"), exist_ok=True)
    counts: Counter = Counter()
    tiles = 0
    ss = max(1, int(supersample))
    for ty in range(0, H, tile_px):
        for tx in range(0, W, tile_px):
            x0, y0, x1, y1 = tx, ty, tx + tile_px, ty + tile_px

            def hits(arrs):
                return [a for a in arrs if a[:, 0].max() >= x0 and a[:, 0].min() <= x1
                        and a[:, 1].max() >= y0 and a[:, 1].min() <= y1]

            img = Image.new("L", (tile_px * ss, tile_px * ss), 255)
            dr = ImageDraw.Draw(img)
            drawn = 0
            for _cls, lines, fills, text in inst:
                for a in hits(fills):
                    dr.polygon([tuple(p) for p in (a - (x0, y0)) * ss], fill=0)
                    drawn += 1
                for a in hits(lines) + hits(text):
                    dr.line([tuple(p) for p in (a - (x0, y0)) * ss], fill=0, width=ss)
                    drawn += 1
            if not drawn:
                continue
            labels = []
            for cls, ids in things:
                pts = np.concatenate([a for i in ids for a in inst[i][1] + inst[i][2]] or [np.zeros((0, 2))])
                if len(pts) < 3:
                    continue
                if pts[:, 0].max() < x0 or pts[:, 0].min() > x1 or pts[:, 1].max() < y0 or pts[:, 1].min() > y1:
                    continue
                hull = cv2.convexHull(pts.astype(np.float32)).reshape(-1, 2)
                if len(hull) < 3 or cv2.contourArea(hull) < MIN_AREA_PX:
                    bx0, by0 = pts.min(0) - 1
                    bx1, by1 = pts.max(0) + 1
                    hull = np.array([[bx0, by0], [bx1, by0], [bx1, by1], [bx0, by1]], np.float32)
                poly = _clip(hull, x0, y0, x1 - 1, y1 - 1)
                if len(poly) >= 3 and cv2.contourArea(poly) >= MIN_AREA_PX:
                    labels.append((cls, poly - (x0, y0)))
            for cls, a in shapes:
                if a[:, 0].max() < x0 or a[:, 0].min() > x1 or a[:, 1].max() < y0 or a[:, 1].min() > y1:
                    continue
                poly = _clip(a.astype(np.float32), x0, y0, x1 - 1, y1 - 1)
                if len(poly) >= 3 and abs(cv2.contourArea(poly)) >= MIN_AREA_PX:
                    labels.append((cls, poly - (x0, y0)))
            for cls in PIECES:
                m = Image.new("L", (tile_px, tile_px), 0)
                md = ImageDraw.Draw(m)
                any_ = False
                for c, lines, fills, _t in inst:
                    if c != cls:
                        continue
                    for a in hits(fills):
                        md.polygon([tuple(p) for p in a - (x0, y0)], fill=255)
                        any_ = True
                    for a in hits(lines):
                        md.line([tuple(p) for p in a - (x0, y0)], fill=255, width=1)
                        any_ = True
                if any_:
                    labels += [(cls, p) for p in piece_polygons(np.array(m))]
            if not labels and not keep_empty:
                continue
            if ss > 1:
                img = img.resize((tile_px, tile_px), Image.LANCZOS)
            name = f"{stem}_{ty // tile_px:03d}_{tx // tile_px:03d}"
            img.save(os.path.join(out_dir, "images", name + ".png"), optimize=True)
            with open(os.path.join(out_dir, "labels", name + ".txt"), "w") as f:
                for cls, p in labels:
                    p = p.clip(0, tile_px - 1) / tile_px
                    f.write(f"{names[cls]} " + " ".join(f"{v:.5f}" for v in p.reshape(-1)) + "\n")
                    counts[cls] += 1
            tiles += 1

    yaml_path = os.path.join(out_dir, "dataset.yaml")
    with open(yaml_path, "w", encoding="utf-8") as f:
        f.write(f"path: {os.path.abspath(out_dir)}\ntrain: images\nval: images\nnames:\n")
        f.writelines(f"  {i}: {c}\n" for i, c in enumerate(CLASSES))
    blocks_total = sum(1 for it in items if it[4].startswith("block")) + sum(unmatched_blocks.values())
    report = {
        "source": os.path.basename(path), "tiles": tiles, "px_per_m": px_per_m, "unit_in_metres": unit_m,
        "sheet_px": [W, H], "instances": dict(counts.most_common()),
        "matched": {c: dict(v.most_common(10)) for c, v in sorted(matched.items())},
        "unmatched_blocks": dict(unmatched_blocks.most_common(25)),
        "block_coverage": round(1 - sum(unmatched_blocks.values()) / blocks_total, 3) if blocks_total else None,
        "warnings": ds.warnings,
    }
    with open(os.path.join(out_dir, f"{stem}.labels.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    return report


# ---------------------------------------------------------------- read a plan image


def _load_image(path: str, page: int = 0, dpi: int = 150) -> Tuple[np.ndarray, Optional[float]]:
    """Grayscale image, and its dpi when known (PDF pages are rendered at dpi)."""
    if path.lower().endswith(".pdf"):
        try:
            import fitz  # pymupdf
        except ImportError as exc:
            raise ImportError("PDF input needs pymupdf: pip install pymupdf") from exc
        doc = fitz.open(path)
        pix = doc[page].get_pixmap(dpi=dpi, colorspace=fitz.csGRAY)
        return np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width).copy(), float(dpi)
    from PIL import Image

    im = Image.open(path)
    d = im.info.get("dpi")
    if im.mode in ("RGBA", "LA"):
        bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
        im = Image.alpha_composite(bg, im.convert("RGBA"))
    return np.array(im.convert("L")), (float(d[0]) if d else None)


def _nms(boxes: np.ndarray, scores: np.ndarray, iou: float) -> List[int]:
    order = scores.argsort()[::-1]
    keep = []
    while len(order):
        i = order[0]
        keep.append(int(i))
        xx0 = np.maximum(boxes[i, 0], boxes[order[1:], 0])
        yy0 = np.maximum(boxes[i, 1], boxes[order[1:], 1])
        xx1 = np.minimum(boxes[i, 2], boxes[order[1:], 2])
        yy1 = np.minimum(boxes[i, 3], boxes[order[1:], 3])
        inter = np.clip(xx1 - xx0, 0, None) * np.clip(yy1 - yy0, 0, None)
        area = lambda b: (b[..., 2] - b[..., 0]) * (b[..., 3] - b[..., 1])
        ov = inter / (area(boxes[i]) + area(boxes[order[1:]]) - inter + 1e-9)
        order = order[1:][ov < iou]
    return keep


def _detect_tiles(net, gray: np.ndarray, kw: Dict[str, Any], tta: bool = False):
    """Overlapping 1000 px tiles; detections cut by an inner tile edge are dropped (a neighbour sees them whole).
    tta adds a mirrored pass per tile. Returns (boxes xyxy, scores, class ids, polygons) in image pixels."""
    import cv2

    H, W = gray.shape
    tile, stride = TILE_PX, int(TILE_PX * 0.8)
    ys = list(range(0, max(1, H - tile) + 1, stride)) or [0]
    xs = list(range(0, max(1, W - tile) + 1, stride)) or [0]
    if ys[-1] + tile < H:
        ys.append(H - tile)
    if xs[-1] + tile < W:
        xs.append(W - tile)
    rgb = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
    boxes, scores, classes, polys = [], [], [], []
    for y in ys:
        for x in xs:
            y, x = max(0, y), max(0, x)
            crop = rgb[y:y + tile, x:x + tile]
            if crop.size == 0 or crop.min() > 200:  # blank paper
                continue
            cw = crop.shape[1]
            for flip in ((False, True) if tta else (False,)):
                r = net.predict(np.ascontiguousarray(crop[:, ::-1]) if flip else crop, **kw)[0]
                if r.boxes is None or not len(r.boxes):
                    continue
                b = r.boxes.xyxy.cpu().numpy().copy()
                xy = list(r.masks.xy) if r.masks is not None else [None] * len(b)
                if flip:
                    b[:, [0, 2]] = cw - b[:, [2, 0]]
                    xy = [None if p is None else np.stack([cw - p[:, 0], p[:, 1]], 1) for p in xy]
                b += [x, y, x, y]
                for k in range(len(b)):
                    bx = b[k]
                    edge = (bx[0] <= x + 2 and x > 0) or (bx[1] <= y + 2 and y > 0) or \
                           (bx[2] >= x + tile - 2 and x + tile < W) or (bx[3] >= y + tile - 2 and y + tile < H)
                    if edge:
                        continue
                    boxes.append(bx)
                    scores.append(float(r.boxes.conf[k]))
                    classes.append(int(r.boxes.cls[k]))
                    polys.append(None if xy[k] is None else xy[k] + [x, y])
    return boxes, scores, classes, polys


def detect_image(path: str, model: str, px_per_m: Optional[float] = None, scale: Optional[float] = None,
                 dpi: Optional[float] = None, conf: float = 0.25, page: int = 0, imgsz: int = 1024,
                 device: Optional[str] = None, tta: bool = False) -> Dataset:
    """Run a floor-plan segmentation model over a plan image, tile by tile, and return a Dataset.

    Scale: give px_per_m directly, or the drawing scale (e.g. 100 for 1:100) together with the image's dpi (read
    from the file when it carries one; PDFs are rendered at 150 dpi). With a scale the image is resized to the
    model's 50 px/m and areas come out in m2; without one it is read as is and areas stay in pixels.
    """
    cv2 = _need_cv2()
    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise ImportError("detect needs Ultralytics (AGPL-3.0): pip install ultralytics") from exc

    gray, file_dpi = _load_image(path, page=page)
    ds = Dataset(kind="image")
    dpi = dpi or file_dpi
    if px_per_m is None and scale:
        if not dpi:
            raise ValueError("The image does not record its dpi; pass --dpi with --scale, or pass --px-per-m.")
        px_per_m = dpi / 0.0254 / scale
    resize = (PX_PER_M / px_per_m) if px_per_m else 1.0
    if not px_per_m:
        ds.warn("No scale given: the plan was read at its own resolution and areas are in pixels. The model was "
                "trained at 50 px per metre; pass --scale and --dpi (or --px-per-m) for better results and m2.")
    net = YOLO(model)
    names = net.names
    kw = dict(imgsz=imgsz, conf=conf, verbose=False, retina_masks=True)
    if device:
        kw["device"] = device

    if not px_per_m:
        # No scale given. At the wrong scale the model misses most doors, so probe a ladder of scales, keep the one
        # where doors are found most confidently, measure them there, then re-read at the model's 50 px/m.
        best: Tuple[float, List[float]] = (0.0, [])
        top = min(1.0, 4000 / max(gray.shape))
        for f in (top, top * 0.7, top * 0.5, top * 0.35, top * 0.25):
            if max(gray.shape) * f < 600:
                break
            probe = gray if f == 1.0 else cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
            bx, sc, cl, _p = _detect_tiles(net, probe, dict(kw, conf=max(conf, 0.3)), tta=False)
            found = [(max(b[2] - b[0], b[3] - b[1]) / f, s) for b, s, c in zip(bx, sc, cl) if "door" in str(names[c])]
            strength = sum(s for _, s in found)
            if strength > best[0]:
                best = (strength, [d for d, _ in found])
        doors = best[1]
        est = float(np.median(doors)) / DOOR_M if len(doors) >= 3 else None
        if est and not 0.1 <= PX_PER_M / est <= 4.0:   # an implausible rescale: trust nothing
            ds.warn(f"Scale estimate from doors ({est:.0f} px/m) is implausible and was ignored.")
            doors = []
        if len(doors) >= 3:
            px_per_m = float(np.median(doors)) / DOOR_M
            ds.meta["scale_source"] = f"estimated from {len(doors)} doors (median {np.median(doors):.0f} px = {DOOR_M} m)"
            ds.warnings = [w for w in ds.warnings if not w.startswith("No scale given")]
            ds.warn(f"No scale given: estimated {px_per_m:.1f} px/m from {len(doors)} doors. Pass --scale and --dpi "
                    "(or --px-per-m) when the plan has a known scale.")
        resize = (PX_PER_M / px_per_m) if px_per_m else 1.0
    if abs(resize - 1) > 0.02:
        gray = cv2.resize(gray, None, fx=resize, fy=resize, interpolation=cv2.INTER_AREA if resize < 1 else cv2.INTER_CUBIC)
    H, W = gray.shape
    boxes, scores, classes, polys = _detect_tiles(net, gray, kw, tta=tta)
    keep: List[int] = []
    if boxes:
        B, S, C = np.array(boxes), np.array(scores), np.array(classes)
        for c in set(classes):
            idx = np.nonzero(C == c)[0]
            keep += [int(idx[i]) for i in _nms(B[idx], S[idx], 0.5)]
    m_per_px = (1.0 / PX_PER_M) if px_per_m else None
    for n, i in enumerate(sorted(keep, key=lambda i: (classes[i], boxes[i][1], boxes[i][0]))):
        cls = names[classes[i]]
        x0, y0, x1, y1 = (float(v) for v in boxes[i])
        p = polys[i]
        area_px = float(abs(cv2.contourArea(p.astype(np.float32)))) if p is not None and len(p) >= 3 else (x1 - x0) * (y1 - y0)
        perim_px = float(cv2.arcLength(p.astype(np.float32), True)) if p is not None and len(p) >= 3 else 2 * ((x1 - x0) + (y1 - y0))
        rec: Dict[str, Any] = {
            "id": f"E{n + 1}", "class": cls, "group": COARSE.get(cls, cls), "confidence": round(scores[i], 3),
            "x_px": round(x0 / resize, 1), "y_px": round(y0 / resize, 1),
            "width_px": round((x1 - x0) / resize, 1), "height_px": round((y1 - y0) / resize, 1),
            "area_px": round(area_px / resize ** 2, 1),
        }
        if m_per_px:
            rec["width_m"] = round((x1 - x0) * m_per_px, 3)
            rec["height_m"] = round((y1 - y0) * m_per_px, 3)
            rec["area_m2"] = round(area_px * m_per_px ** 2, 3)
            if cls in PIECES:
                # a long thin polygon's perimeter is about twice its centre-line length
                rec["length_m_approx"] = round(perim_px * m_per_px / 2, 2)
        if p is not None:
            rec["polygon_px"] = [[round(float(a) / resize, 1), round(float(b) / resize, 1)] for a, b in p]
        ds.records.append(rec)

    rows: Dict[str, Dict[str, Any]] = {}
    for r in ds.records:
        row = rows.setdefault(r["class"], {"class": r["class"], "group": r["group"], "count": 0,
                                           "mean_confidence": 0.0, "area": 0.0, "length_m_approx": 0.0})
        row["count"] += 1
        row["mean_confidence"] += r["confidence"]
        row["area"] += r.get("area_m2", r["area_px"])
        row["length_m_approx"] += r.get("length_m_approx", 0.0)
    for row in rows.values():
        row["mean_confidence"] = round(row["mean_confidence"] / row["count"], 3)
        row["area"] = round(row["area"], 3)
        row["length_m_approx"] = round(row["length_m_approx"], 2) or None
        row["area_unit"] = "m2" if m_per_px else "px"
    ds.tables["element_counts"] = sorted(rows.values(), key=lambda r: (r["group"], -r["count"]))
    ds.meta.update(source_kind="plan image", model=os.path.basename(model), image_px=[int(W / resize), int(H / resize)],
                   px_per_m=px_per_m, confidence_threshold=conf, detections=len(ds.records),
                   note="Detections from a vision model: counts and areas are estimates, check them against the plan.")
    return ds


# ---------------------------------------------------------------- read a CAD drawing: names where they speak, model where not


def _box(it: Dict[str, Any]) -> Optional[np.ndarray]:
    arrs = it["lines"] + it["fills"]
    if not arrs:
        return None
    p = np.concatenate(arrs)
    return np.array([p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()])


def _iou_matrix(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    x0 = np.maximum(a[:, None, 0], b[None, :, 0]); y0 = np.maximum(a[:, None, 1], b[None, :, 1])
    x1 = np.minimum(a[:, None, 2], b[None, :, 2]); y1 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.clip(x1 - x0, 0, None) * np.clip(y1 - y0, 0, None)
    area = lambda q: np.clip(q[:, 2] - q[:, 0], 1, None) * np.clip(q[:, 3] - q[:, 1], 1, None)
    return inter / (area(a)[:, None] + area(b)[None, :] - inter + 1e-9)


def vote_blocks(items: List[Dict[str, Any]], det_boxes: np.ndarray, det_scores: np.ndarray, det_classes: List[str],
                min_iou: float = 0.3, min_agree: float = 0.6, min_seen: float = 0.3):
    """Give every block insert the model's best overlapping detection, then decide per block DEFINITION.

    All inserts of one block are the same symbol, so their votes pool: a block placed 40 times gets 40 votes and one
    misread insert cannot flip it. A block's class is its name rule when the name says it (DOOR-900), else the model's
    majority when the model saw at least min_seen of its inserts and min_agree of the vote weight agrees.
    Returns (per-insert assignments, per-block table, set of detection indices used by inserts).
    """
    inserts = [(k, it, _box(it)) for k, it in enumerate(items) if it.get("block") and _box(it) is not None]
    assign: Dict[int, Tuple[str, float]] = {}
    used = set()
    if inserts and len(det_boxes):
        B = np.stack([b for _, _, b in inserts])
        iou = _iou_matrix(B, det_boxes)
        for r, (k, _it, _b) in enumerate(inserts):
            j = int(np.argmax(iou[r] * det_scores))
            if iou[r, j] >= min_iou:
                assign[k] = (det_classes[j], float(det_scores[j]))
                used.add(j)
    per: Dict[str, Dict[str, Any]] = {}
    for k, it, _b in inserts:
        row = per.setdefault(it["block"], {"block": it["block"], "inserts": 0, "seen_by_model": 0,
                                           "_votes": Counter(), "name_class": None, "layer": it["layer"]})
        row["inserts"] += 1
        if it["cls"] and it["why"].startswith("block"):
            row["name_class"] = it["cls"]
        elif it["cls"] and not row["name_class"]:
            row["layer_class"] = it["cls"]
        if k in assign:
            row["seen_by_model"] += 1
            row["_votes"][assign[k][0]] += assign[k][1]
    table = []
    for row in per.values():
        votes = row.pop("_votes")
        total = sum(votes.values())
        model_cls, w = (votes.most_common(1)[0] if votes else (None, 0.0))
        row["model_class"] = model_cls
        row["model_agreement"] = round(w / total, 3) if total else None
        confident = model_cls and row["seen_by_model"] / row["inserts"] >= min_seen and w / total >= min_agree
        if row["name_class"]:
            row["class"], row["class_source"] = row["name_class"], "block name"
        elif confident:
            row["class"], row["class_source"] = model_cls, "model vote"
        elif row.get("layer_class"):
            row["class"], row["class_source"] = row["layer_class"], "layer name"
        else:
            row["class"], row["class_source"] = None, "unresolved"
        row["conflict"] = bool(row["name_class"] and confident and model_cls != row["name_class"])
        table.append(row)
    table.sort(key=lambda r: (-r["inserts"], str(r["block"])))
    return assign, table, used


def detect_drawing(path: str, model: str, conf: float = 0.25, imgsz: int = 1024, device: Optional[str] = None,
                   tta: bool = False, rules_path: Optional[str] = None, units: Optional[float] = None) -> Dataset:
    """A DXF/DWG read both ways: block and layer names where they say what an element is, the floor-plan model where
    they do not (anonymous or project-specific block names), pooled per block definition. Walls, rooms and other
    elements that are not blocks come from the model. Blocks whose name and model disagree are listed for review."""
    _need_cv2()
    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise ImportError("detect needs Ultralytics (AGPL-3.0): pip install ultralytics") from exc

    d = _load_drawing(path, rules_path, PX_PER_M, units)
    ds = Dataset(kind="image")
    ds.warnings = list(d["ds"].warnings)
    W, H = d["W"], d["H"]
    if W * H > 20000 * 20000:
        raise ValueError(f"The drawing renders to {W} x {H} px at 50 px/m; check its units (--units).")
    gray, _ = _render(d["items"], 0, 0, W, H, ss=2 if W * H <= 8000 * 8000 else 1)
    net = YOLO(model)
    names = net.names
    kw = dict(imgsz=imgsz, conf=conf, verbose=False, retina_masks=True)
    if device:
        kw["device"] = device
    boxes, scores, classes, polys = _detect_tiles(net, gray, kw, tta=tta)
    keep: List[int] = []
    if boxes:
        Bx, S, C = np.array(boxes), np.array(scores), np.array(classes)
        for c in set(classes):
            idx = np.nonzero(C == c)[0]
            keep += [int(idx[i]) for i in _nms(Bx[idx], S[idx], 0.5)]
    det_boxes = np.array([boxes[i] for i in keep]).reshape(-1, 4)
    det_scores = np.array([scores[i] for i in keep])
    det_cls = [str(names[classes[i]]) for i in keep]
    det_polys = [polys[i] for i in keep]
    assign, table, used = vote_blocks(d["items"], det_boxes, det_scores, det_cls)
    block_class = {r["block"]: (r["class"], r["class_source"]) for r in table}

    m = 1.0 / PX_PER_M
    n = 0
    for k, it in enumerate(d["items"]):
        if not it.get("block"):
            continue
        b = _box(it)
        if b is None:
            continue
        cls, src = block_class.get(it["block"], (None, "unresolved"))
        n += 1
        ds.records.append({"id": it["handle"] or f"B{n}", "source": "block insert", "block": it["block"],
                           "layer": it["layer"], "class": cls, "group": COARSE.get(cls) if cls else None,
                           "class_source": src, "model_class": assign.get(k, (None, None))[0],
                           "confidence": round(assign[k][1], 3) if k in assign else None,
                           "x_m": round(float(b[0]) * m, 3), "y_m": round(float(b[1]) * m, 3),
                           "width_m": round(float(b[2] - b[0]) * m, 3), "height_m": round(float(b[3] - b[1]) * m, 3)})
    for j in range(len(det_boxes)):
        if j in used:
            continue
        cls = det_cls[j]
        x0, y0, x1, y1 = (float(v) for v in det_boxes[j])
        p = det_polys[j]
        import cv2

        area = float(abs(cv2.contourArea(p.astype(np.float32)))) if p is not None and len(p) >= 3 else (x1 - x0) * (y1 - y0)
        rec = {"id": f"M{j + 1}", "source": "model", "block": None, "layer": None, "class": cls,
               "group": COARSE.get(cls, cls), "class_source": "model", "model_class": cls,
               "confidence": round(float(det_scores[j]), 3), "x_m": round(x0 * m, 3), "y_m": round(y0 * m, 3),
               "width_m": round((x1 - x0) * m, 3), "height_m": round((y1 - y0) * m, 3), "area_m2": round(area * m * m, 3)}
        if cls in PIECES and p is not None and len(p) >= 3:
            rec["length_m_approx"] = round(float(cv2.arcLength(p.astype(np.float32), True)) * m / 2, 2)
        ds.records.append(rec)

    counts: Dict[str, Dict[str, Any]] = {}
    for r in ds.records:
        if not r["class"]:
            continue
        row = counts.setdefault(r["class"], {"class": r["class"], "group": r["group"], "count": 0, "from_block_names": 0,
                                             "from_model_votes": 0, "from_model_only": 0, "length_m_approx": 0.0})
        row["count"] += 1
        key = {"block name": "from_block_names", "layer name": "from_block_names", "model vote": "from_model_votes",
               "model": "from_model_only"}.get(r["class_source"])
        if key:
            row[key] += 1
        row["length_m_approx"] += r.get("length_m_approx") or 0.0
    for row in counts.values():
        row["length_m_approx"] = round(row["length_m_approx"], 2) or None
    ds.tables["element_counts"] = sorted(counts.values(), key=lambda r: (str(r["group"]), -r["count"]))
    ds.tables["block_classes"] = table
    conflicts = [r for r in table if r["conflict"]]
    if conflicts:
        ds.tables["name_model_conflicts"] = conflicts
        ds.warn(f"{len(conflicts)} block(s) are named as one element but look like another to the model; "
                "see name_model_conflicts.")
    unresolved = sum(r["inserts"] for r in table if r["class"] is None)
    ds.meta.update(source_kind="CAD drawing (names + model)", model=os.path.basename(model), sheet_px=[W, H],
                   px_per_m=PX_PER_M, unit_in_metres=d["unit_m"], detections=len(det_boxes),
                   blocks=len(table), block_inserts=sum(r["inserts"] for r in table),
                   block_inserts_unresolved=unresolved, confidence_threshold=conf,
                   note="Block classes from names are exact; model votes and model-only elements are estimates.")
    return ds
