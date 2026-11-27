#!/usr/bin/env python3
"""Check skill and agent files against Anthropic's skill authoring checklist.

Usage: python check_skills.py [ROOT] [--no-model-effort]

Finds every `skills/<name>/SKILL.md` and `agents/*.md` under ROOT (default: the current folder), including
those under `.claude/`. Prints one line per finding, `FAIL` or `WARN`, and exits 1 if anything failed.
Needs Python 3.9+ and no packages.

The limits come from the skill authoring best practices and the Claude Code skills and subagents pages
(see skills/improve-harness/principles.md for the links and the date they were read).
"""
import re
import sys
from pathlib import Path

NAME_MAX = 64            # checklist: name is at most 64 characters
DESC_MAX = 1024          # checklist: description is at most 1,024 characters
LISTING_MAX = 1536       # Claude Code cuts description + when_to_use at 1,536 characters in the skill listing
BODY_MAX = 500           # checklist: keep the SKILL.md body under 500 lines
REF_TOC_OVER = 100       # checklist: a reference file over 100 lines starts with a contents list
SHOUT_MAX = 3            # more capitalised emphasis words than this is worth a look
RESERVED = ("claude", "anthropic")
SKIP_DIRS = {".git", "node_modules", "worktrees", "__pycache__", ".venv", "dist", "build", "evals"}   # evals hold fixture skills
MODELS = {"inherit", "opus", "sonnet", "haiku", "fable"}
EFFORTS = {"low", "medium", "high", "xhigh", "max"}
SHOUT = re.compile(r"\b(CRITICAL|IMPORTANT|MUST|NEVER|ALWAYS|MANDATORY)\b")
LINK = re.compile(r"\[[^\]]*\]\(([^)#\s]+)(?:#[^)]*)?\)")
FIRST_PERSON = re.compile(r"^(I |I'|We |You can |Use this to )|\b(I can|I will|helps you)\b")
TRIGGER = re.compile(r"\b(use (when|after|before|for|in|at|proactively)|when asked)\b", re.I)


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
        elif key and line.startswith((" ", "\t")):          # a folded or indented continuation line
            fields[key] = (fields[key] + " " + line.strip()).strip()
    body = text[end + 4:]
    return fields, body.lstrip("\n")


def local_links(body, folder):
    """Links in `body` that point at files on disk, as (target text, resolved path)."""
    out = []
    for target in LINK.findall(body):
        if re.match(r"^[a-z][a-z0-9+.-]*:", target) or target.startswith("/"):
            continue                                        # a URL, or a site-absolute path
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
            continue                                        # a full model ID
        if value not in allowed:
            report("FAIL", path, f"`{key}: {value}` is not one of {', '.join(sorted(allowed))}")


def check_body(path, body, report):
    shouts = len(SHOUT.findall(body))
    if shouts > SHOUT_MAX:
        report("WARN", path, f"{shouts} emphasis words in capitals; current models follow plain statements")
    if re.search(r"[\w.]+\\[\w.]+\\?[\w.]*\.(md|py|sh|json|js|csv)\b", body):
        report("WARN", path, "a file path uses backslashes; use forward slashes")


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
    for target, resolved in local_links(body, path.parent):
        if not resolved.exists():
            report("FAIL", path, f"links to `{target}`, which does not exist")
            continue
        if resolved.suffix != ".md" or path.parent not in resolved.parents:
            continue                                        # only the skill's own reference files are checked further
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


def find(root):
    skills, agents = [], []
    for path in sorted(root.rglob("*.md")):
        parts = path.relative_to(root).parts
        if SKIP_DIRS & set(parts):
            continue
        if path.name == "SKILL.md" and len(parts) >= 3 and parts[-3] == "skills":
            skills.append(path)
        elif len(parts) >= 2 and parts[-2] == "agents":
            agents.append(path)
    return skills, agents


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    root = Path(args[0] if args else ".").resolve()
    require = "--no-model-effort" not in argv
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

    skills, agents = find(root)
    for path in skills:
        check_skill(path, report, require)
    for path in agents:
        check_agent(path, report, require)
    for level, shown, message in findings:
        print(f"{level}  {shown}: {message}")
    fails = sum(1 for level, *_ in findings if level == "FAIL")
    warns = len(findings) - fails
    print(f"\n{len(skills)} skill(s), {len(agents)} agent(s): {fails} problem(s), {warns} warning(s).")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
