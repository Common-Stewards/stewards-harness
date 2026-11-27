#!/usr/bin/env python3
"""Fail when a plugin's behavior changed in a PR without bumping its plugin.json version and CHANGELOG.md.

Usage: python scripts/check_version.py [BASE]   (default BASE: origin/main)
"""
import json
import pathlib
import subprocess
import sys

BEHAVIOR_DIRS = ("skills/", "agents/", "hooks/", "scripts/", "templates/", ".claude-plugin/")


def git(*args):
    out = subprocess.run(["git", *args], capture_output=True, text=True)
    return out.stdout if out.returncode == 0 else None


def version_at(ref, manifest_rel):
    text = git("show", f"{ref}:{manifest_rel}")
    return json.loads(text).get("version") if text else None


def main(argv):
    base = argv[0] if argv else "origin/main"
    changed = git("diff", "--name-only", f"{base}...HEAD")
    if changed is None:
        print(f"FAIL  can't compare with {base}. Run `git fetch` or pass another base")
        return 1
    changed_files = [p.strip() for p in changed.splitlines() if p.strip()]
    plugins_root = pathlib.Path("plugins")
    if not plugins_root.is_dir():
        print("OK    no plugins/ directory")
        return 0

    changelog = pathlib.Path("CHANGELOG.md").read_text(encoding="utf-8") if pathlib.Path("CHANGELOG.md").is_file() else ""
    failed = False
    checked = 0

    for plugin_dir in sorted(p for p in plugins_root.iterdir() if p.is_dir()):
        prefix = f"plugins/{plugin_dir.name}/"
        manifest_rel = f"{prefix}.claude-plugin/plugin.json"
        if not pathlib.Path(manifest_rel).is_file():
            continue
        touched = [
            f for f in changed_files
            if f.startswith(prefix)
            and any(f[len(prefix):].startswith(b) for b in BEHAVIOR_DIRS)
            and not pathlib.Path(f).name.startswith("test_")
        ]
        if not touched:
            continue
        checked += 1
        now = json.loads(pathlib.Path(manifest_rel).read_text(encoding="utf-8")).get("version")
        before = version_at(base, manifest_rel)
        if before is not None and now == before:
            print(
                f"FAIL  {plugin_dir.name}: {len(touched)} behavior file(s) changed but {manifest_rel} is still {now}. "
                "Bump version and add a CHANGELOG.md entry."
            )
            failed = True
        elif f"## {now}" not in changelog:
            print(f"FAIL  {plugin_dir.name}: CHANGELOG.md has no '## {now}' section")
            failed = True
        else:
            print(f"OK    {plugin_dir.name}: version {before} -> {now}")

    if checked == 0:
        print("OK    no plugin behavior files changed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
