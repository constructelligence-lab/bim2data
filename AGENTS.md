# Instructions for AI agents using bim2data

These instructions are for coding agents (Claude Code, Cursor, Codex, Copilot, OpenCode) and MCP
clients that work with building models and drawings through bim2data.

## Pick the right entry point

- **The bim2data MCP server is connected** (`bim2data mcp`): call `inspect_file` first, then
  `query_elements`, `quantity_takeoff`, `qc_report`, `describe_tables` + `sql_query`, `get_relationships`
  (what an element, space or system connects to), or `diff_files`.
  `set_properties` edits an IFC model into a new file (preview first, the default); `convert_file` writes
  Excel/CSV/SQLite/GLB outputs. Nothing else writes to disk. The server also offers four prompts:
  `audit_model`, `takeoff_report`, `compare_versions`, `fill_properties`.
- **You have a shell**: `bim2data info <file> --json` for a summary, `bim2data tables <file>`, then
  `bim2data query <file> "SELECT ..."` (no files written). Add `--json` to any command for
  machine-readable output.
- **You are writing Python**: `from bim2data import read`. `read(path)` returns `records`, `tables`
  (`quantities`, `classes`, `layers`, `blocks`, `text`, `qc_summary`, `qc_issues`), `meta` and `warnings`.

## Facts to get right

- **Revit (.rvt/.rfa) cannot be read.** Tell the user to export IFC (File › Export › IFC, IFC4
  Reference View, tick *Export base quantities*). Do not look for workarounds.
- **DWG needs a converter.** If `bim2data doctor` shows neither ODA File Converter nor LibreDWG,
  ask the user to install one or save as DXF.
- **Units.** IFC quantities are converted to SI: `Qto_*` values and `geometry` columns are in m,
  m², m³ and kg, whatever units the model was authored in. Other IFC properties are as the author
  wrote them. DXF lengths are in drawing units (`meta.units`); `layers` has `total_length_m` and
  `closed_area_m2` when the drawing declares units.
- **Two quantity sources.** Report which one you used. If `elements_with_qto` is less than `count`,
  the `Qto_*` totals are partial; the geometry totals cover every element with a shape.
- **Classification is indicative.** `masterformat` and `uniformat` come from IFC class, material,
  predefined type and `IsExternal`; `classification_basis` says which. Say "mapped to" rather than
  "is". Author classifications are in `classifications`.
- **Location.** Use `location` for grouping: it is the storey in buildings and the facility part in
  bridges, roads and railways. `storey` is null outside buildings.
- **IFC5 (.ifcx)** is read and written like IFC. Overlay layers stack with `--layer` (later wins); editing an
  .ifcx writes a small overlay layer, not a copy. IFC5 is an alpha: say so when it matters.
- **Relationships** (IFC and IFC5) are in the `relationships` table and `get_relationships` / `bim2data graph`:
  `contained_in`, `part_of`, `instance_of`, `made_of`, `in_system`, `in_zone`, `serves`, `connected_to`, `flows_to`,
  `hosted_by` (a door or window in its wall), `bounds` (an element bounding a space), `covers`. Use them for "which
  walls bound this room" or "what is in this system" instead of guessing from names or storeys.
- **Never overwrite.** `convert` refuses an existing output folder. Pass `--force` only when the user asked for it.

## Editing a model

`bim2data set model.ifc --where ifc_class=IfcWall --where Pset_WallCommon.IsExternal=true --value
Pset_WallCommon.FireRating=2HR` (or the `set_properties` tool) writes `model.edited.ifc`; add `--dry-run` to preview.
`bim2data apply model.ifc edited.xlsx` writes back the cells a person changed in the Elements sheet that `convert`
produced (or a CSV of `id,set,name,value`). The source is never overwritten. Quantity sets (`Qto_*`) cannot be
edited. A property that only exists on the element's type becomes an occurrence override, and the change log says so.
Always show the user the change list before writing.

## Useful queries (SQLite output)

Booleans in `properties.value` are 1 and 0. The tables and how they join:

```mermaid
erDiagram
    elements ||--o{ properties : "id"
    elements ||--o{ relationships : "source_id / target_id"
    elements ||--o{ qc_issues : "id"
    elements ||--o| schedule_doors : "id"
    elements ||--o| schedule_rooms : "id"
```

- `elements`: one row per element; `id` (GlobalId), `ifc_class`, `name`, `type_name`, `storey`, `location`,
  `masterformat`, `uniformat`, `materials`, `record_json` (everything, including `$.geometry.volume_m3`).
- `properties`: `id, kind ('property'|'quantity'), set_name, name, value`.
- `relationships`: `source_id, relation, target_id, target_kind, target_class, target_name`. A target is an element,
  or a `spatial`, `type`, `material`, `system` or `zone` node.
- `qc_issues`, `schedule_doors`, `schedule_windows`, `schedule_rooms`: join on `id`. `quantities`, `classes`,
  `qc_summary`, `manifest` are summaries with no id.


```sql
SELECT masterformat, masterformat_title, COUNT(*) n,
       ROUND(SUM(json_extract(record_json,'$.geometry.volume_m3')),2) m3
FROM elements GROUP BY 1,2 ORDER BY 1;

SELECT e.name, e.location, p.value FROM properties p JOIN elements e USING(id)
WHERE p.set_name = 'Pset_WallCommon' AND p.name = 'FireRating';

SELECT s.name AS space, e.name AS bounded_by, e.ifc_class FROM relationships r
JOIN elements e ON e.id = r.source_id JOIN elements s ON s.id = r.target_id WHERE r.relation = 'bounds';

SELECT layer, COUNT(*) n, ROUND(SUM(length),1) len FROM entities GROUP BY layer ORDER BY n DESC;
```

## Reporting results

Give quantities with units and their source. Point out QC failures that affect the answer, such as
duplicates that double-count or proxies the mapping cannot classify. Do not present a model take-off
as a priced estimate.

## More commands

- `bim2data estimate model.ifc --prices prices.csv`: prices quantities; unpriced elements are listed, never guessed.
- `bim2data ids model.ifc spec.ids`: buildingSMART IDS check (needs `ifctester`).
- `bim2data graph model.ifc [element]` / `convert --to graph`: graph JSON, GraphML, Neo4j CSV and one context
  document per element (`graph/<model>.context.jsonl`) for search and retrieval.
- IFC records also feed `schedule_doors`, `schedule_windows`, `schedule_rooms` tables.
