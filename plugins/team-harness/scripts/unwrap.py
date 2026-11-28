#!/usr/bin/env python3
"""Shell wrapper unwrapping, config-driven protected-path checks, and shared-checkout guards.

Pure Python 3.9+ stdlib module imported by `guard_actions.py`. Contains ZERO client-specific
paths, org names, or drive letters — all machine/project protections load dynamically from:
  1. `${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json` (per-machine volume labels, paths, checkouts)
  2. `<repo>/.claude/harness.md` (`Shared checkout: never switch branch` opt-in)
  3. `<repo>/.claude/guard-paths.json` (repo-owned protected paths + optional overrideToken)
"""
import base64
import ctypes
from dataclasses import dataclass, field
import json
import os
import re
import string

MAX_UNWRAP_DEPTH = 4

_VOLUME_CACHE = None

# ------------------------------------------------------------------ path helpers


def to_windows(path):
    """Convert Git Bash /c/foo paths to C:/foo on Windows."""
    if not path:
        return path
    m = re.match(r"^/([A-Za-z])(/.*)?$", path)
    if m and os.name == "nt":
        return f"{m.group(1).upper()}:{m.group(2) or '/'}"
    return path


def absolute(path):
    return os.path.isabs(path) or bool(re.match(r"^[A-Za-z]:[/\\]", path))


def norm_path(path, cwd=""):
    """Normalize a path to forward-slash form (lowercased on Windows) for prefix checks."""
    if not path:
        return ""
    p = path.strip().strip('"').strip("'")
    if not p:
        return ""
    # Expand ~ and common env vars if present
    if p == "~" or p.startswith("~/") or p.startswith("~\\"):
        p = os.path.expanduser(p)
    p = to_windows(p)
    if not absolute(p) and cwd and not p.startswith(("$", "%")):
        p = os.path.join(to_windows(cwd), p)
    p = p.replace("\\", "/")
    # Collapse /./ and // (preserve leading // for UNC)
    unc = p.startswith("//")
    p = re.sub(r"/+", "/", p)
    if unc:
        p = "/" + p
    # Resolve .. segments safely using posix-style normalization on the path part
    if re.match(r"^[A-Za-z]:/", p):
        drive, rest = p[:2], p[2:]
        rest = os.path.normpath(rest).replace("\\", "/")
        if not rest.startswith("/"):
            rest = "/" + rest
        p = drive + rest
    elif p.startswith("/"):
        p = os.path.normpath(p).replace("\\", "/")
    if os.name == "nt" or re.match(r"^[A-Za-z]:/", p):
        p = p.lower()
    if len(p) > 3 and p.endswith("/"):
        p = p.rstrip("/")
    return p


def is_under(path_norm, prefix_norm):
    if not path_norm or not prefix_norm:
        return False
    pref = prefix_norm.rstrip("/")
    if not pref:
        return path_norm.startswith("/")
    return path_norm == pref or path_norm.startswith(pref + "/")


def basename_lower(token):
    t = token.strip().strip('"').strip("'")
    t = t.replace("\\", "/")
    return t.rsplit("/", 1)[-1].lower()


# ------------------------------------------------------------------ Windows volume labels


def get_volume_labels():
    """Return {label_lower: 'x:/'} for mounted Windows drives via GetVolumeInformationW."""
    global _VOLUME_CACHE
    if _VOLUME_CACHE is not None:
        return _VOLUME_CACHE
    labels = {}
    if os.name != "nt":
        _VOLUME_CACHE = labels
        return labels
    try:
        kernel32 = ctypes.windll.kernel32
        get_vol = kernel32.GetVolumeInformationW
        get_drive_type = kernel32.GetDriveTypeW
        for letter in string.ascii_uppercase:
            root = f"{letter}:\\"
            if get_drive_type(root) <= 1:  # 0=UNKNOWN, 1=NO_ROOT_DIR
                continue
            buf = ctypes.create_unicode_buffer(261)
            ok = get_vol(root, buf, 261, None, None, None, None, 0)
            if ok and buf.value:
                labels[buf.value.strip().lower()] = f"{letter.lower()}:/"
    except Exception:
        pass
    _VOLUME_CACHE = labels
    return labels


# ------------------------------------------------------------------ config loader


@dataclass
class ProtectedVolume:
    label: str
    root: str  # normalized drive root e.g. 'f:/'
    allow_move_into: list = field(default_factory=list)


@dataclass
class GuardConfig:
    protected_volumes: list = field(default_factory=list)
    machine_protected_paths: list = field(default_factory=list)
    repo_protected_paths: list = field(default_factory=list)
    repo_override_token: str = ""
    shared_checkouts: list = field(default_factory=list)
    repo_root: str = ""
    repo_is_shared_checkout: bool = False
    is_worktree_fn: object = None  # optional test override: fn(repo_root) -> bool


