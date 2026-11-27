# PDF Deliverables (`.pdf`)

## Extracting Text and Tables

- Use `pdfplumber` for structured table and layout-preserving text extraction.
- Use `pypdf` for page counts, metadata, merging, splitting, and rotation.
- Use `qpdf` for repairing malformed PDFs or linearizing outputs.

## Creating New PDFs

- For data-heavy reports with controlled pagination, use `reportlab` (Platypus `SimpleDocTemplate`, `Paragraph`, `Table`, `KeepTogether`) or headless HTML-to-PDF rendering.
- In `reportlab` `Paragraph` markup, use `<sub>` and `<super>` tags (not `<sup>`) and escape `&`, `<`, and `>` in user text.
- Never let a table row split awkwardly across pages without repeating the header row (`repeatRows=1`).

## Visual QA

1. Render every page to PNG: `pdftoppm -png -r 150 report.pdf page`
2. Inspect each image for text clipping, overlapping labels, margins, and chart legibility.
3. Verify total page count and confirm no stray blank trailing page exists.
