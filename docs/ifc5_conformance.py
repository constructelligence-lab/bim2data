#!/usr/bin/env python3
"""Read every IFC5 (.ifcx) example in buildingSMART's IFC5-development repository with bim2data and write
docs/IFC5-CONFORMANCE.md.

    git clone --depth 1 https://github.com/buildingSMART/IFC5-development
    python docs/ifc5_conformance.py IFC5-development/examples

The examples are not copied into this repository (that repository has no licence); only the results are.
For each file: does it read, how long it takes, elements and classes found, meshes measured, graph size and
warnings. Where the example ships the same model as IFC (STEP), the two reads are compared: every GlobalId,
class and storey must match.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from bim2data import __version__  # noqa: E402
from bim2data.core import read  # noqa: E402
from bim2data.graph import summary  # noqa: E402


# IFC5 examples written to stack on another example: the domestic hot water model reuses Hello Wall's storey node
# (its boiler's parent is Hello Wall's storey UUID), so it is compared as a layer on Hello Wall.
TWIN_BASE = {"Domestic Hot Water/domestic-hot-water.ifcx": "Hello Wall/hello-wall.ifcx"}


def _same_name(x, y):
    # exporters turn the IFC name into the IFC5 child key with spaces as underscores, when there is no Name property
    return (x or "").replace("_", " ") == (y or "").replace("_", " ")


def compare(ifcx_ds, ifc_path):
    ifc = read(ifc_path, geometry=False, svg=False)
    a = {r["id"]: r for r in ifcx_ds.records}
    b = {r["id"]: r for r in ifc.records}
    common = set(a) & set(b)
    cls = sum(a[i]["ifc_class"] == b[i]["ifc_class"] for i in common)
    st = sum(_same_name(a[i].get("storey"), b[i].get("storey")) for i in common)
    diffs = Counter(f"{a[i]['ifc_class']} in IFC5, {b[i]['ifc_class']} in IFC" for i in common if a[i]["ifc_class"] != b[i]["ifc_class"])
    missing = Counter(f"{b[i]['ifc_class']} {b[i]['name']}" for i in set(b) - set(a))
    return {"ifc_elements": len(b), "ids_matched": len(common), "class_match": cls, "storey_match": st,
            "only_ifcx": len(set(a) - set(b)), "only_ifc": len(set(b) - set(a)),
            "notes": [f"{n}x {k}" for k, n in diffs.items()] + [f"{n}x {k} only in the IFC file" for k, n in missing.items()]}


def content(path):
    """What a file holds when it has no IFC classes: geometry, alignment, points, coordinate systems."""
    import json

    with open(path, encoding="utf-8") as f:
        data = json.load(f).get("data", [])
    c = Counter()
    for n in data:
        for k in (n.get("attributes") or {}):
            if k == "usd::usdgeom::mesh":
                c["meshes"] += 1
            elif k == "usd::usdgeom::basiscurves":
                c["curves"] += 1
            elif k.startswith("bsi::ifc::alignment"):
                c["alignment segments"] += 1
            elif k == "bsi::ifc::linearreference":
                c["linear references"] += 1
            elif k.startswith(("points::", "pcd::")):
                c["point clouds"] += 1
            elif k.startswith("epsg"):
                c["coordinate systems"] += 1
            elif k.startswith(("bsi::ifc::prop::", "bsi::ifc-")):
                c["property values"] += 1
    return ", ".join(f"{v:,} {k}" for k, v in c.most_common()) or "no attributes bim2data reads"


def as_overlay(path, bases):
    """Read an overlay on top of the base model it was written for (the same folder, or its parent)."""
    import json

    here = os.path.dirname(path)
    cands = [b for b in bases if os.path.dirname(b) in (here, os.path.dirname(here)) and b != path]
    if not cands:
        return None
    base = max(cands, key=lambda b: bases[b])
    before = {r["id"]: json.dumps(r, sort_keys=True, default=str) for r in read(base, geometry=False, svg=False).records}
    ds = read(base, geometry=False, svg=False, layers=[path])
    after = {r["id"]: json.dumps(r, sort_keys=True, default=str) for r in ds.records}
    changed = sum(1 for k in after if k in before and after[k] != before[k])
    return {"base": os.path.basename(base), "elements": len(ds.records), "changed": changed,
            "added": len(set(after) - set(before)), "removed": len(set(before) - set(after))}


def main(root: str, out: str) -> int:
    files = sorted(os.path.join(d, f) for d, _, fs in os.walk(root) for f in fs if f.endswith(".ifcx"))
    rows = []
    for p in files:
        rel = os.path.relpath(p, root)
        row = {"file": rel, "mb": os.path.getsize(p) / 1e6}
        t = time.time()
        try:
            ds = read(p, geometry=True, svg=False)
            row.update(ok=True, seconds=time.time() - t, elements=len(ds.records),
                       classes=Counter(r["ifc_class"] for r in ds.records), meshes=len(ds.meshes),
                       measured=sum(1 for r in ds.records if (r.get("geometry") or {}).get("volume_m3") is not None),
                       graph=summary(ds), layers=len(ds.meta.get("layers") or []),
                       warnings=[w for w in ds.warnings if not w.startswith("IFC5 is an alpha")])
            twin = p[:-1]  # foo.ifcx -> foo.ifc
            if os.path.exists(twin):
                base = TWIN_BASE.get(rel.replace(os.sep, "/"))
                if base:
                    tds = read(os.path.join(root, base), geometry=False, svg=False, layers=[p])
                    tds.records = [r for r in tds.records if r["id"] in {x["id"] for x in ds.records}]
                    row["twin"] = compare(tds, twin)
                    row["twin"]["notes"].insert(0, f"read as a layer on {os.path.basename(base)}")
                else:
                    row["twin"] = compare(ds, twin)
        except Exception as exc:  # report, never stop the run
            row.update(ok=False, seconds=time.time() - t, error=f"{type(exc).__name__}: {exc}"[:200])
        rows.append(row)
        print(f"{'ok ' if row['ok'] else 'ERR'} {row['seconds']:6.1f}s {rel}", flush=True)

    bases = {os.path.join(root, r["file"]): r["elements"] for r in rows if r.get("elements")}
    for r in rows:
        if r["ok"] and not r.get("elements"):
            p = os.path.join(root, r["file"])
            r["content"] = content(p)
            try:
                r["overlay"] = as_overlay(p, bases)
            except Exception as exc:
                r["overlay_error"] = f"{type(exc).__name__}: {exc}"[:160]

    try:
        upstream = subprocess.run(["git", "-C", root, "log", "-1", "--format=%h %cs"], capture_output=True, text=True).stdout.strip()
    except Exception:
        upstream = "unknown"
    ok = sum(r["ok"] for r in rows)
    with_el = [r for r in rows if r.get("elements")]
    twins = [r for r in rows if "twin" in r]
    L = ["# IFC5 (IFCX) conformance", "",
         f"Every `.ifcx` example in [buildingSMART/IFC5-development](https://github.com/buildingSMART/IFC5-development) "
         f"(commit {upstream}), read by bim2data {__version__} with geometry. Generated by `docs/ifc5_conformance.py`; the "
         "examples themselves are not copied here.", "",
         f"**{ok} of {len(rows)} files read without an error.** {len(with_el)} contain building or infrastructure "
         "elements; the rest are overlays, property layers or point clouds that add to another file.", ""]
    if twins:
        L += ["## Same model as IFC (STEP) and IFC5", "",
              "Where an example ships both, the IFC5 read is compared with the IFC read, element by element.", "",
              "| Example | Elements (IFC5 / IFC) | GlobalIds matched | Same class | Same storey | Differences |", "|---|---|---|---|---|---|"]
        for r in twins:
            tw = r["twin"]
            L.append(f"| {r['file']} | {r['elements']:,} / {tw['ifc_elements']:,} | {tw['ids_matched']:,} | "
                     f"{tw['class_match']:,} | {tw['storey_match']:,} | {'; '.join(tw['notes']) or 'none'} |")
        L += ["", "Storey names are compared with underscores read as spaces: IFC5 exporters use the IFC name, with spaces "
              "replaced, as the child key when they write no Name property. Every difference listed is in the example "
              "files themselves.", ""]
    L += ["## Every file", "",
          "| File | MB | Read | Seconds | Elements | Measured | Graph nodes / relationships | Top classes | Notes |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if not r["ok"]:
            L.append(f"| {r['file']} | {r['mb']:.1f} | **error** | {r['seconds']:.1f} | | | | | {r['error']} |")
            continue
        top = ", ".join(f"{k} {v}" for k, v in r["classes"].most_common(3))
        g = r["graph"]
        notes = ""
        if r.get("overlay"):
            o = r["overlay"]
            notes = (f"overlay on {o['base']}: {o['elements']:,} elements, {o['changed']:,} changed, {o['added']:,} added, "
                     f"{o['removed']:,} removed")
        elif "content" in r:
            notes = "no IFC classes: " + r["content"]
        if r.get("overlay") and o["changed"] + o["added"] + o["removed"] == 0:
            notes += f" (adds {r['content']})"
        warn = [w for w in r["warnings"] if not w.startswith("The model has no IFC quantity sets")]
        if warn:
            notes = (notes + "; " if notes else "") + "; ".join(warn[:2])
        notes = notes.replace("|", "/")[:220]
        L.append(f"| {r['file']} | {r['mb']:.1f} | yes | {r['seconds']:.1f} | {r['elements']:,} | {r['measured']:,} | "
                 f"{g['nodes']:,} / {g['edges']:,} | {top} | {notes} |")
    L += ["", "*Measured* is the number of elements with a volume computed from their USD meshes. *Elements* counts "
          "objects with an IFC class under the project, as in an IFC4 read; overlay files that only add properties "
          "or presentation have none of their own.", ""]
    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print(f"wrote {out}: {ok}/{len(rows)} read")
    return 0 if ok == len(rows) else 1


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    sys.exit(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else os.path.join(here, "IFC5-CONFORMANCE.md")))
