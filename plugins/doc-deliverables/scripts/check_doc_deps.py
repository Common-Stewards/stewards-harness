#!/usr/bin/env python3
"""Check document-deliverable dependencies and flag Windows Store Python stubs.

Exits 0 if the active Python interpreter is real Python 3.9+ (even when optional
CLI/library dependencies or secondary `python3` Store stubs generate warnings).
Exits 1 if the active interpreter is < 3.9 or is a WindowsApps Store alias stub,
or when `--strict` is passed and any check reports WARN or MISSING.
"""
import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

PYTHON_PACKAGES = (
    ("openpyxl", "XLSX creation and editing"),
    ("pandas", "Tabular bulk read/export"),
    ("pypdf", "PDF merge, split, rotate, and form inspection"),
    ("pdfplumber", "PDF layout text and table extraction"),
    ("reportlab", "PDF generation"),
    ("defusedxml", "Safe OOXML parsing in recalc.py / soffice.py"),
    ("markitdown", "Local Markdown preview of DOCX/XLSX/PDF"),
)

CLI_TOOLS = (
    ("markitdown", "Local CLI conversion of DOCX/XLSX/PDF to Markdown"),
    ("pandoc", "DOCX/Markdown conversion"),
    ("soffice", "LibreOffice headless PDF conversion and XLSX recalc.py"),
    ("pdftoppm", "Poppler PDF page rendering for visual QA"),
    ("qpdf", "PDF merge, split, linearize, and decrypt CLI"),
    ("node", "Node.js runtime for docx-js generation"),
)

WINDOWS_LIBREOFFICE_PATHS = (
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
)


def is_windows_store_stub(path_str):
    """Return True when a command path points to the Microsoft Store WindowsApps alias."""
    if not path_str:
        return False
    norm = path_str.replace("/", "\\").lower()
    return "\\microsoft\\windowsapps\\" in norm or norm.endswith("\\windowsapps\\python.exe") or norm.endswith(
        "\\windowsapps\\python3.exe"
    )


def find_soffice(which_fn=shutil.which, exists_fn=os.path.isfile):
    found = which_fn("soffice")
    if found:
        return found
    if os.name == "nt":
        for candidate in WINDOWS_LIBREOFFICE_PATHS:
            if exists_fn(candidate):
                return candidate
    return None


def check_python_stubs(
    which_fn=shutil.which,
    executable=None,
    version_info=None,
    env=None,
    exists_fn=os.path.isfile,
    platform_name=None,
):
    """Inspect active interpreter, `python`, and `python3` for version and Windows Store stubs."""
    exe = os.path.abspath(executable or sys.executable or "")
    ver = version_info or sys.version_info
    env_map = env if env is not None else os.environ
    plat = platform_name if platform_name is not None else os.name

    py_which = which_fn("python") or ""
    py3_which = which_fn("python3") or ""

    fails = []
    warns = []

    if tuple(ver[:2]) < (3, 9):
        fails.append(f"Python {ver[0]}.{ver[1]} is below required 3.9.")
    if is_windows_store_stub(exe):
        fails.append(f"Active python executable is a Windows Store alias stub ({exe}).")
    if py_which and is_windows_store_stub(py_which):
        fails.append(f"`python` on PATH resolves to a Windows Store stub ({py_which}).")

    if py3_which and is_windows_store_stub(py3_which):
        warns.append(
            f"`python3` on PATH resolves to a Windows Store stub ({py3_which}); "
            "always invoke `python` or disable App Execution Aliases for python3.exe."
        )
    elif plat == "nt":
        local_app = env_map.get("LOCALAPPDATA", "")
        if local_app:
            stub3 = os.path.join(local_app, "Microsoft", "WindowsApps", "python3.exe")
            if exists_fn(stub3) and not py3_which:
                warns.append(
                    f"WindowsApps python3.exe stub detected ({stub3}); prefer `python` in scripts and skills."
                )

    return {
        "executable": exe,
        "version": f"{ver[0]}.{ver[1]}.{ver[2]}" if len(ver) >= 3 else f"{ver[0]}.{ver[1]}",
        "python_on_path": py_which or None,
        "python3_on_path": py3_which or None,
        "fails": fails,
        "warns": warns,
    }


def check_dependencies(which_fn=shutil.which, find_spec_fn=importlib.util.find_spec, exists_fn=os.path.isfile):
    """Collect CLI, Python module, and Node `docx` dependency status."""
    cli_status = {}
    for cmd, purpose in CLI_TOOLS:
        resolved = find_soffice(which_fn=which_fn, exists_fn=exists_fn) if cmd == "soffice" else which_fn(cmd)
        cli_status[cmd] = {
            "present": bool(resolved),
            "path": resolved,
            "purpose": purpose,
        }

    py_status = {}
    for pkg, purpose in PYTHON_PACKAGES:
        py_status[pkg] = {
            "present": find_spec_fn(pkg) is not None,
            "purpose": purpose,
        }

    node_docx = {"present": False, "path": None, "purpose": "docx npm package for creating .docx files"}
    if cli_status["node"]["present"]:
        try:
            proc = subprocess.run(
                [cli_status["node"]["path"], "-e", "console.log(require.resolve('docx'))"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                node_docx["present"] = True
                node_docx["path"] = proc.stdout.strip()
        except Exception:
            pass

    return {"cli": cli_status, "python_packages": py_status, "node_docx": node_docx}


def run_check(strict=False):
    py = check_python_stubs()
    deps = check_dependencies()
    missing_optional = [
        *[f"cli:{k}" for k, v in deps["cli"].items() if not v["present"]],
        *[
            f"py:{k}"
            for k, v in deps["python_packages"].items()
            if not v["present"] and not (k == "markitdown" and deps["cli"]["markitdown"]["present"])
        ],
        *([] if deps["node_docx"]["present"] else ["npm:docx"]),
    ]
    exit_code = 1 if py["fails"] or (strict and (py["warns"] or missing_optional)) else 0
    return {
        "ok": exit_code == 0,
        "python": py,
        "dependencies": deps,
        "missing_optional": missing_optional,
        "exit_code": exit_code,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Verify document tools and detect Windows Store python stubs.")
    parser.add_argument("--json", action="store_true", help="Print JSON report")
    parser.add_argument("--strict", action="store_true", help="Exit 1 on warnings or missing optional tools")
    args = parser.parse_args(argv)

    report = run_check(strict=args.strict)
    if args.json:
        print(json.dumps(report, indent=2))
        return report["exit_code"]

    py = report["python"]
    print(f"Python: {py['version']} ({py['executable']})")
    for msg in py["fails"]:
        print(f"  FAIL  {msg}")
    for msg in py["warns"]:
        print(f"  WARN  {msg}")

    print("\nCLI tools:")
    for cmd, info in report["dependencies"]["cli"].items():
        tag = "OK     " if info["present"] else "MISSING"
        detail = info["path"] if info["present"] else info["purpose"]
        print(f"  {tag}  {cmd:<12} {detail}")

    print("\nPython packages:")
    for pkg, info in report["dependencies"]["python_packages"].items():
        tag = "OK     " if info["present"] else "MISSING"
        print(f"  {tag}  {pkg:<12} {info['purpose']}")

    docx_info = report["dependencies"]["node_docx"]
    print(f"\nNode docx: {'OK (' + docx_info['path'] + ')' if docx_info['present'] else 'MISSING (install locally inside a project when creating .docx files)'}")
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
