"""Build the live demo site: run `bim2data demo` and wrap its real outputs in one static page.

    python docs/build_site.py [out_dir]      # default: site/

Everything shown on the page (the 3D model, the change view, the report, the plan and every download) is written
by bim2data itself in the same run, so the page cannot drift from what the tool does. GitHub Pages deploys it
from .github/workflows/pages.yml.
"""

from __future__ import annotations

import base64
import html
import json
import os
import urllib.parse
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from bim2data import __version__  # noqa: E402
from bim2data.cli import main as bim2data_main  # noqa: E402

REPO = "https://github.com/constructelligence-lab/bim2data"
SITE = "https://constructelligence-lab.github.io/bim2data/"
MCP = {"command": "uvx", "args": ["--from", "git+https://github.com/constructelligence-lab/bim2data", "bim2data", "mcp"]}
CURSOR = ("https://cursor.com/en/install-mcp?name=bim2data&config="
          + base64.b64encode(json.dumps(MCP, separators=(",", ":")).encode()).decode())
VSCODE = ("https://vscode.dev/redirect/mcp/install?name=bim2data&config="
          + urllib.parse.quote(json.dumps({"type": "stdio", **MCP}, separators=(",", ":")), safe=""))

DOWNLOADS = [
    ("Inputs", [
        ("inputs/sample-house.ifc", "The IFC4 model", "two storeys, with a planted duplicate wall and an unclassified proxy"),
        ("inputs/sample-house-v2.ifc", "The changed version", "one wall removed, a light added, two elements edited"),
        ("inputs/sample-plan.dxf", "A DXF floor plan", "layers, blocks and text"),
        ("inputs/rules.json", "Project rules", "checks run alongside the built-in QC (YAML works too)"),
        ("inputs/prices.csv", "A unit-price book", "illustrative rates, not real prices"),
    ]),
    ("From the IFC model", [
        ("house/sample-house.xlsx", "Excel workbook", "summary, quantities, QC, elements and properties"),
        ("house/sample-house.sqlite", "SQLite database", "query it with any SQL tool"),
        ("house/sample-house.elements.csv", "Elements CSV", "one row per element, every property a column"),
        ("house/sample-house.quantities.csv", "Quantity take-off CSV", "by MasterFormat, class, type and storey"),
        ("house/sample-house.estimate.csv", "Cost estimate CSV", "priced from the price book"),
        ("house/sample-house.schedule_doors.csv", "Door schedule CSV", ""),
        ("house/sample-house.jsonl", "JSON Lines", "one nested record per element"),
        ("house/sample-house.glb", "GLB 3D model", "opens in Blender, Windows 3D Viewer or any glTF viewer"),
        ("house/sample-house.qc.bcf", "BCF issues", "for Solibri, BIMcollab, Revit or Bonsai"),
        ("house/sample-house.report.html", "HTML report", "one self-contained page"),
        ("house/sample-house.relationships.csv", "Relationships CSV", "containment, types, systems, hosts, space boundaries"),
        ("house/graph/sample-house.graphml", "GraphML graph", "for Gephi, yEd or networkx"),
        ("house/graph/sample-house.context.jsonl", "Context documents (JSONL)", "one text document per element, for search and RAG"),
    ]),
    ("From the comparison", [
        ("diff/diff.xlsx", "Change workbook", "every added, removed and modified element"),
        ("diff/changes.csv", "Changes CSV", ""),
        ("diff/diff.glb", "Colour-coded 3D diff", ""),
        ("diff/changes.bcf", "Changes as BCF", ""),
    ]),
    ("From the property edit", [
        ("edit/sample-house.rated.ifc", "The edited IFC model", "FireRating 2HR on every external wall, written to a new file"),
        ("edit/changes.csv", "Change log CSV", "element, property, old and new value"),
    ]),
    ("From the DXF plan", [
        ("plan/sample-plan.xlsx", "Excel workbook", "entities, layers, blocks and text"),
        ("plan/sample-plan.svg", "SVG plan", ""),
        ("plan/sample-plan.blocks.csv", "Block counts CSV", "a door and window count from block names"),
    ]),
]

