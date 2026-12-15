import io
from pathlib import Path
import json
import os
import sqlite3
import struct
import sys

import pytest

from bim2data import UnsupportedFormat, convert, read
from bim2data.diff import diff_datasets
from bim2data.model import Dataset
from bim2data import writers as W

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "examples"))
import make_samples  # noqa: E402


@pytest.fixture(scope="session")
def samples(tmp_path_factory):
    d = tmp_path_factory.mktemp("samples")
    make_samples.build_ifc(str(d / "house.ifc"), version=1)
    make_samples.build_ifc(str(d / "house-v2.ifc"), version=2)
    make_samples.build_dxf(str(d / "plan.dxf"))
    return d


@pytest.fixture(scope="session")
def house(samples):
    return read(str(samples / "house.ifc"))


@pytest.fixture(scope="session")
def plan(samples):
    return read(str(samples / "plan.dxf"))


def by_name(ds, name):
    return [r for r in ds.records if r.get("name") == name]


# ------------------------------------------------------------------ IFC

def test_ifc_reads_elements_and_skips_openings(house):
    classes = {r["ifc_class"] for r in house.records}
    assert {"IfcWall", "IfcSlab", "IfcColumn", "IfcDoor", "IfcWindow", "IfcSpace"} <= classes
    assert "IfcOpeningElement" not in classes
    assert house.meta["schema"] == "IFC4"
    assert house.meta["length_unit_in_metres"] == 1.0


def test_ifc_properties_types_materials_location(house):
    w = by_name(house, "W002")[0]
    assert w["type_name"] == "EXT-300 Brick cavity"
    assert w["materials"] == ["Brick masonry"]
    assert w["psets"]["Pset_WallCommon"]["FireRating"] == "1HR"
    assert w["quantities"]["Qto_WallBaseQuantities"]["NetVolume"] == pytest.approx(9.0)
    assert w["storey"] == "Ground Floor" and w["facility"] == "House A" and w["location"] == "Ground Floor"
    space = by_name(house, "G.01")[0]
    assert space["storey"] == "Ground Floor", "spaces are aggregated, not contained, under storeys"


def test_ifc_classification(house):
    ext = by_name(house, "W002")[0]
    assert (ext["masterformat"], ext["uniformat"]) == ("04", "B2010")
    drywall = by_name(house, "W004")[0]
    assert (drywall["masterformat"], drywall["uniformat"]) == ("09", "C1010"), "steel stud must not win over gypsum"
    base = by_name(house, "S001")[0]
    assert (base["masterformat"], base["uniformat"]) == ("03", "A1030")
    door = by_name(house, "D001")[0]
    assert door["uniformat"] == "B2030"
    assert by_name(house, "G.01")[0]["classification_basis"] == "space"
    assert by_name(house, "Generic Model 1")[0]["classification_basis"] == "unmapped"


def test_ifc_geometry_quantities(house):
    w = by_name(house, "W002")[0]
    assert w["geometry"]["volume_m3"] == pytest.approx(9.0, rel=1e-3)
    col = by_name(house, "C001")[0]
    assert col["geometry"]["volume_m3"] == pytest.approx(0.27, rel=1e-3)
    assert len(house.meshes) >= 15


def test_takeoff_sums_only_extensive_quantities(house):
    rows = [r for r in house.tables["quantities"] if r["ifc_class"] == "IfcWall" and r["location"] == "Ground Floor"
            and r["masterformat"] == "04"]
    assert len(rows) == 1
    row = rows[0]
    assert row["count"] == 5 and row["elements_with_qto"] == 4
    assert row["NetVolume"] == pytest.approx(34.2)
    assert row["geometry_volume_m3"] == pytest.approx(41.4, rel=1e-3)
    assert "Width" not in row and "Height" not in row


def test_ifc_qc(house):
    failing = {c["check"]: c["failing"] for c in house.tables["qc_summary"]}
    assert failing["possible_duplicate"] == 1
    assert failing["proxy_element"] == 1
    assert failing["no_location"] == 1
    assert failing["duplicate_globalid"] == 0
    assert failing["no_material"] == 2  # door and window


# ------------------------------------------------------------------ DXF

def test_dxf_entities_blocks_text(plan):
    assert plan.meta["units"] == "millimetres"
    doors = [r for r in plan.records if r["type"] == "INSERT"]
    assert len(doors) == 4
    assert {d.get("attributes", {}).get("MARK") for d in doors} == {"D01", "D02", "D03", None}
    blocks = plan.tables["blocks"]
    assert blocks[0]["block"] == "DOOR-900" and blocks[0]["count"] == 4
    texts = {t["text"] for t in plan.tables["text"]}
    assert "KITCHEN\nBuilt-in units" in texts and "D03" in texts


def test_dxf_lengths_and_areas(plan):
    outer = [r for r in plan.records if r["type"] == "LWPOLYLINE"][0]
    assert outer["length"] == pytest.approx(36000) and outer["area"] == pytest.approx(80_000_000)
    hatch = [r for r in plan.records if r["type"] == "HATCH"][0]
    assert hatch["area"] == pytest.approx(4700 * 7400)
    circle = [r for r in plan.records if r["type"] == "CIRCLE"][0]
    assert circle["length"] == pytest.approx(2 * 3.141592653589793 * 400, rel=1e-4)
    wall = [r for r in plan.tables["layers"] if r["layer"] == "A-WALL"][0]
    assert wall["total_length_m"] == pytest.approx(84.4)


def test_dxf_qc(plan):
    failing = {c["check"]: c["failing"] for c in plan.tables["qc_summary"]}
    assert failing["duplicate_entity"] == 1
    assert failing["zero_length"] == 1
    assert failing["layer_zero"] == 1
    assert failing["hidden_layer_content"] == 1
    assert failing["block_without_attributes"] == 1


def test_dxf_svg(plan):
    assert plan.svg.lstrip().startswith("<?xml") and 'width="100%"' in plan.svg[:400]


# ------------------------------------------------------------------ outputs

