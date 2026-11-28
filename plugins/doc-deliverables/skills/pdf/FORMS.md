# PDF Form Filling Guide

## Contents

- Check Whether a PDF Has Fillable Form Fields
- Fillable Fields (AcroForm)
- Non-Fillable Fields (Coordinate Extraction + Annotations)
- Visual Verification

Complete these steps in order before writing form-filling code.

## Check Whether a PDF Has Fillable Form Fields

Inspect the PDF with `pypdf` first:

```python
from pypdf import PdfReader

reader = PdfReader("input.pdf")
fields = reader.get_fields() or {}
print(f"Fillable fields: {len(fields)}")
for name, meta in fields.items():
    print(name, meta.get("/FT"), meta.get("/V"), meta.get("/Opt"))
```

If `get_fields()` returns entries, follow **Fillable Fields (AcroForm)**. Otherwise follow **Non-Fillable Fields**.

## Fillable Fields (AcroForm)

1. Extract page coordinates and checkbox/radio export values (`/AP` states) so every field value matches the PDF's exact state strings:

```python
import json
from pypdf import PdfReader

reader = PdfReader("input.pdf")
out = []
for page_idx, page in enumerate(reader.pages, 1):
    for annot_ref in page.get("/Annots") or []:
        annot = annot_ref.get_object()
        if annot.get("/Subtype") != "/Widget":
            continue
        parent = annot.get("/Parent")
        target = parent.get_object() if parent else annot
        name = target.get("/T")
        ft = target.get("/FT")
        states = list((annot.get("/AP") or {}).get("/N", {}).keys())
        out.append({
            "page": page_idx,
            "field_id": str(name),
            "type": str(ft),
            "rect": [float(v) for v in annot.get("/Rect", [])],
            "states": [str(s) for s in states if str(s) != "/Off"],
        })
print(json.dumps(out, indent=2))
```

2. Render the pages to images to map labels visually (`pdftoppm -png -r 150 input.pdf form_pages`).
3. Populate fields using `writer.append(reader)` and `writer.update_page_form_field_values(page, values)` per page (use `auto_regenerate=False` if viewer appearance rendering behaves oddly, and test in Poppler + LibreOffice):

```python
from pypdf import PdfReader, PdfWriter

reader = PdfReader("input.pdf")
writer = PdfWriter()
writer.append(reader)

values = {
    "last_name": "Example",
    "checkbox_1": "/Yes",  # match exact export state from states[]
}
for page in writer.pages:
    writer.update_page_form_field_values(page, values)

with open("filled.pdf", "wb") as f:
    writer.write(f)
```

## Non-Fillable Fields (Coordinate Extraction + Annotations)

When `get_fields()` is empty, check whether `pdfplumber` detects selectable text labels and box lines before falling back to pixel estimation.

### Approach A: Structure-Based Coordinates (Preferred)

Extract word bounding boxes and horizontal lines with `pdfplumber` (origin at top-left in PDF points):

```python
import pdfplumber

with pdfplumber.open("input.pdf") as pdf:
    for idx, page in enumerate(pdf.pages, 1):
        print(f"Page {idx}: {page.width}x{page.height} pt")
        for word in page.extract_words():
            print(word["text"], round(word["x0"], 1), round(word["top"], 1), round(word["x1"], 1), round(word["bottom"], 1))
        for rect in page.rects:
            if 6 <= rect["width"] <= 20 and 6 <= rect["height"] <= 20:
                print("Checkbox candidate:", rect["x0"], rect["top"], rect["x1"], rect["bottom"])
```

Compute non-overlapping entry bounding boxes (`entry_x0 = label.x1 + 5`, constrained to the row boundary) and verify no boxes overlap or shrink below font height before stamping text.

### Approach B: Visual Estimation (Scanned / Image-Only PDFs)

When `extract_words()` returns empty or `(cid:...)` placeholders:

1. Render pages at 200 DPI (`pdftoppm -png -r 200 input.pdf pages`).
2. Crop around field regions if needed and measure pixel coordinates `(x0, top, x1, bottom)`.
3. Convert image pixels back to PDF points (`pdf_x = img_x * (pdf_width / img_width)` and `pdf_y_from_bottom = pdf_height - img_y * (pdf_height / img_height)`).

### Overlay Text Cleanly (`reportlab` + `pypdf`)

Create a transparent overlay PDF matching each page's `(pdf_width, pdf_height)` with `reportlab.pdfgen.canvas.Canvas`, then merge each overlay page onto the original with `base_page.merge_page(overlay_page)`. Keep checkboxes centered inside square bounds and clip or wrap long text to fit within the entry width.

## Visual Verification

Render every output page and read the PNGs directly before delivering:

```bash
pdftoppm -png -r 150 filled.pdf verify_pages
```

Confirm aligned baselines, unclipped multi-word answers, checked boxes, and zero overlapping labels.
