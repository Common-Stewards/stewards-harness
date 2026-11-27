#!/usr/bin/env python3
"""Check local Python and CLI dependencies used for .docx, .xlsx, and .pdf deliverables.

Prints a concise status table and exits 0 so it can be run safely during preflight.
"""
import importlib.util
import shutil
import sys

PY_MODULES = [
    ("openpyxl", "Excel workbook creation & inspection"),
    ("pypdf", "PDF merge/split/metadata"),
    ("pdfplumber", "PDF text & table extraction"),
    ("reportlab", "Programmatic PDF generation"),
    ("PIL", "Image inspection for visual QA (Pillow)"),
    ("markitdown", "Quick Markdown conversion for Office docs"),
]

CLI_TOOLS = [
    ("soffice", "LibreOffice headless conversion & Excel formula recalc"),
    ("pdftoppm", "PDF-to-PNG rendering for visual QA (Poppler)"),
    ("pandoc", "Document conversion and .docx reading"),
    ("qpdf", "PDF repair, decryption, and linearization"),
    ("node", "Node.js runtime for `docx` npm package"),
]


def main():
    exe = sys.executable or ""
    print(f"Python: {sys.version.split()[0]} ({exe})")
    if "windowsapps" in exe.lower():
        print("  WARNING: Python points to a WindowsApps Store alias; install real Python 3.12+.")

    print("\nPython packages:")
    for mod, purpose in PY_MODULES:
        found = importlib.util.find_spec(mod) is not None
        print(f"  [{'OK' if found else 'MISSING':7s}] {mod:12s} - {purpose}")

    print("\nCLI tools:")
    for tool, purpose in CLI_TOOLS:
        path = shutil.which(tool)
        print(f"  [{'OK' if path else 'MISSING':7s}] {tool:12s} - {purpose}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