def test_convert_all_formats(samples, tmp_path):
    res = convert(str(samples / "house.ifc"), out_dir=str(tmp_path / "out"))
    names = set(res.manifest["files"])
    for ext in ("jsonl", "xlsx", "sqlite", "glb", "elements.csv", "properties.csv", "quantities.csv", "qc_issues.csv"):
        assert f"house.{ext}" in names
    m = json.load(open(tmp_path / "out" / "manifest.json"))
    assert len(m["source_sha256"]) == 64 and m["element_count"] == len(res.dataset.records)

    from openpyxl import load_workbook

    wb = load_workbook(tmp_path / "out" / "house.xlsx", read_only=True)
    assert wb.sheetnames[:3] == ["Summary", "QC summary", "Quantities"]
    assert {"Elements", "Properties", "QC issues"} <= set(wb.sheetnames)

    con = sqlite3.connect(tmp_path / "out" / "house.sqlite")
    n = con.execute("select count(*) from elements where ifc_class='IfcWall'").fetchone()[0]
    assert n == 11
    v = con.execute("select json_extract(record_json, '$.geometry.volume_m3') from elements where name='C001'").fetchone()[0]
    assert v == pytest.approx(0.27, rel=1e-3)


def test_never_overwrites_without_force(samples, tmp_path):
    out = str(tmp_path / "o")
    convert(str(samples / "plan.dxf"), out_dir=out, formats=["csv"])
    with pytest.raises(FileExistsError):
        convert(str(samples / "plan.dxf"), out_dir=out, formats=["csv"])
    convert(str(samples / "plan.dxf"), out_dir=out, formats=["csv"], force=True)


def test_glb_is_valid(samples, tmp_path):
    res = convert(str(samples / "house.ifc"), out_dir=str(tmp_path / "g"), formats=["glb"])
    data = open(tmp_path / "g" / "house.glb", "rb").read()
    magic, version, length = struct.unpack("<III", data[:12])
    assert magic == 0x46546C67 and version == 2 and length == len(data)
    jlen, jtype = struct.unpack("<II", data[12:20])
    assert jtype == 0x4E4F534A
    gltf = json.loads(data[20:20 + jlen])
    blen, btype = struct.unpack("<II", data[20 + jlen:28 + jlen])
    assert btype == 0x004E4942 and blen == gltf["buffers"][0]["byteLength"]
    for view in gltf["bufferViews"]:
        assert view["byteOffset"] % 4 == 0 and view["byteOffset"] + view["byteLength"] <= blen
    ids = {n.get("name") for n in gltf["nodes"]}
    assert by_name(res.dataset, "W002")[0]["id"] in ids


def test_excel_cells_never_become_formulas():
    assert W._cell("=HYPERLINK(\"x\")") == "'=HYPERLINK(\"x\")"
    assert W._cell("-12.5") == "-12.5"
    assert W._cell("x" * 40000).endswith("[truncated]")


def test_flatten():
    flat = W.flatten({"id": "a", "psets": {"P": {"x": 1}}, "type_psets": {"T": {"y": [1, 2]}},
                      "attributes": {"MARK": "D1"}, "materials": ["A", "B"]})
    assert flat == {"id": "a", "P.x": 1, "type:T.y": "1; 2", "attr.MARK": "D1", "materials": "A; B"}


def test_closed_formats_explain_themselves(tmp_path):
    p = tmp_path / "model.rvt"
    p.write_bytes(b"\0")
    with pytest.raises(UnsupportedFormat, match="Export > IFC"):
        read(str(p))


# ------------------------------------------------------------------ diff

def test_diff(samples):
    d = diff_datasets(read(str(samples / "house.ifc"), qc=False), read(str(samples / "house-v2.ifc"), qc=False))
    assert (d.meta["added"], d.meta["removed"], d.meta["modified"]) == (1, 1, 2)
    added = [r for r in d.records if r["change"] == "added"][0]
    assert added["ifc_class"] == "IfcLightFixture"
    moves = {c["id"]: c["delta"] for c in d.tables["field_changes"] if c["field"] == "centre_shift"}
    assert pytest.approx(0.5) in list(moves.values())
    wall_change = [q for q in d.tables["quantity_change"] if q["masterformat"] == "04"][0]
    assert wall_change["count_change"] == -1 and wall_change["volume_change_m3"] == pytest.approx(-7.2, rel=1e-3)


# ------------------------------------------------------------------ MCP

def _rpc(lines):
    from bim2data import mcp

    out = io.StringIO()
    mcp.serve(io.StringIO("\n".join(json.dumps(m) for m in lines) + "\n"), out)
    return [json.loads(x) for x in out.getvalue().splitlines()]


def test_mcp(samples):
    path = str(samples / "house.ifc")
    replies = _rpc([
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "quantity_takeoff", "arguments": {"path": path, "group_by": ["masterformat"]}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "sql_query", "arguments": {"path": path, "sql": "DROP TABLE elements"}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "query_elements", "arguments": {"path": path, "property": "FireRating", "property_value": "30MIN"}}},
    ])
    assert len(replies) == 5  # the notification gets no reply
    assert replies[0]["result"]["serverInfo"]["name"] == "bim2data"
    assert len(replies[1]["result"]["tools"]) == 12
    rows = replies[2]["result"]["structuredContent"]["rows"]
    assert {r["masterformat"] for r in rows} >= {"03", "04", "08", "09"}
    assert replies[3]["result"]["isError"] is True
    hits = replies[4]["result"]["structuredContent"]
    assert hits["matched"] == 1 and hits["elements"][0]["name"] == "D001"


# ------------------------------------------------------------------ rules, BCF, diff GLB

def _rules_file(tmp_path, rules):
    p = tmp_path / "rules.json"
    p.write_text(json.dumps({"rules": rules}))
    return str(p)