CSS = """
:root{--bg:#fff;--fg:#1d1d1f;--mut:#6e6e73;--card:#f5f5f7;--line:#d2d2d7;--acc:#0071e3}
@media (prefers-color-scheme:dark){:root{--bg:#000;--fg:#f5f5f7;--mut:#a1a1a6;--card:#1c1c1e;--line:#38383a;--acc:#2997ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);
font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
main{max-width:1080px;margin:0 auto;padding:48px 24px 80px}
a{color:var(--acc);text-decoration:none}a:hover{text-decoration:underline}
.eyebrow{font-size:13px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--acc)}
h1{font-size:44px;line-height:1.1;margin:8px 0 12px;letter-spacing:-.02em}
h2{font-size:26px;margin:56px 0 8px;letter-spacing:-.01em}
.lead{font-size:20px;color:var(--mut);max-width:760px;margin:0 0 24px}
.sub{color:var(--mut);margin:0 0 16px;max-width:760px}
pre{background:var(--card);border:1px solid var(--line);padding:14px 16px;overflow-x:auto;font-size:14px;margin:0 0 12px}
code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.cta{display:flex;gap:12px;flex-wrap:wrap;margin:20px 0 0}
.btn{display:inline-block;padding:10px 18px;border:1px solid var(--line);color:var(--fg);font-weight:600}
.btn.primary{background:var(--acc);border-color:var(--acc);color:#fff}
.btn:hover{text-decoration:none;border-color:var(--acc)}
.viewer{border:1px solid var(--line);background:var(--card)}
.tabs{display:flex;border-bottom:1px solid var(--line)}
.tabs button{flex:0 0 auto;background:none;border:0;border-bottom:2px solid transparent;color:var(--mut);
font:inherit;font-weight:600;padding:12px 18px;cursor:pointer}
.tabs button[aria-selected=true]{color:var(--fg);border-bottom-color:var(--acc)}
model-viewer{width:100%;height:520px;background:transparent;--poster-color:transparent}
.legend{display:flex;gap:18px;flex-wrap:wrap;padding:10px 18px;border-top:1px solid var(--line);color:var(--mut);font-size:14px}
.legend[hidden]{display:none}
.legend i{display:inline-block;width:12px;height:12px;margin-right:6px;vertical-align:-1px}
iframe{width:100%;height:900px;border:1px solid var(--line);background:var(--card)}
.plan{border:1px solid var(--line);background:#fff;padding:16px}.plan img{width:100%;display:block}
.dl h3{font-size:15px;margin:24px 0 8px;color:var(--mut);font-weight:600}
.dl ul{list-style:none;margin:0;padding:0;border-top:1px solid var(--line)}
.dl li{display:flex;gap:12px;justify-content:space-between;padding:10px 0;border-bottom:1px solid var(--line)}
.dl li span{color:var(--mut);font-size:14px;text-align:right}
footer{margin-top:64px;color:var(--mut);font-size:14px}
@media (max-width:640px){h1{font-size:32px}model-viewer{height:380px}iframe{height:700px}.dl li{flex-direction:column;gap:0}.dl li span{text-align:left}}
"""

JS = """
for (const b of document.querySelectorAll('.tabs button')) b.addEventListener('click', () => {
  for (const o of document.querySelectorAll('.tabs button')) o.setAttribute('aria-selected', o === b);
  document.getElementById('mv').src = b.dataset.src;
  document.getElementById('legend').hidden = b.dataset.legend !== 'yes';
});
"""


def size(path: str) -> str:
    n = os.path.getsize(path)
    return f"{n / 1024:.0f} KB" if n >= 1024 else f"{n} B"


# ---- search pages: one page per thing people search for, each showing real outputs from the same demo run ----

