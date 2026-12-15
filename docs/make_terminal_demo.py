"""Write docs/terminal.svg: an animated terminal showing `bim2data demo`, then `bim2data set`, then the change log.

    python docs/make_terminal_demo.py

The commands are run for real, in a temporary folder, and their output is shown as printed (only the temporary
folder's path is shortened). GitHub plays the SVG's CSS animation in the README; it loops every ~20 seconds.
"""

from __future__ import annotations

import html
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = [sys.executable, "-m", "bim2data"]
OUT = os.path.join(ROOT, "docs", "terminal.svg")

W, LINE, PAD, TOP, CH = 920, 19, 18, 44, 7.83   # width, line height, padding, title bar, char width at 13px
TOTAL = 21.0


def run(args, cwd):
    p = subprocess.run(BIN + args, cwd=cwd, capture_output=True, text=True, env={**os.environ, "COLUMNS": "100"})
    if p.returncode != 0:
        raise SystemExit(p.stderr)
    return [l.replace(cwd + os.sep, "") for l in p.stdout.rstrip().splitlines()]


def scenes(tmp):
    shutil.copy(os.path.join(ROOT, "examples", "sample-house.ifc"), tmp)
    demo = run(["demo", "-o", "demo"], tmp)
    cmd_set = ["set", "sample-house.ifc", "--where", "ifc_class=IfcWall", "--where", "Pset_WallCommon.IsExternal=true",
               "--value", "Pset_WallCommon.FireRating=2HR"]
    done = run(cmd_set, tmp)
    diff = run(["diff", "sample-house.ifc", "sample-house.edited.ifc"], tmp)
    log_cmd = "cut -d, -f2-7 demo/edit/changes.csv | column -t -s, | head -7"
    table = subprocess.run(log_cmd, shell=True, cwd=tmp, capture_output=True, text=True, check=True).stdout.rstrip().splitlines()
    return [
        [("$ ", "pip install git+https://github.com/constructelligence-lab/bim2data"), ("$ ", "bim2data demo")] + demo,
        [("$ ", "bim2data set sample-house.ifc --where ifc_class=IfcWall \\"),
         ("  ", "    --where Pset_WallCommon.IsExternal=true --value Pset_WallCommon.FireRating=2HR")] + done,
        [("$ ", "bim2data diff sample-house.ifc sample-house.edited.ifc")] + diff + [""]
        + [("$ ", log_cmd + "   # the change log")] + table,
    ]


def colour(text):
    if text.startswith("✓"):
        return "ok"
    if text.lstrip().startswith("!"):
        return "warn"
    if "→" in text and "'" in text:
        return "chg"
    return ""


def build():
    with tempfile.TemporaryDirectory() as tmp:
        tmp = os.path.realpath(tmp)
        sc = scenes(tmp)
    rows = max(len(s) for s in sc)
    H = TOP + PAD * 2 + rows * LINE
    slot = TOTAL / len(sc)
    css, body = [], []
    n = 0
    for s_i, lines in enumerate(sc):
        start, end = s_i * slot, (s_i + 1) * slot - 0.3
        t = start + 0.3
        css.append(f"@keyframes s{s_i}{{0%,{start / TOTAL * 100:.2f}%{{opacity:0}}{start / TOTAL * 100 + 0.01:.2f}%,"
                   f"{end / TOTAL * 100:.2f}%{{opacity:1}}{end / TOTAL * 100 + 0.01:.2f}%,100%{{opacity:0}}}}"
                   f".s{s_i}{{opacity:0;animation:s{s_i} {TOTAL}s linear infinite}}")
        out = []
        for l_i, line in enumerate(lines):
            y = TOP + PAD + 13 + l_i * LINE
            if isinstance(line, tuple):
                prompt, cmd = line
                typing = min(1.4, 0.03 * len(cmd) + 0.2)
                a, b = t / TOTAL * 100, (t + typing) / TOTAL * 100
                css.append(f"@keyframes l{n}{{0%,{a:.2f}%{{clip-path:inset(0 100% 0 0)}}{b:.2f}%,100%{{clip-path:inset(0 0 0 0)}}}}"
                           f".l{n}{{animation:l{n} {TOTAL}s steps(40,end) infinite}}")
                out.append(f'<text x="{PAD}" y="{y}"><tspan class="p">{html.escape(prompt)}</tspan></text>'
                           f'<text x="{PAD + 2 * CH:.1f}" y="{y}" class="c l{n}">{html.escape(cmd)}</text>')
                t += typing + 0.35
            else:
                a = t / TOTAL * 100
                css.append(f"@keyframes l{n}{{0%,{a:.2f}%{{opacity:0}}{a + 0.01:.2f}%,100%{{opacity:1}}}}"
                           f".l{n}{{animation:l{n} {TOTAL}s linear infinite}}")
                text = line if len(line) <= 112 else line[:110].rsplit(" ", 1)[0] + " …"
                out.append(f'<text x="{PAD}" y="{y}" class="{colour(line)} l{n}" xml:space="preserve">{html.escape(text)}</text>')
                t += 0.09
            n += 1
        if t > end:
            raise SystemExit(f"scene {s_i} needs {t - start:.1f}s, has {slot:.1f}s: raise TOTAL")
        body.append(f'<g class="s{s_i}">{"".join(out)}</g>')
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" role="img"
 aria-label="Terminal: bim2data demo converts, checks, prices and compares a sample IFC model; bim2data set writes FireRating 2HR to every external wall in a new IFC file; bim2data diff and the change log list the nine changed walls">
<style>
text{{font:13px ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;fill:#d4d4d8}}
.p{{fill:#7dd3fc}}.c{{fill:#f4f4f5}}.ok{{fill:#86efac}}.warn{{fill:#fcd34d}}.chg{{fill:#e4e4e7}}
{''.join(css)}
@media (prefers-reduced-motion:reduce){{g{{animation:none!important}}g.s0{{opacity:1}}text{{animation:none!important;clip-path:none!important;opacity:1!important}}}}
</style>
<rect width="{W}" height="{H}" rx="10" fill="#18181b"/>
<rect width="{W}" height="{TOP - 10}" rx="10" fill="#27272a"/><rect y="{TOP - 20}" width="{W}" height="10" fill="#27272a"/>
<circle cx="20" cy="17" r="6" fill="#ef4444"/><circle cx="40" cy="17" r="6" fill="#f59e0b"/><circle cx="60" cy="17" r="6" fill="#22c55e"/>
<text x="{W / 2}" y="21" text-anchor="middle" style="fill:#a1a1aa;font-size:12px">bim2data: IFC to data, and back</text>
{''.join(body)}
</svg>
"""
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(svg)
    print(f"wrote {OUT} ({len(svg) // 1024} KB, {rows} rows)")


if __name__ == "__main__":
    build()