def test_rules(samples, tmp_path):
    from bim2data.rules import RulesError, load_rules

    path = _rules_file(tmp_path, [
        {"name": "fire", "select": {"ifc_class": "IfcWall", "Pset_WallCommon.IsExternal": True},
         "require": ["Pset_WallCommon.FireRating"], "severity": "error"},
        {"name": "interior fire", "select": {"ifc_class": "IfcWall", "Pset_WallCommon.IsExternal": False},
         "require": ["Pset_WallCommon.FireRating"]},
        {"name": "unique names", "select": {"ifc_class": "IfcWall"}, "unique": ["name"]},
        {"name": "pattern", "select": {"ifc_class": "IfcDoor*"}, "pattern": {"name": "^D\\d{3}$"}},
        {"name": "thin", "select": {"ifc_class": "IfcWall"}, "range": {"Qto_WallBaseQuantities.Width": [0.2, 1]}},
        {"name": "no proxies", "forbid": {"ifc_class": "IfcBuildingElementProxy"}},
        {"name": "layers", "select": {"type": "LINE"}, "allowed": {"layer": ["A-*"]}},
    ])
    ds = read(str(samples / "house.ifc"), geometry=False, rules=path)
    f = {c["check"]: (c["failing"], c.get("selected")) for c in ds.tables["qc_summary"] if c["check"].startswith("rule:")}
    assert f["rule: fire"] == (0, 9)
    assert f["rule: interior fire"] == (2, 2)          # drywall walls have an empty FireRating
    assert f["rule: unique names"][0] == 2              # the planted duplicate W001
    assert f["rule: pattern"] == (0, 1)
    assert f["rule: thin"][0] == 0                      # walls without Qto are skipped, not failed
    assert f["rule: no proxies"] == (1, 18)
    assert f["rule: layers"] == (0, 0)                  # nothing selected in an IFC
    with pytest.raises(RulesError):
        load_rules(_rules_file(tmp_path, [{"name": "empty"}]))


def test_example_rules_parse():
    from bim2data.rules import load_rules

    here = os.path.join(HERE, "..", "examples")
    assert load_rules(os.path.join(here, "rules.json")) == load_rules(os.path.join(here, "rules.yaml"))


def test_bcf(house, tmp_path):
    import zipfile

    from bim2data.bcf import qc_to_bcf

    n = qc_to_bcf(house, str(tmp_path / "qc.bcf"))
    z = zipfile.ZipFile(tmp_path / "qc.bcf")
    names = z.namelist()
    assert "bcf.version" in names and n == sum(1 for x in names if x.endswith("markup.bcf"))
    dup = [r for r in house.tables["qc_issues"] if r["check"] == "possible_duplicate"][0]["id"]
    assert any(dup in z.read(x).decode() for x in names if x.endswith(".bcfv"))


def test_diff_outputs(samples, tmp_path):
    from bim2data.cli import main

    out = tmp_path / "d"
    assert main(["diff", str(samples / "house.ifc"), str(samples / "house-v2.ifc"), "-o", str(out)]) == 0
    for f in ("diff.xlsx", "changes.csv", "field_changes.csv", "quantity_change.csv", "diff.glb", "changes.bcf"):
        assert (out / f).exists(), f
    data = open(out / "diff.glb", "rb").read()
    jlen = struct.unpack("<I", data[12:16])[0]
    gltf = json.loads(data[20:20 + jlen])
    changes = {n.get("extras", {}).get("change") for n in gltf["nodes"]}
    assert {"removed", "modified", "unchanged"} <= changes


def test_cli_qc_gate(samples, tmp_path):
    from bim2data.cli import main

    assert main(["qc", str(samples / "house.ifc"), "--fast", "--fail-on", "error"]) == 0
    assert main(["qc", str(samples / "house.ifc"), "--fast", "--fail-on", "warning"]) == 1


# ------------------------------------------------------------------ schedules, estimate, report

PRICES = "code,description,ifc_class,masterformat,type_name,material,unit,rate\n" \
         "1,Doors,IfcDoor,,,,ea,800\n2,Slabs,IfcSlab,,,,m2,100\n3,Any wall,IfcWall,,,,m3,300\n4,Gypsum,IfcWall,09,,,m3,200\n"


def test_schedules(house):
    doors = house.tables["schedule_doors"]
    assert doors[0]["mark"] == "D001" and doors[0]["fire_rating"] == "30MIN" and doors[0]["width_m"] == 0.95
    rooms = house.tables["schedule_rooms"]
    assert rooms[0]["number"] == "G.01" and rooms[0]["area_m2"] > 30 and rooms[0]["name"]
    assert house.tables["schedule_area_by_storey"][0]["rooms"] == 1


def test_estimate(samples, tmp_path):
    from bim2data.estimate import PriceBookError, load_prices

    book = tmp_path / "p.csv"
    book.write_text(PRICES)
    ds = read(str(samples / "house.ifc"), prices=str(book), currency="EUR")
    lines = {r["price_line"]: r for r in ds.tables["estimate"] if r.get("price_line")}
    assert lines[1]["quantity"] == 1 and lines[1]["amount"] == 800
    assert lines[4]["elements"] >= 1  # the more specific gypsum line beats the generic wall line
    total = ds.tables["estimate"][-1]["amount"]
    assert total == pytest.approx(sum(r["amount"] for r in lines.values()), abs=0.05)
    assert ds.meta["estimate_total"] == total and ds.meta["estimate_coverage_percent"] < 100
    assert any(u["ifc_class"] == "IfcColumn" for u in ds.tables["estimate_unpriced"])
    assert any("NOT in the total" in w for w in ds.warnings)
    bad = tmp_path / "bad.csv"
    bad.write_text("ifc_class,unit,rate\nIfcWall,furlongs,5\n")
    with pytest.raises(PriceBookError):
        load_prices(str(bad))


def test_html_report(samples, tmp_path):
    book = tmp_path / "p.csv"
    book.write_text(PRICES)
    res = convert(str(samples / "house.ifc"), out_dir=str(tmp_path / "o"), prices=str(book), formats=["html"])
    page = open([f for f in res.files if f.endswith(".report.html")][0], encoding="utf-8").read()
    assert page.startswith("<!doctype html>") and "Cost estimate" in page and "Door schedule" in page
    assert "<script" not in page.lower()  # self-contained and inert


def test_ids(samples, tmp_path):
    from bim2data.cli import main
    from bim2data.idscheck import IdsError

    ids_file = str(Path(__file__).resolve().parent.parent / "examples" / "sample.ids")
    ds = read(str(samples / "house.ifc"), ids=ids_file)
    status = {s["specification"]: s["status"] for s in ds.tables["ids_summary"]}
    assert status["Windows need a fire rating"] == "FAIL" and status["Walls have a material"] == "pass"
    assert any(f["name"] == "WN001" and "property set" in f["reason"] for f in ds.tables["ids_failures"])
    assert main(["ids", str(samples / "house.ifc"), ids_file]) == 1
    with pytest.raises(IdsError):
        read(str(samples / "house.ifc"), ids=str(tmp_path / "missing.ids"))


