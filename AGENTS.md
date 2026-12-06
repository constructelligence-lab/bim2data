# Instructions for AI agents using bim2data

These instructions are for coding agents (Claude Code, Cursor, Codex, Copilot, OpenCode) and MCP
clients that work with building models and drawings through bim2data.

## Pick the right entry point

- **The bim2data MCP server is connected** (`bim2data mcp`): call `inspect_file` first, then
  `query_elements`, `quantity_takeoff`, `qc_report`, `describe_tables` + `sql_query`, or `diff_files`.
  Only `convert_file` writes to disk.
- **You have a shell**: `bim2data info <file> --json` for a summary, then
  `bim2data convert <file> --to sqlite` and query the SQLite file. Add `--json` to any command for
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
- **Never overwrite.** `convert` refuses an existing output folder. Pass `--force` only when the user asked for it.

## Useful queries (SQLite output)

```sql
SELECT masterformat, masterformat_title, COUNT(*) n,
       ROUND(SUM(json_extract(record_json,'$.geometry.volume_m3')),2) m3
FROM elements GROUP BY 1,2 ORDER BY 1;

SELECT e.name, e.location, p.value FROM properties p JOIN elements e USING(id)
WHERE p.set_name = 'Pset_WallCommon' AND p.name = 'FireRating';

SELECT layer, COUNT(*) n, ROUND(SUM(length),1) len FROM entities GROUP BY layer ORDER BY n DESC;
```

## Reporting results

Give quantities with units and their source. Point out QC failures that affect the answer, such as
duplicates that double-count or proxies the mapping cannot classify. Do not present a model take-off
as a priced estimate.

## More commands

- `bim2data estimate model.ifc --prices prices.csv`: prices quantities; unpriced elements are listed, never guessed.
- `bim2data ids model.ifc spec.ids`: buildingSMART IDS check (needs `ifctester`).
- IFC records also feed `schedule_doors`, `schedule_windows`, `schedule_rooms` tables.
