---
name: docx
description: Creates, inspects, edits, and verifies Word documents (.docx) and templates (.dotx) on Windows and Unix using markitdown, docx (npm), Python zipfile, and LibreOffice visual QA while honoring repository document guards. Use when creating reports, memos, letters, or templates as .docx files, extracting content, or applying XML edits.
license: Apache-2.0 (see ../../LICENSE and ../../NOTICE)
model: inherit
effort: medium
---

# DOCX Creation, Editing, and Analysis

A `.docx` is a ZIP archive of XML files. Run [check_doc_deps.py](../../scripts/check_doc_deps.py) before starting if local tool availability is unknown, and always invoke `python` (never `python3`, which may resolve to a Windows Store stub).

| Task | Approach |
|---|---|
| **Quick read / inspect** | `markitdown file.docx -o out.md` (preferred local offline CLI) or `pandoc -t markdown file.docx` |
| **Create new document** | Write a Node script using `docx` (`require('docx')`) — see gotchas below |
| **Edit existing document** | Check repository document guards first; otherwise Python `zipfile` unpack -> edit `word/document.xml` -> rezip |

## Honor Repository Document Guards First

Before modifying or deleting any existing `.docx` file:

1. Check `.claude/harness.md`, `CLAUDE.md`, `.claude/guard-paths.json`, and `.claude/scripts/` in the target workspace.
2. If the repository provides a dedicated `.docx` text or review-note helper script (such as `Set-DocxText.ps1` or `Add-ReviewNotes.ps1`), route edits through that helper instead of unpacking XML directly so formatting, styles, and team review rules stay intact.
3. Never delete or move protected documents outside rules declared in `.claude/guard-paths.json` or `${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json`.

## Creating with `docx` (npm) — Gotchas

Write a local script and `require('docx')`. If `docx` is missing, install it only as a local dependency inside the working project or scratch directory (`npm install docx`), never globally (`-g`).

- **Page size defaults to A4.** For US Letter, set `page: { size: { width: 12240, height: 15840 } }` (DXA; `1440 = 1 inch`).
- **Landscape:** pass portrait dimensions with `orientation: PageOrientation.LANDSCAPE`; `docx` swaps width and height internally.
- **Tables need dual widths:** set `columnWidths` on the table and `width` on every cell, both in `WidthType.DXA` (`PERCENTAGE` breaks in Google Docs). Column widths must sum to the table width.
- **Table shading:** use `ShadingType.CLEAR`, never `SOLID` (renders solid black).
- **Lists:** never insert literal bullet glyphs (`•`); use a `numbering` config with `LevelFormat.BULLET`.
- **`ImageRun` requires `type:`** (`"png"`, `"jpg"`, etc.).
- **`PageBreak` must sit inside a `Paragraph`.**
- **Never use `\n` in text runs** — create separate `Paragraph` elements.
- **Headings:** style every level used (`title`, `heading1`, `heading2`, etc.) in `styles.default` with explicit font, `spacing: { before, after }`, and `keepNext: true`.
- **TOC:** use built-in `HeadingLevel.*` or set `outlineLevel` on custom heading styles.
- **Horizontal rules:** use a paragraph bottom border, never a single-cell table.
- **Dot-leader / right-aligned same line:** use `PositionalTab` (`alignment: PositionalTabAlignment.RIGHT`, `leader: PositionalTabLeader.DOT`) inside a `TextRun`, not spaces or periods.

## Verify the Output (Windows-Safe)

Strip directory-only ZIP entries before opening in cloud co-editing services (Word and Google Docs can reject ZIPs with `'*/'` directory records), convert to PDF via [soffice.py](../../scripts/office/soffice.py), and render page images with `pdftoppm` for visual inspection:

```bash
python -c "import zipfile, shutil; src='output.docx'; tmp='output.clean.docx';
with zipfile.ZipFile(src) as zin, zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as zout:
    [zout.writestr(i, zin.read(i.filename)) for i in zin.infolist() if not i.is_dir()]
shutil.move(tmp, src)"
python "${CLAUDE_PLUGIN_ROOT}/scripts/office/soffice.py" --headless --convert-to pdf output.docx
pdftoppm -jpeg -r 100 output.pdf page
```

Inspect every rendered `page-*.jpg` image directly before delivery.

## Editing Existing Documents (Python `zipfile`)

Convert legacy `.doc` files first (`python "${CLAUDE_PLUGIN_ROOT}/scripts/office/soffice.py" --headless --convert-to docx file.doc`). Always unpack with Python `zipfile` rather than shell `unzip` (untrusted external `.docx` archives can carry symlinks):

```bash
python -c "import sys, zipfile; zipfile.ZipFile(sys.argv[1]).extractall('unpacked')" input.docx
```

Edit `unpacked/word/document.xml` carefully in place without pretty-printing whitespace between `<w:r>` runs. Word often fragments phrases across adjacent runs because of spell-check or revision markers, so inspect `<w:r>` boundaries before search-and-replace. Repack without directory entries:

```bash
python -c "import os, zipfile;
with zipfile.ZipFile('out.docx', 'w', zipfile.ZIP_DEFLATED) as z:
    for r, _, fs in os.walk('unpacked'):
        for f in fs:
            p = os.path.join(r, f)
            z.write(p, os.path.relpath(p, 'unpacked').replace('\\\\', '/'))"
```

When authoring tracked changes, wrap modified runs in `<w:ins>` / `<w:del>` with `w:id`, `w:author`, and `w:date`, and use `<w:delText>` (not `<w:t>`) inside `<w:del>`. Place `<w:del/>` before other `<w:rPr>` children in `<w:pPr><w:rPr>` when deleting paragraph breaks so XML schema element order remains valid.
