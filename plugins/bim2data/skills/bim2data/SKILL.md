---
name: bim2data
description: Use when the user has a building model or CAD drawing (.ifc, .ifczip, IFC5 .ifcx, .dxf, .dwg) and wants to know what is in it, count or measure elements (quantity take-off), check data quality or IDS requirements, price it, compare two versions, export it to Excel/CSV/SQLite/GLB, or fill in or change properties such as FireRating, IsExternal or Name. Also when they mention IFC to Excel, BIM data extraction, model QC, or a Revit model (which must be exported to IFC first).
---

# Working with IFC, DXF and DWG files through bim2data

bim2data reads building models and drawings on the user's machine. Nothing is uploaded. Use the `bim2data`
MCP tools when they are connected; otherwise run the `bim2data` command (`uvx --from
git+https://github.com/constructelligence-lab/bim2data bim2data ...` if it is not installed).

## Pick the tool for the question

| The user wants | MCP tool | Shell |
|---|---|---|
| What is in this file | `inspect_file` (always first) | `bim2data info FILE --json` |
| Find elements | `query_elements` | `bim2data query FILE "SELECT ..."` |
| Anything a table can answer | `describe_tables` then `sql_query` | `bim2data tables FILE`, then `query` |
| Quantities | `quantity_takeoff` | `bim2data takeoff FILE --by masterformat,location` |
| Data quality, project rules | `qc_report` (with `rules_path`) | `bim2data qc FILE --rules rules.yaml` |
| Door, window, room schedules | `get_schedule` | `convert` writes them |
| A price | `estimate_cost` (needs the user's price book) | `bim2data estimate FILE --prices prices.csv` |
| What a room, element or system connects to | `get_relationships` | `bim2data graph FILE "Living room"` |
| What changed between versions | `diff_files` | `bim2data diff OLD NEW -o changes/` |
| Change or fill in properties | `set_properties` | `bim2data set FILE --where ... --value ...` or `bim2data apply FILE edited.xlsx` |
| Files for Excel, Power BI, Blender | `convert_file` | `bim2data convert FILE` |
| IFC5 (IFCX) | any tool reads `.ifcx` | `bim2data convert FILE.ifcx --layer overlay.ifcx`, `convert FILE.ifc --to ifcx` |

## Rules that keep answers right

- **IFC5 (.ifcx) is an alpha format.** Overlays stack with `--layer` (later wins); editing an .ifcx writes a small
  overlay layer that imports the original.
- **Revit files (.rvt/.rfa) cannot be read.** Ask the user to export IFC (IFC4 Reference View, with base
  quantities ticked). Do not hunt for workarounds.
- **DWG needs a converter.** If `bim2data doctor` shows neither ODA File Converter nor LibreDWG, ask the user to
  install one or to save as DXF.
- **Say where each quantity comes from.** `Qto_*` values are the authoring tool's quantities, converted to SI.
  `geometry_*` values are measured from the shapes. If `elements_with_qto` is below `count`, the Qto totals are
  partial.
- **Classification is a mapping.** MasterFormat and Uniformat codes are inferred from IFC class, material and type
  (`classification_basis` says how). Write "mapped to division 03", not "is division 03".
- **Point out QC issues that change the answer:** duplicates double-count, proxies cannot be classified, elements
  with no location drop out of per-storey totals.
- **A take-off or estimate is a starting point to check, never a bid.** Rates come from the user, never from you.

## Editing a model

`set_properties` and `bim2data set|apply` write a **new** .ifc file. The source is never changed.

1. Find the elements first (`query_elements` or SQL), and confirm the filter with the user if it is broad.
2. Call `set_properties` with `where` + `values` (e.g. `{"ifc_class": "IfcWall", "Pset_WallCommon.IsExternal": true}`
   and `{"Pset_WallCommon.FireRating": "2HR"}`). It previews by default.
3. Show the user the change list (count, old and new values, any `override of type value` or `problems`).
4. Only after they agree, call it again with `dry_run: false`, and give them the new file's path.

Quantity sets (`Qto_*`) cannot be edited, because they are measured from the geometry. Edit the model in the
authoring tool instead. For bulk edits a person makes in Excel: `bim2data convert FILE --to xlsx`, edit cells
in the Elements sheet, then `bim2data apply FILE FILE.bim2data/NAME.xlsx`. Only changed cells are written.

## Useful SQL

In the `properties` table booleans are stored as 1 and 0, numbers as numbers, and everything else as text.

```sql
-- volume by MasterFormat division
SELECT masterformat, masterformat_title, COUNT(*) n,
       ROUND(SUM(json_extract(record_json,'$.geometry.volume_m3')),2) m3
FROM elements GROUP BY 1,2 ORDER BY 1;

-- which external walls have no fire rating
SELECT e.id, e.name, e.location FROM elements e
WHERE e.ifc_class = 'IfcWall'
  AND EXISTS (SELECT 1 FROM properties p WHERE p.id = e.id AND p.name = 'IsExternal' AND p.value = 1)
  AND NOT EXISTS (SELECT 1 FROM properties p WHERE p.id = e.id AND p.name = 'FireRating' AND p.value <> '');
```
