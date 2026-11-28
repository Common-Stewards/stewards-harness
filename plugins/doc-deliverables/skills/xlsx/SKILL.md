---
name: xlsx
description: Creates, inspects, audits, and recalculates spreadsheets (.xlsx, .xlsm, .csv, .tsv) using markitdown, openpyxl, pandas, and LibreOffice recalc.py while honoring repository workbook guards. Use when building financial models, cleaning tabular spreadsheets, editing existing workbooks, or verifying formula outputs.
license: Apache-2.0 (see ../../LICENSE and ../../NOTICE)
model: inherit
effort: high
---

# XLSX Creation, Editing, and Analysis

Run [check_doc_deps.py](../../scripts/check_doc_deps.py) if tool availability is unknown, and always invoke `python` (never `python3`).

| Task | Approach |
|---|---|
| **Quick look at sheets** | `markitdown file.xlsx` (`## SheetName` per sheet; reads `.xlsm` too; no cell coordinates) |
| **Create or edit with formulas/styles** | `openpyxl` — see gotchas below |
| **Bulk tabular transform** | `pandas` (`read_excel`, `to_excel`) |
| **Read a formula model** | Two `openpyxl` loads (`data_only=True` for cached values + default for formulas) |

## Honor Repository Workbook Guards First

Before editing any existing spreadsheet:

1. Check `.claude/harness.md`, `CLAUDE.md`, `.claude/guard-paths.json`, and `.claude/scripts/` in the target workspace.
2. If the repository supplies a dedicated workbook edit script (such as `Set-XlsxCell.ps1`), route targeted cell edits through it rather than saving a rewritten workbook directly with `openpyxl`.
3. Never save a workbook loaded with `load_workbook(..., data_only=True)` — that permanently replaces every formula with its cached literal value.

## Requirements for Every Output

- **Professional font** (Arial or Times New Roman) unless the project or existing workbook uses another font.
- **Zero formula errors.** Never deliver while [recalc.py](../../scripts/recalc.py) reports `errors_found` (except documented `not_computed` items). Prove inherited errors by inspecting the original file with `data_only=True`.
- **Use formulas, never hardcoded totals.** Write `sheet['B10'] = '=SUM(B2:B9)'` so totals recalculate dynamically.
- **Match existing conventions on edits.** Inspect designated input cells (distinct color/fill) and preserve existing formulas and sheet names.
- **Document assumptions and hardcoded numbers** in cell comments or adjacent source notes.

## Recalculate (Mandatory When Formulas Exist)

`openpyxl` writes formula strings without cached values, so `data_only=True` and previewers read `None` until LibreOffice evaluates them:

```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/recalc.py" output.xlsx 30
```

`recalc.py` delegates to [soffice.py](../../scripts/office/soffice.py) on an isolated copy and writes only evaluated values back into the workbook. Inspect the JSON output:

- Verify `"status": "success"` and `"total_errors": 0`. Because `"errors_found"` still exits `0`, never treat exit code `0` alone as passing.
- An `"error"` key means LibreOffice could not run and nothing was recalculated (exits `1`).
- `"not_computed"` lists functions LibreOffice lacks (`_xlfn.XLOOKUP`, `_xlfn.LET`) or external workbook links (`='[1]Sheet'!$B$2`); any formula referencing them will show `#NAME?` until opened in Excel.
- A green recalc proves formulas evaluate, not that ranges are right. Spot-check 2–3 key totals manually.

## Choosing Formulas That Survive Verification

- **Prefer Excel-2007 functions** (`SUMIFS`, `INDEX`, `MATCH`, `IFERROR`, `SUMPRODUCT`) with zero prefix needed.
- **Post-2007 functions supported by LibreOffice require `_xlfn.`:** `_xlfn.TEXTJOIN`, `_xlfn.CONCAT`, `_xlfn.IFS`, `_xlfn.SWITCH`, `_xlfn.MAXIFS`, `_xlfn.MINIFS`. Without `_xlfn.`, Excel and LibreOffice emit `#NAME?`.
- **Avoid `XLOOKUP`, `XMATCH`, `SORT`, `FILTER`, `UNIQUE`, and `SEQUENCE`:** LibreOffice lacks them and `openpyxl` writes no dynamic-array spill metadata. Use `INDEX`/`MATCH` for lookups and sort, filter, or deduplicate in Python before writing rows.
- Check for unbalanced parentheses and missing required arguments (`ROUND(A1, 2)`).

## `openpyxl` Gotchas

- **Merged cells:** write only the top-left anchor cell (`MergedCell.value` is read-only elsewhere).
- **`.xlsm` macros:** always pass `keep_vba=True` to `load_workbook`.
- **Quoted sheet names:** quote any sheet name with spaces (`='Assumptions Inputs'!$B$5`) or formulas return `#VALUE!`.
- **Shapes and slicers:** saving with `openpyxl` drops `xl/drawings/` shapes (`<xdr:sp `) and `xl/slicers/`. Inspect the archive first and warn or edit XML directly if present.
- **Rich text:** pass `rich_text=True` when reading partially formatted cells (`CellRichText`).
- **Number formats:** set explicit `number_format` on every new formula cell (`$#,##0;($#,##0);"-"`, `0.0%`, `yyyy-mm-dd`).
- **Charts:** set `chart.roundedCorners = False`, `.overlay = False` on `chart.legend` and titles, `chart.x_axis.delete = False` and `chart.y_axis.delete = False` on axis charts, and `chart.y_axis.crossAx = 500` for `DateAxis`.

## Financial Model Defaults

Unless overridden by the request or existing file: blue (`0,0,255`) for hardcoded inputs, black for formulas, green (`0,128,0`) for cross-sheet links, red (`255,0,0`) for external workbook links, yellow fill (`255,255,0`) for key assumption cells, percentages stored as fractions (`0.15` for `15.0%`), and years formatted as text (`"2026"`).
