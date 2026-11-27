---
name: doc-deliverables
description: Guides creation, surgical editing, formula verification, and visual QA of .docx, .xlsx, and .pdf deliverables using deterministic tooling and progressive-disclosure format references. Use when generating, editing, or auditing Word documents, Excel spreadsheets, or PDF reports.
model: inherit
effort: medium
---

# Document Deliverables

Use deterministic libraries and visual rendering rather than blind binary edits whenever creating or modifying `.docx`, `.xlsx`, or `.pdf` files.

## Preflight

1. Check if the current repository defines project-specific document scripts in `CLAUDE.md` or `.claude/scripts/` (for example, dedicated XML text-replacement or cell-update wrappers). When present, use those repo-owned wrappers for existing files instead of ad-hoc scripts.
2. Check available local tools once before starting:

```bash
python "${CLAUDE_PLUGIN_ROOT}/scripts/check_doc_deps.py"
```

## Format References

Read only the reference file matching the format you are working on:

- **Word documents (`.docx`):** [`references/docx.md`](references/docx.md)
- **Spreadsheets (`.xlsx`):** [`references/xlsx.md`](references/xlsx.md)
- **PDF reports (`.pdf`):** [`references/pdf.md`](references/pdf.md)

## Visual QA Rule

Before finalizing any human-facing `.docx`, `.xlsx`, or `.pdf`, render pages to PNG (LibreOffice `soffice --headless --convert-to pdf` followed by `pdftoppm -png -r 150`) and visually inspect every page for clipped text, broken tables, formula errors (`#REF!`, `#NAME?`, `#VALUE!`), and orphan headings.