def test_parquet(samples, tmp_path):
    import pyarrow.parquet as pq

    res = convert(str(samples / "house.ifc"), out_dir=str(tmp_path / "pq"), formats=["parquet"])
    el = [f for f in res.files if f.endswith(".elements.parquet")][0]
    assert pq.read_table(el).num_rows == len(res.dataset.records)


def test_takeoff_command_never_sums_dimensions(samples, tmp_path, capsys):
    from bim2data.cli import main
    from bim2data.mcp import quantity_takeoff

    out = tmp_path / "t.csv"
    assert main(["takeoff", str(samples / "house.ifc"), "--by", "ifc_class", "--csv", str(out)]) == 0
    assert out.exists() and "IfcWall" in capsys.readouterr().out
    rows = quantity_takeoff({"path": str(samples / "house.ifc"), "group_by": ["ifc_class"]})["rows"]
    assert not any(k.lower() in ("width", "height", "thickness") for r in rows for k in r)


def test_default_formats_need_no_optional_dependency():
    from bim2data.cli import _formats

    assert "parquet" not in _formats("default") and "parquet" in _formats("all")


# ---------------------------------------------------------------- floor plans as pictures (bim2data.plans)

def test_plan_rules_classify_blocks_before_layers():
    from bim2data.plans import classify, load_rules

    rules = load_rules(None)
    assert classify("DOOR-900", "A-DOOR", rules)[0] == "door_single"
    assert classify("Door - Double 1800", "0", rules)[0] == "door_double"
    assert classify("WC-01", "P-FIXT", rules)[0] == "toilet"
    assert classify("蹲便器", "0", rules)[0] == "squat_toilet"
    assert classify("Bathroom label", "A-ANNO", rules)[0] is None   # "bathroom" is not a bathtub
    assert classify(None, "A-WALL", rules)[0] == "wall"
    assert classify(None, "A-GLAZ-CURT", rules)[0] == "curtain_wall"
    assert classify("TITLEBLOCK", "0", rules)[0] is None


def test_plan_user_rules_rejects_unknown_class(tmp_path):
    from bim2data.plans import load_rules

    p = tmp_path / "rules.json"
    p.write_text(json.dumps({"block": [["^KITCH", "kitchen"]]}))
    with pytest.raises(ValueError, match="kitchen"):
        load_rules(str(p))
    p.write_text(json.dumps({"block": [["^MYDOOR", "door_double"]]}))
    from bim2data.plans import classify

    assert classify("MYDOOR-A", "0", load_rules(str(p)))[0] == "door_double"


def test_wall_ring_keeps_the_room_empty():
    """A closed wall around a room is a ring: filling its label must not paint the room as wall."""
    cv2 = pytest.importorskip("cv2")
    import numpy as np

    from bim2data.plans import piece_polygons

    m = np.zeros((200, 200), np.uint8)
    cv2.rectangle(m, (20, 20), (180, 180), 1, 1)
    cv2.rectangle(m, (28, 28), (172, 172), 1, 1)   # double-line wall, 8 px thick
    polys = piece_polygons(m)
    assert len(polys) == 1
    filled = np.zeros_like(m)
    cv2.fillPoly(filled, [polys[0].astype(np.int32)], 1)
    assert filled[100, 100] == 0           # room interior stays empty
    assert filled[24, 100] == 1            # wall body is labelled
    assert 0.1 < filled.mean() < 0.25      # a ring, not a solid square


def test_label_drawing_writes_yolo_tiles(samples, tmp_path):
    pytest.importorskip("cv2")
    from bim2data.plans import CLASSES, label_drawing

    r = label_drawing(str(samples / "plan.dxf"), str(tmp_path / "ds"))
    assert r["tiles"] == 1 and r["unit_in_metres"] == 0.001
    assert r["instances"]["door_single"] == 4      # DOOR-900 inserts on A-DOOR
    assert r["instances"]["wall"] >= 1
    assert r["block_coverage"] == 1.0
    lines = (tmp_path / "ds" / "labels").glob("*.txt").__next__().read_text().splitlines()
    for ln in lines:
        v = ln.split()
        assert 0 <= int(v[0]) < len(CLASSES) and len(v) >= 7 and len(v) % 2 == 1
        assert all(0.0 <= float(x) <= 1.0 for x in v[1:])
    assert "names:" in (tmp_path / "ds" / "dataset.yaml").read_text()
    img = next((tmp_path / "ds" / "images").glob("*.png"))
    from PIL import Image

    assert Image.open(img).size == (1000, 1000)


def test_label_cli_refuses_ifc_and_reports(samples, tmp_path, capsys):
    pytest.importorskip("cv2")
    from bim2data.cli import main

    assert main(["label", str(samples / "house.ifc"), "-o", str(tmp_path / "x")]) == 2
    assert main(["label", str(samples / "plan.dxf"), "-o", str(tmp_path / "y")]) == 0
    assert "door_single 4" in capsys.readouterr().out


def test_image_dataset_writes_detections_table(tmp_path):
    ds = Dataset(kind="image", records=[{"id": "E1", "class": "door_single", "group": "door", "confidence": 0.9}],
                 tables={"element_counts": [{"class": "door_single", "count": 1}]}, meta={"detections": 1})
    assert ds.main_table == "detections"
    files = W.write_csv(ds, str(tmp_path), "plan")
    assert any(f.endswith("plan.detections.csv") for f in files)


