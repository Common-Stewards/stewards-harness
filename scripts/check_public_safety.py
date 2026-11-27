#!/usr/bin/env python3
"""Fail CI if any file in this public repository contains secrets, personal data, or machine-local paths.

Usage: python scripts/check_public_safety.py [ROOT]
Needs Python 3.9+ and no third-party packages.
"""
import pathlib
import re
import sys

SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "evals"}

RULES = [
    ("secret_token", re.compile(r"(ghp_|github_pat_|sk-ant-|AIza[0-9A-Za-z_-]|xoxb-|AKIA[0-9A-Z]{16})[A-Za-z0-9_\-]{6,}")),
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("win_user_path", re.compile(r"[A-Za-z]:\\Users\\(?!example\b|username\b|<)[A-Za-z0-9._ -]+", re.I)),
    ("unix_home_path", re.compile(r"/(?:home|Users)/(?!example\b|username\b|<)[A-Za-z0-9._-]+")),
    ("phone_number", re.compile(r"\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b")),
    ("real_email", re.compile(r"\b(?!noreply@|example@|team@example\.org|user@example\.com)[A-Za-z0-9._%+-]+@(?!example\.(?:com|org|net)\b|users\.noreply\.github\.com\b|anthropic\.com\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", re.I)),
]


def scan(root):
    findings = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if SKIP_DIRS & set(rel.parts):
            continue
        if path.name == "check_public_safety.py":
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for rule_name, pattern in RULES:
            matches = pattern.findall(text)
            if matches:
                findings.append((rel.as_posix(), rule_name, len(matches)))
    return findings


def main(argv):
    root = pathlib.Path(argv[0] if argv else ".").resolve()
    findings = scan(root)
    if findings:
        for rel, rule, count in findings:
            print(f"FAIL  {rel}: matched {rule} ({count} hit(s))")
        print(f"\nPublic-safety check failed with {len(findings)} finding(s).")
        return 1
    print("OK    public-safety check passed (0 secrets, personal emails, phone numbers, or local user paths).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
