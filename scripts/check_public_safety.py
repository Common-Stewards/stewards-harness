#!/usr/bin/env python3
"""Fail CI if any file or git commit in this public repository leaks secrets, PII, or private terms.

Usage:
    python scripts/check_public_safety.py [ROOT] [--forbidden-terms <comma-list-or-file>] [--max-commits N] [--no-git]

Scans all repository files (including `evals/`), checks non-UTF-8 or unexpected binary files,
scans recent git commit authors/emails/messages, and enforces optional `--forbidden-terms` or
`STEWARDS_FORBIDDEN_TERMS`. Needs Python 3.9+ and no third-party packages.
"""
import os
import pathlib
import re
import subprocess
import sys

SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv"}
ALLOWED_BINARY_EXTS = set()

RULES = [
    ("secret_token", re.compile(r"(?:(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{6,}|github_pat_[A-Za-z0-9_]{6,}|sk-ant-[A-Za-z0-9_-]{6,}|AIza[0-9A-Za-z_-]{7,}|xox[baprs]-[0-9A-Za-z-]{6,}|AKIA[0-9A-Z]{16})")),
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----")),
    ("win_user_path", re.compile(r"[A-Za-z]:[/\\]Users[/\\](?!(?:example|username|user|<user>)\b)[A-Za-z0-9._ -]+", re.I)),
    ("unix_home_path", re.compile(r"/(?:home|Users)/(?!(?:example|username|user|<user>|sandbox|runner)\b)[A-Za-z0-9._-]+")),
    ("phone_number", re.compile(r"\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b")),
    ("real_email", re.compile(r"\b(?!noreply@|example@|team@example\.org|user@example\.com)[A-Za-z0-9._%+-]+@(?!example\.(?:com|org|net)\b|users\.noreply\.github\.com\b|anthropic\.com\b)[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", re.I)),
    ("shared_drive", re.compile(r"Shared drives[/\\](?!(?:Example|Example-Shared-Drive|Org-Drive|Project-Drive|Team)\b)[A-Za-z0-9._ -]+", re.I)),
    ("private_folder", re.compile(r"\b\d+\s*-\s*[A-Za-z]+\s*\(private\)", re.I)),
]


def _expand_terms_arg(val):
    p = pathlib.Path(val)
    if p.is_file():
        out = []
        for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line and not line.startswith("#"):
                out.append(line)
        return out
    return [t.strip() for t in val.split(",") if t.strip()]


def parse_forbidden_terms(terms=None, env_value=None):
    raw_terms = []
    env_str = os.environ.get("STEWARDS_FORBIDDEN_TERMS", "") if env_value is None else env_value
    for item in env_str.split(","):
        if item.strip():
            raw_terms.append(item.strip())
    for item in terms or ():
        if item and item.strip():
            raw_terms.append(item.strip())
    seen = set()
    compiled = []
    for t in raw_terms:
        key = t.lower()
        if key not in seen:
            seen.add(key)
            compiled.append((re.compile(re.escape(t), re.I), t))
    return compiled


def scan_text(label, text, forbidden_terms=(), rules=RULES):
    findings = []
    for rule_name, pattern in rules:
        matches = pattern.findall(text)
        if matches:
            findings.append((label, rule_name, len(matches)))
    for term_re, raw_term in forbidden_terms:
        matches = term_re.findall(text)
        if matches:
            findings.append((label, f"forbidden_term:{raw_term}", len(matches)))
    return findings


def _resolve_base_ref(root):
    """Return a remote base ref (e.g. origin/main) when present so PRs scan new commits only."""
    candidates = []
    gh_base = os.environ.get("GITHUB_BASE_REF", "").strip()
    if gh_base:
        candidates.append(f"origin/{gh_base}")
    candidates.append("origin/main")
    for ref in candidates:
        try:
            proc = subprocess.run(
                ["git", "-C", str(root), "rev-parse", "--verify", "--quiet", ref],
                capture_output=True, text=True, timeout=5,
            )
            if proc.returncode == 0:
                return ref
        except (OSError, subprocess.SubprocessError):
            return ""
    return ""


_GH_PR_MERGE_RE = re.compile(r"^Merge [0-9a-f]{7,40} into [0-9a-f]{7,40}$")