def test_label_room_outline_keeps_its_shape(tmp_path):
    """A closed outline on a room/area layer becomes one room polygon, concave as drawn (not a hull)."""
    pytest.importorskip("cv2")
    import ezdxf
    import numpy as np

    from bim2data.plans import CLASSES, label_drawing

    doc = ezdxf.new()
    doc.header["$INSUNITS"] = 6  # metres
    msp = doc.modelspace()
    l_shape = [(0, 0), (8, 0), (8, 3), (3, 3), (3, 6), (0, 6)]
    msp.add_lwpolyline(l_shape, close=True, dxfattribs={"layer": "A-AREA"})
    msp.add_lwpolyline([(-0.2, -0.2), (8.2, -0.2), (8.2, 6.2), (-0.2, 6.2)], close=True, dxfattribs={"layer": "A-WALL"})
    path = tmp_path / "room.dxf"
    doc.saveas(path)
    r = label_drawing(str(path), str(tmp_path / "ds"))
    assert r["instances"].get("room") == 1
    room_id = CLASSES.index("room")
    line = [ln for ln in next((tmp_path / "ds" / "labels").glob("*.txt")).read_text().splitlines()
            if ln.split()[0] == str(room_id)][0]
    p = np.array(line.split()[1:], float).reshape(-1, 2) * 1000
    area = 0.5 * abs(np.dot(p[:, 0], np.roll(p[:, 1], 1)) - np.dot(p[:, 1], np.roll(p[:, 0], 1)))
    assert abs(area / 50 ** 2 - 33.0) < 1.0     # 8x3 + 3x3 = 33 m2, not the 48 m2 hull


def _ins(block, x, cls=None, why="", layer="0"):
    import numpy as np
    sq = np.array([[x, 0], [x + 40, 0], [x + 40, 40], [x, 40], [x, 0]], float)
    return {"block": block, "cls": cls, "why": why, "layer": layer, "lines": [sq], "fills": [], "text": [], "handle": None}


def test_vote_blocks_pools_inserts_and_flags_conflicts():
    import numpy as np

    from bim2data.plans import vote_blocks

    items = ([_ins("X17", 100 * i) for i in range(5)]                                  # anonymous name: model decides
             + [_ins("DOOR-900", 1000 + 100 * i, "door_single", "block DOOR-900") for i in range(3)]  # name decides
             + [_ins("Z9", 2000)])                                                       # never seen by the model
    boxes, scores, cls = [], [], []
    for i in range(5):            # X17: four toilets and one misread sink
        boxes.append([100 * i, 0, 100 * i + 40, 40]); scores.append(0.8); cls.append("toilet" if i else "sink")
    for i in range(3):            # DOOR-900 looks like a window to the model: a conflict to review
        boxes.append([1000 + 100 * i, 0, 1000 + 100 * i + 40, 40]); scores.append(0.9); cls.append("window")
    _assign, table, used = vote_blocks(items, np.array(boxes, float), np.array(scores), cls)
    by = {r["block"]: r for r in table}
    assert by["X17"]["class"] == "toilet" and by["X17"]["class_source"] == "model vote"
    assert by["X17"]["model_agreement"] == 0.8
    assert by["DOOR-900"]["class"] == "door_single" and by["DOOR-900"]["conflict"] is True
    assert by["Z9"]["class"] is None and by["Z9"]["class_source"] == "unresolved"
    assert used == set(range(8))


def test_vote_blocks_needs_agreement():
    import numpy as np

    from bim2data.plans import vote_blocks

    items = [_ins("Q", 100 * i) for i in range(4)]
    boxes = [[100 * i, 0, 100 * i + 40, 40] for i in range(4)]
    _a, table, _u = vote_blocks(items, np.array(boxes, float), np.full(4, 0.7), ["sink", "toilet", "sink", "toilet"])
    assert table[0]["class"] is None    # a 50/50 split is not a decision


def test_bundled_samples_match_examples():
    import filecmp
    from bim2data.cli import SAMPLES

    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    names = sorted(os.listdir(SAMPLES))
    assert "sample-house.ifc" in names and "sample-plan.dxf" in names
    for n in names:
        assert filecmp.cmp(os.path.join(SAMPLES, n), os.path.join(here, "examples", n), shallow=False), n


def test_demo_runs_on_bundled_samples(tmp_path, capsys):
    from bim2data.cli import main

    out = tmp_path / "demo"
    assert main(["demo", "-o", str(out)]) == 0
    for rel in ("house/sample-house.report.html", "house/sample-house.xlsx", "house/sample-house.glb",
                "plan/sample-plan.svg", "diff/diff.glb", "diff/changes.csv", "edit/sample-house.rated.ifc",
                "edit/changes.csv"):
        assert (out / rel).exists(), rel
    text = capsys.readouterr().out
    assert "1 added · 1 removed · 2 modified" in text
    assert main(["demo", "-o", str(out)]) == 2  # refuses to overwrite without --force


def test_demo_paths_across_windows_drives(monkeypatch):
    from bim2data import cli

    def other_drive(path, start=None):
        raise ValueError("path is on mount 'C:', start on mount 'D:'")

    monkeypatch.setattr(cli.os.path, "relpath", other_drive)
    assert cli._shown("C:/out/demo") == "C:/out/demo"


# --- writing properties back to IFC ------------------------------------------------------------------------

HOUSE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples", "sample-house.ifc")


def _wall(path=HOUSE, name="W001"):
    return next(r for r in read(path, geometry=False).records if r["name"] == name)


def test_apply_edits_writes_a_new_file_and_leaves_the_source(tmp_path):
    from bim2data.edit import apply_edits

    before = open(HOUSE, "rb").read()
    w = _wall()["id"]
    out = tmp_path / "edited.ifc"
    res = apply_edits(HOUSE, [
        {"id": w, "set": "Pset_WallCommon", "name": "FireRating", "value": "2HR"},
        {"id": w, "set": "Pset_WallCommon", "name": "LoadBearing", "value": "false"},
        {"id": w, "set": "Pset_WallCommon", "name": "IsExternal", "value": True},  # already true
        {"id": w, "set": "Pset_Custom", "name": "Inspected", "value": "true"},
        {"id": w, "set": None, "name": "Name", "value": "W001-A"},
        {"id": w, "set": "Qto_WallBaseQuantities", "name": "Length", "value": "3"},
        {"id": "no-such-guid", "set": "Pset_WallCommon", "name": "FireRating", "value": "x"},
    ], out_path=str(out))
    assert open(HOUSE, "rb").read() == before
    assert res["changed"] == 4 and res["unchanged"] == 1 and len(res["problems"]) == 2
    assert {c["how"] for c in res["changes"]} == {"updated", "added", "attribute"}
    w2 = _wall(str(out), "W001-A")
    assert w2["psets"]["Pset_WallCommon"] == {"IsExternal": True, "FireRating": "2HR", "LoadBearing": False}
    assert w2["psets"]["Pset_Custom"] == {"Inspected": True}


