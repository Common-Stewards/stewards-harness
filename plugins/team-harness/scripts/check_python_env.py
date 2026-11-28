#!/usr/bin/env python3
"""Verify Python 3.9+ health and guard.json presence for team-harness (SessionStart / manual).

Safe to run from a SessionStart hook or manually: ALWAYS exits 0 with plain-text warnings
when Python is missing/stubbed or `${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json` is absent or invalid,
so it never blocks interactive sessions.
"""
import json
import os
import shutil
import sys


def _is_windows_apps_stub(path_str):
    if not path_str:
        return False
    norm = path_str.replace("/", "\\").lower()
    return "\\windowsapps\\" in norm


def check_env(
    executable=None,
    version_info=None,
    which_fn=shutil.which,
    env=None,
    isfile_fn=os.path.isfile,
):
    """Return (exe, warnings) checking Python 3.9+, Store stubs, and guard.json."""
    exe = os.path.abspath(executable or sys.executable or "")
    ver = version_info or sys.version_info
    env_map = env if env is not None else os.environ
    warnings = []

    if tuple(ver[:2]) < (3, 9):
        warnings.append(
            f"Python {ver[0]}.{ver[1]} is below required 3.9; install Python 3.12+ for team-harness hooks."
        )
    if _is_windows_apps_stub(exe):
        warnings.append(
            f"Active python executable points to a Microsoft Store WindowsApps alias ({exe}); install real Python 3.12+."
        )

    py_on_path = which_fn("python") or ""
    if not py_on_path:
        warnings.append("`python` was not found on PATH; team-harness PreToolUse action guard is inactive.")
    elif _is_windows_apps_stub(py_on_path):
        warnings.append(
            f"`python` on PATH resolves to a WindowsApps Store stub ({py_on_path}); disable the App Execution Alias for python.exe."
        )

    py3_on_path = which_fn("python3") or ""
    if py3_on_path and _is_windows_apps_stub(py3_on_path):
        warnings.append(
            f"`python3` on PATH resolves to a WindowsApps Store stub ({py3_on_path}); always invoke `python`."
        )

    config_dir = env_map.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    guard_path = os.path.join(config_dir, "guard.json")
    if not isfile_fn(guard_path):
        warnings.append(
            f"No guard.json found at {guard_path}; machine-local volume/path/shared-checkout protections are not configured. "
            "Copy guard.json.example from stewards-harness to enable them."
        )
    else:
        if os.path.isfile(guard_path):
            try:
                with open(guard_path, encoding="utf-8") as f:
                    json.load(f)
            except Exception as exc:
                warnings.append(
                    f"guard.json at {guard_path} is unreadable or invalid JSON ({type(exc).__name__}); machine-local protections are skipped."
                )

    return exe, warnings


def main():
    try:
        _, warnings = check_env()
        if warnings:
            print("WARNING (team-harness SessionStart check):")
            for item in warnings:
                print(f"  - {item}")
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
