#!/usr/bin/env python3
"""Check that `python` resolves to a real Python 3.9+ interpreter (not a Windows Store stub).

Safe to run manually or from a SessionStart hook; exits 0 with a plain warning if misconfigured
so it never blocks interactive work.
"""
import os
import shutil
import sys


def check_env():
    exe = os.path.abspath(sys.executable or "")
    issues = []
    if sys.version_info < (3, 9):
        issues.append(f"Python {sys.version_info.major}.{sys.version_info.minor} is below 3.9.")
    if "windowsapps" in exe.lower():
        issues.append(f"Current python executable points to Microsoft Store alias ({exe}).")
    py_on_path = shutil.which("python") or ""
    if py_on_path and "windowsapps" in py_on_path.lower():
        issues.append(f"`python` on PATH resolves to WindowsApps stub ({py_on_path}).")
    return exe, issues


def main():
    exe, issues = check_env()
    if issues:
        print("WARNING: team-harness action guard requires a real Python 3.9+ installation on PATH:")
        for item in issues:
            print(f"  - {item}")
        print("  Fix: install Python 3.12+ from python.org and disable Windows App Execution Aliases for python.exe/python3.exe.")
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
