# Spreadsheet Deliverables (`.xlsx`)

## Reading Existing Workbooks

- For quick tabular summaries, use `python -m markitdown workbook.xlsx`.
- For financial or formula models, load twice with `openpyxl`:
  - `load_workbook(path, data_only=True)` to inspect cached calculated values.
  - `load_workbook(path, data_only=False)` to inspect actual formulas.
  - Never save a workbook loaded with `data_only=True` — saving strips every formula and replaces it with static values.

## Building Formula-Driven Models

- Write dynamic Excel formulas (`SUM`, `SUMIFS`, `INDEX`/`MATCH`, `IFERROR`, `ROUND`) instead of hard-coding calculated totals.
- Stick to Excel 2007+ compatible functions when workbooks will be recalculated in LibreOffice (avoid `XLOOKUP`, `FILTER`, `UNIQUE`, and dynamic array spills unless Excel-only compatibility is confirmed).
- Format numbers explicitly (`$#,##0`, `0.0%`, `yyyy-mm-dd`) and set column widths with padding so values never render as `###`.
- When editing an existing workbook in a repository that provides a dedicated cell-update wrapper (such as `.claude/scripts/Set-XlsxCell.ps1`), route edits through that wrapper to preserve charts, styles, and conditional formatting.

## Recalculation and Error Verification

- `openpyxl` does not evaluate formulas. Recalculate via LibreOffice (`soffice --headless --convert-to xlsx` or a recalculation script), then re-open with `data_only=True` and verify zero cells contain `#REF!`, `#DIV/0!`, `#VALUE!`, `#NAME?`, `#N/A`, or `#NUM!`.
- Render to PDF and PNG (`soffice --headless --convert-to pdf` + `pdftoppm -png -r 150`) to confirm print areas, landscape orientation, and fit-to-page scaling.
