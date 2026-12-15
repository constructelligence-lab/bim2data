# Changelog

## Unreleased

- README opens with an animated terminal (docs/terminal.svg, written by `docs/make_terminal_demo.py` from real runs):
  `bim2data demo`, then `bim2data set`, then the diff and the change log.
- **Site: one page per task** people search for: IFC to Excel, IFC to CSV, compare two IFC files, IFC quantity
  take-off, Excel to IFC (write back) and IFC MCP server. Each shows real output from the same demo build (tables
  from the CSVs, the 3D diff, real MCP tool calls) and is in the sitemap. Graph outputs added to the downloads.
- **The model as a graph.** Relationships from IFC and IFC5: containment, aggregation, type, material, systems,
  zones, groups, services, element and port connections (with flow direction), doors and windows hosted in walls,
  space boundaries and coverings. `relationships` table in every tabular output; `convert --to graph` writes
  node-link JSON, GraphML, Neo4j import CSVs and `context.jsonl` (one self-contained text per element, space, storey,
  type and system, for search and RAG); `bim2data graph FILE [element]` and the `get_relationships` MCP tool (12 tools).
- **IFC5 conformance:** `docs/ifc5_conformance.py` reads all 47 `.ifcx` examples in buildingSMART/IFC5-development
  (results in docs/IFC5-CONFORMANCE.md): 47 read; where an example also ships as IFC, GlobalIds, classes and storeys
  match except where the example files differ. IFC5 classes are now checked against the IFC 4.3 schema: class codes
  with the predefined type appended (`IfcBridgePartPIER`) are split, every spatial element (road, bridge and facility
  parts) is spatial, ports and alignment segments are no longer counted as elements, and connections between ports
  join their elements. Earthworks cuts are kept as elements in IFC and IFC5 (other subtractions are still skipped).
- SQLite schema diagram (docs/database-*.svg, drawn from a real conversion) and a Mermaid ER diagram in README and AGENTS.md.
- The sample house now states wall connections, the door and window openings in W001, the walls that bound G.01,
  a zone and (v2) a lighting system; elements, quantities and QC are unchanged.

- **IFC5 (IFCX) in and out.** Read `.ifcx` files with layer composition (local imports, `--layer` overlays, `null`
  deletes, `inherits` for types), USD meshes measured for volume/area/footprint, and the same tables as IFC4.
  `--to ifcx` writes an IFC model as IFCX (spatial tree, assemblies, types, psets, materials, colours, meshes; ids are
  GlobalIds expanded to UUIDs). `set`/`apply` on an `.ifcx` write an overlay layer. Round trip IFC4 -> IFCX -> tables
  shows no diff on the samples. Python: `bim2data.ifcx.read_ifcx`, `write_ifcx`, `write_overlay`.

- **Write-back to IFC.** `bim2data set` (filters + values) and `bim2data apply` (an edited Elements sheet or CSV, or
  `id,set,name,value` rows) write property and attribute edits into a NEW IFC file; the source is never changed. Only
  values that differ are written (an untouched export changes nothing), types are kept, type-only properties become
  occurrence overrides, shared property sets are unshared first, Qto_* sets are refused. Output passes IfcOpenShell
  schema validation. Python: `bim2data.edit.apply_edits`, `apply_table`, `select`, `edits_for`.
- MCP: `set_properties` tool (previews by default; 11 tools) and four prompts: `audit_model`, `takeoff_report`,
  `compare_versions`, `fill_properties`. Server instructions updated.
- `bim2data query FILE "SELECT ..."` and `bim2data tables FILE`: SQL over a model without writing files.
- Claude Code plugin and marketplace (`/plugin marketplace add constructelligence-lab/bim2data`) with the MCP
  server and a `bim2data` skill; one-click install links for Cursor and VS Code in the README and on the site.
- The demo also sets FireRating on the external walls (edit/ in its output); the site serves llms.txt and
  llms-full.txt for AI agents.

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
