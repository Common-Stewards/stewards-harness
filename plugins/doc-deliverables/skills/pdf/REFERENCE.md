# PDF Processing Advanced Reference

Adapted from `anthropics/skills` (`skills/pdf/REFERENCE.md`, Apache-2.0).

## Contents

- pypdfium2 Library (Apache/BSD License)
- JavaScript Libraries (`pdf-lib`, `pdfjs-dist`)
- Advanced Command-Line Operations (`poppler-utils`, `qpdf`)
- Advanced Python Techniques (`pdfplumber`, `reportlab`)
- Complex Workflows & Memory Management
- Troubleshooting Common Issues
- License Summary

## pypdfium2 Library (Apache/BSD License)

`pypdfium2` binds Chromium's PDFium engine for fast PDF rendering and text extraction in Python without external Poppler binaries.

### Render PDF to Images

```python
import pypdfium2 as pdfium

pdf = pdfium.PdfDocument("document.pdf")
for i, page in enumerate(pdf, 1):
    bitmap = page.render(scale=2.0, rotation=0)
    img = bitmap.to_pil()
    img.save(f"page_{i}.png", "PNG")
```

### Extract Text with `pypdfium2`

```python
import pypdfium2 as pdfium

pdf = pdfium.PdfDocument("document.pdf")
for i, page in enumerate(pdf, 1):
    text = page.get_textpage().get_text_range()
    print(f"Page {i}: {len(text)} chars")
```

## JavaScript Libraries

### `pdf-lib` (MIT License)

Use `pdf-lib` when manipulating or creating PDFs in Node or browser bundles without native binaries:

```javascript
import { PDFDocument, rgb, StandardFonts } from "pdf-lib";
import fs from "node:fs";

const pdfDoc = await PDFDocument.create();
const font = await pdfDoc.embedFont(StandardFonts.Helvetica);
const bold = await pdfDoc.embedFont(StandardFonts.HelveticaBold);
const page = pdfDoc.addPage([612, 792]); // US Letter
const { height } = page.getSize();

page.drawText("Summary Report", { x: 50, y: height - 50, size: 18, font: bold, color: rgb(0.1, 0.2, 0.5) });
page.drawText("Generated locally with pdf-lib.", { x: 50, y: height - 80, size: 12, font });
fs.writeFileSync("created.pdf", await pdfDoc.save());
```

Copy pages between PDFs with `mergedPdf.copyPages(sourcePdf, [0, 2])` and `mergedPdf.addPage(p)`.

### `pdfjs-dist` (Apache-2.0 License)

Use `pdfjs-dist` for structured coordinate text extraction or browser canvas rendering:

```javascript
import * as pdfjsLib from "pdfjs-dist";

const pdf = await pdfjsLib.getDocument("document.pdf").promise;
for (let i = 1; i <= pdf.numPages; i++) {
  const page = await pdf.getPage(i);
  const content = await page.getTextContent();
  const items = content.items.map((item) => ({
    text: item.str,
    x: item.transform[4],
    y: item.transform[5],
  }));
  console.log(`Page ${i}: ${items.length} text spans`);
}
```

## Advanced Command-Line Operations

### `poppler-utils` (`pdftotext`, `pdftoppm`, `pdfimages`)

```bash
# XML with per-word bounding boxes
pdftotext -bbox-layout document.pdf output.xml

# Render specific page range to PNG or JPEG
pdftoppm -png -r 300 -f 1 -l 3 document.pdf high_res_pages
pdftoppm -jpeg -jpegopt quality=85 -r 200 document.pdf jpeg_output

# Inspect or extract embedded images in native format
pdfimages -list document.pdf
pdfimages -all document.pdf images/img
```

### `qpdf`

```bash
# Split into 3-page chunks or extract arbitrary page ranges
qpdf --split-pages=3 input.pdf output_group_%02d.pdf
qpdf input.pdf --pages input.pdf 1,3-5,8,10-end -- extracted.pdf

# Linearize for fast web streaming or inspect/repair damaged PDFs
qpdf --linearize input.pdf optimized.pdf
qpdf --check input.pdf
qpdf --fix-qdf damaged.pdf repaired.pdf

# Encrypt or decrypt
qpdf --encrypt user_pass owner_pass 256 --print=none --modify=none -- input.pdf encrypted.pdf
qpdf --password=SECRET --decrypt encrypted.pdf decrypted.pdf
```

## Advanced Python Techniques

### `pdfplumber` Coordinate & Table Tuning

```python
import pdfplumber

with pdfplumber.open("complex_table.pdf") as pdf:
    page = pdf.pages[0]
    bbox_text = page.within_bbox((72, 72, 540, 300)).extract_text()
    tables = page.extract_tables({
        "vertical_strategy": "lines",
        "horizontal_strategy": "lines",
        "snap_tolerance": 3,
        "intersection_tolerance": 15,
    })
    page.to_image(resolution=150).save("debug_layout.png")
```

### `reportlab` Styled Tables

```python
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

doc = SimpleDocTemplate("table_report.pdf", pagesize=letter)
styles = getSampleStyleSheet()
table = Table([["Item", "Q1", "Q2"], ["Units", "120", "135"]])
table.setStyle(TableStyle([
    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2937")),
    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
]))
doc.build([Paragraph("Quarterly Table", styles["Title"]), table])
```

## Complex Workflows & Memory Management

- **Large PDFs:** stream page ranges with `qpdf --split-pages` or process chunks of 10 pages in `pypdf` instead of holding all rendered bitmaps in RAM.
- **Cropping:** adjust `page.mediabox.left`, `.bottom`, `.right`, `.top` in PDF points (`72 pt = 1 inch`) before `writer.add_page(page)`.
- **Text extraction speed:** `pdftotext` is fastest for plain text; `pdfplumber` excels at ruled tables.

## Troubleshooting Common Issues

- **Encrypted PDFs:** call `if reader.is_encrypted: reader.decrypt(password)` (install `cryptography` for AES-256 PDFs).
- **Corrupted XRef tables:** run `qpdf --check file.pdf` and repair with `qpdf --replace-input file.pdf` on a working copy.
- **Scanned PDFs with no text layer:** render pages with `pdftoppm -png -r 200` and run `pytesseract.image_to_string(...)`.

## License Summary

- `pypdf`, `reportlab`: BSD License
- `pdfplumber`, `pdf-lib`: MIT License
- `pypdfium2`: Apache-2.0 / BSD-3-Clause
- `qpdf`, `pdfjs-dist`: Apache-2.0 License
- `poppler-utils`: GPL-2.0 License