def test_apply_refuses_to_overwrite(tmp_path):
    from bim2data.edit import EditError, apply_edits

    edit = [{"id": _wall()["id"], "set": "Pset_WallCommon", "name": "FireRating", "value": "2HR"}]
    with pytest.raises(EditError):
        apply_edits(HOUSE, edit, out_path=HOUSE)
    out = tmp_path / "x.ifc"
    out.write_text("keep")
    with pytest.raises(EditError):
        apply_edits(HOUSE, edit, out_path=str(out))
    assert out.read_text() == "keep"


def test_untouched_round_trip_changes_nothing(tmp_path):
    from bim2data.edit import apply_table

    convert(HOUSE, out_dir=str(tmp_path / "o"), formats=["xlsx", "csv"])
    for name in ("sample-house.xlsx", "sample-house.elements.csv", "sample-house.properties.csv"):
        res = apply_table(HOUSE, str(tmp_path / "o" / name), dry_run=True)
        assert res["changed"] == 0 and not res["problems"], (name, res["changes"][:3], res["problems"][:3])


def test_round_trip_through_excel(tmp_path):
    from openpyxl import load_workbook

    from bim2data.cli import main

    convert(HOUSE, out_dir=str(tmp_path / "o"), formats=["xlsx"])
    book = tmp_path / "o" / "sample-house.xlsx"
    wb = load_workbook(book)
    ws = wb["Elements"]
    head = [c.value for c in ws[1]]
    row = next(r for r in ws.iter_rows(min_row=2) if r[head.index("name")].value == "W001")
    row[head.index("Pset_WallCommon.FireRating")].value = "90 min"
    wb.save(book)
    out = tmp_path / "edited.ifc"
    assert main(["apply", HOUSE, str(book), "-o", str(out)]) == 0
    assert _wall(str(out))["psets"]["Pset_WallCommon"]["FireRating"] == "90 min"


def test_set_command_with_filters(tmp_path, capsys):
    from bim2data.cli import main

    out = tmp_path / "fr.ifc"
    assert main(["set", HOUSE, "--where", "ifc_class=IfcWall", "--where", "Pset_WallCommon.IsExternal=true",
                 "--value", "Pset_WallCommon.FireRating=2HR", "-o", str(out)]) == 0
    recs = read(str(out), geometry=False).records
    external = [r for r in recs if r["ifc_class"] == "IfcWall" and r["psets"].get("Pset_WallCommon", {}).get("IsExternal")]
    assert external and all(r["psets"]["Pset_WallCommon"]["FireRating"] == "2HR" for r in external)
    inner = [r for r in recs if r["ifc_class"] == "IfcWall" and r not in external]
    assert all(r["psets"].get("Pset_WallCommon", {}).get("FireRating") != "2HR" for r in inner)
    assert main(["set", HOUSE, "--where", "ifc_class=IfcBeam", "--value", "Tag=x", "--dry-run"]) == 1


def test_mcp_set_properties_previews_by_default(tmp_path):
    from bim2data.mcp import handle

    out = tmp_path / "m.ifc"
    args = {"path": HOUSE, "where": {"ifc_class": "IfcWall", "Pset_WallCommon.IsExternal": True},
            "values": {"Pset_WallCommon.FireRating": "2HR"}, "out_path": str(out)}
    r = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "set_properties", "arguments": args}})
    sc = r["result"]["structuredContent"]
    assert sc["dry_run"] and sc["changed"] > 0 and not out.exists()
    r = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": "set_properties", "arguments": {**args, "dry_run": False}}})
    assert r["result"]["structuredContent"]["out_path"] == str(out) and out.exists()


def test_mcp_prompts():
    from bim2data.mcp import handle

    names = [p["name"] for p in handle({"jsonrpc": "2.0", "id": 1, "method": "prompts/list"})["result"]["prompts"]]
    assert names == ["audit_model", "takeoff_report", "compare_versions", "fill_properties"]
    r = handle({"jsonrpc": "2.0", "id": 2, "method": "prompts/get",
                "params": {"name": "takeoff_report", "arguments": {"path": "/m.ifc"}}})
    assert "/m.ifc" in r["result"]["messages"][0]["content"]["text"]
    assert "error" in handle({"jsonrpc": "2.0", "id": 3, "method": "prompts/get", "params": {"name": "takeoff_report"}})


