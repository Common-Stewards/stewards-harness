# Document Deliverables Plugin

Progressive-disclosure guides and local environment checks for generating, surgically editing, recalculating, and visually QA'ing `.docx`, `.xlsx`, and `.pdf` deliverables.

Provides the `doc-deliverables` skill, focused single-level reference files (`references/docx.md`, `references/xlsx.md`, `references/pdf.md`), and `scripts/check_doc_deps.py` to detect missing Python packages, CLI converters (`soffice`, `pdftoppm`, `pandoc`, `qpdf`), or Windows Store Python alias stubs before building reports.

Enable `doc-deliverables@stewards-market` in `.claude/settings.json` and invoke `doc-deliverables:doc-deliverables` whenever authoring or auditing Office documents and PDFs.