def table(path: str, cols=None, n: int = 10, rename=None) -> str:
    """An HTML table from a CSV bim2data wrote (first n rows; long values cut)."""
    import csv
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    cols = cols or list(rows[0].keys())
    rename = rename or {}
    head = "".join(f"<th>{html.escape(rename.get(c, c))}</th>" for c in cols)
    body = []
    for r in rows[:n]:
        cells = []
        for c in cols:
            v = r.get(c) or ""
            v = v if len(v) <= 40 else v[:38] + "…"
            num = v.replace(".", "", 1).replace("-", "", 1).isdigit() and not (v.startswith("0") and "." not in v and len(v) > 1)
            cells.append(f'<td{" class=n" if num else ""}>{html.escape(v)}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    more = f'<p class="note">Showing {min(n, len(rows))} of {len(rows)} rows.</p>' if len(rows) > n else ""
    return f'<div class="tw"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>{more}'


def dl(demo: str, items) -> str:
    lis = "".join(f'<li><a href="../demo/{rel}" download>{html.escape(name)}</a><span>{size(os.path.join(demo, rel))}</span></li>'
                  for rel, name in items)
    return f'<div class="dl"><ul>{lis}</ul></div>'


def mcp_call(name: str, arguments: dict, demo: str, shown: dict) -> str:
    """A real tools/call against the demo input, shown as the request and (trimmed) result an MCP client sees."""
    from bim2data import mcp as m
    real = {k: (os.path.join(demo, v) if k.endswith("path") else v) for k, v in arguments.items()}
    result = m.HANDLERS[name](real)
    for k, n in shown.items():
        if isinstance(result.get(k), list):
            result[k] = result[k][:n]
    result.pop("context", None)
    req = json.dumps({"method": "tools/call", "params": {"name": name, "arguments": {
        k: (v.split("/")[-1] if k.endswith("path") else v) for k, v in arguments.items()}}}, indent=1)
    req = json.dumps({"method": "tools/call", "params": {"name": name, "arguments": {
        k: (v.split("/")[-1] if k.endswith("path") else v) for k, v in arguments.items()}}})
    lines = []
    for k, v in result.items():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            inner = ",\n".join("    " + json.dumps(x, default=str) for x in v)
            lines.append(f'  "{k}": [\n{inner}\n  ]')
        else:
            lines.append(f'  "{k}": {json.dumps(v, default=str)}')
    out = "{\n" + ",\n".join(lines) + "\n}"
    return (f"<pre class=\"req\"><code>{html.escape(req)}</code></pre>"
            f"<pre class=\"out\"><code>{html.escape(out)}</code></pre>")


def search_pages(demo: str):
    h, d, e = os.path.join(demo, "house"), os.path.join(demo, "diff"), os.path.join(demo, "edit")
    q = os.path.join(h, "sample-house.quantities.csv")
    return [
        {"slug": "ifc-to-excel", "nav": "IFC to Excel",
         "title": "IFC to Excel converter (free, open source, offline) | bim2data",
         "h1": "IFC to Excel converter",
         "desc": "Convert an IFC model to an Excel workbook: one row per element with every property as a column, plus "
                 "quantities, schedules and QC sheets. Free, MIT-licensed, runs offline.",
         "lead": "bim2data turns an IFC file into an Excel workbook with one row per element and every property set as "
                 "a column, plus sheets for quantities, door, window and room schedules, and data-quality checks. "
                 "It runs on your own machine; the model never leaves it.",
         "cmd": "pip install git+" + REPO + "\nbim2data convert model.ifc --to xlsx\n# writes model.bim2data/model.xlsx",
         "body": [("The Elements sheet, from the sample model",
                   "The first rows of the workbook's Elements sheet (also written as elements.csv). Location, type, "
                   "material, a MasterFormat mapping and geometry volumes come from the model.",
                   table(os.path.join(h, "sample-house.elements.csv"),
                         ["name", "ifc_class", "type_name", "location", "materials", "masterformat", "geometry.volume_m3"], 10)),
                  ("Editing in Excel and writing it back",
                   "Change cells in the Elements sheet and <code>bim2data apply model.ifc model.xlsx</code> writes the "
                   "changes into a new IFC file. See <a href=\"../excel-to-ifc/\">Excel to IFC</a>.", "")],
         "files": [("house/sample-house.xlsx", "The Excel workbook"), ("inputs/sample-house.ifc", "The IFC model it came from")]},
        {"slug": "ifc-to-csv", "nav": "IFC to CSV",
         "title": "IFC to CSV: elements, properties and quantities as CSV files | bim2data",
         "h1": "IFC to CSV",
         "desc": "Export an IFC model to CSV: elements (one row each), properties in long form, quantities, "
                 "relationships and schedules. Also JSONL, SQLite and Parquet. Free and open source.",
         "lead": "bim2data writes an IFC model as plain CSV files: <code>elements.csv</code> with one row per element, "
                 "<code>properties.csv</code> in long form (element, set, name, value), quantities, relationships, "
                 "schedules and QC issues. The same data goes to JSON Lines, SQLite or Parquet.",
         "cmd": "bim2data convert model.ifc --to csv\nbim2data convert models/ --to csv,sqlite   # a whole folder",
         "body": [("properties.csv: every property, one row each",
                   "Long form suits pandas, Power BI and SQL. Booleans are true and false.",
                   table(os.path.join(h, "sample-house.properties.csv"), None, 10)),
                  ("relationships.csv: what each element is connected to",
                   "Containment, types, materials, systems, hosts and space boundaries. See the "
                   "<a href=\"" + REPO + "#the-model-as-a-graph\">graph docs</a>.",
                   table(os.path.join(h, "sample-house.relationships.csv"),
                         ["relation", "target_kind", "target_class", "target_name"], 8))],
         "files": [("house/sample-house.elements.csv", "elements.csv"), ("house/sample-house.properties.csv", "properties.csv"),
                   ("house/sample-house.relationships.csv", "relationships.csv"), ("house/sample-house.jsonl", "JSON Lines")]},
        {"slug": "compare-ifc-files", "nav": "Compare IFC files",
         "title": "Compare two IFC files: what was added, removed and changed | bim2data",
         "h1": "Compare two IFC files",
         "desc": "Diff two versions of an IFC model: added, removed, moved and changed elements, the property and "
                 "quantity changes, a colour-coded 3D view and BCF issues. Free and open source.",
         "lead": "<code>bim2data diff</code> matches elements by GlobalId and lists what was added, removed, moved or "
                 "changed, with old and new values, the quantity change by division, a colour-coded GLB and a BCF "
                 "file for your coordination tool.",
         "cmd": "bim2data diff tender.ifc current.ifc -o changes/",
         "body": [("What changed between the two sample versions", "", table(os.path.join(d, "changes.csv"),
                   ["change", "ifc_class", "name", "location_or_layer", "fields"])),
                  ("Field by field", "", table(os.path.join(d, "field_changes.csv"), ["ifc_class", "field", "old", "new", "delta"])),
                  ("In 3D", "Green added, orange modified, red removed. Drag to orbit.",
                   '<model-viewer src="../demo/diff/diff.glb" camera-controls auto-rotate camera-orbit="35deg 55deg auto" '
                   'alt="Colour-coded 3D diff written by bim2data"></model-viewer>')],
         "files": [("diff/diff.xlsx", "Change workbook"), ("diff/changes.csv", "changes.csv"), ("diff/diff.glb", "3D diff (GLB)"),
                   ("diff/changes.bcf", "Changes as BCF"), ("inputs/sample-house.ifc", "Version 1"),
                   ("inputs/sample-house-v2.ifc", "Version 2")]},
        {"slug": "ifc-quantity-takeoff", "nav": "Quantity take-off",
         "title": "IFC quantity take-off by MasterFormat, storey and type | bim2data",
         "h1": "IFC quantity take-off",
         "desc": "Quantity take-off from an IFC model grouped by MasterFormat, Uniformat, class, type or storey, from "
                 "Qto quantity sets and from the geometry, then priced from your own rates. Free and open source.",
         "lead": "bim2data sums volumes, areas, lengths and counts from an IFC model, grouped any way you need. It reports "
                 "both sources: the <code>Qto_*</code> quantity sets the author exported, and volumes and areas "
                 "computed from the geometry, so you can see when the Qto data is partial.",
         "cmd": "bim2data takeoff model.ifc --by masterformat,ifc_class,location\n"
                "bim2data estimate model.ifc --prices prices.csv",
         "body": [("The take-off of the sample model",
                   "<code>elements_with_qto</code> below <code>count</code> means the Qto totals are partial; the "
                   "geometry columns (m³, m²) cover every element with a shape.",
                   table(q, ["masterformat", "masterformat_title", "ifc_class", "type_name", "location", "count",
                             "elements_with_qto", "NetVolume", "geometry_volume_m3", "geometry_footprint_area_m2"], 12,
                         {"masterformat": "div", "masterformat_title": "division", "elements_with_qto": "with Qto",
                          "NetVolume": "Qto m³", "geometry_volume_m3": "geometry m³", "geometry_footprint_area_m2": "footprint m²"})),
                  ("Priced from a unit-price book",
                   "Illustrative rates from <code>prices.csv</code>; anything that cannot be priced is listed, never guessed.",
                   table(os.path.join(h, "sample-house.estimate.csv"),
                         ["code", "description", "unit", "quantity", "rate", "amount", "quantity_basis"]))],
         "files": [("house/sample-house.quantities.csv", "quantities.csv"), ("house/sample-house.estimate.csv", "estimate.csv"),
                   ("inputs/prices.csv", "The price book")]},
        {"slug": "excel-to-ifc", "nav": "Excel to IFC",
         "title": "Excel to IFC: write edited property values back into the model | bim2data",
         "h1": "Excel to IFC (write back)",
         "desc": "Edit IFC property values in Excel or CSV and write them back into a new IFC file, or set a property "
                 "on every element that matches a filter. With a change log. Free and open source.",
         "lead": "Export the model to Excel, change the cells, and bim2data writes the changed values into a new IFC "
                 "file with a change log of every element, property, old and new value. The source file is never "
                 "overwritten, and quantity sets cannot be edited.",
         "cmd": "bim2data apply model.ifc model.xlsx            # cells you changed in the Elements sheet\n"
                "bim2data set model.ifc --where ifc_class=IfcWall \\\n"
                "    --where Pset_WallCommon.IsExternal=true \\\n"
                "    --value Pset_WallCommon.FireRating=2HR --dry-run",
         "body": [("The change log from the demo edit",
                   "FireRating set to 2HR on every external wall of the sample model, written to "
                   "<code>sample-house.rated.ifc</code>.",
                   table(os.path.join(e, "changes.csv"), ["element_name", "ifc_class", "set", "property", "old", "new", "how"]))],
         "files": [("edit/sample-house.rated.ifc", "The edited IFC model"), ("edit/changes.csv", "Change log"),
                   ("house/sample-house.xlsx", "The workbook to edit")]},
        {"slug": "ifc-mcp-server", "nav": "IFC MCP server",
         "title": "IFC MCP server for Claude, Cursor and VS Code | bim2data",
         "h1": "IFC MCP server",
         "desc": "An MCP server that lets Claude, Cursor or VS Code read IFC, IFC5, DXF and DWG files: query elements, "
                 "take off quantities, run QC and SQL, follow relationships, diff models and edit properties.",
         "lead": "bim2data is a local MCP server, so an AI assistant can open building models on your machine and answer "
                 "from the data rather than guess: elements, quantities, schedules, data-quality issues, SQL, "
                 "relationships and model diffs. Edits go to a new IFC file, after a preview.",
         "cmd": json.dumps({"mcpServers": {"bim2data": MCP}}, indent=2),
         "body": [("Install",
                   f'<a href="{CURSOR}">Install in Cursor</a> · <a href="{VSCODE}">Install in VS Code</a> · '
                   'in Claude Code: <code>/plugin marketplace add constructelligence-lab/bim2data</code> then '
                   '<code>/plugin install bim2data@bim2data</code>. Other clients: add the JSON above to their config.', ""),
                  ("A real call: quantity take-off",
                   "Run against the demo model when this page was built (result trimmed).",
                   mcp_call("quantity_takeoff", {"path": "inputs/sample-house.ifc", "group_by": ["masterformat", "ifc_class"]},
                            demo, {"rows": 4})),
                  ("A real call: which walls bound this room?", "",
                   mcp_call("get_relationships", {"path": "inputs/sample-house.ifc", "element": "G.01", "relation": "bounds"},
                            demo, {"nodes": 6, "edges": 6})),
                  ("Tools", "", "<ul class=\"tools\">" + "".join(
                      f"<li><code>{n}</code> {html.escape(desc.split('. ')[0].rstrip('.'))}.</li>"
                      for n, desc, *_ in __import__("bim2data.mcp", fromlist=["TOOLS"]).TOOLS) + "</ul>")],
         "files": [("inputs/sample-house.ifc", "The sample IFC model")]},
    ]


PAGE_CSS = """
.crumbs{font-size:14px;color:var(--mut)}
.tw{overflow-x:auto;border:1px solid var(--line);margin:0 0 8px}
table{border-collapse:collapse;width:100%;font-size:13px}
th,td{padding:6px 10px;border-bottom:1px solid var(--line);text-align:left;white-space:nowrap}
th{background:var(--card);font-weight:600}td.n{text-align:right;font-variant-numeric:tabular-nums}
.note{font-size:13px;color:var(--mut);margin:0 0 8px}
pre.out{max-height:420px}pre.req{white-space:pre-wrap;word-break:break-word}
.tools{padding-left:18px}.tools li{margin:4px 0}
.more{display:flex;gap:8px 16px;flex-wrap:wrap;font-size:15px}
"""


def page_html(p, pages, demo: str) -> str:
    url = f"{SITE}{p['slug']}/"
    sections = "".join(f"<h2>{html.escape(t)}</h2>" + (f'<p class="sub">{s}</p>' if s else "") + b for t, s, b in p["body"])
    others = " ".join(f'<a href="../{o["slug"]}/">{html.escape(o["nav"])}</a>' for o in pages if o is not p)
    mv = ('<script type="module" src="https://ajax.googleapis.com/ajax/libs/model-viewer/4.1.0/model-viewer.min.js"></script>'
          if "model-viewer" in "".join(b for *_, b in p["body"]) else "")
    ld = json.dumps({"@context": "https://schema.org", "@type": "SoftwareApplication", "name": "bim2data",
                     "applicationCategory": "DeveloperApplication", "operatingSystem": "Windows, macOS, Linux",
                     "softwareVersion": __version__, "license": "https://opensource.org/licenses/MIT", "url": url,
                     "codeRepository": REPO, "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
                     "description": p["desc"]})
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(p['title'])}</title>
<meta name="description" content="{html.escape(p['desc'])}">
<link rel="canonical" href="{url}">
<meta property="og:title" content="{html.escape(p['title'])}">
<meta property="og:description" content="{html.escape(p['desc'])}">
<meta property="og:image" content="{SITE}social-preview.png">
<meta property="og:url" content="{url}">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{ld}</script>
{mv}
<style>{CSS}{PAGE_CSS}</style>
</head>
<body>
<main>
<div class="crumbs"><a href="../">bim2data</a> › {html.escape(p['nav'])}</div>
<h1>{html.escape(p['h1'])}</h1>
<p class="lead">{p['lead']}</p>
<pre><code>{html.escape(p['cmd'])}</code></pre>
<div class="cta"><a class="btn primary" href="{REPO}">bim2data on GitHub</a><a class="btn" href="../">Full live demo</a></div>
{sections}
<h2>Download these files</h2>
<p class="sub">Written by bim2data from the synthetic sample model in the same build as this page.</p>
{dl(demo, p['files'])}
<h2>Also</h2>
<div class="more">{others}</div>
<footer>bim2data is free and open source under the MIT licence, and runs offline. <a href="{REPO}">Source and docs on GitHub</a>.
Sample models are synthetic; prices are illustrative.</footer>
</main>
</body>
</html>
"""


def build(out: str) -> None:
    if os.path.exists(out):
        shutil.rmtree(out)
    os.makedirs(out)
    demo = os.path.join(out, "demo")
    rc = bim2data_main(["demo", "-o", demo])
    if rc != 0:
        raise SystemExit(f"bim2data demo failed with exit code {rc}")
    shutil.copy2(os.path.join(ROOT, "docs", "social-preview.png"), os.path.join(out, "social-preview.png"))

    groups = []
    for title, items in DOWNLOADS:
        lis = []
        for rel, name, note in items:
            path = os.path.join(demo, rel)
            if not os.path.exists(path):
                raise SystemExit(f"expected demo output is missing: {rel}")
            extra = html.escape(note + (" · " if note else "") + size(path))
            lis.append(f'<li><a href="demo/{rel}" download>{html.escape(name)}</a><span>{extra}</span></li>')
        groups.append(f"<h3>{html.escape(title)}</h3><ul>{''.join(lis)}</ul>")

    pages = search_pages(demo)
    desc = ("Live demo of bim2data, the free open-source IFC, DXF and DWG converter: a real IFC model converted to "
            "Excel, CSV, SQLite and 3D, with quantity take-off, QC checks, a cost estimate and a model diff.")
    page = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>bim2data live demo: IFC to Excel, take-off, QC and model diff</title>
<meta name="description" content="{desc}">
<link rel="canonical" href="{SITE}">
<link rel="alternate" type="text/plain" title="llms.txt" href="{SITE}llms.txt">
<meta property="og:title" content="bim2data: IFC, DXF and DWG to Excel, CSV, SQLite and 3D">
<meta property="og:description" content="{desc}">
<meta property="og:image" content="{SITE}social-preview.png">
<meta property="og:url" content="{SITE}">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{{"@context":"https://schema.org","@type":"SoftwareApplication","name":"bim2data",
"applicationCategory":"DeveloperApplication","operatingSystem":"Windows, macOS, Linux","softwareVersion":"{__version__}",
"license":"https://opensource.org/licenses/MIT","url":"{SITE}","codeRepository":"{REPO}",
"offers":{{"@type":"Offer","price":"0","priceCurrency":"USD"}},"description":"{desc}"}}</script>
<script type="module" src="https://ajax.googleapis.com/ajax/libs/model-viewer/4.1.0/model-viewer.min.js"></script>
<style>{CSS}{PAGE_CSS}</style>
</head>
<body>
<main>
<div class="eyebrow">Live demo · bim2data {__version__}</div>
<h1>IFC, DXF and DWG to Excel, CSV, SQLite and 3D</h1>
<p class="lead">Everything on this page was written by bim2data from the sample files below, in the same build.
Nothing was edited by hand. It runs offline on your own machine, and it is free and MIT-licensed.</p>
<pre><code>pip install git+{REPO}
bim2data demo --open          # this page's outputs, on your machine
bim2data convert model.ifc    # then your own model</code></pre>
<div class="cta"><a class="btn primary" href="{REPO}">View on GitHub</a>
<a class="btn" href="{REPO}#quick-start">Quick start</a>
<a class="btn" href="{REPO}#use-it-from-claude-cursor-or-any-mcp-client">Use it from Claude or Cursor (MCP)</a></div>

<h2>The model, and what changed</h2>
<p class="sub">The GLB that bim2data writes from the IFC model, and the colour-coded diff between two versions of it. Drag to orbit.</p>
<div class="viewer">
<div class="tabs" role="tablist">
<button role="tab" aria-selected="true" data-src="demo/house/sample-house.glb" data-legend="no">Model</button>
<button role="tab" aria-selected="false" data-src="demo/diff/diff.glb" data-legend="yes">What changed</button>
</div>
<model-viewer id="mv" src="demo/house/sample-house.glb" camera-controls auto-rotate camera-orbit="35deg 55deg auto" shadow-intensity="0.6"
 exposure="1" alt="3D model of the sample house written by bim2data"></model-viewer>
<div class="legend" id="legend" hidden><span><i style="background:#2eb84a"></i>added</span>
<span><i style="background:#f59919"></i>modified</span><span><i style="background:#d93333"></i>removed</span>
<span><i style="background:#bfbfbf;opacity:.5"></i>unchanged</span></div>
</div>

<h2>The report</h2>
<p class="sub">One self-contained HTML page per model: element counts, data-quality checks (built-in and project
rules), the take-off, schedules and the cost estimate. <a href="demo/house/sample-house.report.html">Open it full size</a>.</p>
<iframe src="demo/house/sample-house.report.html" title="bim2data HTML report for the sample house" loading="lazy"></iframe>

<h2>The DXF floor plan</h2>
<p class="sub">DXF and DWG drawings become tables of entities, layers, blocks and text, plus this SVG.</p>
<div class="plan"><img src="demo/plan/sample-plan.svg" alt="SVG floor plan written by bim2data from the sample DXF" loading="lazy"></div>

<h2>Use it from Claude, Cursor or VS Code</h2>
<p class="sub">bim2data is also an MCP server with 12 tools and 4 prompts, so an AI assistant can inspect, query, take off,
check, price, compare and edit models on your machine. Edits go to a new IFC file, after a preview.</p>
<div class="cta" style="margin:0 0 16px"><a class="btn primary" href="{CURSOR}">Install in Cursor</a>
<a class="btn" href="{VSCODE}">Install in VS Code</a>
<a class="btn" href="{REPO}#use-it-from-claude-cursor-or-any-mcp-client">Claude Desktop and others</a></div>
<pre><code># Claude Code: the MCP server plus a skill with the units, sources and editing rules
/plugin marketplace add constructelligence-lab/bim2data
/plugin install bim2data@bim2data</code></pre>
<p class="sub">Then ask: “What's in this model?” · “Concrete volume by storey” · “Set FireRating 2HR on every external
wall” · “What changed between the tender model and this one?” Instructions for agents: <a href="llms.txt">llms.txt</a>,
<a href="llms-full.txt">llms-full.txt</a>.</p>

<h2>Download every output</h2>
<p class="sub">The real files, as bim2data wrote them. Open the workbook in Excel, or the database in any SQLite tool.</p>
<div class="dl">{''.join(groups)}</div>

<h2>By task</h2>
<div class="more">{" ".join(f'<a href="{p["slug"]}/">{html.escape(p["h1"])}</a>' for p in pages)}</div>

<footer>bim2data is open source under the MIT licence. <a href="{REPO}">Source, issues and docs on GitHub</a> ·
<a href="https://constructelligence.co/guides/ifc-dxf-dwg-to-excel/">Guide</a> ·
Sample models are synthetic, built by <code>examples/make_samples.py</code>; the prices are illustrative.</footer>
</main>
<script>{JS}</script>
</body>
</html>
"""
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(page)
    for p in pages:
        os.makedirs(os.path.join(out, p["slug"]))
        with open(os.path.join(out, p["slug"], "index.html"), "w", encoding="utf-8") as f:
            f.write(page_html(p, pages, demo))
    # For AI agents and crawlers: the repo's llms.txt with absolute links, and a full version with the agent docs.
    raw = f"https://github.com/constructelligence-lab/bim2data/blob/main/"
    llms = open(os.path.join(ROOT, "llms.txt"), encoding="utf-8").read()
    for rel in ("README.md", "AGENTS.md", "CHANGELOG.md"):
        llms = llms.replace(f"]({rel})", f"]({raw}{rel})")
    llms = llms.replace("](examples)", f"]({raw}examples)")
    llms = llms.replace("Agent skill: plugins/", f"Agent skill: {raw}plugins/")
    with open(os.path.join(out, "llms.txt"), "w", encoding="utf-8") as f:
        f.write(llms)
    with open(os.path.join(out, "llms-full.txt"), "w", encoding="utf-8") as f:
        f.write(llms.rstrip() + "\n\n")
        for rel in ("AGENTS.md", "plugins/bim2data/skills/bim2data/SKILL.md"):
            f.write(f"\n---\n\n<!-- {rel} -->\n\n" + open(os.path.join(ROOT, rel), encoding="utf-8").read().rstrip() + "\n")
    with open(os.path.join(out, "robots.txt"), "w") as f:
        f.write(f"User-agent: *\nAllow: /\nSitemap: {SITE}sitemap.xml\n")
    with open(os.path.join(out, "sitemap.xml"), "w") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                f"<url><loc>{SITE}</loc></url>" + "".join(f"<url><loc>{SITE}{p['slug']}/</loc></url>" for p in pages)
                + "</urlset>\n")
    print(f"\nsite written to {out}")


if __name__ == "__main__":
    build(os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "site")))