def scan_git_commits(root, forbidden_terms=(), max_commits=200, base_ref=None, all_commits=False):
    findings = []
    if not (root / ".git").exists():
        return findings
    rev_range = None
    if not all_commits:
        resolved = base_ref if base_ref is not None else _resolve_base_ref(root)
        if resolved:
            rev_range = f"{resolved}..HEAD"
    cmd = ["git", "-C", str(root), "log"]
    if rev_range:
        cmd.append(rev_range)
    elif max_commits and max_commits > 0:
        cmd.extend(["-n", str(max_commits)])
    cmd.append("--format=%H|%P|%an|%ae|%cn|%ce|%s")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15)
    except (OSError, subprocess.SubprocessError) as exc:
        return [("<git>", f"git_log_error:{type(exc).__name__}", 1)]
    if proc.returncode != 0:
        return findings
    for line in proc.stdout.splitlines():
        if not line.strip():
            continue
        parts = line.split("|", 6)
        if len(parts) < 7:
            continue
        sha, parents, an, ae, cn, ce, subject = parts
        # Skip GitHub's synthetic PR merge preview commit (refs/pull/*/merge); PR commits are scanned directly.
        if len(parents.split()) > 1 and cn == "GitHub" and ce == "noreply@github.com" and _GH_PR_MERGE_RE.match(subject):
            continue
        short = sha[:8]
        # Scan authors/committers/subject together for secrets, emails, paths, and forbidden terms
        meta = f"{an} <{ae}> {cn} <{ce}> {subject}"
        findings.extend(scan_text(f"git:{short}", meta, forbidden_terms=forbidden_terms))
    return findings


def scan(root, forbidden_terms=(), scan_git=True, max_commits=200, base_ref=None, all_commits=False):
    findings = []
    self_path = pathlib.Path(__file__).resolve()
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if SKIP_DIRS & set(rel.parts):
            continue
        if path.resolve() == self_path or path.name == "check_public_safety.py":
            continue
        try:
            raw = path.read_bytes()
        except OSError:
            findings.append((rel.as_posix(), "unreadable_file", 1))
            continue
        if path.suffix.lower() not in ALLOWED_BINARY_EXTS and b"\x00" in raw:
            findings.append((rel.as_posix(), "unexpected_binary", 1))
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            findings.append((rel.as_posix(), "non_utf8_file", 1))
            continue
        findings.extend(scan_text(rel.as_posix(), text, forbidden_terms=forbidden_terms))

    if scan_git:
        findings.extend(
            scan_git_commits(
                root,
                forbidden_terms=forbidden_terms,
                max_commits=max_commits,
                base_ref=base_ref,
                all_commits=all_commits,
            )
        )
    return findings


def _parse_argv(argv):
    positional = []
    raw_terms = []
    scan_git = True
    max_commits = 200
    base_ref = None
    all_commits = False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--no-git":
            scan_git = False
            i += 1
        elif a == "--all-commits":
            all_commits = True
            i += 1
        elif a == "--base" and i + 1 < len(argv):
            base_ref = argv[i + 1]
            i += 2
        elif a.startswith("--base="):
            base_ref = a.split("=", 1)[1]
            i += 1
        elif a == "--forbidden-terms" and i + 1 < len(argv):
            raw_terms.extend(_expand_terms_arg(argv[i + 1]))
            i += 2
        elif a.startswith("--forbidden-terms="):
            raw_terms.extend(_expand_terms_arg(a.split("=", 1)[1]))
            i += 1
        elif a == "--max-commits" and i + 1 < len(argv):
            max_commits = int(argv[i + 1])
            i += 2
        elif a.startswith("--max-commits="):
            max_commits = int(a.split("=", 1)[1])
            i += 1
        elif a.startswith("--"):
            i += 1
        else:
            positional.append(a)
            i += 1
    return positional, raw_terms, scan_git, max_commits, base_ref, all_commits


def main(argv):
    positional, raw_terms, scan_git, max_commits, base_ref, all_commits = _parse_argv(argv)
    root = pathlib.Path(positional[0] if positional else ".").resolve()
    if not root.is_dir():
        print(f"FAIL  {root}: not a directory")
        return 1
    forbidden = parse_forbidden_terms(raw_terms)
    findings = scan(
        root,
        forbidden_terms=forbidden,
        scan_git=scan_git,
        max_commits=max_commits,
        base_ref=base_ref,
        all_commits=all_commits,
    )
    if findings:
        for rel, rule, count in findings:
            print(f"FAIL  {rel}: matched {rule} ({count} hit(s))")
        print(f"\nPublic-safety check failed with {len(findings)} finding(s).")
        return 1
    print("OK    public-safety check passed (0 secrets, personal emails, phone numbers, binary/non-UTF-8 surprises, or forbidden terms).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
