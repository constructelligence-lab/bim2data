"""Screenshots of real bim2data output for the README, light and dark.

    python docs/build_site.py && python docs/make_screenshots.py

Serves site/ locally and captures it with headless Chrome (set CHROME to its path if it is not in the usual place).
Writes docs/screenshots/{report,diff}-{light,dark}.png.
"""

from __future__ import annotations

import functools
import http.server
import os
import shutil
import subprocess
import sys
import tempfile
import threading

from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = os.path.join(ROOT, "site")
OUT = os.path.join(ROOT, "docs", "screenshots")
CANDIDATES = [
    os.environ.get("CHROME", ""),
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    shutil.which("google-chrome") or "", shutil.which("chromium") or "", shutil.which("chromium-browser") or "",
]


def chrome() -> str:
    for c in CANDIDATES:
        if c and os.path.exists(c):
            return c
    raise SystemExit("Chrome not found; set CHROME=/path/to/chrome")


def shoot(url: str, dark: bool, size, path: str) -> None:
    flags = ["--force-dark-mode", "--blink-settings=preferredColorScheme=0"] if dark else \
        ["--blink-settings=preferredColorScheme=1"]
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run([chrome(), "--headless=new", "--hide-scrollbars", f"--user-data-dir={profile}",
                        f"--window-size={size[0]},{size[1]}", "--virtual-time-budget=10000",
                        f"--screenshot={path}", *flags, url],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main() -> None:
    if not os.path.exists(os.path.join(SITE, "index.html")):
        raise SystemExit("build the site first: python docs/build_site.py")
    # A page that shows only the colour-coded diff, at the camera angle the demo page uses.
    index = open(os.path.join(SITE, "index.html"), encoding="utf-8").read()
    start, end = index.index('<div class="viewer">'), index.index("<h2>The report</h2>")
    head = index[:index.index("<main>")]
    viewer = index[start:end].replace('id="mv" src="demo/house/sample-house.glb"', 'id="mv" src="demo/diff/diff.glb"') \
        .replace('id="legend" hidden', 'id="legend"').replace(' auto-rotate', '')
    viewer = viewer[viewer.index("</div>", viewer.index('class="tabs"')) + 6:]  # drop the tabs
    with open(os.path.join(SITE, "_shot-diff.html"), "w", encoding="utf-8") as f:
        f.write(head + '<main style="padding:0;max-width:none"><div class="viewer" style="border:0">' + viewer
                + "</main></body></html>")

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    handler = functools.partial(Quiet, directory=SITE)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}/"
    os.makedirs(OUT, exist_ok=True)
    try:
        for mode in ("light", "dark"):
            dark = mode == "dark"
            p = os.path.join(OUT, f"report-{mode}.png")
            shoot(base + "demo/house/sample-house.report.html", dark, (1280, 1000), p)
            Image.open(p).crop((100, 30, 1180, 860)).save(p, optimize=True)
            p = os.path.join(OUT, f"diff-{mode}.png")
            shoot(base + "_shot-diff.html", dark, (1080, 600), p)
            Image.open(p).save(p, optimize=True)
            print("wrote", os.path.relpath(p, ROOT).replace("diff-", "{report,diff}-"))
    finally:
        server.shutdown()
        os.remove(os.path.join(SITE, "_shot-diff.html"))


if __name__ == "__main__":
    sys.exit(main())
