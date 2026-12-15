# bim2data: convert IFC, DXF and DWG to Excel, CSV, JSON, SQLite and 3D, with quantity take-off, QC and cost estimates

**[See it working: live demo →](https://constructelligence-lab.github.io/bim2data/)** · [Guide](https://constructelligence.co/guides/ifc-dxf-dwg-to-excel/) · More tools: [open-source construction tools](https://constructelligence.co/guides/open-source-construction-tools/)

**bim2data** is a free, open-source Python tool and command-line program that turns BIM and CAD
files into data. Give it an **IFC** model or a **DXF/DWG** drawing (or a folder of them) and it
writes an Excel workbook, CSV tables, JSON Lines, a SQLite database, a GLB 3D model, an SVG plan,
BCF issues and a one-page HTML report. Revit users export IFC first (see [Revit and DWG](#revit-and-dwg)).

<p align="center">
  <a href="#try-it-without-a-model">Try it</a> ·
  <a href="https://constructelligence-lab.github.io/bim2data/">Live demo</a> ·
  <a href="#common-tasks">Common tasks</a> ·
  <a href="#how-it-compares">Compare</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="https://github.com/constructelligence-lab/bim2data/blob/main/CHANGELOG.md">Changelog</a>
</p>

<p align="center">
  <a href="https://github.com/constructelligence-lab/bim2data/actions/workflows/test.yml"><img alt="CI" src="https://github.com/constructelligence-lab/bim2data/actions/workflows/test.yml/badge.svg"></a>
  <img alt="Input: IFC, DXF, DWG" src="https://img.shields.io/badge/input-IFC%20%C2%B7%20DXF%20%C2%B7%20DWG-0071e3?style=flat-square">
  <img alt="IFC 2x3, 4, 4.3, IFC5 (IFCX)" src="https://img.shields.io/badge/IFC-2x3%20%C2%B7%204%20%C2%B7%204.3%20%C2%B7%20IFC5-0071e3?style=flat-square">
  <img alt="Python 3.9+" src="https://img.shields.io/badge/python-3.9%2B-1d1d1f?style=flat-square">
  <img alt="MCP server" src="https://img.shields.io/badge/MCP-12%20tools-6d4aff?style=flat-square">
  <img alt="Offline" src="https://img.shields.io/badge/runs-offline-34c759?style=flat-square">
  <img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-6e6e73?style=flat-square">
</p>

<p align="center"><img src="docs/terminal.svg" width="920" alt="Terminal: bim2data demo converts, checks, prices and compares a sample IFC model; bim2data set writes FireRating 2HR to every external wall into a new IFC file; bim2data diff and the change log list the nine changed walls"></p>

## Try it without a model

No model to hand? `bim2data demo` runs the whole pipeline on a bundled sample house (IFC4), a changed
version of it and a DXF floor plan, then opens the report:

```bash
pip install git+https://github.com/constructelligence-lab/bim2data
bim2data demo --open              # convert, check, price and diff the samples
bim2data convert model.ifc        # then your own: Excel, CSV, JSON, SQLite, GLB, BCF and an HTML report
```

With [uv](https://docs.astral.sh/uv/) there is nothing to install first:
`uvx --from git+https://github.com/constructelligence-lab/bim2data bim2data demo --open`

These are screenshots of that output, not mock-ups. The [live demo](https://constructelligence-lab.github.io/bim2data/)
has the 3D model to orbit and every file to download.

<table>
<tr>
<td width="55%"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/constructelligence-lab/bim2data/main/docs/screenshots/report-dark.png"><img src="https://raw.githubusercontent.com/constructelligence-lab/bim2data/main/docs/screenshots/report-light.png" alt="The HTML report bim2data writes for the sample house: 18 elements, 2 storeys, IFC4, 72% of records passing QC, a priced estimate, and elements by class"></picture><br><sub><b>The report:</b> counts, QC, take-off and the estimate</sub></td>
<td width="45%"><picture><source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/constructelligence-lab/bim2data/main/docs/screenshots/diff-dark.png"><img src="https://raw.githubusercontent.com/constructelligence-lab/bim2data/main/docs/screenshots/diff-light.png" alt="The colour-coded 3D diff bim2data writes between two versions of the sample house: a removed wall in red, a modified wall and column in orange, everything unchanged in translucent grey"></picture><br><sub><b>The model diff:</b> removed in red, modified in orange, added in green</sub></td>
</tr>
</table>

It also does the work that usually comes after conversion:

- **Quantity take-off** by MasterFormat division, Uniformat II code, IFC class, type and location, in SI
  units, from the model's own quantity sets plus volumes and areas computed from geometry.
- **Door, window and room schedules**, and a **cost estimate** from your own unit-price book.
- **Data-quality checks**, your own **project rules** (YAML) and **buildingSMART IDS** validation, with a
  `--fail-on` CI gate, a GitHub Action and BCF export for Solibri, BIMcollab, Revit and Bonsai.
- **Model diff**: what was added, removed, moved or changed between two versions, with a colour-coded 3D diff.
- **Write-back**: set or fill in properties by filter, or apply edits made in Excel, into a new IFC file.
- **SQL** over any model, a **Python API**, and an **MCP server** (plus a Claude Code plugin) so Claude, Cursor or
  any MCP client can inspect, query, take off, price, diff and edit models on your machine.

MIT licence. Runs offline on Windows, macOS and Linux. Reads IFC2x3, IFC4 and IFC4.3 (bridges, roads, rail).

<p align="center"><strong>If bim2data saves you an afternoon of copying model data into spreadsheets, a ⭐ helps other people find it.</strong></p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/constructelligence-lab/bim2data/main/docs/how-it-works-dark.svg">
    <img src="https://raw.githubusercontent.com/constructelligence-lab/bim2data/main/docs/how-it-works-light.svg" alt="bim2data reads IFC, DXF and DWG files, classifies, measures, checks, estimates and compares them, and writes Excel, CSV, JSON, SQLite, GLB, SVG, BCF and HTML reports. Use it from the command line, Python, an MCP server or a GitHub Action." width="1000">
  </picture>
</p>

## Contents

- [Try it without a model](#try-it-without-a-model)
- [Common tasks](#common-tasks)
- [What you get](#what-you-get)
- [Quick start](#quick-start)
- [Take-off and classification](#take-off-and-classification)
- [Schedules, cost estimate and HTML report](#schedules-cost-estimate-and-html-report)
- [IDS and Parquet](#ids-does-the-model-carry-the-data-it-should)
- [Data-quality checks](#data-quality-checks)
- [Project rules](#project-rules)
- [Compare two versions](#compare-two-versions)
- [Edit properties and write them back to IFC](#edit-properties-and-write-them-back-to-ifc)
- [IFC5 (IFCX): read, write and edit as layers](#ifc5-ifcx-read-write-and-edit-as-layers)
- [In CI: GitHub Action and Docker](#in-ci-github-action-and-docker)
- [Query with SQL](#query-with-sql)
- [The model as a graph](#the-model-as-a-graph)
- [Use it from Claude, Cursor or any MCP client](#use-it-from-claude-cursor-or-any-mcp-client)
- [Floor plans as pictures: label and detect](#floor-plans-as-pictures-label-and-detect)
- [Python API](#python-api)
- [Revit and DWG](#revit-and-dwg)
- [How it compares](#how-it-compares)
- [Tested on](#tested-on)
- [Limits](#limits)
- [FAQ](#faq)

## Common tasks

**How do I convert an IFC file to Excel?** `bim2data convert model.ifc --to xlsx`. The workbook has
Summary, Quantities, QC, Elements and Properties sheets.

**How do I convert IFC to CSV or JSON?** `bim2data convert model.ifc --to csv,jsonl`. One row per element
with every property as a `Pset.Property` column, or one nested JSON record per line.

**How do I get a quantity take-off from an IFC model?** The `Quantities` table groups counts, volumes,
areas and lengths by MasterFormat, class, type and location. See [Take-off and classification](#take-off-and-classification).

**How do I price an IFC model?** `bim2data estimate model.ifc --prices prices.csv`. See
[Schedules, cost estimate and HTML report](#schedules-cost-estimate-and-html-report).

**How do I get a door and window schedule from a model or a DWG?** IFC conversions include
`schedule_doors`, `schedule_windows` and `schedule_rooms`. For DXF/DWG, the `blocks` table lists every block
with its attribute tags, which is the schedule most drawings already contain.

**Can I convert Revit (.rvt) to Excel?** Export IFC from Revit, then convert that. No open-source tool reads
`.rvt` directly. See [Revit and DWG](#revit-and-dwg).

**How do I convert DWG or DXF to Excel, CSV or SVG?** `bim2data convert plan.dwg`. DXF is read directly;
DWG needs the free ODA File Converter or LibreDWG installed.

**How do I convert IFC to GLB (glTF) for the web?** `bim2data convert model.ifc --to glb`. One node per
element, named by GlobalId, with IFC colours.

**How do I compare two versions of a BIM model?** `bim2data diff v1.ifc v2.ifc -o changes/`.

**How do I check an IFC model against an IDS file?** `bim2data ids model.ifc requirements.ids`.

**How do I write Excel edits back into an IFC model?** `bim2data apply model.ifc edited.xlsx -o new.ifc`, or set
values by filter with `bim2data set`. See [Edit properties](#edit-properties-and-write-them-back-to-ifc).

**How do I let an AI assistant read my BIM model?** Run `bim2data mcp` as an MCP server. See
[Use it from Claude, Cursor or any MCP client](#use-it-from-claude-cursor-or-any-mcp-client).

## What you get

`bim2data convert house.ifc` writes `house.ifc.bim2data/` next to the file. It never overwrites an
existing output folder unless you pass `--force`.

| File | IFC model | DXF / DWG drawing |
| --- | --- | --- |
| `.xlsx` | Summary, QC summary, Quantities, Classes, QC issues, Elements, Properties | Summary, QC summary, Layers, Blocks, Text, QC issues, Entities, Properties |
| `.elements.csv` / `.entities.csv` | One row per element; every property is a `Pset.Property` column | One row per entity: layer, type, block, attributes, text, length, area |
| `.properties.csv` | Long form: element, set, property, value. It never gets too wide for Excel | Block attributes in long form |
| `.quantities.csv` | Count and summed quantities by division, class, type and location | |
| `.layers.csv` `.blocks.csv` `.text.csv` | | Lengths and areas per layer (in metres when units are known); block counts with attribute tags, i.e. the door, window and fixture schedule hiding in most drawings; all text |
| `.qc_summary.csv` `.qc_issues.csv` | Each check and each failing element | Each check and each failing entity |
| `.jsonl` | One full, nested record per element | One full record per entity |
| `.sqlite` | All of the above as tables, plus `record_json` for `json_extract` | Same |
| `.glb` | 3D model, one node per element named by its GlobalId, IFC colours | |
| `.svg` | | The model-space plan on an A3 sheet |
| `.report.html` | One-page report: summary, schedules, QC, take-off, estimate | open in any browser |
| `.qc.bcf` | BCF 2.1: one topic per failing check, with the elements selected | |
| `manifest.json` | Source SHA-256, schema, units, counts, warnings and files written | Same |

Each IFC element record holds the following:

- **Identity:** GlobalId, class, predefined type, name, tag.
- **Type and materials:** type name and class, materials.
- **Location:** site, facility (building, bridge, road, railway), facility part, storey, container and parent assembly.
- **Properties:** every property set, type property set and quantity set.
- **Classification:** classification references written by the author (Uniclass, OmniClass…), plus bim2data's MasterFormat and Uniformat mapping and how it was made.
- **Geometry:** bounding box, volume, surface area and footprint area.

## Quick start

```bash
bim2data demo --open                            # try it on the bundled samples first
bim2data convert model.ifc                      # everything, into model.ifc.bim2data/
bim2data convert drawings/ -o out/              # a whole folder, recursively
bim2data convert plan.dxf --to xlsx,svg         # just some formats
bim2data info model.ifc                         # summary on screen, nothing written
bim2data takeoff model.ifc --by storey,ifc_class --csv takeoff.csv
bim2data estimate model.ifc --prices prices.csv # price the take-off
bim2data ids model.ifc requirements.ids         # buildingSMART IDS check
bim2data qc model.ifc --fail-on error           # exit 1 if any error-level check fails
bim2data qc model.ifc --rules rules.yaml --bcf issues.bcf
bim2data diff model-v1.ifc model-v2.ifc -o changes/
bim2data query model.ifc "SELECT ifc_class, COUNT(*) FROM elements GROUP BY 1"
bim2data set model.ifc --where ifc_class=IfcDoor --value Pset_DoorCommon.FireRating=FD30 --dry-run
bim2data apply model.ifc edited.xlsx -o model-edited.ifc   # write Excel edits back to a new IFC
bim2data doctor                                 # what is installed, DWG converter status
bim2data mcp                                    # run the MCP server over stdio
```

Add `--json` to `convert`, `info`, `qc` or `diff` for machine-readable output.

`bim2data demo` runs on copies of these. Try them yourself in [`examples/`](https://github.com/constructelligence-lab/bim2data/blob/main/examples): a two-storey house in IFC4 (with a planted
duplicate wall and an unclassified proxy), a changed version of it, a DXF floor plan and a rules
file. `python examples/make_samples.py` rebuilds them from code.

## Take-off and classification

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/constructelligence-lab/bim2data/main/docs/takeoff-dark.svg">
    <img src="https://raw.githubusercontent.com/constructelligence-lab/bim2data/main/docs/takeoff-light.svg" alt="An IFC element's quantities come from its quantity sets, converted to SI, or from geometry; they are classified by MasterFormat, grouped in a quantities table and priced from a unit-price book." width="1000">
  </picture>
</p>

The **Quantities** table groups elements by MasterFormat division, IFC class, type and location. For
each group it sums the quantities that add up: volumes, areas, lengths and weights. It never sums
dimensions like width or height. It shows two sources side by side:

- **The model's quantity sets** (`Qto_WallBaseQuantities.NetVolume` and so on). These are what the
  author's tool calculated. Many exports leave them out: in Revit, tick *Export base quantities*.
- **Geometry**: `geometry_volume_m3` and `geometry_footprint_area_m2`, computed from each element's
  triangulated shape after openings are cut.

Both are in **SI units: m, m², m³ and kg**. Exporters mix units (Revit often writes lengths in
millimetres and areas in square metres), so each quantity is converted using its own unit.

`elements_with_qto` says how many elements in each group carried quantity sets, so a partial
total is never mistaken for a full one. When the two sources disagree, look before you price.

**MasterFormat and Uniformat** codes are an *indicative* mapping that puts each element where an
estimator would start:

- **Walls and frames** are refined by material keywords: concrete → 03, masonry → 04, steel → 05,
  timber → 06, gypsum → 09.
- **Walls and doors** are refined by `IsExternal`: exterior wall B2010 or partition C1010, exterior door B2030 or interior door C1020.
- **Slabs and coverings** are refined by predefined type: base slab A1030, roof B1020, ceiling C3030, flooring C3020.

About 110 IFC classes are mapped, including IFC4.3 infrastructure (tracks, rails, pavements, kerbs,
earthworks, bearings, surface features). Every record carries `classification_basis`, such as
`ifc_class+material+IsExternal`, so nobody mistakes a guess for a fact. Classifications the author
wrote into the model are exported untouched in `classifications`.

## Schedules, cost estimate and HTML report

Every IFC conversion writes door, window and room schedules (`schedule_doors`, `schedule_windows`,
`schedule_rooms`, `schedule_area_by_storey`) with sizes in metres, areas in m², fire ratings and storeys.

Give it a unit-price book and it prices the model:

```bash
bim2data estimate model.ifc --prices examples/prices.csv --currency USD
bim2data convert model.ifc --prices examples/prices.csv      # adds estimate sheets to the Excel file
```

A price line says what it matches (`ifc_class`, `masterformat`, `type_name`, `material`, `predefined_type`;
blank matches anything), a `unit` (`m3`, `m2`, `m`, `ea`) and a `rate`. The most specific line wins.
Quantities come from the model's own `Qto_*` where present, otherwise from geometry; each line says which.
Elements with no price line, or no quantity in the requested unit, are listed in `estimate_unpriced` and
left out of the total, with the percentage priced. It is a first-pass check against the model, not a bid.

`convert` also writes `<file>.report.html`: one self-contained page (no scripts, no network) with the
summary, class chart, data-quality table, schedules, take-off and estimate. Email it or attach it.

## IDS: does the model carry the data it should?

[IDS](https://github.com/buildingSMART/IDS) is buildingSMART's open standard for stating what data a model
must contain ("every door has a fire rating"). bim2data runs the reference checker and ties each failure
back to the element, its storey and the reason:

```bash
pip install "bim2data[ids]"
bim2data ids model.ifc examples/sample.ids          # exit 1 if a required specification fails
bim2data convert model.ifc --ids requirements.ids   # adds ids_summary / ids_failures to every output
```

Use IDS for the standard, shareable requirements and `--rules` for quick project checks.

## Parquet

`bim2data convert model.ifc --to parquet` writes one Parquet file per table, for pandas, DuckDB or Spark
(`pip install "bim2data[parquet]"`). It is not in the default set because it needs an optional dependency.

## Data-quality checks

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/constructelligence-lab/bim2data/main/docs/quality-dark.svg">
    <img src="https://raw.githubusercontent.com/constructelligence-lab/bim2data/main/docs/quality-light.svg" alt="Built-in checks, project rules and IDS produce findings graded error, warning or info, which go to Excel and CSV, BCF issues and a CI gate." width="1000">
  </picture>
</p>

| Check | Severity | What it catches |
| --- | --- | --- |
| `duplicate_globalid` | error | Two elements share a GlobalId; links to other tools break |
| `no_location` | warning | Element not placed in any site, building, storey or facility part |
| `no_name` | warning | Element without a Name |
| `proxy_element` | warning | `IfcBuildingElementProxy`: the authoring tool could not say what it is |
| `no_material` | warning | Built element (wall, slab, door…) without a material |
| `possible_duplicate` | warning | Same class, type, location and bounding box as another element: modelled twice |
| `no_geometry` / `zero_volume` | warning | No shape (aggregates whose parts have shapes are exempt), or a solid with no measurable volume |
| `space_no_number` | warning | Room without a name or number |
| `no_type` / `no_properties` / `unclassified` | info | Gaps that break type schedules, property reports and the take-off mapping |
| `drawing_units_missing` | warning | DXF without `$INSUNITS`: lengths are in unknown units |
| `duplicate_entity` | warning | An exact copy on top of another line, arc, block or text, which double-counts take-offs |
| `zero_length` | warning | Zero-length line or polyline |
| `layer_zero` / `hidden_layer_content` / `block_without_attributes` | info | Content a layer-based take-off would miss or that nobody can see |

The report says how many elements pass every error and warning check. It does not invent a
weighted "quality score". In CI, `bim2data qc model.ifc --fail-on error` exits 1 when an
error-level check fails. `--bcf issues.bcf` writes the failures as BCF 2.1 topics (validated
against the buildingSMART schema), so they open in coordination tools with the elements selected.

## Project rules

Write your employer's information requirements once and check every model against them:

```yaml
rules:
  - name: External walls carry a fire rating
    select: {ifc_class: IfcWall, Pset_WallCommon.IsExternal: true}
    require: [Pset_WallCommon.FireRating]
    severity: error
  - name: Door marks are unique
    select: {ifc_class: "IfcDoor*"}
    unique: [tag]
  - name: Wall names follow the W-number scheme
    select: {ifc_class: IfcWall}
    pattern: {name: "^W\\d{3}$"}
  - name: Wall thickness is between 50 and 600 mm
    select: {ifc_class: IfcWall}
    range: {Qto_WallBaseQuantities.Width: [0.05, 0.6]}
  - name: Only approved layers
    select: {type: [LINE, LWPOLYLINE]}
    allowed: {layer: ["A-*", "S-*"]}
```

Fields are the CSV column names. `select` takes values, lists or glob patterns. The checks are
`require`, `unique`, `pattern`, `range`, `allowed` and `forbid`. Each rule shows up in the QC
summary next to the built-in checks, with how many elements it selected. YAML needs `pyyaml`;
JSON works with no extra install. See [`examples/rules.yaml`](https://github.com/constructelligence-lab/bim2data/blob/main/examples/rules.yaml).

## Compare two versions

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/constructelligence-lab/bim2data/main/docs/diff-dark.svg">
    <img src="https://raw.githubusercontent.com/constructelligence-lab/bim2data/main/docs/diff-light.svg" alt="Two model versions are matched by GlobalId and sorted into added, removed, modified and unchanged, with a change table, a colour-coded 3D diff, BCF topics and quantity change." width="1000">
  </picture>
</p>

```text
$ bim2data diff examples/sample-house.ifc examples/sample-house-v2.ifc
17 matched · 1 added · 1 removed · 2 modified · 15 unchanged

  ifc_class        added  removed  modified
  IfcWall          0      1        1
  IfcLightFixture  1      0        0
  IfcColumn        0      0        1

quantity change
  masterformat  ifc_class        count_change  volume_change_m3
  04            IfcWall          -1            -7.2
  09            IfcWall          0             0.3
  26            IfcLightFixture  1             0.0
```

Elements are matched by GlobalId, which survives re-export from the same authoring model.
DXF entities are matched by handle. For every matched element the diff compares every
attribute, property and quantity, the bounding-box centre (`centre_shift`, so moves show) and
the computed volume. With `-o`, it writes `changes.csv`, `field_changes.csv`, `quantity_change.csv`
and `diff.xlsx`. For IFC it also writes `diff.glb`, one model coloured by change (added green,
modified orange, removed red, unchanged translucent grey), and `changes.bcf`. If under 20% of ids
match, it warns that the files may not be versions of one model.

## Edit properties and write them back to IFC

bim2data can also change a model. It writes a **new** IFC file and never touches the original.

```bash
# every external wall gets a fire rating
bim2data set model.ifc --where ifc_class=IfcWall --where Pset_WallCommon.IsExternal=true \
    --value Pset_WallCommon.FireRating=2HR -o model-rated.ifc

# or round-trip through Excel: convert, edit cells in the Elements sheet, apply
bim2data convert model.ifc --to xlsx
bim2data apply model.ifc model.ifc.bim2data/model.xlsx --dry-run     # list the changes
bim2data apply model.ifc model.ifc.bim2data/model.xlsx -o model-edited.ifc
```

Only cells that differ from the model become edits, so an untouched workbook changes nothing. A CSV of
`id,set,name,value` rows works too. Values keep their type (a boolean stays a boolean), properties that are new
are added, and a property the element only inherits from its type becomes an occurrence override (the change log
says so). Quantity sets (`Qto_*`) are measured from the geometry and are not editable. Edited files pass
IfcOpenShell's schema validation. `--where` matches record fields (`ifc_class`, `storey`, `location`, `type_name`,
`masterformat`...) or any `Pset.Property` column; `*` means "has a value" and an empty value means "has none".

Without writing any files, `bim2data query model.ifc "SELECT ..."` runs SQL straight against a model, and
`bim2data tables model.ifc` lists what you can query.

## IFC5 (IFCX): read, write and edit as layers

[IFC5](https://github.com/buildingSMART/IFC5-development) is buildingSMART's next format: JSON files (`.ifcx`)
that stack as layers, where a later layer adds or overrides attributes of the nodes below it. It is an alpha, and
few tools read it yet. bim2data reads, writes and edits it.

```bash
bim2data convert model.ifcx                                   # every output, same tables as IFC4
bim2data convert model.ifcx --layer fire-ratings.ifcx         # stack overlay layers on top (later wins)
bim2data convert model.ifc --to ifcx                          # IFC2x3/4/4.3 -> IFC5 (IFCX)
bim2data set model.ifcx --where ifc_class=IfcWall --value Pset_WallCommon.FireRating=2HR
                                                              # writes model.edited.ifcx: a small layer, not a copy
```

- **Reading** composes the layers (imports with relative paths are followed, `null` removes a child), walks the
  spatial tree from `IfcProject`, and fills the same tables as an IFC4 model: classes, storeys, types, materials,
  properties, and volume, area and footprint measured from the USD meshes. Openings marked invisible are not counted.
- **Writing** turns an IFC model into one IFCX file: the spatial tree, assemblies, types (as `inherits`), property
  sets, materials, colours and one triangulated `Body` mesh per element. IFC5 ids are the IFC GlobalIds expanded to
  UUIDs, so ids match in both directions and `bim2data diff model.ifc model.ifcx` reports no changes.
- **Editing** an `.ifcx` writes an overlay that imports the original and holds only the changed attributes, the
  way IFC5 is meant to be edited.

**Checked on every IFC5 example buildingSMART publishes** ([results](docs/IFC5-CONFORMANCE.md)): all 47 `.ifcx` files
read, overlays are read on the model they were written for, and where an example also ships as IFC, every GlobalId,
class and storey matches, including the 11,942 elements of the Tekla house; the few differences are in the example
files themselves. Class codes are checked against the IFC 4.3 schema. IFC5 property names beyond the 19 core ones are
not standardised yet, so bim2data keeps full property-set names in its own `bim2data::pset::` attributes alongside
the standard `bsi::ifc::prop::` ones.

## In CI: GitHub Action and Docker

Gate pull requests on model quality:

```yaml
- uses: constructelligence-lab/bim2data@v0.1.0
  with:
    files: models/
    rules: models/rules.yaml
    fail-on: error
    convert: true        # also upload the Excel/CSV/SQLite/GLB/BCF as a build artifact
```

Or run it in a container, which includes LibreDWG for DWG where the base image packages it:

```bash
docker build -t bim2data .
docker run --rm -v "$PWD:/data" bim2data convert /data/model.ifc
```

## Query with SQL

Every conversion includes a SQLite file: `elements` (or `entities`), `properties`, `relationships`,
`quantities`, `qc_issues`, the schedules, and `record_json` for anything nested. Everything that describes one
element joins on `id`, the IFC GlobalId:

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/database-dark.svg">
    <img src="docs/database-light.svg" alt="The bim2data SQLite database: elements has one row per element keyed by id; properties, relationships, qc_issues and the schedule tables join to it on id; quantities, classes, qc_summary and manifest are summaries" width="100%">
  </picture>
</p>

```mermaid
erDiagram
    elements ||--o{ properties : "id"
    elements ||--o{ relationships : "source_id / target_id"
    elements ||--o{ qc_issues : "id"
    elements ||--o| schedule_doors : "id"
    elements ||--o| schedule_windows : "id"
    elements ||--o| schedule_rooms : "id"
    elements {
        text id PK "IFC GlobalId"
        text ifc_class
        text name
        text type_name
        text storey
        text location
        text masterformat
        text uniformat
        text record_json "everything, nested"
    }
    properties {
        text id FK
        text kind "property or quantity"
        text set_name
        text name
        any value "booleans are 1 and 0"
    }
    relationships {
        text source_id FK
        text relation "contained_in, hosted_by, bounds..."
        text target_id
        text target_kind "element, spatial, type, system..."
    }
    qc_issues {
        text id FK
        text severity
        text check
        text detail
    }
```

The diagram is drawn from a real conversion by `docs/make_diagrams.py`, so it changes when the schema does.

```sql
-- concrete volume by storey, from geometry
SELECT storey, ROUND(SUM(json_extract(record_json, '$.geometry.volume_m3')), 2) AS m3
FROM elements WHERE masterformat = '03' GROUP BY storey;

-- every fire-rated element
SELECT e.ifc_class, e.name, p.value AS fire_rating
FROM properties p JOIN elements e ON e.id = p.id
WHERE p.name = 'FireRating' AND p.value <> '';  -- properties: id, kind, set_name, name, value

-- what each door sits in, from the relationships table
SELECT d.name AS door, w.name AS wall FROM relationships r
JOIN elements d ON d.id = r.source_id JOIN elements w ON w.id = r.target_id
WHERE r.relation = 'hosted_by';

-- door schedule from a DWG: one row per door block with its attributes
SELECT id, layer, block, json_extract(record_json, '$.attributes.MARK') AS mark
FROM entities WHERE type = 'INSERT' AND layer LIKE '%DOOR%';
```

It works with `sqlite3`, DuckDB, DBeaver, Excel's ODBC driver and pandas.

## The model as a graph

A model is more than a list of elements: a door sits in a wall, a wall bounds a room, a pump is in a system and
connects to a pipe. bim2data reads those relationships from IFC and IFC5 and writes them out for graph tools and
for AI search.

```bash
bim2data graph model.ifc                     # what is in the graph
bim2data graph model.ifc "Living room"       # what a room, element, storey, type or system connects to
bim2data convert model.ifc --to graph        # graph/ folder: JSON, GraphML, Neo4j CSV, context JSONL
```

| Relationship | From IFC |
|---|---|
| `contained_in`, `part_of` | spatial containment and aggregation (storeys, spaces, assemblies, facility parts) |
| `instance_of`, `made_of` | type and material |
| `in_system`, `in_zone`, `in_group`, `serves` | systems, zones, groups, and the buildings a system serves |
| `connected_to`, `flows_to` | element and port connections; flow direction when the ports say so |
| `hosted_by` | a door or window in its wall (through the opening) |
| `bounds`, `covers` | space boundaries and coverings |

- **`graph.json`** is node-link JSON (`networkx.node_link_graph(data, edges="edges")` reads it); **`.graphml`** opens
  in Gephi, yEd and Cytoscape; **`neo4j/`** has `nodes.csv` and `relationships.csv` for
  `neo4j-admin database import full --nodes=nodes.csv --relationships=relationships.csv`.
- **`context.jsonl`** has one self-contained text per element, space, storey, type and system: what it is, where it is,
  what it connects to, its properties and quantities. Put it in any search index or vector store and an assistant
  can answer "which walls bound the kitchen and what is their fire rating?" from one retrieved document:

```text
IfcWall "W001" (STANDARD), id 1yimYCTpLQJmbGCc8ign7J, in project Sample House.
Type: EXT-300 Brick cavity (IfcWallType).
Location: storey Ground Floor, facility House A, site Site.
Materials: Brick masonry.
Is connected to W003 (IfcWall), W005 (IfcWall), W004 (IfcWall).
Bounds space G.01 (IfcSpace).
Hosts D001 (IfcDoor), WN001 (IfcWindow).
Properties: Pset_WallCommon: IsExternal=True; FireRating=1HR; LoadBearing=True.
Quantities (SI): Qto_WallBaseQuantities.NetVolume=9, ..., geometry.volume_m3=9.
```

The same relationships are in the `relationships` table of every SQLite, Excel and CSV output, and the
`get_relationships` MCP tool answers the same questions in a chat.

## Use it from Claude, Cursor or any MCP client

`bim2data mcp` is an MCP server over stdio. It opens no port and makes no network connections; it reads the files
the assistant names, on your machine. Install it in one step:

[![Install in Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=bim2data&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJnaXQraHR0cHM6Ly9naXRodWIuY29tL2NvbnN0cnVjdGVsbGlnZW5jZS1sYWIvYmltMmRhdGEiLCJiaW0yZGF0YSIsIm1jcCJdfQ==)
[![Install in VS Code](https://img.shields.io/badge/VS_Code-Install_bim2data-0098FF?style=flat-square&logo=visualstudiocode&logoColor=white)](https://vscode.dev/redirect/mcp/install?name=bim2data&config=%7B%22type%22%3A%22stdio%22%2C%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22--from%22%2C%22git%2Bhttps%3A%2F%2Fgithub.com%2Fconstructelligence-lab%2Fbim2data%22%2C%22bim2data%22%2C%22mcp%22%5D%7D)

```bash
# Claude Code: the plugin adds the MCP server and a skill that teaches Claude the units, sources and editing rules
/plugin marketplace add constructelligence-lab/bim2data
/plugin install bim2data@bim2data

# or just the server
claude mcp add bim2data -- uvx --from git+https://github.com/constructelligence-lab/bim2data bim2data mcp
```

For Claude Desktop or any other client, add this to its MCP settings (with bim2data installed, `"command": "bim2data",
"args": ["mcp"]` works too):

```json
{ "mcpServers": { "bim2data": { "command": "uvx",
  "args": ["--from", "git+https://github.com/constructelligence-lab/bim2data", "bim2data", "mcp"] } } }
```

| Tool | Ask it things like |
| --- | --- |
| `inspect_file` | "What's in this model?" "What units is this drawing in?" |
| `query_elements` | "List the 60-minute doors" "Which walls on level 2 are external?" |
| `quantity_takeoff` | "Concrete volume by storey" "Block counts by layer" |
| `get_schedule` | "Give me the door schedule" "Room areas by storey" |
| `estimate_cost` | "Price this model with our rates file" |
| `qc_report` | "Is this model fit to price from?" "Check it against our rules file" |
| `describe_tables` / `sql_query` | Anything else, as a read-only SELECT |
| `diff_files` | "What changed between the tender model and this one?" |
| `get_relationships` | "Which walls bound the living room?" "What is this pump connected to?" |
| `set_properties` | "Set FireRating 2HR on every external wall" "Fill in the missing door marks" (previews first, writes a new IFC) |
| `convert_file` | "Give me the Excel for this" |

Prompts (slash commands in Claude Code and Claude Desktop): `audit_model`, `takeoff_report`, `compare_versions` and
`fill_properties`. Only `set_properties` (after a preview) and `convert_file` write files, and neither overwrites
the model.

[AGENTS.md](https://github.com/constructelligence-lab/bim2data/blob/main/AGENTS.md) and the
[bim2data skill](https://github.com/constructelligence-lab/bim2data/blob/main/plugins/bim2data/skills/bim2data/SKILL.md)
have instructions for AI agents and coding assistants (Claude Code, Codex, Cursor, Copilot) using bim2data.

## Floor plans as pictures: label and detect

Everything above reads a drawing's own vector data. Two commands connect that to computer vision, for plans that only
exist as pictures (PDF exports, scans, screenshots):

```bash
pip install "bim2data[plans]"                    # adds OpenCV

# A DXF/DWG labels itself: block and layer names say what each element is.
bim2data label drawings/ -o cad-dataset/         # 20 m x 20 m tiles at 50 px/m, YOLO-seg polygons

# Read a plan image back into tables with a trained floor-plan model (you install Ultralytics, AGPL-3.0)
pip install ultralytics
bim2data detect plan.pdf --model floorplans.pt --scale 100 --dpi 150   # 1:100 sheet rendered at 150 dpi
```

**label** renders each drawing to grey-ink tiles and writes one polygon per element: doors, windows, stairs,
lifts, sanitary fixtures, appliances and furniture from block names (DOOR-900, WC-01, 蹲便器 ...), walls, curtain
walls and railings from layer names (A-WALL, A-GLAZ-CURT ...). The class list, scale and mask rules match the
FloorPlanCAD tiles that the floor-plan model is trained on, so your drawings can be added to its training set. Walls
become one polygon per connected piece, and a wall ring around a room stays a ring. Blocks that match no rule are
drawn but not labelled; each run lists the most common ones, so you can add rules (`--rules rules.json`,
`{"block": [["^MYDOOR", "door_double"]], "layer": [...]}`) until only real background is left.

**detect** tiles the image with overlap, runs the model, merges duplicates, and writes `detections` (one row per
element: class, group, confidence, box, area, polygon) and `element_counts` to Excel, CSV, SQLite, JSONL or HTML.
With a scale, areas are in m² and walls get an approximate length. Without one, detect probes several sizes, measures
the doors it finds (a door is taken as 0.85 m) and re-reads the plan at the model's scale; the manifest says when the
scale was estimated. `--tta` also reads each tile mirrored. Closed outlines on room/area layers become `room`
labels. These are model estimates: check them against the plan.

Given a DXF or DWG, **detect** combines both readings. It renders the drawing, runs the model, and for each block
definition pools the model's votes over every insert of it. A block whose name already says what it is keeps that
class. An unnamed one takes the model's class when the votes agree, and a name the model disputes is listed in
`name_model_conflicts`. `element_counts` says which counts came from block names, model votes or the model alone.

## Python API

```python
from bim2data import read, convert
from bim2data.diff import diff_datasets

ds = read("model.ifc")                         # nothing written
walls = [r for r in ds.records if r["ifc_class"] == "IfcWall"]
ds.tables["quantities"]                          # the take-off table
ds.tables["qc_summary"]                          # the checks

convert("plan.dxf", formats=["xlsx", "svg"])     # writes plan.dxf.bim2data/
diff_datasets(read("v1.ifc"), read("v2.ifc")).meta
```

## Revit and DWG

**Revit (.rvt, .rfa) is a closed format.** No open-source library can read it. The converters that
do read it are built on a commercial SDK, and bim2data does not pretend otherwise: it tells you to
export IFC.

In Revit: *File › Export › IFC*. Choose *IFC4 Reference View* and tick *Export base quantities* so
the take-off has the author's quantities. With Revit open,
[revit-mcp](https://github.com/constructelligence-lab/revit-mcp) can do the export for you.

**DWG is closed too.** bim2data converts it to DXF with a free converter it finds on your machine,
then reads the DXF:

- [ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter): free, closed
  source, the most faithful.
- [LibreDWG](https://www.gnu.org/software/libredwg/): open source (GPL-3.0), provides `dwg2dxf`.
  `brew install libredwg`, `apt install libredwg-tools`, or set `BIM2DATA_DWG2DXF` to its path.

`bim2data doctor` shows which converter it found. If you have neither, save as DXF from your CAD tool.

## How it compares

DDC's [cad2data](https://github.com/datadrivenconstruction/cad2data-Revit-IFC-DWG) is the
best-known free converter of this kind. This is a fair reading of its README as of December 2026:

| | bim2data | DDC cad2data |
| --- | --- | --- |
| Converter licence | **MIT, open source** | Non-commercial EULA, closed binaries (workflows and docs are MIT) |
| Revit .rvt / .rfa | Via IFC export | **Native, no Revit needed** |
| DWG | Via ODA File Converter or LibreDWG | **Native** |
| DXF input | **Yes** | DWG only (DXF is an output) |
| IFC schemas | IFC2x3, IFC4, **IFC4.3 (bridges, roads, rail)** | IFC2x3, IFC4 |
| Outputs | Excel, CSV, JSONL, SQLite, GLB, SVG, BCF | Excel, CSV, JSONL, SQLite, GLB, glTF, OBJ, IFC, SVG, DXF |
| Quantities | Quantity sets converted to SI, **plus volumes and areas computed from geometry** | From the source model |
| MasterFormat / Uniformat | **Built in, offline, says how each code was chosen** | AI classification in an n8n workflow (needs your API credentials) |
| Rules, diff, BCF | Built into the same tool | Separate `ddc-tools` package |
| MCP server, CI | Built in; GitHub Action and Dockerfile | Separate integrations; Docker and GitHub Action |
| Use as a Python library | **Yes** | No (command-line executables) |
| Platforms | Anywhere Python runs | Windows, Linux and macOS builds |

Use cad2data when you need to read `.rvt` without Revit, or output formats bim2data does not
write. Use bim2data when you want open-source code you can read, change and ship in a commercial
product, IFC4.3 infrastructure models, or classification and take-off without an AI service.

## Tested on

Seven [buildingSMART sample files](https://github.com/buildingSMART/Sample-Test-Files) across three
schemas, plus the samples in `examples/`. Every file converted with no errors. On the 32 elements
that carry both, the volume computed from geometry matched the author's `NetVolume` with a median
difference of 0.00001%, and every one was within 0.0001%.

| File | Schema | Elements | Classified | With geometry | Located |
| --- | --- | ---: | ---: | ---: | ---: |
| Infra-Bridge | IFC2X3 | 68 | 59 | 48 | 68 |
| Infra-Plumbing | IFC2X3 | 29 | 28 | 27 | 29 |
| Building-Architecture | IFC4 | 15 | 12 | 13 | 15 |
| Building-Hvac | IFC4 | 6 | 4 | 5 | 6 |
| Building-Structural | IFC4 | 17 | 15 | 16 | 17 |
| Infra-Rail | IFC4X3 | 75 | 74 | 73 | 75 |
| Infra-Road | IFC4X3 | 55 | 54 | 53 | 55 |

Every unclassified element is an `IfcBuildingElementProxy`, which carries no information to
classify by. Most elements without geometry are element assemblies, whose parts carry the shapes.
DXF reading was also checked against drawings from the ezdxf test suite: clipped blocks, uncommon
entities, heavy text and georeferenced drawings.

## Limits

- **Quantities are a starting point to check, not a priced estimate.** Geometry volumes come from
  triangulated shapes and are exact for closed solids. Open or badly modelled shapes are flagged
  `zero_volume`. Complex quantities (`IfcPhysicalComplexQuantity`) are not read.
- **The MasterFormat and Uniformat mapping works at division level** and is indicative. It does not
  read specifications.
- **Hatch areas** treat the first boundary as the outside and later ones as holes, which is right
  for the common case. Polyline bulges and arcs are measured as true arcs.
- **Very large models:** Excel stops at 1,048,576 rows and 16,000 columns. When it does, the CSV,
  JSONL and SQLite outputs are complete and a warning says so.
- **DXF handles** change when content is pasted into a new drawing, so diff DXF versions of the same file.
- **ifcXML** is not read; save as IFC-SPF (`.ifc`) or `.ifczip`.

## FAQ

**What is bim2data?** An open-source Python library and CLI that reads IFC, DXF and DWG files and writes
spreadsheets, databases, 3D models and reports, plus quantity take-off, QC, cost estimates and model diff.

**Is it free?** Yes. MIT licence, including for commercial use.

**Does it need Revit, AutoCAD or an internet connection?** No. It runs offline. DWG needs a free converter
(ODA File Converter or LibreDWG); DXF and IFC need nothing extra.

**Which IFC versions work?** IFC2x3, IFC4 and IFC4.3, as `.ifc` or `.ifczip`.

**Is the take-off accurate enough to bid from?** It is a check against the model, not a bid. Quantities come
from the author's quantity sets where present and from geometry otherwise, and the output says which.
On buildingSMART samples, geometry volumes matched the authors' within 0.0001%.

**Can it read Revit files?** Not directly; nothing open source can. Export IFC4 with base quantities.

**Can I use it from Python?** Yes: `from bim2data import read, convert`. See [Python API](#python-api).

**How is it different from DDC cad2data?** See [How it compares](#how-it-compares): bim2data is MIT-licensed,
reads DXF and IFC4.3, and classifies offline; cad2data reads `.rvt` and DWG natively.

## Contributing

Issues and pull requests are welcome, especially IFC classes to map, QC checks you rely on, and sample
files that break it. Run the tests with `pip install -e .[test] && pytest`.

## Licence

MIT. See [LICENSE](https://github.com/constructelligence-lab/bim2data/blob/main/LICENSE). bim2data uses IfcOpenShell (LGPL-3.0), ezdxf (MIT), openpyxl (MIT),
NumPy (BSD), Pillow (MIT-CMU) and optionally PyYAML (MIT) as installed libraries. See [NOTICE.md](https://github.com/constructelligence-lab/bim2data/blob/main/NOTICE.md).

Made by [Constructelligence](https://constructelligence.co) as part of
[constructelligence-lab](https://github.com/constructelligence-lab): open data, tools and guides for
construction.
