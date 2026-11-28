#!/usr/bin/env python3
"""Lint skills, agents, anti-bypass host rules, and privacy/path hygiene.

Usage:
    python plugins/team-harness/scripts/check_skills.py [ROOT] [--no-model-effort] [--forbidden-terms <list-or-file>]

Checks:
  1. Authoring checklist on every `skills/<name>/SKILL.md` and `agents/*.md`
     (frontmatter name/folder match, reserved words, description length/voice/triggers,
     explicit `model` & `effort`, body < 500 lines, local links + 1-level refs + >100L TOC).
  2. P5 §6 anti-bypass rules on `SKILL.md` and `agents/*.md`:
     fails if instructions tell agents to run `npm install -g`, `pnpm add -g`,
     `yarn global add`, `curl|wget ... | sh|bash|pwsh`, `iwr|irm ... | iex`,
     `claude mcp add ... -- npx`, `npx skills add`, or unpinned/non-allowlisted
     third-party `npx -y` / `pnpx` / `bunx` / `uvx` / `pipx run` on the host.
  3. Zero personal machine paths, private folder leaks, secret prefixes, or vendor
     upsells across repository text files (plus optional `--forbidden-terms` or
     `STEWARDS_FORBIDDEN_TERMS` env check).

Needs Python 3.9+ and no third-party packages. Exits 1 if any finding is `FAIL`.
"""
import os
import re
import sys
from pathlib import Path

NAME_MAX = 64
DESC_MAX = 1024
LISTING_MAX = 1536
BODY_MAX = 500
REF_TOC_OVER = 100
SHOUT_MAX = 3
RESERVED = ("claude", "anthropic")
SKIP_DIRS = {".git", "node_modules", "worktrees", "__pycache__", ".venv", "dist", "build", "evals"}
TEXT_EXTS = {
    ".md", ".txt", ".py", ".mjs", ".js", ".ts", ".sh", ".ps1", ".cmd",
    ".json", ".yml", ".yaml", ".toml", ".example", ".csv",
}
MODELS = {"inherit", "opus", "sonnet", "haiku", "fable"}
EFFORTS = {"low", "medium", "high", "xhigh", "max"}
SHOUT = re.compile(r"\b(CRITICAL|IMPORTANT|MUST|NEVER|ALWAYS|MANDATORY)\b")
LINK = re.compile(r"\[[^\]]*\]\(([^)#\s]+)(?:#[^)]*)?\)")
FIRST_PERSON = re.compile(r"^(I |I'|We |You can |Use this to )|\b(I can|I will|helps you)\b")
TRIGGER = re.compile(r"\b(use (when|after|before|for|in|at|proactively)|when asked)\b", re.I)

# P5 §6 anti-bypass rules
GLOBAL_INSTALL_RE = re.compile(
    r"(?:"
    r"\b(?:npm|pnpm|bun)(?:\.cmd)?\s+(?:install|i|add)\b[^\n`'\";|]*(?:\s|^)(?:-g|--global)(?=\s|$|[`'\";|])"
    r"|\b(?:npm|pnpm|bun)(?:\.cmd)?\s+(?:-g|--global)\s+(?:install|i|add)\b"
    r"|\byarn\s+global\s+add\b"
    r")",
    re.I,
)
PIPE_TO_SHELL_RE = re.compile(
    r"(?:"
    r"\b(?:curl|wget)\b[^\n|]*\|\s*(?:sudo\s+)?(?:sh|bash|zsh|dash|ash|ksh|pwsh|powershell)(?:\.exe)?\b"
    r"|\b(?:iwr|invoke-webrequest|irm|invoke-restmethod)\b[^\n|]*\|\s*(?:iex|invoke-expression)\b"
    r")",
    re.I,
)
UNPINNED_RUNNER_RE = re.compile(
    r"\b(?:(npx|pnpx|bunx)(?:\.cmd)?\s+(?:--yes|-y)\s+|(uvx|pipx\s+run)\s+)([^\s`'\";|)]+)",
    re.I,
)
TRUSTED_LOCAL_DEV_TOOLS = {"wrangler", "vitest", "astro", "tsc", "drizzle-kit", "playwright"}
CONTAINER_CONTEXT_RE = re.compile(r"\b(?:docker\s+run|run-sandbox|run-seomator|run-mt6-eval)\b", re.I)
MCP_NPX_ADD_RE = re.compile(r"\bclaude\s+mcp\s+add\b[^\n]*--\s*(?:npx|pnpx|uvx)\b", re.I)
SKILLS_ADD_RE = re.compile(r"\b(?:npx(?:\.cmd)?\s+(?:(?:--yes|-y)\s+)?)?skills\s+add\b", re.I)

