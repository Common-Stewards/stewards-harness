# Word Deliverables (`.docx`)

## Reading Existing Documents

- Extract structured text quickly with `pandoc file.docx -t markdown` or `python -m markitdown file.docx`.
- To inspect tracked changes, comments, or exact XML styles, read `word/document.xml` via Python `zipfile` (avoid shell `unzip` on Windows paths).

## Creating New Documents

- Prefer the `docx` npm package (`docx-js`) or `python-docx` with explicit typography and layout:
  - Set US Letter page size explicitly (`12240 x 15840` DXA) and explicit margins.
  - Set both table column widths (`columnWidths`) and cell widths (`WidthType.DXA`) so LibreOffice and Word agree.
  - Use `ShadingType.CLEAR` for shaded table headers/callouts (never solid shading that hides text).
  - Keep headings attached to following paragraphs (`keepNext`) to avoid orphan headings at page bottoms.
- Before uploading `.docx` archives to Google Drive or sharing externally, verify the zip contains no redundant empty directory entries (`zip -d out.docx '*/'` or rebuild cleanly with Python `zipfile`).

## Editing Existing Documents

- Prefer repo-specific `.docx` editing scripts when a repository provides them.
- Otherwise unpack with Python `zipfile`, make targeted XML edits preserving existing `w:rPr` formatting runs, validate well-formed XML (`xml.etree.ElementTree`), and repack without corrupting `[Content_Types].xml` or `_rels/.rels`.

## Visual QA

1. Convert to PDF: `soffice --headless --convert-to pdf out.docx`
2. Render PNGs: `pdftoppm -png -r 150 out.pdf page`
3. Inspect each rendered PNG for table overflow, page breaks, and header/footer alignment.