def find_repo_root(cwd):
    """Walk up from cwd to locate the nearest directory containing `.git` (file or dir)."""
    if not cwd:
        return ""
    cur = os.path.abspath(to_windows(cwd))
    for _ in range(30):
        if os.path.exists(os.path.join(cur, ".git")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return ""


def default_config_dir():
    return os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")


def load_guard_config(cwd, config_dir=None, volume_labels=None):
    """Load per-machine guard.json + project .claude/harness.md + .claude/guard-paths.json."""
    cfg = GuardConfig()
    cdir = config_dir or default_config_dir()
    labels = volume_labels if volume_labels is not None else get_volume_labels()

    # 1. Per-machine guard.json
    guard_json = os.path.join(cdir, "guard.json")
    try:
        if os.path.isfile(guard_json):
            with open(guard_json, encoding="utf-8") as f:
                data = json.load(f)
            for item in data.get("protectedVolumes") or []:
                if isinstance(item, dict):
                    label = str(item.get("label") or "").strip()
                    marker = str(item.get("markerFile") or "").strip()
                    allow_rel = [str(x) for x in (item.get("allowMoveInto") or []) if x]
                else:
                    label, marker, allow_rel = str(item).strip(), "", []
                root = ""
                if label and label.lower() in labels:
                    root = labels[label.lower()]
                elif marker and os.name == "nt":
                    for letter in string.ascii_uppercase:
                        if os.path.exists(f"{letter}:\\{marker}"):
                            root = f"{letter.lower()}:/"
                            break
                if root:
                    allow_norm = [
                        norm_path(a, cwd=root) if not absolute(a) else norm_path(a)
                        for a in allow_rel
                    ]
                    cfg.protected_volumes.append(
                        ProtectedVolume(label=label or marker, root=root, allow_move_into=allow_norm)
                    )
            for p in data.get("protectedPaths") or []:
                if p:
                    cfg.machine_protected_paths.append(norm_path(str(p)))
            for p in data.get("sharedCheckouts") or []:
                if p:
                    cfg.shared_checkouts.append(norm_path(str(p)))
    except Exception:
        pass

    # 2. Project .claude/harness.md & .claude/guard-paths.json
    repo_root = find_repo_root(cwd)
    cfg.repo_root = repo_root
    if repo_root:
        harness_md = os.path.join(repo_root, ".claude", "harness.md")
        try:
            if os.path.isfile(harness_md):
                with open(harness_md, encoding="utf-8", errors="ignore") as f:
                    text = f.read()
                if re.search(r"shared\s+checkout\s*:\s*never\s+switch\s+branch", text, re.I):
                    cfg.repo_is_shared_checkout = True
        except Exception:
            pass

        guard_paths = os.path.join(repo_root, ".claude", "guard-paths.json")
        try:
            if os.path.isfile(guard_paths):
                with open(guard_paths, encoding="utf-8") as f:
                    gp = json.load(f)
                for p in gp.get("protectedPaths") or []:
                    if p:
                        cfg.repo_protected_paths.append(norm_path(str(p), cwd=repo_root))
                tok = str(gp.get("overrideToken") or "").strip()
                if tok:
                    cfg.repo_override_token = tok
        except Exception:
            pass

    return cfg


# ------------------------------------------------------------------ tokenization & splitting

# When True, `$(...)` and unquoted backtick spans are kept whole by the splitter and the tokenizer,
# and their contents are inspected as commands of their own. shell_decision() also runs one pass with
# this off and keeps the stricter verdict, so the substitution-aware parse can never lose a verdict the
# plain parse found.
SUBST_AWARE = True

_HEREDOC_START = re.compile(r"<<-?[ \t]*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")


def _skip_heredoc_body(s, i, delim):
    """Return the index just after the heredoc terminator line that follows position i (end of the
    `<<DELIM` line), or -1 when the terminator never appears."""
    nl = s.find("\n", i)
    if nl == -1:
        return -1
    pos = nl + 1
    while pos <= len(s):
        end = s.find("\n", pos)
        line = s[pos:] if end == -1 else s[pos:end]
        if line.strip() == delim or line.lstrip("\t").rstrip() == delim:
            return len(s) if end == -1 else end
        if end == -1:
            return -1
        pos = end + 1
    return -1


def _scan_subst_end(s, i):
    """s[i:i+2] == '$('. Return the index just past the matching ')', or -1 when it is not closed.

    Quotes and quoted-delimiter heredocs inside the substitution are skipped, so an apostrophe or a
    stray ')' in a commit message written through `$(cat <<'EOF' ... EOF)` doesn't end the scan early.
    An unclosed substitution returns -1 and the caller treats `$(` as plain text (the pre-0.3.1 parse).
    """
    depth = 0
    j, n = i + 1, len(s)
    while j < n:
        c = s[j]
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return j + 1
        elif c == "'":
            k = s.find("'", j + 1)
            if k == -1:
                return -1
            j = k
        elif c == '"':
            k = j + 1
            while k < n and s[k] != '"':
                if s[k] == "\\":
                    k += 1
                elif s.startswith("$(", k):
                    e = _scan_subst_end(s, k)
                    if e == -1:
                        return -1
                    k = e - 1
                k += 1
            if k >= n:
                return -1
            j = k
        elif c == "<" and s.startswith("<<", j) and not s.startswith("<<<", j):
            m = _HEREDOC_START.match(s, j)
            if m:
                e = _skip_heredoc_body(s, m.end(), m.group(2))
                if e == -1:
                    return -1
                j = e
                continue
        elif c == "`":
            k = _scan_backtick_end(s, j)
            if k != -1:
                j = k - 1
        j += 1
    return -1


def _scan_backtick_end(s, i):
    """s[i] == '`'. Return the index just past the closing backtick on the same line, or -1.

    A backtick with no partner on its line is PowerShell's escape or line-continuation character, so it
    stays plain text.
    """
    nl = s.find("\n", i + 1)
    limit = len(s) if nl == -1 else nl
    k = s.find("`", i + 1, limit)
    return -1 if k == -1 else k + 1


def extract_substitutions(command):
    """Return the inner text of each top-level `$(...)` (unquoted or inside double quotes) and each
    unquoted backtick span. Single-quoted text is literal and skipped.

    A substitution whose body is only `cat` of a quoted-delimiter heredoc (the usual way to pass a
    commit message or PR body) returns nothing: that body is data, not commands.
    """
    found = []
    quote = None
    i, n = 0, len(command)
    while i < n:
        c = command[i]
        if quote == "'":
            if c == "'":
                quote = None
            i += 1
            continue
        if quote == '"':
            if c == "\\" and i + 1 < n:
                i += 2
                continue
            if command.startswith("$(", i):
                e = _scan_subst_end(command, i)
                if e != -1:
                    found.append(command[i + 2 : e - 1])
                    i = e
                    continue
            if c == '"':
                quote = None
            i += 1
            continue
        if c in ("'", '"'):
            quote = c
            i += 1
            continue
        if command.startswith("$(", i):
            e = _scan_subst_end(command, i)
            if e != -1:
                found.append(command[i + 2 : e - 1])
                i = e
                continue
        if c == "`":
            e = _scan_backtick_end(command, i)
            if e != -1:
                found.append(command[i + 1 : e - 1])
                i = e
                continue
        i += 1

    result = []
    for inner in found:
        m = re.match(r"\s*cat\s+" + _HEREDOC_START.pattern, inner)
        if m:
            if m.group(1):                       # quoted delimiter: body is not expanded
                continue
            body = inner[m.end():]
            result.extend(extract_substitutions(body))
            continue
        if inner.strip():
            result.append(inner)
    return result


def split_segments(command):
    """Split a command on &&, ||, ;, |, and newlines while respecting quotes.

    Returns a list of (segment_text, next_operator) tuples.
    """
    result = []
    buf = []
    quote = None
    i, n = 0, len(command)
    while i < n:
        c = command[i]
        if quote:
            buf.append(c)
            if quote == "'" and c == "'":
                quote = None
            elif quote == '"':
                if c == "\\" and i + 1 < n and command[i + 1] in ('"', "\\"):
                    buf.append(command[i + 1])
                    i += 2
                    continue
                if c == "`" and i + 1 < n and command[i + 1] == '"':
                    buf.append(command[i + 1])
                    i += 2
                    continue
                if SUBST_AWARE and c == "$" and command.startswith("$(", i):
                    e = _scan_subst_end(command, i)
                    if e != -1:
                        buf.extend(command[i + 1 : e])
                        i = e
                        continue
                if c == '"':
                    quote = None
            i += 1
            continue

        if c in ("'", '"'):
            quote = c
            buf.append(c)
            i += 1
            continue

        if SUBST_AWARE and command.startswith("$(", i):
            e = _scan_subst_end(command, i)
            if e != -1:
                buf.extend(command[i:e])
                i = e
                continue
        if SUBST_AWARE and c == "`":
            e = _scan_backtick_end(command, i)
            if e != -1:
                buf.extend(command[i:e])
                i = e
                continue

        # Check two-char operators first
        two = command[i : i + 2]
        if two in ("&&", "||"):
            seg = "".join(buf).strip()
            if seg:
                result.append((seg, two))
            buf = []
            i += 2
            continue
        if c in (";", "|", "\n"):
            seg = "".join(buf).strip()
            if seg:
                result.append((seg, c))
            buf = []
            i += 1
            continue

        buf.append(c)
        i += 1

    seg = "".join(buf).strip()
    if seg:
        result.append((seg, ""))
    return result


def tokenize_cmd(segment):
    """Split a command segment into tokens without mangling Windows backslashes."""
    tokens = []
    cur = []
    in_tok = False
    quote = None
    i, n = 0, len(segment)
    while i < n:
        c = segment[i]
        if quote == "'":
            if c == "'":
                quote = None
            else:
                cur.append(c)
            i += 1
            continue
        if quote == '"':
            if c == "\\" and i + 1 < n and segment[i + 1] == '"':
                # Distinguish bash escaped quote from Windows trailing backslash `"C:\dir\"`
                nxt = segment[i + 2] if i + 2 < n else " "
                so_far = "".join(cur)
                if nxt in " \t;&|" and re.match(r"^[A-Za-z]:\\", so_far):
                    cur.append("\\")
                    quote = None
                    i += 2
                    continue
                cur.append('"')
                i += 2
                continue
            if c == "`" and i + 1 < n and segment[i + 1] == '"':
                cur.append('"')
                i += 2
                continue
            if SUBST_AWARE and segment.startswith("$(", i):
                e = _scan_subst_end(segment, i)
                if e != -1:
                    cur.append(segment[i:e])
                    i = e
                    continue
            if c == '"':
                quote = None
            else:
                cur.append(c)
            i += 1
            continue

        if c in ("'", '"'):
            quote = c
            in_tok = True
            i += 1
            continue
        if SUBST_AWARE and segment.startswith("$(", i):
            e = _scan_subst_end(segment, i)
            if e != -1:
                cur.append(segment[i:e])
                in_tok = True
                i = e
                continue
        if SUBST_AWARE and c == "`":
            e = _scan_backtick_end(segment, i)
            if e != -1:
                cur.append(segment[i:e])
                in_tok = True
                i = e
                continue
        if c in (" ", "\t", "\r"):
            if in_tok:
                tokens.append("".join(cur))
                cur = []
                in_tok = False
            i += 1
            continue
        if segment.startswith("<<<", i):
            if in_tok:
                tokens.append("".join(cur))
                cur = []
                in_tok = False
            tokens.append("<<<")
            i += 3
            continue

        cur.append(c)
        in_tok = True
        i += 1

    if in_tok:
        tokens.append("".join(cur))
    return tokens


# Shell keywords that start a compound command; the command after them runs as usual.
COMPOUND_KEYWORDS = {"then", "do", "else", "elif", "if", "while", "until", "!", "{", "("}
# Runners that take their own options, then run the rest of the line as a command.
_RUNNER_VALUE_FLAGS = {
    "exec": {"-a"},
    "timeout": {"-s", "--signal", "-k", "--kill-after"},
    "nice": {"-n", "--adjustment"},
    "xargs": {"-n", "--max-args", "-I", "-i", "--replace", "-L", "-l", "--max-lines", "-P", "--max-procs",
              "-d", "--delimiter", "-a", "--arg-file", "-E", "-e", "--eof", "-s", "--max-chars"},
}


def strip_command_prefixes(tokens):
    """Strip leading VAR=val assignments, env, command, nohup, time, & (PS call op), compound-command
    keywords (then, do, else, {, (, !) and runners (exec, timeout, nice, xargs) with their options."""
    i = 0
    opened = 0
    tokens = list(tokens)
    while i < len(tokens):
        t = tokens[i]
        low = basename_lower(t)
        if t in ("&", "."):
            i += 1
            continue
        if t in COMPOUND_KEYWORDS:
            opened += t == "("
            i += 1
            continue
        if t.startswith("(") and len(t) > 1 and not t.startswith("(("):
            tokens[i] = t[1:]
            opened += 1
            continue
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=.*", t):
            i += 1
            continue
        if low in ("env", "command", "nohup", "time"):
            i += 1
            while i < len(tokens) and (tokens[i].startswith("-") or "=" in tokens[i]):
                if tokens[i] in ("-u", "-C", "--chdir") and i + 1 < len(tokens):
                    i += 2
                else:
                    i += 1
            continue
        if low in _RUNNER_VALUE_FLAGS:
            value_flags = _RUNNER_VALUE_FLAGS[low]
            i += 1
            while i < len(tokens) and tokens[i].startswith("-") and tokens[i] != "-":
                flag = tokens[i].split("=", 1)[0]
                if flag in value_flags and "=" not in tokens[i] and i + 1 < len(tokens):
                    i += 2
                else:
                    i += 1
            if low == "timeout" and i < len(tokens) and re.fullmatch(r"\d+(\.\d+)?[smhd]?", tokens[i]):
                i += 1                                                     # the duration
            continue
        break
    rest = tokens[i:]
    # Drop the closers that match what was stripped: `(git push origin main)`, `( cmd )`, `{ cmd; }`.
    while opened and rest:
        last = rest[-1]
        if last == ")":
            rest = rest[:-1]
            opened -= 1
        elif last.endswith(")") and last.count(")") > last.count("("):
            rest = rest[:-1] + [last[:-1]] if last[:-1] else rest[:-1]
            opened -= 1
        else:
            break
    if rest and rest[-1] == "}":
        rest = rest[:-1]
    return rest


def ran_through_xargs(raw_tokens, head="git"):
    """True when `xargs` comes before the first `head` token, so the command gets extra arguments
    from stdin that the guard can't see."""
    for t in raw_tokens:
        low = basename_lower(t)
        if low in (head, head + ".exe"):
            return False
        if low == "xargs":
            return True
    return False


# ------------------------------------------------------------------ wrapper unwrapping

SHELL_BINS = {"sh", "bash", "zsh", "dash", "ash", "ksh", "sh.exe", "bash.exe", "zsh.exe"}
PWSH_BINS = {"powershell", "powershell.exe", "pwsh", "pwsh.exe"}
CMD_BINS = {"cmd", "cmd.exe"}
PY_BINS = {"python", "python3", "py", "python.exe", "python3.exe", "py.exe"}
NODE_BINS = {"node", "node.exe", "bun", "bun.exe", "deno", "deno.exe"}
SCRIPT_BINS = {"perl", "perl.exe", "ruby", "ruby.exe"}
PIPE_SHELL_TARGETS = SHELL_BINS | PWSH_BINS | {"iex", "invoke-expression"}

NON_WRAPPER_TEXT_HEADS = {
    "echo", "printf", "write-output", "write-host", "rg", "grep", "egrep", "fgrep", "select-string"
}
NON_WRAPPER_GIT_SUBS = {"commit", "log", "show", "diff", "grep", "describe", "tag"}

PWSH_NO_VAL_FLAGS = {
    "-noprofile", "-nop", "-noninteractive", "-noni", "-nologo", "-nol",
    "-noexit", "-noe", "-sta", "-mta", "-login", "-l", "-version", "-v",
}
PWSH_VAL_FLAGS = {
    "-executionpolicy", "-ep", "-windowstyle", "-w", "-inputformat", "-if",
    "-outputformat", "-of", "-workingdirectory", "-wd", "-settingsfile",
    "-configurationname", "-custompipename",
}


def decode_powershell_b64(encoded):
    """Decode PowerShell UTF-16LE Base64 -EncodedCommand. Returns str or None."""
    cleaned = re.sub(r"\s+", "", encoded or "")
    if not cleaned:
        return None
    try:
        raw = base64.b64decode(cleaned, validate=True)
        if not raw or len(raw) % 2 != 0:
            return None
        text = raw.decode("utf-16-le")
        if not text.strip():
            return None
        return text
    except Exception:
        return None


def _parse_powershell_wrapper(tokens):
    """Strict option-list parser for powershell/pwsh (fixes A5: Section-C.docx / -File)."""
    inner = []
    flags = []
    i = 1
    n = len(tokens)
    while i < n:
        tok = tokens[i]
        low = tok.lower()
        if low in ("-file", "-f", "/file"):
            # Everything after -File is a script path + script arguments, not inline code.
            break
        if low in PWSH_NO_VAL_FLAGS:
            i += 1
            continue
        if low in PWSH_VAL_FLAGS:
            i += 2
            continue
        if low.startswith("-") or low.startswith("/"):
            flag = low[1:]
            # PowerShell unambiguous prefix matching for -EncodedCommand (exclude -ep)
            if flag in ("e", "ec", "enc", "encoded", "encodedcommand") or (
                len(flag) >= 2 and "encodedcommand".startswith(flag) and flag != "ep"
            ):
                val = tokens[i + 1] if i + 1 < n else ""
                decoded = decode_powershell_b64(val)
                if decoded is None:
                    flags.append(
                        (
                            "deny",
                            "Blocked: PowerShell -EncodedCommand payload could not be decoded as UTF-16LE base64.",
                        )
                    )
                else:
                    inner.append(decoded)
                break
            # PowerShell unambiguous prefix matching for -Command
            if flag in ("c", "cmd", "command") or (
                len(flag) >= 2 and "command".startswith(flag)
            ):
                rest = tokens[i + 1 :]
                if rest:
                    inner.append(rest[0] if len(rest) == 1 else " ".join(rest))
                break
            i += 1
            continue
        # First positional argument without -File:
        # If it is a plain .ps1 script path, treat as script execution, not inline code.
        if tok.lower().endswith(".ps1") and not any(ch in tok for ch in ";|&\n"):
            break
        rest = tokens[i:]
        inner.append(rest[0] if len(rest) == 1 else " ".join(rest))
        break
    return inner, flags


def _extract_interpreter_strings(code):
    """Extract embedded shell command strings and subprocess arg lists from python/node/perl/ruby code."""
    extracted = []
    # Match list-form subprocess/spawn args like ["git", "push", "origin", "main"]
    for m in re.finditer(r"\[([^\[\]]{3,300})\]", code):
        elems = re.findall(r"""(?:'([^']*)'|"([^"]*)")""", m.group(1))
        words = [a or b for a, b in elems]
        if words and len(words) >= 2:
            extracted.append(" ".join(words))
    # Match string literals passed to system/exec/run/Popen/spawn
    if re.search(r"\b(subprocess|os\.system|os\.popen|child_process|execSync|spawnSync|execFileSync|system|exec)\b", code):
        for m in re.finditer(r"""(?:'([^']{4,400})'|"([^"]{4,400})")""", code):
            lit = m.group(1) or m.group(2)
            if lit and any(k in lit for k in ("git ", "gh ", "rm ", "del ", "Remove-Item", "Move-Item", "wrangler", "prod:", "npm ", "pnpm ")):
                extracted.append(lit)
    return extracted


def extract_wrapped_commands(command, depth=0):
    """Recursively unwrap shell/interpreter wrappers up to MAX_UNWRAP_DEPTH.

    Returns (commands: list[str], interpreter_snippets: list[tuple[str, str]], flags: list[tuple[str, str]])
    where `commands` includes the original command plus all unwrapped shell commands,
    `interpreter_snippets` holds (lang, code) pairs for direct FS-delete scanning,
    and `flags` holds ('deny'|'ask', reason) findings from unwrapping itself.
    """
    commands = [command]
    interp_snippets = []
    flags = []

    if depth >= MAX_UNWRAP_DEPTH:
        flags.append(
            (
                "ask",
                f"Command nests more than {MAX_UNWRAP_DEPTH} shell wrappers; confirm before running.",
            )
        )
        return commands, interp_snippets, flags

    # $(...) and backtick command substitutions run as commands of their own (B4).
    if SUBST_AWARE:
        for inner in extract_substitutions(command):
            sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(inner, depth + 1)
            commands.extend(sub_cmds)
            interp_snippets.extend(sub_interp)
            flags.extend(sub_flags)

    segs = split_segments(command)
    for idx, (seg, next_op) in enumerate(segs):
        raw_tokens = tokenize_cmd(seg)
        tokens = strip_command_prefixes(raw_tokens)
        if not tokens:
            continue
        head = basename_lower(tokens[0])

        # Inline PowerShell FromBase64String + iex / Invoke-Expression
        if re.search(r"FromBase64String", seg, re.I) and re.search(r"\b(iex|Invoke-Expression)\b", seg, re.I):
            flags.append(
                (
                    "deny",
                    "Blocked: base64-decoded payload executed via Invoke-Expression (iex).",
                )
            )

        # Pipe-to-shell detection
        if next_op == "|" and idx + 1 < len(segs):
            next_tokens = strip_command_prefixes(tokenize_cmd(segs[idx + 1][0]))
            next_head = basename_lower(next_tokens[0]) if next_tokens else ""
            if next_head in PIPE_SHELL_TARGETS:
                if re.search(r"FromBase64String", seg, re.I):
                    flags.append(
                        (
                            "deny",
                            "Blocked: base64-decoded payload piped into a shell / Invoke-Expression.",
                        )
                    )
                elif head in ("curl", "wget", "irm", "invoke-restmethod", "iwr", "invoke-webrequest"):
                    flags.append(
                        (
                            "ask",
                            f"Piping `{head}` output directly into `{next_head}` executes remote code; confirm before running.",
                        )
                    )
                elif head in ("echo", "printf", "write-output") and len(tokens) > 1:
                    payload_tokens = [t for t in tokens[1:] if not t.startswith("-")]
                    if payload_tokens:
                        payload = " ".join(payload_tokens)
                        sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(payload, depth + 1)
                        commands.extend(sub_cmds)
                        interp_snippets.extend(sub_interp)
                        flags.extend(sub_flags)

        # sh / bash / zsh / dash -c or <<<
        if head in SHELL_BINS:
            if "<<<" in tokens:
                hs_idx = tokens.index("<<<")
                if hs_idx + 1 < len(tokens):
                    sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(tokens[hs_idx + 1], depth + 1)
                    commands.extend(sub_cmds)
                    interp_snippets.extend(sub_interp)
                    flags.extend(sub_flags)
            i = 1
            while i < len(tokens):
                t = tokens[i]
                if t == "<<<":
                    break
                if t == "-c" or (re.fullmatch(r"-[A-Za-z]+", t) and "c" in t[1:]):
                    if i + 1 < len(tokens):
                        sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(tokens[i + 1], depth + 1)
                        commands.extend(sub_cmds)
                        interp_snippets.extend(sub_interp)
                        flags.extend(sub_flags)
                    break
                if t in ("-o", "+o"):
                    i += 2
                    continue
                if t.startswith("-") or t.startswith("+"):
                    i += 1
                    continue
                break

        # cmd /c or /k
        elif head in CMD_BINS:
            for i, t in enumerate(tokens[1:], start=1):
                if t.lower() in ("/c", "/k", "-c", "-k"):
                    rest = tokens[i + 1 :]
                    if rest:
                        payload = rest[0] if len(rest) == 1 else " ".join(rest)
                        sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(payload, depth + 1)
                        commands.extend(sub_cmds)
                        interp_snippets.extend(sub_interp)
                        flags.extend(sub_flags)
                    break

        # powershell / pwsh
        elif head in PWSH_BINS:
            ps_inner, ps_flags = _parse_powershell_wrapper(tokens)
            flags.extend(ps_flags)
            for payload in ps_inner:
                sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(payload, depth + 1)
                commands.extend(sub_cmds)
                interp_snippets.extend(sub_interp)
                flags.extend(sub_flags)

        # python / py -c
        elif head in PY_BINS:
            i = 1
            while i < len(tokens):
                t = tokens[i]
                if t == "-c" and i + 1 < len(tokens):
                    code = tokens[i + 1]
                    interp_snippets.append(("python", code))
                    for embedded in _extract_interpreter_strings(code):
                        sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(embedded, depth + 1)
                        commands.extend(sub_cmds)
                        interp_snippets.extend(sub_interp)
                        flags.extend(sub_flags)
                    break
                if t in ("-W", "-X"):
                    i += 2
                    continue
                if t.startswith("-"):
                    i += 1
                    continue
                break

        # node / bun / deno -e / --eval / -p / --print
        elif head in NODE_BINS:
            i = 1
            while i < len(tokens):
                t = tokens[i]
                if t in ("-e", "--eval", "-p", "--print") and i + 1 < len(tokens):
                    code = tokens[i + 1]
                    interp_snippets.append(("node", code))
                    for embedded in _extract_interpreter_strings(code):
                        sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(embedded, depth + 1)
                        commands.extend(sub_cmds)
                        interp_snippets.extend(sub_interp)
                        flags.extend(sub_flags)
                    break
                if t.startswith("-"):
                    i += 1
                    continue
                break

        # perl / ruby -e
        elif head in SCRIPT_BINS:
            i = 1
            while i < len(tokens):
                t = tokens[i]
                if t in ("-e", "-E") and i + 1 < len(tokens):
                    code = tokens[i + 1]
                    interp_snippets.append((head, code))
                    for embedded in _extract_interpreter_strings(code):
                        sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(embedded, depth + 1)
                        commands.extend(sub_cmds)
                        interp_snippets.extend(sub_interp)
                        flags.extend(sub_flags)
                    break
                if t.startswith("-"):
                    i += 1
                    continue
                break

    return commands, interp_snippets, flags


# ------------------------------------------------------------------ gh auth switch (R5)


def check_gh_auth_switch(command):
    """Return ('ask', reason) when command runs `gh auth switch`."""
    for seg, _ in split_segments(command):
        tokens = strip_command_prefixes(tokenize_cmd(seg))
        if len(tokens) >= 3 and basename_lower(tokens[0]) in ("gh", "gh.exe"):
            if tokens[1] == "auth" and tokens[2] == "switch":
                return (
                    "ask",
                    "Running `gh auth switch` mutates global GitHub CLI state shared by parallel sessions. "
                    "Prefer per-command `GH_TOKEN` or SSH host aliases, or confirm if you intend to switch globally.",
                )
    return None, ""


# ------------------------------------------------------------------ destructive & protected paths

DELETE_HEADS = {"rm", "rmdir", "rd", "del", "erase", "remove-item", "ri", "clear-content", "clc", "unlink", "shred"}
MOVE_HEADS = {"mv", "move", "move-item", "mi", "rename-item", "rni", "ren"}
SAFE_TEMP_MARKERS = (
    "/tmp/", "$temp", "$tmp", "$tmpdir", "%temp%", "%tmp%", "$env:temp", "$env:tmp",
    "appdata/local/temp/", "/temp/",
)
SAFE_BUILD_DIRS = {
    "dist", ".astro", "build", ".next", ".wrangler", "__pycache__", ".pytest_cache",
    "node_modules/.cache", ".cache", ".vite", "out",
}


def _is_safe_temp_or_build(raw_target, cwd):
    """Allow normal recursive deletes of temp/build caches (A6)."""
    if not raw_target or ".." in raw_target:
        return False
    low = raw_target.strip().strip('"').strip("'").replace("\\", "/").lower()
    if low in ("/tmp", "/tmp/*", "$temp", "$tmp", "%temp%", "$env:temp"):
        return True
    if any(m in low for m in SAFE_TEMP_MARKERS):
        return True
    # Relative build directory (e.g. `rm -rf dist`, `rm -rf site/dist`, `rm -rf node_modules/.cache`)
    if not absolute(raw_target) and not low.startswith(("~", "/", "$", "%")):
        trimmed = low.lstrip("./").rstrip("/")
        if trimmed in SAFE_BUILD_DIRS:
            return True
        if any(trimmed.endswith("/" + b) for b in SAFE_BUILD_DIRS):
            return True
    return False


def _matches_always_protected(raw_target, target_norm):
    """Filesystem roots, home root, ~/.ssh, ~/.claude*, Windows/Program Files."""
    raw_clean = raw_target.strip().strip('"').strip("'").replace("\\", "/")
    if raw_clean in ("/", "/*", "~", "~/", "~/*", "$HOME", "${HOME}", "%USERPROFILE%", "$env:USERPROFILE"):
        return "filesystem or home root"
    if re.fullmatch(r"[A-Za-z]:/?\*?", raw_clean):
        return f"drive root ({raw_clean})"
    if re.match(r"^/(c|d|e|f|g|h)/?$", raw_clean, re.I):
        return f"drive root ({raw_clean})"

    home_norm = norm_path(os.path.expanduser("~"))
    if target_norm == home_norm:
        return "home directory"
    ssh_norm = norm_path(os.path.join(os.path.expanduser("~"), ".ssh"))
    if is_under(target_norm, ssh_norm):
        return "~/.ssh"
    # ~/.claude and ~/.claude-*
    if re.match(r"^" + re.escape(home_norm) + r"/\.claude(-[a-z0-9_]+)?(/|$)", target_norm):
        return "~/.claude* config directory"
    if re.match(r"^[a-z]:/(windows|program files|program files \(x86\))(/|$)", target_norm):
        return "Windows system directory"
    return ""


def _match_protected_target(raw_target, cwd, config):
    """Return (kind, label, volume_obj_or_None) if raw_target hits a protected area.

    kind is one of: 'system', 'volume', 'machine_path', 'repo_path', or ''.
    """
    if not raw_target or raw_target.startswith("-"):
        return "", "", None
    target_norm = norm_path(raw_target, cwd=cwd)
    # Also recognize Git Bash /x/... drive paths when matching configured Windows drives on POSIX hosts
    git_bash_drive = re.match(r"^/([A-Za-z])(/.*)?$", raw_target.strip().strip('"').strip("'"))
    alt_win_norm = (
        norm_path(f"{git_bash_drive.group(1).upper()}:{git_bash_drive.group(2) or '/'}")
        if git_bash_drive
        else ""
    )
    sys_hit = _matches_always_protected(raw_target, target_norm)
    if sys_hit:
        return "system", sys_hit, None
    for vol in config.protected_volumes:
        if is_under(target_norm, vol.root) or (alt_win_norm and is_under(alt_win_norm, vol.root)):
            return "volume", f"protected volume '{vol.label}' ({vol.root})", vol
    for mp in config.machine_protected_paths:
        if is_under(target_norm, mp) or (alt_win_norm and is_under(alt_win_norm, mp)):
            return "machine_path", f"protected path ({mp})", None
    for rp in config.repo_protected_paths:
        if is_under(target_norm, rp) or (alt_win_norm and is_under(alt_win_norm, rp)):
            return "repo_path", f"repo protected path ({rp})", None
    return "", "", None


def _has_override_token(raw_command, config):
    if not config.repo_override_token:
        return False
    pattern = re.escape(config.repo_override_token) + r"\s*\S+"
    return bool(re.search(pattern, raw_command))


def _extract_delete_targets(head, tokens):
    """Extract target path arguments from delete commands."""
    targets = []
    skip_next = False
    for tok in tokens[1:]:
        if skip_next:
            skip_next = False
            continue
        low = tok.lower()
        if low in ("-path", "-literalpath"):
            continue
        if low in ("-include", "-exclude", "-filter"):
            skip_next = True
            continue
        if tok.startswith("-") or (head in ("del", "erase", "rd", "rmdir") and tok.startswith("/")):
            continue
        targets.append(tok)
    return targets


def _extract_move_src_dst(head, tokens):
    """Extract (sources, destination) for mv / Move-Item / Rename-Item."""
    sources = []
    dest = ""
    i = 1
    positional = []
    while i < len(tokens):
        t = tokens[i]
        low = t.lower()
        if low in ("-path", "-literalpath") and i + 1 < len(tokens):
            sources.append(tokens[i + 1])
            i += 2
            continue
        if low in ("-destination", "-newname") and i + 1 < len(tokens):
            dest = tokens[i + 1]
            i += 2
            continue
        if t.startswith("-") or (head in ("move", "ren") and t.startswith("/")):
            i += 1
            continue
        positional.append(t)
        i += 1
    if not sources and not dest and len(positional) >= 2:
        sources = positional[:-1]
        dest = positional[-1]
    elif not sources and positional:
        sources = positional
    elif not dest and positional:
        dest = positional[-1]
    return sources, dest


def check_destructive_and_protected(command, cwd, config, raw_original_command=None):
    """Return ('deny', reason) if command performs destructive ops on system/protected targets."""
    raw_for_override = raw_original_command if raw_original_command is not None else command
    folder = to_windows(cwd)

    for seg, next_op in split_segments(command):
        tokens = strip_command_prefixes(tokenize_cmd(seg))
        if not tokens:
            continue
        head = basename_lower(tokens[0])

        # Track cd / pushd / Set-Location within compound commands
        if head in ("cd", "pushd", "set-location", "sl") and len(tokens) > 1:
            tgt = to_windows(tokens[-1])
            folder = tgt if absolute(tgt) else os.path.join(folder, tgt)
            continue

        # Skip non-wrapper text/search segments unless piped to a shell
        if head in NON_WRAPPER_TEXT_HEADS and next_op != "|":
            continue
        if head in ("git", "git.exe") and len(tokens) > 1 and tokens[1] in NON_WRAPPER_GIT_SUBS:
            continue

        # .NET static File/Directory Delete or Move calls in PowerShell
        for m in re.finditer(
            r"\[(?:System\.)?IO\.(?:File|Directory)\]::(?:Delete|Move)\s*\(([^)]+)\)", seg, re.I
        ):
            args = [a.strip().strip('"').strip("'") for a in m.group(1).split(",") if a.strip()]
            for arg in args:
                kind, label, _ = _match_protected_target(arg, folder, config)
                if kind:
                    if kind == "repo_path" and _has_override_token(raw_for_override, config):
                        continue
                    return "deny", f"Blocked: .NET file deletion/move targets {label}."

        # Delete commands
        if head in DELETE_HEADS:
            targets = _extract_delete_targets(head, tokens)
            for tgt in targets:
                kind, label, _ = _match_protected_target(tgt, folder, config)
                if not kind:
                    continue
                if kind != "system" and _is_safe_temp_or_build(tgt, folder):
                    continue
                if kind == "repo_path" and _has_override_token(raw_for_override, config):
                    continue
                return "deny", f"Blocked: `{head}` targets {label}. Destructive operations on protected paths are refused."

        # Move / rename commands (honoring allowMoveInto on protected volumes, R6)
        elif head in MOVE_HEADS:
            sources, dest = _extract_move_src_dst(head, tokens)
            for src in sources:
                kind, label, _ = _match_protected_target(src, folder, config)
                if kind:
                    if kind == "repo_path" and _has_override_token(raw_for_override, config):
                        continue
                    return "deny", f"Blocked: `{head}` moves/renames from {label}."
            if dest:
                kind, label, vol = _match_protected_target(dest, folder, config)
                if kind == "volume" and vol is not None:
                    dest_norm = norm_path(dest, cwd=folder)
                    m_dest = re.match(r"^/([A-Za-z])(/.*)?$", dest.strip().strip('"').strip("'"))
                    alt_dest = norm_path(f"{m_dest.group(1).upper()}:{m_dest.group(2) or '/'}") if m_dest else ""
                    if any(
                        is_under(dest_norm, allowed) or (alt_dest and is_under(alt_dest, allowed))
                        for allowed in vol.allow_move_into
                    ):
                        continue  # Explicitly permitted archive/offload destination ("move, never delete")
                    return (
                        "deny",
                        f"Blocked: `{head}` destination targets {label} outside configured allowMoveInto folders.",
                    )
                elif kind:
                    if kind == "repo_path" and _has_override_token(raw_for_override, config):
                        continue
                    return "deny", f"Blocked: `{head}` destination targets {label}."

        # robocopy /MIR or /PURGE, rsync --delete
        elif head in ("robocopy", "robocopy.exe"):
            low_toks = [t.lower() for t in tokens[1:]]
            if "/mir" in low_toks or "/purge" in low_toks:
                pos = [t for t in tokens[1:] if not t.startswith("/")]
                for tgt in pos[:2]:
                    kind, label, _ = _match_protected_target(tgt, folder, config)
                    if kind:
                        if kind == "repo_path" and _has_override_token(raw_for_override, config):
                            continue
                        return "deny", f"Blocked: `robocopy /MIR|/PURGE` targets {label}."
        elif head in ("rsync", "rsync.exe"):
            if any(t == "--delete" or t.startswith("--delete-") for t in tokens[1:]):
                pos = [t for t in tokens[1:] if not t.startswith("-")]
                for tgt in pos:
                    kind, label, _ = _match_protected_target(tgt, folder, config)
                    if kind:
                        if kind == "repo_path" and _has_override_token(raw_for_override, config):
                            continue
                        return "deny", f"Blocked: `rsync --delete` targets {label}."

    return None, ""


def check_interpreter_snippets(snippets, cwd, config, raw_original_command=""):
    """Inspect python -c / node -e / perl -e / ruby -e code for direct destructive FS calls."""
    fs_del_re = re.compile(
        r"(?:\bshutil\.rmtree|\bos\.remove|\bos\.unlink|\bos\.rmdir|\bunlink\s*\(|\brmdir\s*\(|"
        r"\.rmSync\s*\(|\bfs\.rm\s*\(|\)\.rm\s*\(|\.unlinkSync\s*\(|\.rmdirSync\s*\(|"
        r"\brimraf\b|\bFileUtils\.rm_rf\b|\bremove_tree\b)"
    )
    for lang, code in snippets:
        if not fs_del_re.search(code):
            continue
        # Extract string literals that look like paths
        for m in re.finditer(r"""(?:'([^']{1,300})'|"([^"]{1,300})")""", code):
            lit = m.group(1) or m.group(2)
            if not lit:
                continue
            kind, label, _ = _match_protected_target(lit, cwd, config)
            if kind:
                if kind == "repo_path" and _has_override_token(raw_original_command, config):
                    continue
                return (
                    "deny",
                    f"Blocked: inline `{lang}` destructive filesystem call targets {label}.",
                )
    return None, ""


# ------------------------------------------------------------------ shared-checkout guard (R7, A2)


def _is_git_worktree(repo_root, config):
    if config.is_worktree_fn is not None:
        return bool(config.is_worktree_fn(repo_root))
    if not repo_root:
        return False
    dot_git = os.path.join(repo_root, ".git")
    # In a linked git worktree, .git is a FILE; in a primary checkout, .git is a DIRECTORY.
    return os.path.isfile(dot_git)


def _is_shared_checkout_dir(target_dir, config):
    target_norm = norm_path(target_dir)
    if not target_norm:
        return False
    # Explicit machine guard.json sharedCheckouts list
    for sc in config.shared_checkouts:
        if is_under(target_norm, sc):
            return not _is_git_worktree(sc, config)
    # Repo .claude/harness.md opt-in (`Shared checkout: never switch branch`)
    if config.repo_is_shared_checkout and config.repo_root:
        repo_norm = norm_path(config.repo_root)
        if is_under(target_norm, repo_norm):
            return not _is_git_worktree(config.repo_root, config)
    # If command ran `git -C <other_repo>` pointing to another repo with harness.md
    other_root = find_repo_root(target_dir)
    if other_root and other_root != config.repo_root:
        if _is_git_worktree(other_root, config):
            return False
        hmd = os.path.join(other_root, ".claude", "harness.md")
        try:
            if os.path.isfile(hmd):
                with open(hmd, encoding="utf-8", errors="ignore") as f:
                    txt = f.read()
                if re.search(r"shared\s+checkout\s*:\s*never\s+switch\s+branch", txt, re.I):
                    return True
        except Exception:
            pass
    return False


def check_shared_checkout(command, cwd, config):
    """Deny branch/working-tree mutation inside an opted-in shared checkout (never in a worktree)."""
    folder = to_windows(cwd)
    for seg, _ in split_segments(command):
        tokens = strip_command_prefixes(tokenize_cmd(seg))
        if not tokens:
            continue
        head = basename_lower(tokens[0])
        if head in ("cd", "pushd", "set-location", "sl") and len(tokens) > 1:
            tgt = to_windows(tokens[-1])
            folder = tgt if absolute(tgt) else os.path.join(folder, tgt)
            continue
        if head not in ("git", "git.exe"):
            continue

        # Parse global git options before subcommand (specifically -C <dir>)
        where = folder
        i = 1
        while i < len(tokens) and tokens[i].startswith("-"):
            if tokens[i] == "-C" and i + 1 < len(tokens):
                c_dir = to_windows(tokens[i + 1])
                where = c_dir if absolute(c_dir) else os.path.join(folder, c_dir)
                i += 2
                continue
            if tokens[i] in ("-c", "--git-dir", "--work-tree") and i + 1 < len(tokens):
                i += 2
                continue
            i += 1
        if i >= len(tokens):
            continue
        sub = tokens[i]
        rest = tokens[i + 1 :]

        # Read-only and worktree commands are always allowed
        if sub in ("fetch", "status", "log", "diff", "show", "worktree", "branch", "rev-parse", "remote"):
            continue

        if not _is_shared_checkout_dir(where, config):
            continue

        reason_tail = (
            "This checkout is marked as a shared checkout (never switch branches or discard work here). "
            "Use `git worktree add` to work on an isolated branch instead."
        )
        if sub == "switch":
            return "deny", f"Blocked: `git switch` in a shared checkout. {reason_tail}"
        whole_tree = (".", "./", "*", ":/", ":/*", ":.")
        if sub == "checkout":
            # Only `git checkout [<rev>] -- <paths>` with real paths is allowed. Without `--` the first
            # argument may be a branch (`feat/x` has a slash too), so it's held (X3).
            if "--" in rest:
                before = rest[: rest.index("--")]
                after = rest[rest.index("--") + 1 :]
                if any(a in ("-b", "-B", "--orphan", "-t", "--track", "--detach") for a in before):
                    return "deny", f"Blocked: `git checkout` branch switch in a shared checkout. {reason_tail}"
                if after and not any(a in whole_tree for a in after):
                    continue
                return "deny", f"Blocked: `git checkout -- .` discards working tree changes in a shared checkout. {reason_tail}"
            if any(a in ("--ours", "--theirs") for a in rest):
                pos = [a for a in rest if not a.startswith("-")]
                if pos and not any(a in whole_tree for a in pos):
                    continue                         # conflict resolution: paths only, can't switch branch
            return "deny", (
                "Blocked: `git checkout` without `--` can switch branches in a shared checkout; to restore a "
                f"file, use `git checkout -- <path>`. {reason_tail}"
            )
        if sub == "restore":
            pos = [a for a in rest if not a.startswith("-")]
            if not pos or any(a in whole_tree for a in pos):
                return "deny", f"Blocked: `git restore .` discards working tree changes in a shared checkout. {reason_tail}"
        if sub in ("rebase", "merge"):
            return "deny", f"Blocked: `git {sub}` rewrites the branch checked out in a shared checkout. {reason_tail}"
        if sub == "pull" and any(a in ("-r", "--rebase") or a.startswith("--rebase=") for a in rest) \
                and not any(a in ("--no-rebase", "--rebase=false") for a in rest):
            return "deny", f"Blocked: `git pull --rebase` rewrites the branch checked out in a shared checkout. {reason_tail}"
        if sub == "reset" and any(a == "--hard" for a in rest):
            return "deny", f"Blocked: `git reset --hard` in a shared checkout. {reason_tail}"
        if sub == "clean" and any(a == "--force" or (a.startswith("-") and not a.startswith("--") and "f" in a[1:]) for a in rest):
            return "deny", f"Blocked: `git clean -f` in a shared checkout. {reason_tail}"
        if sub == "stash" and (not rest or rest[0] not in ("list", "show")):
            return "deny", f"Blocked: `git stash` mutates working state in a shared checkout. {reason_tail}"

    return None, ""