# Privacy, machine-path, secret, and vendor-upsell leak patterns
WIN_USER_PATH_RE = re.compile(r"[A-Za-z]:[/\\]Users[/\\](?!(?:example|user|<user>|username)\b)[A-Za-z0-9._-]+", re.I)
UNIX_USER_PATH_RE = re.compile(r"/(?:Users|home)/(?!(?:example|sandbox|runner|user|<user>|username)\b)[A-Za-z0-9._-]+", re.I)
SHARED_DRIVE_RE = re.compile(r"Shared drives[/\\](?!(?:Example|Example-Shared-Drive|Org-Drive|Project-Drive|Team)\b)[A-Za-z0-9._ -]+", re.I)
PRIVATE_FOLDER_RE = re.compile(r"\b\d+\s*-\s*[A-Za-z]+\s*\(private\)", re.I)
SECRET_LEAK_RE = re.compile(
    r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"
    r"|(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}"
    r"|github_pat_[A-Za-z0-9_]{20,}"
    r"|sk-ant-[A-Za-z0-9_-]{16,}"
    r"|AIza[0-9A-Za-z_-]{20,}"
    r"|xox[baprs]-[0-9A-Za-z-]{10,}"
)
VENDOR_UPSELL_RE = re.compile(r"\b(?:aiseotracker|scribiz|linkdr|genppt|seoroast\.com)\b", re.I)


def front_matter(text):
    """Return (fields, body). Reads the simple `key: value` front matter that skills and agents use."""
    if not text.startswith("---"):
        return None, text
    end = text.find("\n---", 3)
    if end == -1:
        return None, text
    fields, key = {}, None
    for line in text[3:end].splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if m:
            key, value = m.group(1), m.group(2).strip()
            if value in (">", "|", ">-", "|-"):
                value = ""
            fields[key] = value.strip("\"'")
        elif key and line.startswith((" ", "\t")):
            fields[key] = (fields[key] + " " + line.strip()).strip()
    body = text[end + 4:]
    return fields, body.lstrip("\n")


def local_links(body, folder):
    """Links in `body` that point at files on disk, as (target text, resolved path)."""
    out = []
    for target in LINK.findall(body):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("/"):
            continue
        out.append((target, (folder / target).resolve()))
    return out


def check_description(path, fields, report):
    desc = fields.get("description", "")
    if not desc:
        report("FAIL", path, "description is missing or empty")
        return
    if len(desc) > DESC_MAX:
        report("FAIL", path, f"description is {len(desc)} characters (limit {DESC_MAX})")
    listing = len(desc) + len(fields.get("when_to_use", ""))
    if listing > LISTING_MAX:
        report("WARN", path, f"description + when_to_use is {listing} characters; the listing cuts it at {LISTING_MAX}")
    if re.search(r"<[A-Za-z/][^>]*>", desc):
        report("FAIL", path, "description contains an XML tag")
    if FIRST_PERSON.search(desc):
        report("WARN", path, "description is not in the third person (say what the skill does, not 'I' or 'you can')")
    if not TRIGGER.search(desc):
        report("WARN", path, "description does not say when to use it (add 'Use when ...')")


def check_model_effort(path, fields, report, required):
    for key, allowed in (("model", MODELS), ("effort", EFFORTS)):
        value = fields.get(key)
        if value is None:
            if required:
                hint = "`model: inherit` is allowed" if key == "model" else "one of " + ", ".join(sorted(allowed))
                report("FAIL", path, f"`{key}` is not set (set it explicitly; {hint})")
            continue
        if key == "model" and value.startswith("claude-"):
            continue
        if value not in allowed:
            report("FAIL", path, f"`{key}: {value}` is not one of {', '.join(sorted(allowed))}")


def check_body(path, body, report):
    shouts = len(SHOUT.findall(body))
    if shouts > SHOUT_MAX:
        report("WARN", path, f"{shouts} emphasis words in capitals; current models follow plain statements")
    if re.search(r"[\w.]+\\[\w.]+\\?[\w.]*\.(md|py|sh|json|js|csv)\b", body):
        report("WARN", path, "a file path uses backslashes; use forward slashes")