def test_query_cli(capsys):
    from bim2data.cli import main

    assert main(["query", HOUSE, "SELECT COUNT(*) AS n FROM elements WHERE ifc_class='IfcWall'", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["rows"][0]["n"] == 11
    assert main(["query", HOUSE, "DELETE FROM elements"]) == 2


def test_readme_badge_and_plugin_match_the_code():
    import re

    from bim2data import __version__
    from bim2data.mcp import PROMPTS, TOOLS

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    readme = open(os.path.join(root, "README.md"), encoding="utf-8").read()
    assert f"MCP-{len(TOOLS)}%20tools" in readme
    for name, *_ in TOOLS:
        assert f"`{name}`" in readme, name
    for name, *_ in PROMPTS:
        assert f"`{name}`" in readme, name
    plugin = json.load(open(os.path.join(root, "plugins", "bim2data", ".claude-plugin", "plugin.json")))
    market = json.load(open(os.path.join(root, ".claude-plugin", "marketplace.json")))
    assert plugin["version"] == market["plugins"][0]["version"] == __version__
    mcp_cfg = json.load(open(os.path.join(root, "plugins", "bim2data", ".mcp.json")))
    assert mcp_cfg["mcpServers"]["bim2data"]["args"][-1] == "mcp"
    skill = open(os.path.join(root, "plugins", "bim2data", "skills", "bim2data", "SKILL.md"), encoding="utf-8").read()
    assert re.match(r"---\nname: bim2data\ndescription: .{100,}\n---\n", skill)


# --- IFC5 / IFCX ------------------------------------------------------------------------------------------------

def _ifcx(path, data, imports=()):
    path.write_text(json.dumps({"header": {"id": path.name, "ifcxVersion": "ifcx_alpha", "dataVersion": "1.0.0",
                                           "author": "test", "timestamp": "2026-01-01"},
                                "imports": [{"uri": u} for u in imports], "schemas": {}, "data": data}))
    return str(path)


CLS = lambda c: {"bsi::ifc::class": {"code": c}}  # noqa: E731
U = ["11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222",
     "33333333-3333-4333-8333-333333333333", "44444444-4444-4444-8444-444444444444",
     "55555555-5555-4555-8555-555555555555"]


def test_ifcx_composition_rules(tmp_path):
    from bim2data.ifcx import guid_to_uuid, read_ifcx, uuid_to_guid

    base = _ifcx(tmp_path / "base.ifcx", [
        {"path": U[0], "children": {"Site": U[1]}, "attributes": CLS("IfcProject")},
        {"path": U[1], "children": {"Level_1": U[2]}, "attributes": CLS("IfcSite")},
        {"path": U[2], "children": {"Wall": U[3], "Door": U[4]},
         "attributes": {**CLS("IfcBuildingStorey"), "bsi::ifc::prop::Name": "Level 1"}},
        {"path": U[3], "inherits": {"type": "t1"}, "attributes": {**CLS("IfcWall"), "bsi::ifc::prop::IsExternal": True}},
        {"path": "t1", "attributes": {**CLS("IfcWall"), "bsi::ifc::prop::TypeName": "WT-200",
                                      "bsi::ifc::prop::Height": 3.0}},
        {"path": U[4], "attributes": CLS("IfcDoor")},
    ])
    ds = read_ifcx(base, geometry=False)
    wall = next(r for r in ds.records if r["ifc_class"] == "IfcWall")
    assert wall["storey"] == "Level 1" and wall["type_name"] == "WT-200"
    assert wall["psets"]["IFC5"]["IsExternal"] is True and wall["quantities"]["IFC5"]["Height"] == 3.0  # via the type
    assert wall["id"] == uuid_to_guid(U[3]) and guid_to_uuid(wall["id"]) == U[3]
    # a later layer overrides a value, removes a child, and is found through the import
    top = _ifcx(tmp_path / "top.ifcx", [
        {"path": U[3], "attributes": {"bsi::ifc::prop::IsExternal": False}},
        {"path": U[2], "children": {"Door": None}},
    ], imports=["base.ifcx"])
    ds2 = read_ifcx(top, geometry=False)
    assert ds2.meta["layers"] == ["base.ifcx", "top.ifcx"]
    assert [r["ifc_class"] for r in ds2.records] == ["IfcWall"]
    assert ds2.records[0]["psets"]["IFC5"]["IsExternal"] is False


def test_ifcx_round_trip_matches_the_ifc4_model(tmp_path):
    from bim2data.diff import diff_datasets
    from bim2data.ifcx import write_ifcx

    for src in ("sample-house.ifc", "sample-house-v2.ifc"):
        path = os.path.join(os.path.dirname(HOUSE), src)
        out = tmp_path / (src + "x")
        res = write_ifcx(path, str(out))
        assert res["objects"] > 18
        doc = json.loads(out.read_text())
        assert doc["header"]["ifcxVersion"] == "ifcx_alpha" and doc["imports"]
        a, b = read(path), read(str(out))
        d = diff_datasets(a, b)
        assert d.meta["modified"] == d.meta["added"] == d.meta["removed"] == 0, d.records[:3]
        assert a.tables["quantities"] == b.tables["quantities"]
        assert [(q["check"], q["failing"]) for q in a.tables["qc_summary"]] == \
               [(q["check"], q["failing"]) for q in b.tables["qc_summary"]]


def test_ifcx_edits_become_a_layer(tmp_path):
    from bim2data.cli import main
    from bim2data.ifcx import write_ifcx

    base = tmp_path / "house.ifcx"
    write_ifcx(HOUSE, str(base))
    before = base.read_bytes()
    out = tmp_path / "rated.ifcx"
    assert main(["set", str(base), "--where", "ifc_class=IfcWall", "--where", "Pset_WallCommon.IsExternal=true",
                 "--value", "Pset_WallCommon.FireRating=2HR", "-o", str(out)]) == 0
    assert base.read_bytes() == before
    layer = json.loads(out.read_text())
    assert layer["imports"] == [{"uri": "house.ifcx"}] and 0 < len(layer["data"]) < 20
    walls = [r for r in read(str(out), geometry=False).records if r["ifc_class"] == "IfcWall"]
    ext = [w for w in walls if w["psets"]["Pset_WallCommon"].get("IsExternal")]
    assert ext and all(w["psets"]["Pset_WallCommon"]["FireRating"] == "2HR" for w in ext)


def test_convert_to_ifcx_and_layer_flag(tmp_path):
    res = convert(HOUSE, out_dir=str(tmp_path / "o"), formats=["ifcx"])
    out = [f for f in res.files if f.endswith(".ifcx")]
    assert out and read(out[0], geometry=False).meta["element_count"] == 18
    over = _ifcx(tmp_path / "o" / "extra.ifcx", [{"path": None or __import__("bim2data.ifcx", fromlist=["x"]).guid_to_uuid(
        _wall()["id"]), "attributes": {"bim2data::pset::Pset_WallCommon::FireRating": "4HR"}}])
    w = next(r for r in read(out[0], geometry=False, layers=[over]).records if r["name"] == "W001")
    assert w["psets"]["Pset_WallCommon"]["FireRating"] == "4HR"


# --- graph ---------------------------------------------------------------------------------------------------

def _edges(ds, relation):
    names = {r["id"]: r["name"] for r in ds.records}
    names.update({k: v.get("name") for k, v in ds.nodes.items()})
    return {(names.get(e["source"]), names.get(e["target"])) for e in ds.relations if e["relation"] == relation}


def test_graph_reads_the_relationships_ifc_states():
    ds = read(HOUSE, geometry=False)
    assert _edges(ds, "hosted_by") == {("D001", "W001"), ("WN001", "W001")}
    assert _edges(ds, "bounds") == {(w, "G.01") for w in ("W001", "W002", "W003", "W004")}
    assert ("G.01", "Apartment A") in _edges(ds, "in_zone")
    assert ("G.01", "Ground Floor") in _edges(ds, "part_of")  # spaces are aggregated, elements contained
    assert ("W001", "Ground Floor") in _edges(ds, "contained_in")
    assert ("W001", "EXT-300 Brick cavity") in _edges(ds, "instance_of")
    assert len(_edges(ds, "connected_to")) == 12
    assert {r["relation"] for r in ds.tables["relationships"]} >= {"hosted_by", "bounds", "made_of"}
    v2 = read(os.path.join(os.path.dirname(HOUSE), "sample-house-v2.ifc"), geometry=False)
    assert ("L001", "Lighting circuit 1") in _edges(v2, "in_system")
    assert ("Lighting circuit 1", "First Floor") in _edges(v2, "serves")


def test_graph_outputs_load_in_graph_tools(tmp_path):
    import csv
    import xml.etree.ElementTree as ET

    convert(HOUSE, str(tmp_path / "o"), formats=["graph", "sqlite"])
    g = json.loads((tmp_path / "o" / "graph" / "sample-house.graph.json").read_text())
    assert {n["id"] for n in g["nodes"]} >= {e["source"] for e in g["edges"]} | {e["target"] for e in g["edges"]}
    root = ET.parse(tmp_path / "o" / "graph" / "sample-house.graphml").getroot()
    ns = "{http://graphml.graphdrawing.org/xmlns}"
    assert sum(1 for _ in root.iter(ns + "edge")) == len(g["edges"])
    with open(tmp_path / "o" / "graph" / "neo4j" / "relationships.csv") as f:
        rows = list(csv.reader(f))
    assert rows[0][:3] == [":START_ID", ":END_ID", ":TYPE"] and len(rows) == len(g["edges"]) + 1
    docs = [json.loads(line) for line in (tmp_path / "o" / "graph" / "sample-house.context.jsonl").read_text().splitlines()]
    assert len(docs) == len(g["nodes"])
    wall = next(d for d in docs if d["metadata"].get("name") == "W001")
    assert "Hosts D001 (IfcDoor), WN001 (IfcWindow)." in wall["text"] and "Bounds space G.01" in wall["text"]
    con = sqlite3.connect(str(tmp_path / "o" / "sample-house.sqlite"))
    n = con.execute("SELECT COUNT(*) FROM relationships r JOIN elements e ON e.id = r.source_id "
                    "WHERE r.relation = 'hosted_by'").fetchone()[0]
    assert n == 2


def test_graph_cli_and_mcp(capsys):
    from bim2data import mcp
    from bim2data.cli import main

    assert main(["graph", HOUSE, "G.01"]) == 0
    out = capsys.readouterr().out
    assert "W004 (IfcWall)  --bounds-->  G.01 (IfcSpace)" in out
    res = mcp.get_relationships({"path": HOUSE})
    assert res["summary"]["edges_by_relation"]["hosted_by"] == 2
    with pytest.raises(mcp.ToolError, match="matches 2 nodes"):  # the sample has a duplicate W001
        mcp.get_relationships({"path": HOUSE, "element": "W001"})
    res = mcp.get_relationships({"path": HOUSE, "element": "D001", "relation": "hosted_by", "depth": 2})
    assert {n["name"] for n in res["nodes"]} == {"W001", "D001", "WN001"} and "Is hosted in W001" in res["context"]
    with pytest.raises(mcp.ToolError, match="No element"):
        mcp.get_relationships({"path": HOUSE, "element": "no such thing"})


def test_ifcx_graph_classes_ports_and_systems(tmp_path):
    from bim2data import graph as G

    P = ["a0000000-0000-4000-8000-0000000000%02d" % i for i in range(20)]
    path = _ifcx(tmp_path / "plant.ifcx", [
        {"path": P[0], "children": {"Bridge": P[1]}, "attributes": CLS("IfcProject")},
        {"path": P[1], "children": {"Pier": P[2]}, "attributes": CLS("IfcBridge")},
        # some exporters append the predefined type to the class code
        {"path": P[2], "children": {"Beam": P[3], "Pipe_A": P[4], "Pipe_B": P[5], "Space": P[9]},
         "attributes": CLS("IfcBridgePartPIER")},
        {"path": P[3], "attributes": CLS("IfcBeam")},
        {"path": P[4], "children": {"Out": P[6]}, "attributes": {**CLS("IfcPipeSegment"),
                                                                 "bsi::ifc::system::partofsystem": [{"ref": P[8]}]}},
        {"path": P[5], "children": {"In": P[7]}, "attributes": CLS("IfcPipeSegment")},
        {"path": P[6], "attributes": {**CLS("IfcDistributionPort"), "bsi::ifc::system::connectsto": [{"ref": P[7]}]}},
        {"path": P[7], "attributes": CLS("IfcDistributionPort")},
        {"path": P[8], "attributes": {**CLS("IfcDistributionSystem"), "bsi::ifc::prop::Name": "Drainage"}},
        {"path": P[9], "children": {"B1": P[10]}, "attributes": CLS("IfcSpace")},
        {"path": P[10], "attributes": {"bsi::ifc::spaceBoundary": {"relatedelement": {"ref": P[3]},
                                                                   "relatingspace": {"ref": P[9]}}}},
    ])
    ds = read(path, geometry=False)
    assert sorted(r["ifc_class"] for r in ds.records) == ["IfcBeam", "IfcPipeSegment", "IfcPipeSegment", "IfcSpace"]
    pier = next(n for n in ds.nodes.values() if n["ifc_class"] == "IfcBridgePart")
    assert pier["predefined_type"] == "PIER" and pier["kind"] == "spatial"
    assert all(r["location"] == "Pier" for r in ds.records)
    assert _edges(ds, "connected_to") == {("Pipe_A", "Pipe_B")}  # port to port, joined through their pipes
    assert _edges(ds, "in_system") == {("Pipe_A", "Drainage")}
    assert _edges(ds, "bounds") == {("Beam", "Space")}
    assert G.summary(ds)["nodes_by_kind"]["system"] == 1
