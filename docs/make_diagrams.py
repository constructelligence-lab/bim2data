"""Regenerates the README diagrams: python docs/make_diagrams.py  (writes docs/*-light.svg and *-dark.svg)."""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from diagram_kit import PALETTES, Svg  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))


def how_it_works(p):
    s = Svg(1200, 660, p, "How bim2data works",
            "IFC, DXF and DWG files go into bim2data, which reads, classifies, measures, checks, estimates and compares them, "
            "and writes spreadsheets, databases, 3D models, issue files and reports. Revit files are exported to IFC first. "
            "It is used from the command line, Python, an MCP server or a GitHub Action.")
    s.label(40, 38, "Input"); s.label(330, 38, "bim2data"); s.label(940, 38, "Output")
    ins = [("IFC", "IFC2x3 · IFC4 · IFC4.3", "blue"), ("DXF", "Drawings, read directly", "green"),
           ("DWG", "Via ODA or LibreDWG", "amber"), ("Revit", "Export IFC first", "grey")]
    for i, (h, sub, c) in enumerate(ins):
        y = 56 + i * 114
        s.rect(40, y, 230, 100, 22, "card")
        s.rect(60, y + 22, 44, 44, 12, c + "_t" if c != "grey" else "grey_t")
        s.text(82, y + 51, h[:3].upper(), 13, 700, c, "middle")
        s.text(118, y + 41, h, 19, 600); s.text(118, y + 63, sub, 13, 400, "sub")
        cy = y + 50
        if h == "Revit":
            s.arrow(284, cy, 306, cy, "grey", "3 6")
        else:
            s.arrow(284, cy, 316, cy)
    s.rect(330, 56, 540, 444, 34, "blue_t")
    s.text(362, 108, "bim2data", 32, 700, "blue", mono=False)
    s.text(362, 133, "One pass over the model. Everything offline.", 14.5, 400, "sub")
    tiles = [("Read", "ifcopenshell · ezdxf"), ("Classify", "MasterFormat · Uniformat"), ("Measure", "SI quantities · geometry"),
             ("Check", "QC · rules · IDS"), ("Estimate", "Your unit-price book"), ("Compare", "Model diff, 3D changes")]
    for i, (h, sub) in enumerate(tiles):
        x, y = 360 + (i % 2) * 250, 158 + (i // 2) * 110
        s.rect(x, y, 230, 94, 18, "tile", shadow=True)
        s.dot(x + 26, y + 32, 5.5); s.text(x + 44, y + 38, h, 18, 600); s.text(x + 44, y + 64, sub, 13, 400, "sub")
    outs = [("Data", ["Excel", "CSV", "JSON", "SQLite", "Parquet"]), ("3D and plans", ["GLB", "SVG"]),
            ("Review", ["BCF issues", "HTML report"]), ("Insight", ["Schedules", "Estimate", "Diff"])]
    for i, (h, chips) in enumerate(outs):
        y = 56 + i * 114
        s.rect(930, y, 230, 100, 22, "card"); s.text(952, y + 31, h, 18, 600)
        s.chips(952, y + 42, chips, 192, "tile", size=11.5, h=22, gap=5)
        s.arrow(884, y + 50, 916, y + 50)
    s.label(40, 546, "Use it from")
    s.rect(40, 558, 1120, 82, 24, "card")
    ifs = [("Command line", "bim2data convert model.ifc"), ("Python", "from bim2data import read"),
           ("MCP server", "Claude, Cursor, any client"), ("GitHub Action", "QC gate on every push")]
    for i, (h, sub) in enumerate(ifs):
        x = 72 + i * 280
        s.text(x, 595, h, 17, 600); s.text(x, 619, sub, 13, 400, "sub", mono=(i < 2))
        if i:
            s.line(x - 28, 576, x - 28, 622, "line", 1)
    return s.render()


def takeoff(p):
    s = Svg(1200, 560, p, "How bim2data produces a take-off and estimate",
            "An IFC element's quantities come from the author's quantity sets, converted to SI units, or from geometry computed "
            "from its 3D shape. They are classified by MasterFormat and Uniformat, grouped, and priced from a unit-price book.")
    s.label(40, 38, "1  Model"); s.label(320, 38, "2  Measure"); s.label(660, 38, "3  Classify and group"); s.label(930, 38, "4  Price")
    s.rect(40, 56, 240, 410, 24, "card")
    s.text(62, 92, "IfcSlab", 20, 600, mono=True); s.text(62, 116, "Example element", 13.5, 400, "sub")
    for i, (k, v) in enumerate([("Material", "Concrete"), ("Type", "Slab"), ("Storey", "Ground Floor"), ("IsExternal", "false"),
                                ("Quantity set", "NetArea, NetVolume"), ("Geometry", "triangulated mesh")]):
        y = 150 + i * 46
        s.line(62, y - 16, 258, y - 16, "line", 1)
        s.text(62, y + 6, k, 13, 500, "sub"); s.text(258, y + 6, v, 13.5, 500, "ink", "end")
    s.arrow(294, 166, 316, 166); s.arrow(294, 366, 316, 366)
    s.rect(330, 56, 300, 196, 24, "blue_t")
    s.pill(352, 76, "Quantity sets", "tile", "blue")
    s.text(352, 128, "The author's own numbers", 16, 600); s.text(352, 152, "Qto_* values, each converted to SI", 13.5, 400, "sub")
    s.text(352, 190, "12 500 mm → 12.5 m", 15, 600, "blue", mono=True)
    s.text(352, 216, "Example. Mixed units are fixed per quantity", 13, 400, "sub")
    s.rect(330, 270, 300, 196, 24, "green_t")
    s.pill(352, 290, "Geometry", "tile", "green")
    s.text(352, 342, "Computed from the 3D shape", 16, 600); s.text(352, 366, "Volume, surface and footprint area", 13.5, 400, "sub")
    s.text(352, 404, "within 0.0001% of Qto", 15, 600, "green", mono=True)
    s.text(352, 430, "on 32 buildingSMART elements", 13, 400, "sub")
    s.arrow(636, 154, 656, 154); s.arrow(636, 368, 656, 368)
    s.rect(660, 56, 240, 410, 24, "card")
    s.text(682, 92, "Quantities table", 18, 600)
    rows = [("03", "Concrete", "IfcColumn"), ("03", "Concrete", "IfcSlab"), ("04", "Masonry", "IfcWall"),
            ("08", "Openings", "IfcDoor"), ("09", "Finishes", "IfcWall")]
    for i, (c, t, k) in enumerate(rows):
        y = 124 + i * 62
        s.rect(680, y, 200, 50, 14, "tile", shadow=True)
        s.pill(690, y + 13, c, "blue_t", "blue", 12, 700, 8, 24)
        s.text(728, y + 22, t, 14, 600); s.text(728, y + 40, k, 12, 400, "sub", mono=True)
    s.text(682, 448, "+ Uniformat II, type, location", 12.5, 400, "sub")
    s.arrow(904, 261, 926, 261)
    s.rect(930, 56, 230, 410, 24, "card")
    s.text(952, 92, "Estimate", 18, 600)
    lines = [("Slabs", "170.98 m²", "× 95", "16,243"), ("Masonry", "73.80 m³", "× 310", "22,878"),
             ("Gypsum", "3.00 m³", "× 260", "780"), ("Doors", "1 ea", "× 780", "780")]
    for i, (a, q, r, t) in enumerate(lines):
        y = 130 + i * 56
        s.text(952, y, a, 14, 600); s.text(1138, y, t, 14, 600, "ink", "end")
        s.text(952, y + 20, f"{q}  {r}", 12.5, 400, "sub")
        s.line(952, y + 33, 1138, y + 33, "line", 1)
    s.text(952, 380, "Total  USD", 14, 500, "sub"); s.text(1138, 380, "41,434", 24, 700, "blue", "end")
    s.pill(952, 400, "94.1% of elements priced", "green_t", "green", 12, 600, 10, 26)
    s.text(952, 450, "Unpriced items are listed", 11.5, 400, "sub")
    s.rect(40, 486, 1120, 54, 18, "card")
    s.text(600, 519, "Every line states its quantity basis: IFC quantity, geometry, geometry footprint or count.", 14.5, 500, "sub", "middle")
    return s.render()


def quality(p):
    s = Svg(1200, 540, p, "How bim2data checks a model",
            "Built-in checks, your project rules and buildingSMART IDS files produce findings graded error, warning or info. "
            "They go to Excel and CSV, to BCF issues for Solibri, BIMcollab, Revit and Bonsai, and to a CI gate that fails the build.")
    s.label(40, 38, "Checks"); s.label(450, 38, "Findings"); s.label(840, 38, "Where they go")
    srcs = [("Built-in checks", "12 for IFC, 6 for DXF", "blue", "no material · proxy · zero volume"),
            ("Project rules", "YAML or JSON, your wording", "purple", "require · unique · pattern · range · allowed"),
            ("IDS", "buildingSMART standard", "green", "specifications run by ifctester")]
    for i, (h, sub, c, det) in enumerate(srcs):
        y = 56 + i * 140
        s.rect(40, y, 330, 124, 24, "card"); s.dot(66, y + 34, 6, c)
        s.text(84, y + 40, h, 19, 600); s.text(66, y + 68, sub, 14, 500, "sub"); s.text(66, y + 96, det, 12.5, 400, "sub")
        s.arrow(384, y + 62, 436, 232 if i != 1 else 232)
    s.rect(450, 56, 330, 404, 28, "blue_t")
    s.text(476, 96, "Findings", 22, 700)
    s.text(476, 120, "Each one names the element and the storey.", 13.5, 400, "sub")
    sev = [("error", "red_t", "red", "duplicate_globalid", "links to other tools break"),
           ("warning", "amber_t", "amber", "no_material · proxy_element", "likely modelling gaps"),
           ("info", "blue_t", "blue", "no_type · unclassified", "worth knowing")]
    for i, (n, bgc, c, ex, why) in enumerate(sev):
        y = 144 + i * 92
        s.rect(472, y, 286, 78, 18, "tile", shadow=True)
        s.pill(488, y + 14, n, bgc, c, 12, 700)
        s.text(488, y + 52, ex, 13, 500, mono=True); s.text(488, y + 70, why, 12, 400, "sub")
    s.text(476, 438, "14 of 18 records pass every error and warning", 13.5, 600, "ink")
    outs = [("Excel and CSV", "Every failing element, by check", "blue"),
            ("BCF 2.1 issues", "Solibri · BIMcollab · Revit · Bonsai", "purple"),
            ("CI gate", "--fail-on error  →  exit 1", "red")]
    for i, (h, sub, c) in enumerate(outs):
        y = 56 + i * 140
        s.rect(840, y, 320, 124, 24, "card"); s.dot(866, y + 34, 6, c)
        s.text(884, y + 40, h, 19, 600); s.text(866, y + 70, sub, 14, 400, "sub")
        s.arrow(794, 232, 826, y + 62)
    s.text(866, 56 + 2 * 140 + 98, "GitHub Action included", 12.5, 400, "sub")
    s.text(866, 56 + 140 + 98, "Validated against the BCF 2.1 schemas", 12.5, 400, "sub")
    s.rect(40, 476, 1120, 48, 16, "card")
    s.text(600, 507, "The build fails only when a check at the level you choose fails.", 14, 500, "sub", "middle")
    return s.render()


def diff(p):
    s = Svg(1200, 540, p, "How bim2data compares two model versions",
            "Two versions are matched by GlobalId (IFC) or handle (DXF), then sorted into added, removed, modified and unchanged. "
            "Outputs are a change table, a colour-coded 3D diff, BCF topics and the change in quantities.")
    s.label(40, 38, "Two versions"); s.label(330, 38, "Match and sort"); s.label(800, 38, "Outputs")
    for i, (h, sub) in enumerate([("v1", "sample-house.ifc"), ("v2", "sample-house-v2.ifc")]):
        y = 56 + i * 140
        s.rect(40, y, 250, 124, 24, "card")
        s.rect(62, y + 24, 48, 48, 14, "blue_t" if i == 0 else "green_t"); s.text(86, y + 55, h, 18, 700, "blue" if i == 0 else "green", "middle")
        s.text(124, y + 46, "Version " + h[1], 18, 600); s.text(124, y + 68, sub, 12, 400, "sub", mono=True)
        s.text(62, y + 104, "18 elements" if i == 0 else "18 elements", 13, 400, "sub")
        s.arrow(304, y + 62, 336, 192 if i == 0 else 232)
    s.rect(340, 56, 420, 404, 28, "blue_t")
    s.text(366, 96, "Matched by GlobalId", 22, 700)
    s.text(366, 120, "17 elements matched. Handle is used for DXF.", 13.5, 400, "sub")
    buckets = [("Added", "1", "green", "green_t", "IfcLightFixture L001"), ("Removed", "1", "red", "red_t", "Wall W105"),
               ("Modified", "2", "amber", "amber_t", "Wall W004 longer|Column moved 0.5 m"),
               ("Unchanged", "15", "grey", "grey_t", "Nothing to review")]
    for i, (n, c, col, bgc, ex) in enumerate(buckets):
        x, y = 366 + (i % 2) * 190, 146 + (i // 2) * 150
        s.rect(x, y, 176, 134, 20, "tile", shadow=True)
        s.pill(x + 14, y + 14, n, bgc, col, 12, 700)
        s.text(x + 16, y + 74, c, 38, 700, col if col != "grey" else "sub")
        for j, part in enumerate(ex.split("|")):
            s.text(x + 16, y + 100 + j * 17, part, 11.5, 400, "sub")
    s.text(366, 442, "Moves under 1 mm are ignored", 12.5, 400, "sub")
    outs = [("changes.csv · diff.xlsx", "Every field that changed", "blue"),
            ("diff.glb", "Added green, removed red, modified orange", "green"),
            ("changes.bcf", "One topic per change, with the element", "purple"),
            ("Quantity change", "Masonry −7.2 m³ · Gypsum +0.3 m³", "amber")]
    for i, (h, sub, c) in enumerate(outs):
        y = 56 + i * 102
        s.rect(800, y, 360, 90, 22, "card"); s.dot(826, y + 32, 6, c)
        s.text(844, y + 38, h, 17, 600); s.text(826, y + 66, sub, 13, 400, "sub")
        s.arrow(774, 258, 800, y + 45)
    s.rect(40, 476, 1120, 48, 16, "card")
    s.text(600, 507, "Use it to see what a design change did to the quantities before it reaches the estimate.", 14, 500, "sub", "middle")
    return s.render()


DIAGRAMS = {"how-it-works": how_it_works, "takeoff": takeoff, "quality": quality, "diff": diff}

if __name__ == "__main__":
    for name, fn in DIAGRAMS.items():
        for mode, pal in PALETTES.items():
            with open(os.path.join(HERE, f"{name}-{mode}.svg"), "w", encoding="utf-8") as f:
                f.write(fn(pal))
    print("wrote", ", ".join(f"{n}-light/dark.svg" for n in DIAGRAMS))