def _is_pinned_pkg(token):
    # e.g. pkg@1.2.3 or @scope/pkg@1.2.3
    idx = token.rfind("@")
    return idx > 0 and bool(re.match(r"^[0-9]+\.[0-9]+", token[idx + 1:]))


def check_anti_bypass(path, text, report):
    """Fail if a skill or agent instructs host-level P5 §6 bypass commands."""
    for lineno, line in enumerate(text.splitlines(), 1):
        if GLOBAL_INSTALL_RE.search(line):
            report("FAIL", path, f"line {lineno}: instructs global package install on host (`npm/pnpm/yarn -g`); use container or local project devDependency")
        if PIPE_TO_SHELL_RE.search(line):
            report("FAIL", path, f"line {lineno}: instructs pipe-to-shell remote installer (`curl|iwr|irm | sh|iex`)")
        if MCP_NPX_ADD_RE.search(line):
            report("FAIL", path, f"line {lineno}: instructs `claude mcp add ... -- npx` on host; run vetted/pinned or containerized MCPs")
        if SKILLS_ADD_RE.search(line):
            report("FAIL", path, f"line {lineno}: instructs direct `skills add` into host config; quarantine, audit, and vendor instead")
        for m in UNPINNED_RUNNER_RE.finditer(line):
            if CONTAINER_CONTEXT_RE.search(line):
                continue
            pkg = m.group(3)
            base = pkg[1:].split("@")[0] if pkg.startswith("@") else pkg.split("@")[0]
            if base.lower() in TRUSTED_LOCAL_DEV_TOOLS:
                continue
            if not _is_pinned_pkg(pkg):
                report("FAIL", path, f"line {lineno}: instructs unpinned third-party package runner `{pkg}` on host")
            else:
                report("FAIL", path, f"line {lineno}: instructs third-party host `npx -y`/`uvx` for `{pkg}`; run inside sandbox-runner")


def check_leaks(path, text, report, forbidden_terms):
    """Fail if any file leaks personal machine paths, secrets, vendor upsells, or forbidden terms."""
    for lineno, line in enumerate(text.splitlines(), 1):
        if WIN_USER_PATH_RE.search(line) or UNIX_USER_PATH_RE.search(line):
            report("FAIL", path, f"line {lineno}: contains user-specific machine home path")
        if SHARED_DRIVE_RE.search(line):
            report("FAIL", path, f"line {lineno}: contains non-generic Shared Drive path")
        if PRIVATE_FOLDER_RE.search(line):
            report("FAIL", path, f"line {lineno}: contains private folder marker")
        if SECRET_LEAK_RE.search(line):
            report("FAIL", path, f"line {lineno}: contains secret or private key material")
        if VENDOR_UPSELL_RE.search(line):
            report("FAIL", path, f"line {lineno}: contains stripped third-party vendor upsell reference")
        for term_re, raw_term in forbidden_terms:
            if term_re.search(line):
                report("FAIL", path, f"line {lineno}: contains forbidden term `{raw_term}`")


def check_skill(path, report, require_model_effort):
    text = path.read_text(encoding="utf-8", errors="replace")
    fields, body = front_matter(text)
    if fields is None:
        report("FAIL", path, "no front matter (needs `name` and `description` between --- lines)")
        return
    name = fields.get("name", "")
    folder = path.parent.name
    if not name:
        report("FAIL", path, "name is missing")
    else:
        if not re.fullmatch(r"[a-z0-9-]+", name) or len(name) > NAME_MAX:
            report("FAIL", path, f"name `{name}` must be lowercase letters, digits and hyphens, at most {NAME_MAX} characters")
        if any(word in name for word in RESERVED):
            report("FAIL", path, f"name `{name}` contains a reserved word ({' or '.join(RESERVED)})")
        if name != folder:
            report("FAIL", path, f"name `{name}` does not match its folder `{folder}`")
    check_description(path, fields, report)
    check_model_effort(path, fields, report, require_model_effort)
    lines = body.count("\n") + 1
    if lines > BODY_MAX:
        report("FAIL", path, f"body is {lines} lines (limit {BODY_MAX}); move detail into reference files")
    check_body(path, body, report)
    check_anti_bypass(path, text, report)
    for target, resolved in local_links(body, path.parent):
        if not resolved.exists():
            report("FAIL", path, f"links to `{target}`, which does not exist")
            continue
        if resolved.suffix != ".md" or path.parent not in resolved.parents:
            continue
        ref = resolved.read_text(encoding="utf-8", errors="replace")
        if ref.count("\n") + 1 > REF_TOC_OVER and not re.search(r"^#{1,3}\s*(Contents|Table of contents)\b", ref, re.I | re.M):
            report("WARN", resolved, f"over {REF_TOC_OVER} lines with no contents list at the top")
        nested = [t for t, r in local_links(ref, resolved.parent)
                  if r.suffix == ".md" and r != resolved and r != path.resolve() and path.parent in r.parents]
        if nested:
            report("WARN", resolved, f"links on to {', '.join(sorted(set(nested)))}; keep references one level deep from SKILL.md")


