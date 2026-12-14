# Changelog

## Unreleased

- `demo`: runs convert, project rules, a price book and diff on sample models bundled in the package, so the tool
  can be tried without a model (`bim2data demo --open`). The wheel now carries `bim2data/samples/`; a test keeps them
  byte-identical to `examples/`.
- Live demo site (docs/build_site.py, deployed by pages.yml): the 3D model and colour-coded diff in the browser, the
  HTML report, the DXF plan and every output to download, all written by bim2data in the same build.
- README: real output screenshots (docs/make_screenshots.py, light and dark) and a "Try it without a model" section.

- `label`: DXF/DWG floor plans to labelled training tiles for instance segmentation (YOLO-seg), classes from block
  and layer names (US, UK and Chinese naming), FloorPlanCAD scale and class list, coverage report of unmatched blocks.
- `detect`: read a plan image (PNG, JPG, PDF page) with a floor-plan segmentation model into `detections` and
  `element_counts` tables, in every tabular output format. Optional extras: `plans` (OpenCV); Ultralytics is
  installed by the user. Without a scale, detect estimates one from the doors it finds; `--tta` adds a mirrored
  pass. `label` turns closed outlines on room/area layers into `room` polygons.
- `detect` on DXF/DWG: block names plus model votes pooled per block definition (`block_classes`,
  `name_model_conflicts`; counts say how each was derived).

## 0.1.0 (unreleased)

First version.

- Reads IFC2x3, IFC4 and IFC4.3 (`.ifc`, `.ifczip`), DXF, and DWG through the ODA File Converter or LibreDWG.
- Writes Excel, CSV, JSONL, SQLite, GLB (IFC), SVG (DXF/DWG), BCF 2.1 (IFC) and a manifest.
- Take-off quantities from quantity sets and from geometry, grouped by MasterFormat division,
  Uniformat II code, class, type and location.
- Built-in data-quality checks, project rules (YAML/JSON), and a `--fail-on` CI gate.
- `diff` between two versions, with field-level changes, quantity change, a coloured diff GLB and BCF topics.
- Door, window and room schedules; `estimate` command and `--prices` for 5D cost estimates from a unit-price book;
  a self-contained HTML report.
- `takeoff` command (group by any field, CSV out). Fixed: the MCP take-off summed dimensions such as width.
- `ids` command and `--ids`: validate against buildingSMART IDS (optional `ifctester`); optional Parquet output.
- MCP server with ten tools (adds `estimate_cost`, `get_schedule`), a GitHub Action and a Dockerfile.
