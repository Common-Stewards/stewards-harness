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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import unwrap  # noqa: E402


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
    cwd=None,
):
    """Return (exe, warnings) checking Python 3.9+, Store stubs, guard.json, and optional lane binding."""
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
    elif os.path.isfile(guard_path):
        active_cwd = cwd or os.getcwd()
        cfg = unwrap.load_guard_config(active_cwd, config_dir=config_dir, volume_labels={})
        if cfg.config_error:
            warnings.append(
                f"guard.json at {guard_path} is unreadable or invalid ({cfg.config_error}); PreToolUse will fail closed until fixed."
            )
        else:
            for warn in getattr(cfg, "config_warnings", ()) or ():
                warnings.append(f"guard.json warning ({guard_path}): {warn}")
            if cfg.lane_check_enabled:
                if not cfg.allowed_lanes:
                    warnings.append(
                        f"Active profile ({config_dir}) has allowedLanes=[]; PreToolUse will deny tool calls unless launched via Invoke-ClaudeLane.ps1 (cc)."
                    )
                else:
                    eff_lane, conflict = unwrap.resolve_effective_lane(active_cwd, [], cfg)
                    if conflict:
                        warnings.append(f"Lane conflict in {active_cwd}: {conflict} (PreToolUse will deny tool calls).")
                    elif not eff_lane:
                        warnings.append(
                            f"Working directory ({active_cwd}) has no mapped lane in laneRoots or .claude/harness.md "
                            f"(allowedLanes={cfg.allowed_lanes}); PreToolUse will deny tool calls."
                        )
                    elif eff_lane not in cfg.allowed_lanes:
                        warnings.append(
                            f"Working directory lane '{eff_lane}' is not in allowedLanes={cfg.allowed_lanes} for {config_dir}; "
                            "PreToolUse will deny tool calls."
                        )

    return exe, warnings


def main(stdin=None):
    try:
        stream = stdin if stdin is not None else sys.stdin
        cwd = None
        if stream is not None and not stream.isatty():
            raw = stream.read()
            if raw and raw.strip():
                try:
                    payload = json.loads(raw)
                    if isinstance(payload, dict) and payload.get("cwd"):
                        cwd = str(payload["cwd"])
                except Exception:
                    pass
        _, warnings = check_env(cwd=cwd)
        if warnings:
            print("WARNING (team-harness SessionStart check):")
            for item in warnings:
                print(f"  - {item}")
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
