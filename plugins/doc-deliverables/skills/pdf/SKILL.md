---
name: pdf
description: Reads, extracts text and tables from, merges, splits, creates, fills, and visually verifies PDF files using markitdown, pypdf, pdfplumber, reportlab, qpdf, and pdftoppm. Use when processing .pdf inputs, extracting structured content from reports or RFPs, filling PDF forms, or building print-ready PDF deliverables.
license: Apache-2.0 (see ../../LICENSE and ../../NOTICE)
model: inherit
effort: medium
---

# PDF Processing Guide

Run [check_doc_deps.py](../../scripts/check_doc_deps.py) to verify installed PDF tools (`markitdown`, `pypdf`, `pdfplumber`, `reportlab`, `pdftoppm`, `qpdf`). For form workflows, read [FORMS.md](FORMS.md). For `pypdfium2`, `pdf-lib`, `pdfjs-dist`, and advanced `qpdf`/`pdfplumber` patterns, read [REFERENCE.md](REFERENCE.md).

## Privacy and Repository Rules

- Run `markitdown` strictly offline/locally (`markitdown file.pdf -o out.md`). Do not pass cloud document-intelligence flags (`--use-docintel` / `--use-cu`) on sensitive or private files.
- Check `.claude/harness.md` and `.claude/guard-paths.json` before modifying or deleting PDFs in a workspace, and strip personal data or prohibited parcel lists before saving extracted Markdown into git or shared notes.

## Quick Tool Selection

| Task | Tool | Notes |
|---|---|---|
| Quick Markdown preview | `markitdown input.pdf -o out.md` | Fast local conversion of headings and tables |
| Layout text & table extraction | `pdfplumber` | `page.extract_text()` and `page.extract_tables()` |
| Merge, split, rotate, encrypt | `pypdf` or `qpdf` | `PdfReader`/`PdfWriter` or `qpdf --empty --pages ...` |
| Create formatted PDFs | `reportlab` | Canvas or Platypus (`SimpleDocTemplate`, `Letter`) |
| Render pages for visual QA | `pdftoppm` (Poppler) | `pdftoppm -png -r 150 out.pdf page` |
| Scanned image-only PDFs | `pytesseract` + `pdftoppm` | Render images first, then OCR page by page |

## Core Python Patterns

### Extract Text and Tables (`pdfplumber`)

```python
import pdfplumber

with pdfplumber.open("document.pdf") as pdf:
    for i, page in enumerate(pdf.pages, 1):
        print(f"--- Page {i} ---")
        print(page.extract_text() or "")
        for table in page.extract_tables():
            for row in table:
                print(row)
```

### Merge, Split, and Rotate (`pypdf`)

```python
from pypdf import PdfReader, PdfWriter

writer = PdfWriter()
for src in ("doc1.pdf", "doc2.pdf"):
    for page in PdfReader(src).pages:
        writer.add_page(page)
with open("merged.pdf", "wb") as f:
    writer.write(f)
```

Split one page per file with a fresh `PdfWriter()`, or rotate via `page.rotate(90)` before `writer.add_page(page)`.

### Create PDFs (`reportlab`)

```python
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

doc = SimpleDocTemplate("report.pdf", pagesize=letter)
styles = getSampleStyleSheet()
story = [
    Paragraph("Report Title", styles["Title"]),
    Spacer(1, 12),
    Paragraph("Body copy.", styles["Normal"]),
    PageBreak(),
    Paragraph("Section 2", styles["Heading1"]),
]
doc.build(story)
```

**Subscripts and superscripts in ReportLab:** never use Unicode subscript/superscript characters (`₀₁₂`, `⁰¹²`); built-in fonts lack those glyphs and draw solid black boxes. Use XML markup inside `Paragraph`:

```python
Paragraph("H<sub>2</sub>O and x<super>2</super>", styles["Normal"])
```

## Command-Line Tools & Visual QA

```bash
# Extract layout-preserving text with Poppler
pdftotext -layout input.pdf output.txt

# Render generated PDF to PNGs and inspect visually
pdftoppm -png -r 150 report.pdf page

# Merge or decrypt via qpdf
qpdf --empty --pages file1.pdf file2.pdf -- merged.pdf
qpdf --password=SECRET --decrypt encrypted.pdf decrypted.pdf
```

## Next Steps

- Form inspection and filling (AcroForm fields vs. non-fillable annotation coordinates): [FORMS.md](FORMS.md)
- Advanced `pypdfium2`, `pdf-lib`, `pdfjs-dist`, `qpdf`, and OCR workflows: [REFERENCE.md](REFERENCE.md)
