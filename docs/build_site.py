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
<style>{CSS}</style>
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
<p class="sub">bim2data is also an MCP server with 11 tools and 4 prompts, so an AI assistant can inspect, query, take off,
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
                f"<url><loc>{SITE}</loc></url></urlset>\n")
    print(f"\nsite written to {out}")


if __name__ == "__main__":
    build(os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "site")))