def check_agent(path, report, require_model_effort):
    text = path.read_text(encoding="utf-8", errors="replace")
    fields, body = front_matter(text)
    if fields is None:
        report("FAIL", path, "no front matter (needs `name` and `description` between --- lines)")
        return
    if not fields.get("name"):
        report("FAIL", path, "name is missing")
    check_description(path, fields, report)
    check_model_effort(path, fields, report, require_model_effort)
    check_body(path, body, report)
    check_anti_bypass(path, text, report)


def find(root):
    skills, agents, text_files = [], [], []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        parts = path.relative_to(root).parts
        if SKIP_DIRS & set(parts):
            continue
        if path.suffix.lower() in TEXT_EXTS or path.name in ("LICENSE", "NOTICE", ".gitignore"):
            text_files.append(path)
        if path.name == "SKILL.md" and len(parts) >= 3 and parts[-3] == "skills":
            skills.append(path)
        elif path.suffix.lower() == ".md" and len(parts) >= 2 and parts[-2] == "agents":
            agents.append(path)
    return skills, agents, text_files


def _expand_terms_arg(val):
    p = Path(val)
    if p.is_file():
        out = []
        for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if line and not line.startswith("#"):
                out.append(line)
        return out
    return [t.strip() for t in val.split(",") if t.strip()]


def _parse_forbidden_terms(argv):
    terms = []
    env_terms = os.environ.get("STEWARDS_FORBIDDEN_TERMS", "")
    for item in env_terms.split(","):
        if item.strip():
            terms.append(item.strip())
    i = 0
    while i < len(argv):
        if argv[i] == "--forbidden-terms" and i + 1 < len(argv):
            terms.extend(_expand_terms_arg(argv[i + 1]))
            i += 2
            continue
        if argv[i].startswith("--forbidden-terms="):
            terms.extend(_expand_terms_arg(argv[i].split("=", 1)[1]))
        i += 1
    seen = set()
    compiled = []
    for t in terms:
        key = t.lower()
        if key not in seen:
            seen.add(key)
            compiled.append((re.compile(re.escape(t), re.I), t))
    return compiled


def main(argv):
    args = []
    skip_next = False
    for a in argv:
        if skip_next:
            skip_next = False
            continue
        if a == "--forbidden-terms":
            skip_next = True
            continue
        if a.startswith("--"):
            continue
        args.append(a)
    root = Path(args[0] if args else ".").resolve()
    require = "--no-model-effort" not in argv
    forbidden_terms = _parse_forbidden_terms(argv)
    if not root.is_dir():
        print(f"FAIL  {root}: not a folder")
        return 1
    findings = []

    def report(level, path, message):
        try:
            shown = Path(path).resolve().relative_to(root).as_posix()
        except ValueError:
            shown = str(path)
        findings.append((level, shown, message))

    skills, agents, text_files = find(root)
    for path in skills:
        check_skill(path, report, require)
    for path in agents:
        check_agent(path, report, require)
    self_resolved = Path(__file__).resolve()
    for path in text_files:
        if path.resolve() == self_resolved:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        check_leaks(path, text, report, forbidden_terms)
    for level, shown, message in findings:
        print(f"{level}  {shown}: {message}")
    fails = sum(1 for level, *_ in findings if level == "FAIL")
    warns = len(findings) - fails
    print(f"\n{len(skills)} skill(s), {len(agents)} agent(s), {len(text_files)} text file(s): {fails} problem(s), {warns} warning(s).")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
