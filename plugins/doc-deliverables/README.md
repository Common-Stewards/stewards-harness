# Document Deliverables (`doc-deliverables@stewards-market`)

Apache-2.0 `.docx`, `.xlsx`, and `.pdf` creation, inspection, and verification skills adapted from `anthropics/skills` for Windows, `markitdown`, LibreOffice `recalc.py`, and repository-level document guards.

## Install

```text
/plugin install doc-deliverables --marketplace Common-Stewards/stewards-harness
```

## Contents

- `skills/docx/SKILL.md` (`doc-deliverables:docx`) — create via `docx` (npm), read via `markitdown`/`pandoc`, edit safely via Python `zipfile` or repo document-guard helpers, verify visually via LibreOffice + `pdftoppm`.
- `skills/xlsx/SKILL.md` (`doc-deliverables:xlsx`) — quick inspect via `markitdown`, dual-pass `openpyxl` reads, Excel-2007-safe formulas, mandatory `scripts/recalc.py` validation, and repo workbook-guard deference.
- `skills/pdf/SKILL.md` (`doc-deliverables:pdf`) + `FORMS.md` + `REFERENCE.md` — extract text/tables (`markitdown`, `pdfplumber`, `pdftotext`), create (`reportlab` with `<sub>`/`<super>`), merge/split (`pypdf`, `qpdf`), and fill forms.
- `skills/writing-two-pass/SKILL.md` (`doc-deliverables:writing-two-pass`) + `scripts/validate_prose.py` — two-pass Diagnose -> Reconstruct editing for non-SEO prose with deterministic fact-preservation diffing, edit-distance caps, shared `unslop-seo` slop parity, generic voice presets, and anonymized decision-tape templates.
- `scripts/check_doc_deps.py` — checks Python 3.9+, flags Windows Store `python`/`python3` App Execution Alias stubs, and reports availability of CLI/Python/Node document dependencies.
- `scripts/recalc.py` & `scripts/office/soffice.py` — LibreOffice headless recalculation and PDF conversion adapted for Windows and sandboxed environments.

## Check Dependencies

```bash
python plugins/doc-deliverables/scripts/check_doc_deps.py
```
