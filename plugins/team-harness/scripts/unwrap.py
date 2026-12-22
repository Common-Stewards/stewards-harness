#!/usr/bin/env python3
"""Shell wrapper unwrapping, config-driven protected-path checks, and shared-checkout guards.

Pure Python 3.9+ stdlib module imported by `guard_actions.py`. Contains ZERO client-specific
paths, org names, or drive letters — all machine/project protections load dynamically from:
  1. `${CLAUDE_CONFIG_DIR:-~/.claude}/guard.json` (per-machine volume labels, paths, checkouts)
  2. `<repo>/.claude/harness.md` (`Shared checkout: never switch branch` opt-in, default branch)
  3. `<repo>/.claude/guard-paths.json` (repo-owned protected paths + optional overrideToken)
"""
import ast
import base64
import ctypes
from dataclasses import dataclass, field
import fnmatch
import json
import os
import re
import string
import subprocess

MAX_UNWRAP_DEPTH = 4

_VOLUME_CACHE = None

# ------------------------------------------------------------------ path helpers


def to_windows(path):
    """Normalize Windows device/UNC localhost prefixes and Git Bash /c/foo paths to C:/foo."""
    if not path:
        return path
    p = str(path)
    # Strip Win32 extended-length prefix: \\?\UNC\server\share -> \\server\share, \\?\C:\foo -> C:\foo
    m_unc = re.match(r"^(?:\\\\\?\\|//\?/)UNC[/\\](.+)$", p, re.I)
    if m_unc:
        p = "\\\\" + m_unc.group(1)
    else:
        p = re.sub(r"^(?:\\\\\?\\|//\?/)(?=[A-Za-z]:[/\\])", "", p)
    # Convert administrative localhost UNC share \\localhost\c$\foo or //127.0.0.1/c$/foo -> C:/foo
    m_admin = re.match(r"^(?:\\\\|//)(?:localhost|127\.0\.0\.1)[/\\]([A-Za-z])\$[/\\]?(.*)$", p, re.I)
    if m_admin:
        rest = m_admin.group(2).replace("\\", "/")
        return f"{m_admin.group(1).upper()}:/{rest}"
    m = re.match(r"^/([A-Za-z])(/.*)?$", p)
    if m and os.name == "nt":
        return f"{m.group(1).upper()}:{m.group(2) or '/'}"
    return p


def absolute(path):
    return os.path.isabs(path) or bool(re.match(r"^[A-Za-z]:[/\\]", path))


def _expand_home_vars(path_str):
    """Expand ~, $HOME, ${env:USERPROFILE}, and ${env:CLAUDE_CONFIG_DIR} in path targets."""
    if not path_str:
        return path_str
    cdir = os.environ.get("CLAUDE_CONFIG_DIR", "").strip()
    if cdir:
        path_str = re.sub(
            r"^(?:\$\{env:CLAUDE_CONFIG_DIR\}|\$\{CLAUDE_CONFIG_DIR\}|\$CLAUDE_CONFIG_DIR|\$env:CLAUDE_CONFIG_DIR|%CLAUDE_CONFIG_DIR%)(?=[/\\]|$)",
            lambda _: cdir,
            path_str,
            flags=re.I,
        )
    home_dir = os.path.expanduser("~")
    if path_str == "~" or path_str.startswith("~/") or path_str.startswith("~\\"):
        return os.path.expanduser(path_str)
    return re.sub(
        r"^(?:\$\{env:USERPROFILE\}|\$\{env:HOME\}|\$\{HOME\}|\$HOME|\$env:USERPROFILE|\$env:HOME|%USERPROFILE%|%HOMEPATH%)(?=[/\\]|$)",
        lambda _: home_dir,
        path_str,
        flags=re.I,
    )


def norm_path(path, cwd=""):
    """Normalize a path to forward-slash form (lowercased on Windows) for prefix checks."""
    if not path:
        return ""
    p = path.strip().strip('"').strip("'")
    if not p:
        return ""
    p = _expand_home_vars(p)
    p = to_windows(p)
    if not absolute(p) and cwd and not p.startswith(("$", "%")):
        p = os.path.join(to_windows(cwd), p)
    p = p.replace("\\", "/")
    unc = p.startswith("//")
    p = re.sub(r"/+", "/", p)
    if unc:
        p = "/" + p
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


def _strip_flag_prefix(token):
    """Strip `--flag=`, `-Path:`, `-LiteralPath:`, `of=`, or `file:///` prefixes from a token."""
    if not token:
        return ""
    t = str(token).strip().strip('"').strip("'")
    if t.startswith("--") and "=" in t:
        return t.split("=", 1)[1].strip().strip('"').strip("'")
    m_ps = re.match(r"^-[A-Za-z][A-Za-z0-9_-]*:(.+)$", t)
    if m_ps:
        return m_ps.group(1).strip().strip('"').strip("'")
    if re.match(r"^(?:of|if)=(.+)$", t, re.I):
        return t.split("=", 1)[1].strip().strip('"').strip("'")
    if re.match(r"^file:///", t, re.I):
        rest = re.sub(r"^file:///", "", t, flags=re.I)
        if not re.match(r"^[A-Za-z]:", rest):
            rest = "/" + rest
        return rest
    return t


def _expand_home_anywhere(text):
    """Expand ~, $HOME, ${env:USERPROFILE}, %USERPROFILE%, ${env:CLAUDE_CONFIG_DIR} anywhere in text."""
    if not text:
        return ""
    out = text
    cdir = os.environ.get("CLAUDE_CONFIG_DIR", "").strip()
    if cdir:
        cdir_slash = cdir.replace("\\", "/")
        out = re.sub(
            r"(?:\$\{env:CLAUDE_CONFIG_DIR\}|\$\{CLAUDE_CONFIG_DIR\}|\$CLAUDE_CONFIG_DIR|\$env:CLAUDE_CONFIG_DIR|%CLAUDE_CONFIG_DIR%)(?=[/\\'\";\s]|$)",
            lambda _: cdir_slash,
            out,
            flags=re.I,
        )
    home_dir = os.path.expanduser("~").replace("\\", "/")
    out = re.sub(
        r"(?:\$\{env:USERPROFILE\}|\$\{env:HOME\}|\$\{HOME\}|\$HOME|\$env:USERPROFILE|\$env:HOME|%USERPROFILE%|%HOMEPATH%)(?=[/\\'\";\s]|$)",
        lambda _: home_dir,
        out,
        flags=re.I,
    )
    out = re.sub(r"(^|[\s'\"=(])~(?=[/\\])", lambda m: m.group(1) + home_dir, out)
    return out


def norm_real_paths(raw_target, cwd=""):
    """Return normalized path candidates (logical + realpath-resolved) for `raw_target`."""
    if not raw_target:
        return []
    cleaned = _strip_flag_prefix(raw_target)
    if not cleaned or cleaned.startswith("-"):
        return []
    expanded = _expand_home_vars(cleaned)
    if expanded.startswith(("$", "%")):
        return []
    out = []
    n1 = norm_path(expanded, cwd=cwd)
    if n1:
        out.append(n1)
    git_bash_drive = re.match(r"^/([A-Za-z])(/.*)?$", expanded)
    if git_bash_drive:
        alt = norm_path(f"{git_bash_drive.group(1).upper()}:{git_bash_drive.group(2) or '/'}")
        if alt and alt not in out:
            out.append(alt)
    try:
        fs_cand = to_windows(expanded)
        if not absolute(fs_cand) and cwd:
            fs_cand = os.path.join(to_windows(cwd), fs_cand)
        if os.path.isabs(fs_cand) and not any(ch in fs_cand for ch in "*?<>|"):
            rp = norm_path(os.path.realpath(fs_cand))
            if rp and rp not in out:
                out.append(rp)
    except Exception:
        pass
    return out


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
            if get_drive_type(root) <= 1:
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
    allow_move_into: list = field(default_factory=list)  # deprecated; kept so legacy guard.json configs still load


@dataclass
class GuardConfig:
    protected_volumes: list = field(default_factory=list)
    machine_protected_paths: list = field(default_factory=list)
    repo_protected_paths: list = field(default_factory=list)
    repo_override_token: str = ""
    shared_checkouts: list = field(default_factory=list)
    protected_branches: set = field(default_factory=set)
    repo_root: str = ""
    repo_is_shared_checkout: bool = False
    repo_owner_only_merge: bool = False
    repo_merge_mode: str = ""
    repo_owner_gated_paths: list = field(default_factory=list)
    is_worktree_fn: object = None  # optional test override: fn(repo_root) -> bool
    repo_lane: str = ""
    allowed_lanes: list = field(default_factory=list)
    lane_check_enabled: bool = False
    lane_roots: dict = field(default_factory=dict)
    no_access_paths: list = field(default_factory=list)
    safe_mcp_tools: set = field(default_factory=set)
    gh_account_by_owner: dict = field(default_factory=dict)
    config_warnings: list = field(default_factory=list)
    gh_account_error: str = ""
    config_error: str = ""


def has_owner_only_merge_policy(text):
    """True when .claude/harness.md states no changes may merge without the owner/admin."""
    if not text:
        return False
    return bool(
        re.search(r"May merge without the (?:owner|admin)[^:\n]*:[*_` \t]*(?:nothing|none)\b", text, re.I)
        or re.search(r"Always waits for the (?:owner|admin)[*_` \t]*:[*_` \t]*every\s+change\b", text, re.I)
        or re.search(r"Owner[\s-]only\s+merge[*_` \t]*:[*_` \t]*(?:true|yes)\b", text, re.I)
    )


def parse_merge_policy(text):
    """Parse merge mode ('owner-only', 'validated-auto', or '') and explicit Owner-gated paths from harness.md."""
    if not text:
        return "", []
    mode = ""
    if re.search(r"Mode[*_` \t]*:[*_` \t]*owner-only\b", text, re.I):
        mode = "owner-only"
    elif re.search(r"Mode[*_` \t]*:[*_` \t]*validated-auto\b", text, re.I):
        mode = "validated-auto"
    elif has_owner_only_merge_policy(text):
        mode = "owner-only"

    owner_paths = []
    m_paths = re.search(r"Owner-gated\s+paths[*_` \t]*:([^\n]+)", text, re.I)
    if m_paths:
        for pat in re.findall(r"`([^`]+)`", m_paths.group(1)):
            cleaned = pat.strip()
            if cleaned and cleaned not in owner_paths:
                owner_paths.append(cleaned)
    return mode, owner_paths


def parse_max_diff_bytes(text, default=120_000, min_bytes=10_000, hard_cap=500_000):
    """Parse optional `Max auto-merge diff:` byte limit from `.claude/harness.md`, clamped to `[min_bytes, hard_cap]`."""
    if not text:
        return default
    m = re.search(
        r"Max\s+auto-merge\s+diff[*_` \t]*:[*_` \t]*(\d+)\s*(kb|k|mb|m|bytes|b)?\b",
        text,
        re.I,
    )
    if not m:
        return default
    val = int(m.group(1))
    unit = (m.group(2) or "b").lower()
    if unit in ("kb", "k"):
        val *= 1_000
    elif unit in ("mb", "m"):
        val *= 1_000_000
    return max(min_bytes, min(hard_cap, val))


def matches_owner_gated_path(file_path, patterns):
    """True when repo-relative `file_path` matches any prefix or glob in `patterns`."""
    if not file_path or not patterns:
        return False
    p = str(file_path).replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    p = p.lstrip("/").lower()
    if not p:
        return False
    for raw in patterns:
        if not raw:
            continue
        pat = str(raw).replace("\\", "/")
        while pat.startswith("./"):
            pat = pat[2:]
        pat = pat.lstrip("/").lower()
        if not pat:
            continue
        if any(ch in pat for ch in "*?["):
            if pat.endswith("/"):
                if fnmatch.fnmatchcase(p, pat + "*"):
                    return True
            else:
                if fnmatch.fnmatchcase(p, pat) or fnmatch.fnmatchcase(p, pat + "/*"):
                    return True
        elif pat.endswith("/"):
            if p.startswith(pat):
                return True
        else:
            if p == pat or p.startswith(pat + "/"):
                return True
    return False


_MERGE_MODE_RANK = {"": 0, "validated-auto": 1, "owner-only": 2}


def _stricter_merge_mode(a, b):
    return a if _MERGE_MODE_RANK.get(a, 0) >= _MERGE_MODE_RANK.get(b, 0) else b


def _read_base_ref_merge_mode(repo_root):
    """Read `.claude/harness.md` merge mode from local `refs/remotes/origin/<default>` (no stale cache)."""
    if not repo_root or not os.path.exists(os.path.join(repo_root, ".git")):
        return ""
    candidates = []
    try:
        sym = subprocess.run(
            ["git", "-C", repo_root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=2,
        )
        if sym.returncode == 0 and sym.stdout.strip():
            br = sym.stdout.strip()
            if br.startswith("origin/"):
                br = br[len("origin/") :]
            if br:
                candidates.append(br)
    except Exception:
        pass
    for fallback in ("main", "master"):
        if fallback not in candidates:
            candidates.append(fallback)
    for branch in candidates:
        try:
            proc = subprocess.run(
                ["git", "-C", repo_root, "show", f"refs/remotes/origin/{branch}:.claude/harness.md"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=2,
            )
            if proc.returncode == 0:
                return parse_merge_policy(proc.stdout)[0]
        except Exception:
            continue
    return ""


def find_repo_root(cwd):
    """Walk up from cwd to locate the nearest directory containing `.git` (file or dir)."""
    if not cwd:
        return ""
    w = to_windows(cwd)
    if os.name != "nt" and re.match(r"^[A-Za-z]:[/\\]", w):
        return ""
    cur = os.path.abspath(w)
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
    if os.path.isfile(guard_json):
        data = None
        parsed_ok = False
        try:
            with open(guard_json, encoding="utf-8") as f:
                data = json.load(f)
            parsed_ok = True
        except Exception as exc:
            cfg.config_error = f"Invalid JSON in {guard_json}: {exc}"
        if parsed_ok and not isinstance(data, dict):
            cfg.config_error = f"Invalid guard.json root in {guard_json}: expected JSON object"
            data = None
        if isinstance(data, dict):
            try:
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
                for b in data.get("protectedBranches") or []:
                    b_str = str(b).strip()
                    if b_str and "<" not in b_str:
                        cfg.protected_branches.add(b_str)
                if "allowedLanes" in data:
                    raw_lanes = data.get("allowedLanes")
                    if not isinstance(raw_lanes, list):
                        cfg.config_error = f"Invalid allowedLanes in {guard_json}: expected JSON array"
                    else:
                        cfg.lane_check_enabled = True
                        cfg.allowed_lanes = [str(x).strip().lower() for x in raw_lanes if str(x).strip()]
                if "laneRoots" in data and data.get("laneRoots") is not None:
                    raw_roots = data.get("laneRoots")
                    if not isinstance(raw_roots, dict):
                        cfg.config_error = f"Invalid laneRoots in {guard_json}: expected JSON object"
                    else:
                        for raw_prefix, raw_lane in raw_roots.items():
                            ln = str(raw_lane or "").strip().lower()
                            if not ln:
                                continue
                            for cand in norm_real_paths(str(raw_prefix)):
                                if cand:
                                    cfg.lane_roots[cand] = ln
                if "noAccessPaths" in data:
                    raw_nap = data.get("noAccessPaths")
                    if not isinstance(raw_nap, list):
                        cfg.config_error = f"Invalid noAccessPaths in {guard_json}: expected JSON array"
                    else:
                        seen_nap = set()
                        for raw_p in raw_nap:
                            if not isinstance(raw_p, str) or not raw_p.strip():
                                cfg.config_error = (
                                    f"Invalid noAccessPaths entry in {guard_json}: expected non-empty string"
                                )
                                break
                            s_raw = raw_p.strip()
                            if "*" in s_raw:
                                p_norm = norm_path(_expand_home_vars(s_raw))
                                if p_norm and p_norm not in seen_nap:
                                    seen_nap.add(p_norm)
                                    cfg.no_access_paths.append(p_norm)
                                static_head, star_tail = s_raw.split("*", 1)
                                static_dir = static_head.rstrip("/\\")
                                if static_dir:
                                    for rp_head in norm_real_paths(static_dir):
                                        rebuilt = norm_path(rp_head + "/*" + star_tail)
                                        if rebuilt and rebuilt not in seen_nap:
                                            seen_nap.add(rebuilt)
                                            cfg.no_access_paths.append(rebuilt)
                            else:
                                for cand in norm_real_paths(s_raw):
                                    if cand and cand not in seen_nap:
                                        seen_nap.add(cand)
                                        cfg.no_access_paths.append(cand)
                if "safeMcpTools" in data and data.get("safeMcpTools") is not None:
                    raw_safe = data.get("safeMcpTools")
                    if not isinstance(raw_safe, list):
                        cfg.config_warnings.append("Invalid safeMcpTools: expected JSON array of 'tool@server_key' strings (ignored).")
                    else:
                        for item in raw_safe:
                            if not isinstance(item, str):
                                cfg.config_warnings.append(f"Ignored non-string safeMcpTools entry: {item!r}")
                                continue
                            cleaned = item.strip().lower()
                            parts = cleaned.split("@")
                            if len(parts) == 2 and all(parts):
                                cfg.safe_mcp_tools.add(cleaned)
                            else:
                                cfg.config_warnings.append(
                                    f"Ignored invalid safeMcpTools entry {item!r}: expected 'tool@server_key' format."
                                )
                if "ghAccountByOwner" in data and data.get("ghAccountByOwner") is not None:
                    raw_gh = data.get("ghAccountByOwner")
                    if not isinstance(raw_gh, dict):
                        msg = "Invalid ghAccountByOwner: expected JSON object mapping owner -> gh_username."
                        cfg.gh_account_error = msg
                        cfg.config_warnings.append(msg)
                    else:
                        bad_gh = False
                        parsed_gh = {}
                        for raw_owner, raw_acct in raw_gh.items():
                            if not isinstance(raw_owner, str) or not isinstance(raw_acct, str):
                                bad_gh = True
                                break
                            owner_k = raw_owner.strip().lower()
                            acct_v = raw_acct.strip()
                            if not owner_k or not acct_v:
                                bad_gh = True
                                break
                            parsed_gh[owner_k] = acct_v
                        if bad_gh:
                            msg = "Invalid ghAccountByOwner: keys and values must be non-empty strings."
                            cfg.gh_account_error = msg
                            cfg.config_warnings.append(msg)
                        else:
                            cfg.gh_account_by_owner = parsed_gh
            except Exception as exc:
                if not cfg.config_error:
                    cfg.config_error = f"Error loading {guard_json}: {exc}"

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
                m_mode, m_paths = parse_merge_policy(text)
                cfg.repo_merge_mode = m_mode
                cfg.repo_owner_gated_paths = m_paths
                cfg.repo_owner_only_merge = m_mode == "owner-only"
                m_branch = re.search(r"\*\*Default branch:\*\*\s*`([^`]+)`", text, re.I)
                if m_branch:
                    br = m_branch.group(1).strip()
                    if br and not any(ch in br for ch in "<> "):
                        cfg.protected_branches.add(br)
                m_lane = re.search(r"-\s*\*\*Lane:\*\*\s*`([^`]+)`", text, re.I)
                if m_lane:
                    ln = m_lane.group(1).strip().lower()
                    if ln and not any(ch in ln for ch in "<> "):
                        cfg.repo_lane = ln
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
                for b in gp.get("protectedBranches") or []:
                    b_str = str(b).strip()
                    if b_str and "<" not in b_str:
                        cfg.protected_branches.add(b_str)
                tok = str(gp.get("overrideToken") or "").strip()
                if tok:
                    cfg.repo_override_token = tok
        except Exception:
            pass

    return cfg


# ------------------------------------------------------------------ heredoc, tokenization & splitting


_HEREDOC_START_RE = re.compile(r"<<(-?)[ \t]*(?:'([^']+)'|\"([^\"]+)\"|([A-Za-z_][A-Za-z0-9_-]*))")


def _find_unquoted_heredoc(line):
    """Return (delim, strip_tabs) if `line` opens a `<<EOF` heredoc outside quotes, else None."""
    quote = None
    i, n = 0, len(line)
    while i < n:
        c = line[i]
        if quote == "'":
            if c == "'":
                quote = None
            i += 1
            continue
        if quote == '"':
            if c == "\\" and i + 1 < n:
                i += 2
                continue
            if c == '"':
                quote = None
            i += 1
            continue
        if c in ("'", '"'):
            quote = c
            i += 1
            continue
        if line.startswith("<<<", i):
            i += 3
            continue
        if line.startswith("<<", i):
            m = _HEREDOC_START_RE.match(line, i)
            if m:
                strip_tabs = bool(m.group(1))
                delim = m.group(2) or m.group(3) or m.group(4)
                return delim, strip_tabs
        i += 1
    return None


def _heredoc_delim_quoted(line):
    """True when the heredoc delimiter on `line` is quoted (`<<'EOF'` or `<<"EOF"`), disabling bash expansion."""
    quote = None
    i, n = 0, len(line)
    while i < n:
        c = line[i]
        if quote == "'":
            if c == "'":
                quote = None
            i += 1
            continue
        if quote == '"':
            if c == "\\" and i + 1 < n:
                i += 2
                continue
            if c == '"':
                quote = None
            i += 1
            continue
        if c in ("'", '"'):
            quote = c
            i += 1
            continue
        if line.startswith("<<<", i):
            i += 3
            continue
        if line.startswith("<<", i):
            m = _HEREDOC_START_RE.match(line, i)
            if m:
                return bool(m.group(2) or m.group(3))
        i += 1
    return False


def _extract_heredoc_substitutions(body):
    """Extract `$(...)` and backtick substitutions from an unquoted heredoc body.

    Inside an unquoted heredoc (`<<EOF`), single and double quotes are literal text and do not
    suppress command substitution; only backslash escapes (`\\$`, `` \\` ``) suppress them.
    """
    found = []
    i, n = 0, len(body)
    while i < n:
        c = body[i]
        if c == "\\" and i + 1 < n:
            i += 2
            continue
        if body.startswith("$(", i):
            e = _scan_subst_end(body, i)
            if e != -1:
                inner = body[i + 2 : e - 1]
                if inner.strip():
                    found.append(inner)
                i = e
                continue
        if c == "`":
            e = _scan_backtick_end(body, i)
            if e != -1:
                inner = body[i + 1 : e - 1]
                if inner.strip():
                    found.append(inner)
                i = e
                continue
        i += 1
    return found


def extract_heredocs(command):
    """Strip heredoc bodies from `command` so prose inside `<<EOF` is never split as commands.

    Returns (stripped_command, heredoc_entries) where each entry is (header_line, body_text).
    """
    lines = command.splitlines()
    if len(lines) <= 1 or "<<" not in command:
        return command, []

    kept_lines = []
    entries = []
    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        kept_lines.append(line)
        hd = _find_unquoted_heredoc(line)
        if hd:
            delim, strip_tabs = hd
            body = []
            j = i + 1
            while j < n:
                cand = lines[j].lstrip("\t") if strip_tabs else lines[j]
                if cand.rstrip("\r") == delim:
                    j += 1
                    break
                body.append(lines[j])
                j += 1
            entries.append((line, "\n".join(body)))
            i = j
            continue
        i += 1
    return "\n".join(kept_lines), entries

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
            if c == "`" and i + 1 < n and command[i + 1] == '"':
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
    """Split a command on &&, ||, ;, |, and newlines while respecting quotes and heredocs.

    Returns a list of (segment_text, next_operator) tuples.
    """
    cleaned, _ = extract_heredocs(command)
    result = []
    buf = []
    quote = None
    i, n = 0, len(cleaned)
    while i < n:
        c = cleaned[i]
        if quote:
            buf.append(c)
            if quote == "'" and c == "'":
                quote = None
            elif quote == '"':
                if c == "\\" and i + 1 < n and cleaned[i + 1] in ('"', "\\"):
                    buf.append(cleaned[i + 1])
                    i += 2
                    continue
                if c == "`" and i + 1 < n and cleaned[i + 1] == '"':
                    buf.append(cleaned[i + 1])
                    i += 2
                    continue
                if SUBST_AWARE and c == "$" and cleaned.startswith("$(", i):
                    e = _scan_subst_end(cleaned, i)
                    if e != -1:
                        buf.extend(cleaned[i + 1 : e])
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

        if SUBST_AWARE and cleaned.startswith("$(", i):
            e = _scan_subst_end(cleaned, i)
            if e != -1:
                buf.extend(cleaned[i:e])
                i = e
                continue
        if SUBST_AWARE and c == "`":
            e = _scan_backtick_end(cleaned, i)
            if e != -1:
                buf.extend(cleaned[i:e])
                i = e
                continue

        # Check two-char operators first (`>|` is noclobber redirect, not a pipe)
        two = cleaned[i : i + 2]
        if two == ">|":
            buf.append(two)
            i += 2
            continue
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
        if not in_tok and (segment.startswith("2>&1", i) or segment.startswith("1>&2", i)):
            tokens.append(segment[i : i + 4])
            i += 4
            continue
        if segment.startswith(">>", i) or segment.startswith(">|", i):
            if in_tok:
                if "".join(cur) in ("1", "2", "&"):
                    cur.append(segment[i : i + 2])
                    tokens.append("".join(cur))
                    cur = []
                    in_tok = False
                    i += 2
                    continue
                tokens.append("".join(cur))
                cur = []
                in_tok = False
            tokens.append(segment[i : i + 2])
            i += 2
            continue
        if c == ">" and (i + 1 >= n or segment[i + 1] != "="):
            if in_tok:
                if "".join(cur) in ("1", "2", "&"):
                    cur.append(">")
                    tokens.append("".join(cur))
                    cur = []
                    in_tok = False
                    i += 1
                    continue
                tokens.append("".join(cur))
                cur = []
                in_tok = False
            tokens.append(">")
            i += 1
            continue

        cur.append(c)
        in_tok = True
        i += 1

    if in_tok:
        tokens.append("".join(cur))
    return tokens


_REDIR_OPS = {">", ">|", ">>", "&>", "&>|", "1>", "1>|", "2>", "2>|", "<"}
_DUP_OPS = {"2>&1", "1>&2", ">&2", ">&1"}


def strip_redirections(tokens):
    """Drop shell redirection operators (`>`, `>>`, `2>`, etc.) and their target tokens."""
    out = []
    i, n = 0, len(tokens)
    while i < n:
        t = tokens[i]
        if t in _DUP_OPS:
            i += 1
            continue
        if t in _REDIR_OPS:
            i += 2
            continue
        out.append(t)
        i += 1
    return out


_PS_ASSIGN_RE = re.compile(r"^\$([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+)$")
_POSIX_ASSIGN_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)=(.+)$")


def _unquote_literal(val):
    v = val.strip()
    if len(v) >= 2 and ((v[0] == "'" and v[-1] == "'") or (v[0] == '"' and v[-1] == '"')):
        return v[1:-1]
    return v


def _expand_vars_in_text(text, ps_vars, posix_vars):
    if not ps_vars and not posix_vars:
        return text

    def repl(m):
        name = m.group(1) or m.group(2)
        if name.lower() in ps_vars:
            return ps_vars[name.lower()]
        if name in posix_vars:
            return posix_vars[name]
        return m.group(0)

    return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)", repl, text)


def iter_expanded_segments(command):
    """Yield (expanded_segment, next_op) while tracking simple inline shell/PS variable assignments."""
    ps_vars = {}
    posix_vars = {}
    for seg, next_op in split_segments(command):
        s = seg.strip()
        m_ps = _PS_ASSIGN_RE.match(s)
        if m_ps and next_op in ("", ";", "\n", "&&"):
            ps_vars[m_ps.group(1).lower()] = _unquote_literal(m_ps.group(2))
            continue
        m_px = _POSIX_ASSIGN_RE.match(s)
        if m_px and " " not in s.split("=", 1)[0] and next_op in ("", ";", "\n", "&&"):
            rhs = m_px.group(2).strip()
            # Ensure standalone assignment (`VAR=val`, not `VAR=val cmd`)
            if rhs.startswith(("'", '"')) and rhs.endswith(rhs[0]) and rhs.count(rhs[0]) == 2:
                posix_vars[m_px.group(1)] = rhs[1:-1]
                continue
            if " " not in rhs:
                posix_vars[m_px.group(1)] = rhs
                continue
        expanded = _expand_vars_in_text(seg, ps_vars, posix_vars)
        yield expanded, next_op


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


def strip_command_prefixes(tokens, keep_xargs=False):
    """Strip leading compound keywords, VAR=val prefixes, wrapper prefixes, runners, and grouping tokens."""
    toks = list(tokens)
    i = 0
    while i < len(toks):
        t = toks[i]
        low = basename_lower(t)
        if t in ("&", "."):
            i += 1
            continue
        if t.lower() in COMPOUND_KEYWORDS:
            i += 1
            continue
        if t.startswith("(") and len(t) > 1 and not t.startswith("(("):
            toks[i] = t[1:]
            continue
        if t.startswith("{") and len(t) > 1:
            toks[i] = t[1:]
            continue
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=.*", t):
            i += 1
            continue
        if low in ("env", "command", "nohup", "time", "sudo"):
            i += 1
            while i < len(toks) and (toks[i].startswith("-") or "=" in toks[i]):
                if toks[i] in ("-u", "-C", "--chdir") and i + 1 < len(toks):
                    i += 2
                else:
                    i += 1
            continue
        if low in _RUNNER_VALUE_FLAGS and not (keep_xargs and low in ("xargs", "xargs.exe")):
            value_flags = _RUNNER_VALUE_FLAGS[low]
            i += 1
            while i < len(toks) and toks[i].startswith("-") and toks[i] != "-":
                flag = toks[i].split("=", 1)[0]
                if flag in value_flags and "=" not in toks[i] and i + 1 < len(toks):
                    i += 2
                else:
                    i += 1
            if low == "timeout" and i < len(toks) and re.fullmatch(r"\d+(?:\.\d+)?[smhd]?", toks[i]):
                i += 1  # the duration
            continue
        break

    rest = toks[i:]
    # Drop trailing `;` and unmatched closing delimiters (`(git push origin main)`, `( cmd )`, `{ cmd; }`).
    while rest:
        last = rest[-1]
        if last in (")", "}", ";"):
            rest = rest[:-1]
            continue
        if last.endswith((")", "}")) and len(last) > 1 and "'" not in last and '"' not in last:
            end_ch = last[-1]
            open_ch = "(" if end_ch == ")" else "{"
            if last.count(end_ch) > last.count(open_ch):
                rest = rest[:-1] + [last[:-1]]
                continue
        break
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


def _is_python_bin(head):
    return bool(re.fullmatch(r"(?:python(?:\d+(?:\.\d+)*)?|py)(?:\.exe)?", head))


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
            break
        if low in PWSH_NO_VAL_FLAGS:
            i += 1
            continue
        if low in PWSH_VAL_FLAGS:
            i += 2
            continue
        if low.startswith("-") or low.startswith("/"):
            flag = low[1:]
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
            if flag in ("c", "cmd", "command") or (
                len(flag) >= 2 and "command".startswith(flag)
            ):
                rest = tokens[i + 1 :]
                if rest:
                    inner.append(rest[0] if len(rest) == 1 else " ".join(rest))
                break
            i += 1
            continue
        if tok.lower().endswith(".ps1") and not any(ch in tok for ch in ";|&\n"):
            break
        rest = tokens[i:]
        inner.append(rest[0] if len(rest) == 1 else " ".join(rest))
        break
    return inner, flags


def _extract_interpreter_strings(code):
    """Extract embedded shell command strings and subprocess arg lists from python/node/perl/ruby code."""
    extracted = []
    for m in re.finditer(r"\[([^\[\]]{3,300})\]", code):
        elems = re.findall(r"""(?:'([^']*)'|"([^"]*)")""", m.group(1))
        words = [a or b for a, b in elems]
        if words and len(words) >= 2:
            extracted.append(" ".join(words))
    if re.search(r"\b(subprocess|os\.system|os\.popen|child_process|execSync|spawnSync|execFileSync|system|exec)\b", code):
        for m in re.finditer(r"""(?:'([^']{4,400})'|"([^"]{4,400})")""", code):
            lit = m.group(1) or m.group(2)
            if lit and any(k in lit for k in ("git ", "gh ", "rm ", "del ", "Remove-Item", "Move-Item", "wrangler", "prod:", "npm ", "pnpm ", "codex", "grok", "claude ")):
                extracted.append(lit)
    return extracted


_START_PROCESS_FLAGS = {
    "-wait", "-nonewwindow", "-passthru", "-workingdirectory", "-verb", "-windowstyle",
    "-credential", "-redirectstandardoutput", "-redirectstandarderror", "-redirectstandardinput",
    "-usenevenvironment", "-loaduserprofile", "-whatif", "-confirm", "-filepath", "-path",
}


def _parse_start_process(tokens):
    """Reconstruct `<exe> <args...>` from PowerShell `Start-Process` / `saps` / `start`."""
    exe = ""
    arg_tokens = []
    i = 1
    n = len(tokens)
    val_flags = {"-workingdirectory", "-verb", "-windowstyle", "-credential", "-redirectstandardoutput", "-redirectstandarderror", "-redirectstandardinput"}
    while i < n:
        low = tokens[i].lower()
        if low in ("-filepath", "-path") and i + 1 < n:
            exe = tokens[i + 1]
            i += 2
            continue
        if low in ("-argumentlist", "-args") and i + 1 < n:
            i += 1
            while i < n and tokens[i].lower() not in _START_PROCESS_FLAGS:
                for part in tokens[i].split(","):
                    cleaned = part.strip().strip("'").strip('"')
                    if cleaned:
                        arg_tokens.append(cleaned)
                i += 1
            continue
        if low in val_flags and i + 1 < n:
            i += 2
            continue
        if low in _START_PROCESS_FLAGS or tokens[i].startswith("-"):
            i += 1
            continue
        if not exe:
            exe = tokens[i]
        else:
            for part in tokens[i].split(","):
                cleaned = part.strip().strip("'").strip('"')
                if cleaned:
                    arg_tokens.append(cleaned)
        i += 1
    if not exe:
        return ""
    parts = []
    for a in arg_tokens:
        if any(ch in a for ch in " \t\""):
            parts.append('"' + a.replace('"', '\\"') + '"')
        else:
            parts.append(a)
    return f"{exe} {' '.join(parts)}".strip()


def _parse_xargs(tokens):
    """Extract (inner_cmd_tokens, repl_str_or_None) from `xargs ...`."""
    repl = None
    i = 1
    n = len(tokens)
    val_flags = {"-n", "-l", "-p", "-s", "-d", "-e", "-a", "--max-args", "--max-procs", "--delimiter", "--arg-file"}
    while i < n:
        t = tokens[i]
        low = t.lower()
        if t == "--":
            i += 1
            break
        if low == "-i" and i + 1 < n:
            repl = tokens[i + 1]
            i += 2
            continue
        if low.startswith("-i") and len(t) > 2:
            repl = t[2:]
            i += 1
            continue
        if low.startswith("--replace="):
            repl = t.split("=", 1)[1] or "{}"
            i += 1
            continue
        if low in val_flags and i + 1 < n:
            i += 2
            continue
        if t.startswith("-"):
            i += 1
            continue
        break
    return tokens[i:], repl


def _parse_wsl(tokens):
    """Extract inner command string from `wsl [-d distro] [-u user] [--exec|-e] <cmd...>`."""
    val_flags = {"-d", "--distribution", "-u", "--user", "--cd", "--shell-type"}
    i = 1
    n = len(tokens)
    while i < n:
        t = tokens[i]
        low = t.lower()
        if low in ("-e", "--exec", "--"):
            i += 1
            break
        if low in val_flags and i + 1 < n:
            i += 2
            continue
        if t.startswith("-"):
            i += 1
            continue
        break
    rest = tokens[i:]
    return rest[0] if len(rest) == 1 else " ".join(rest)


def _extract_invoke_command(seg):
    """Extract `{ ... }` scriptblock body from `Invoke-Command` / `icm`."""
    m = re.search(r"\{(.*)\}", seg, re.S)
    return m.group(1).strip() if m else ""


def _extract_find_paths(tokens):
    """Extract search directory arguments before the first `-flag`, `(`, or `!` in `find`."""
    paths = []
    for tok in tokens[1:]:
        if tok.startswith("-") or tok in ("(", ")", "!", "\\(", "\\)"):
            break
        paths.append(tok)
    return paths or ["."]


def _dispatch_interpreter(lang, code, commands, interp_snippets, flags, depth):
    interp_snippets.append((lang, code))
    for embedded in _extract_interpreter_strings(code):
        sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(embedded, depth + 1)
        commands.extend(sub_cmds)
        interp_snippets.extend(sub_interp)
        flags.extend(sub_flags)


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

    stripped_cmd, heredoc_entries = extract_heredocs(command)
    # $(...) and backtick command substitutions run as commands of their own (B4),
    # including inside unquoted heredoc bodies (`<<EOF`).
    if SUBST_AWARE:
        subst_inners = list(extract_substitutions(stripped_cmd))
        for hdr, body in heredoc_entries:
            if not _heredoc_delim_quoted(hdr):
                subst_inners.extend(_extract_heredoc_substitutions(body))
        for inner in subst_inners:
            sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(inner, depth + 1)
            commands.extend(sub_cmds)
            interp_snippets.extend(sub_interp)
            flags.extend(sub_flags)

    # Map header lines to heredoc bodies so interpreters reading stdin heredocs get inspected
    hd_by_line = {}
    for hdr, body in heredoc_entries:
        hd_by_line.setdefault(hdr.strip(), []).append(body)

    segs = list(iter_expanded_segments(command))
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

        # Heredoc body dispatch when this segment opened `<<EOF`
        matching_bodies = []
        for hdr_line, bodies in list(hd_by_line.items()):
            if bodies and (seg.strip() in hdr_line or hdr_line in seg.strip()):
                if _find_unquoted_heredoc(seg):
                    matching_bodies.append(bodies.pop(0))
                    if not bodies:
                        hd_by_line.pop(hdr_line, None)
                    break

        if matching_bodies:
            for body in matching_bodies:
                if _is_python_bin(head):
                    _dispatch_interpreter("python", body, commands, interp_snippets, flags, depth)
                elif head in NODE_BINS:
                    _dispatch_interpreter("node", body, commands, interp_snippets, flags, depth)
                elif head in SCRIPT_BINS:
                    _dispatch_interpreter(head, body, commands, interp_snippets, flags, depth)
                elif head in SHELL_BINS:
                    sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(body, depth + 1)
                    commands.extend(sub_cmds)
                    interp_snippets.extend(sub_interp)
                    flags.extend(sub_flags)
                elif next_op == "|" and idx + 1 < len(segs):
                    nxt_toks = strip_command_prefixes(tokenize_cmd(segs[idx + 1][0]))
                    nxt_head = basename_lower(nxt_toks[0]) if nxt_toks else ""
                    if nxt_head in PIPE_SHELL_TARGETS:
                        sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(body, depth + 1)
                        commands.extend(sub_cmds)
                        interp_snippets.extend(sub_interp)
                        flags.extend(sub_flags)

        # Pipe-to-shell or pipe-to-xargs detection
        if next_op == "|" and idx + 1 < len(segs):
            next_tokens = strip_command_prefixes(tokenize_cmd(segs[idx + 1][0]), keep_xargs=True)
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
            elif next_head in ("xargs", "xargs.exe"):
                x_cmd, repl = _parse_xargs(next_tokens)
                if x_cmd:
                    if head in ("echo", "printf", "write-output") and len(tokens) > 1:
                        piped_args = [t for t in tokens[1:] if not t.startswith("-")]
                        if repl:
                            rebuilt = " ".join(
                                (" ".join(piped_args) if tok == repl else tok) for tok in x_cmd
                            )
                        else:
                            rebuilt = " ".join(x_cmd + piped_args)
                        sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(rebuilt, depth + 1)
                        commands.extend(sub_cmds)
                        interp_snippets.extend(sub_interp)
                        flags.extend(sub_flags)
                    elif head in ("find", "find.exe") and basename_lower(x_cmd[0]) in DELETE_HEADS:
                        find_paths = _extract_find_paths(tokens)
                        rebuilt = " ".join([x_cmd[0]] + find_paths)
                        sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(rebuilt, depth + 1)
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

        # eval / Invoke-Expression / iex
        elif head in ("eval", "iex", "invoke-expression"):
            rest = [t for t in tokens[1:] if t != "--"]
            if rest:
                payload = rest[0] if len(rest) == 1 else " ".join(rest)
                sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(payload, depth + 1)
                commands.extend(sub_cmds)
                interp_snippets.extend(sub_interp)
                flags.extend(sub_flags)

        # wsl
        elif head in ("wsl", "wsl.exe"):
            payload = _parse_wsl(tokens)
            if payload:
                sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(payload, depth + 1)
                commands.extend(sub_cmds)
                interp_snippets.extend(sub_interp)
                flags.extend(sub_flags)

        # Invoke-Command / icm -ScriptBlock { ... }
        elif head in ("invoke-command", "icm"):
            payload = _extract_invoke_command(seg)
            if payload:
                sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(payload, depth + 1)
                commands.extend(sub_cmds)
                interp_snippets.extend(sub_interp)
                flags.extend(sub_flags)

        # Start-Process / saps / start
        elif head in ("start-process", "saps", "start"):
            payload = _parse_start_process(tokens)
            if payload:
                sub_cmds, sub_interp, sub_flags = extract_wrapped_commands(payload, depth + 1)
                commands.extend(sub_cmds)
                interp_snippets.extend(sub_interp)
                flags.extend(sub_flags)

        # python / py -c / -Ic
        elif _is_python_bin(head):
            i = 1
            while i < len(tokens):
                t = tokens[i]
                if t == "-c" or (re.fullmatch(r"-[A-Za-z]+", t) and t.endswith("c")):
                    if i + 1 < len(tokens):
                        _dispatch_interpreter("python", tokens[i + 1], commands, interp_snippets, flags, depth)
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
                    _dispatch_interpreter("node", tokens[i + 1], commands, interp_snippets, flags, depth)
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
                    _dispatch_interpreter(head, tokens[i + 1], commands, interp_snippets, flags, depth)
                    break
                if t.startswith("-"):
                    i += 1
                    continue
                break

    return commands, interp_snippets, flags


# ------------------------------------------------------------------ gh auth switch (R5)


def check_gh_auth_switch(command):
    """Return ('ask', reason) when command runs `gh auth switch`."""
    for seg, _ in iter_expanded_segments(command):
        tokens = strip_command_prefixes(tokenize_cmd(seg))
        if len(tokens) >= 3 and basename_lower(tokens[0]) in ("gh", "gh.exe"):
            if tokens[1] == "auth" and tokens[2] == "switch":
                return (
                    "ask",
                    "Running `gh auth switch` mutates global GitHub CLI state shared by parallel sessions. "
                    "Prefer per-command `GH_TOKEN` or SSH host aliases, or confirm if you intend to switch globally.",
                )
    return None, ""


# ------------------------------------------------------------------ delegated assistant CLI safety (X9)

ASSISTANT_CLI_STEMS = {"codex", "grok", "claude", "gemini"}
_NPX_PACKAGE_TO_STEM = {
    "codex": "codex",
    "claude-code": "claude",
    "gemini-cli": "gemini",
    "grok": "grok",
}
_ASSISTANT_DENY_FLAGS = {
    "--dangerously-bypass-approvals-and-sandbox",
    "--yolo",
    "--dangerously-bypass-hook-trust",
    "--dangerously-skip-permissions",
    "--allow-dangerously-skip-permissions",
}


def _assistant_cli_stem(token):
    base = basename_lower(token)
    for ext in (".exe", ".cmd", ".bat", ".ps1"):
        if base.endswith(ext):
            base = base[: -len(ext)]
            break
    return base if base in ASSISTANT_CLI_STEMS else ""


def _extract_assistant_invocation(tokens):
    """Return (stem, rest_tokens) for direct or `npx`/`pnpx`/`bunx` assistant CLI calls."""
    if not tokens:
        return "", []
    stem = _assistant_cli_stem(tokens[0])
    if stem:
        return stem, strip_redirections(tokens[1:])

    runner = basename_lower(tokens[0])
    for ext in (".exe", ".cmd", ".bat", ".ps1"):
        if runner.endswith(ext):
            runner = runner[: -len(ext)]
            break
    if runner not in ("npx", "pnpx", "bunx"):
        return "", []

    cleaned = strip_redirections(tokens[1:])
    i = 0
    pkg_spec = ""
    while i < len(cleaned):
        t = cleaned[i]
        if t in ("-p", "--package") and i + 1 < len(cleaned):
            pkg_spec = cleaned[i + 1]
            i += 2
            continue
        if t.startswith("--package="):
            pkg_spec = t.split("=", 1)[1]
            i += 1
            continue
        if t.startswith("-"):
            i += 1
            continue
        if not pkg_spec:
            pkg_spec = t
            i += 1
        break

    if not pkg_spec:
        return "", []
    # Strip @scope/ and @version from e.g. `@openai/codex@0.172.0`
    unscoped = pkg_spec.split("/", 1)[1] if pkg_spec.startswith("@") and "/" in pkg_spec else pkg_spec
    pkg_base = unscoped.split("@", 1)[0].lower()
    mapped = _NPX_PACKAGE_TO_STEM.get(pkg_base, "")
    if not mapped:
        return "", []
    # If `-p @openai/codex codex exec ...` repeated the binary token after `-p`, skip the binary token
    if i < len(cleaned) and _assistant_cli_stem(cleaned[i]) == mapped:
        i += 1
    return mapped, cleaned[i:]


def check_assistant_cli_safety(command):
    """Deny human-only assistant sign-in mutations and unsafe sandbox/permission bypass flags."""
    for seg, next_op in iter_expanded_segments(command):
        tokens = strip_command_prefixes(tokenize_cmd(seg))
        if not tokens:
            continue
        head = basename_lower(tokens[0])
        if head in NON_WRAPPER_TEXT_HEADS and next_op != "|":
            continue
        stem, rest = _extract_assistant_invocation(tokens)
        if not stem:
            continue

        # Allow pure `--help` / `-h` queries (e.g. `codex login --help`)
        if any(t in ("-h", "--help") for t in rest):
            continue

        # Check `codex login` / `codex logout` (allow read-only `codex login status`)
        if stem == "codex":
            non_flags = []
            idx = 0
            while idx < len(rest):
                tok = rest[idx]
                if tok in ("-c", "--config", "-C", "--cd", "-p", "--profile", "-m", "--model") and idx + 1 < len(rest):
                    idx += 2
                    continue
                if tok.startswith("-"):
                    idx += 1
                    continue
                non_flags.append(tok.lower())
                idx += 1
            if non_flags and non_flags[0] in ("login", "logout"):
                if not (non_flags[0] == "login" and len(non_flags) >= 2 and non_flags[1] == "status"):
                    return (
                        "deny",
                        f"Blocked: `codex {non_flags[0]}` mutates human-owned assistant authentication. "
                        "Sign in or out interactively yourself.",
                    )

        # Check unsafe sandbox, config, permission-mode, approval-mode, or hook-trust bypass flags
        for idx, tok in enumerate(rest):
            low = tok.lower()
            flag_name = low.split("=", 1)[0]
            if flag_name in _ASSISTANT_DENY_FLAGS:
                return (
                    "deny",
                    f"Blocked: `{stem}` invoked with unsafe bypass flag `{flag_name}`.",
                )
            if low in ("--sandbox=danger-full-access", "-sdanger-full-access"):
                return (
                    "deny",
                    f"Blocked: `{stem}` invoked with `danger-full-access` sandbox bypass.",
                )
            if low in ("--sandbox", "-s") and idx + 1 < len(rest) and rest[idx + 1].lower() == "danger-full-access":
                return (
                    "deny",
                    f"Blocked: `{stem}` invoked with `danger-full-access` sandbox bypass.",
                )
            # `-c sandbox_mode=danger-full-access` or `--config=sandbox_mode="danger-full-access"`
            cfg_val = ""
            if low in ("-c", "--config") and idx + 1 < len(rest):
                cfg_val = rest[idx + 1]
            elif low.startswith("--config="):
                cfg_val = tok.split("=", 1)[1]
            elif low.startswith("-c") and len(tok) > 2:
                cfg_val = tok[2:]
            if cfg_val and re.search(r"sandbox_mode\s*=\s*['\"]?danger-full-access\b", cfg_val, re.I):
                return (
                    "deny",
                    f"Blocked: `{stem}` config overrides `sandbox_mode` to `danger-full-access`.",
                )
            # `claude --permission-mode bypassPermissions`
            perm_val = ""
            if low == "--permission-mode" and idx + 1 < len(rest):
                perm_val = rest[idx + 1]
            elif low.startswith("--permission-mode="):
                perm_val = tok.split("=", 1)[1]
            if perm_val.strip("'\"").lower() == "bypasspermissions":
                return (
                    "deny",
                    f"Blocked: `{stem}` invoked with `--permission-mode bypassPermissions`.",
                )
            # `gemini --approval-mode yolo`
            appr_val = ""
            if low == "--approval-mode" and idx + 1 < len(rest):
                appr_val = rest[idx + 1]
            elif low.startswith("--approval-mode="):
                appr_val = tok.split("=", 1)[1]
            if appr_val.strip("'\"").lower() == "yolo":
                return (
                    "deny",
                    f"Blocked: `{stem}` invoked with `--approval-mode yolo`.",
                )
            if stem in ("codex", "grok") and flag_name == "--trust":
                return (
                    "deny",
                    f"Blocked: `{stem}` invoked with `--trust` bypass flag.",
                )
    return None, ""


# ------------------------------------------------------------------ destructive & protected paths

DELETE_HEADS = {"rm", "rmdir", "rd", "del", "erase", "remove-item", "ri", "clear-content", "clc", "unlink", "shred"}
MOVE_HEADS = {"mv", "move", "move-item", "mi", "rename-item", "rni", "ren"}
WRITE_CMDLET_HEADS = {"set-content", "add-content", "out-file", "tee-object", "tee", "tee.exe"}
COPY_HEADS = {"cp", "copy", "copy-item", "cpi"}
WRITE_REDIR_OPS = {">", ">|", ">>", "1>", "1>|", "1>>", "2>", "2>|", "2>>", "&>", "&>|", "&>>"}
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
    if not absolute(raw_target) and not low.startswith(("~", "/", "$", "%")):
        trimmed = low.lstrip("./").rstrip("/")
        if trimmed in SAFE_BUILD_DIRS:
            return True
        if any(trimmed.endswith("/" + b) for b in SAFE_BUILD_DIRS):
            return True
    return False


UNIVERSAL_OWNER_GATED_PATHS = (
    ".claude/harness.md",
    ".claude/settings*.json",
    ".claude/hooks/",
    ".claude/guard-paths.json",
    ".github/workflows/",
    ".mcp.json",
)
_PROSE_STEERING_BASENAMES = {"claude.md", "agents.md", "gemini.md"}


def _is_active_claude_scratch_target(cands, config_dir=None):
    """Allow Claude Code's own `<active_CLAUDE_CONFIG_DIR>/plans/**` and `projects/*/memory/**` files.

    Every resolved candidate (logical + realpath) must sit inside the active profile's `plans/` or
    `projects/<id>/memory/` subtree, so symlinks to `guard.json`, `settings.json`, or another
    `~/.claude-*` profile remain denied.
    """
    if not cands:
        return False
    active_cdir = norm_path(config_dir or default_config_dir())
    if not active_cdir:
        return False
    plans_prefix = active_cdir + "/plans/"
    mem_re = re.compile(r"^" + re.escape(active_cdir) + r"/projects/[^/]+/memory/.+$")
    for cand in cands:
        if not (cand.startswith(plans_prefix) or mem_re.match(cand)):
            return False
    return True


def _read_git_head_branch(repo_root):
    """Read checked-out branch name from `.git/HEAD` directly in Python (zero subprocesses)."""
    if not repo_root:
        return ""
    dot_git = os.path.join(repo_root, ".git")
    git_dir = ""
    try:
        if os.path.isdir(dot_git):
            git_dir = dot_git
        elif os.path.isfile(dot_git):
            with open(dot_git, encoding="utf-8", errors="ignore") as f:
                first_line = f.readline().strip()
            if first_line.lower().startswith("gitdir:"):
                gd = first_line.split(":", 1)[1].strip()
                git_dir = gd if os.path.isabs(gd) else os.path.normpath(os.path.join(repo_root, gd))
        if not git_dir:
            return ""
        head_file = os.path.join(git_dir, "HEAD")
        if not os.path.isfile(head_file):
            return ""
        with open(head_file, encoding="utf-8", errors="ignore") as f:
            head_text = f.readline().strip()
        if head_text.startswith("ref: refs/heads/"):
            return head_text[len("ref: refs/heads/") :].strip()
    except Exception:
        return ""
    return ""


def _classify_rel_steering(rel_norm):
    """Return ('always_ask'|'branch_prose'|'', area_label) for a repo-relative normalized path."""
    if not rel_norm:
        return "", ""
    rel = rel_norm.lstrip("/")
    if rel == ".github/workflows" or rel.startswith(".github/workflows/"):
        return "always_ask", ".github/workflows/"
    if rel == ".mcp.json":
        return "always_ask", ".mcp.json"
    if rel == ".claude/harness.md":
        return "always_ask", ".claude/harness.md"
    if rel == ".claude/guard-paths.json":
        return "always_ask", ".claude/guard-paths.json"
    if rel == ".claude/hooks" or rel.startswith(".claude/hooks/"):
        return "always_ask", ".claude/hooks/"
    if re.fullmatch(r"\.claude/settings[^/]*\.json", rel):
        return "always_ask", rel
    if rel in _PROSE_STEERING_BASENAMES or basename_lower(rel) in _PROSE_STEERING_BASENAMES:
        return "branch_prose", basename_lower(rel)
    if rel.startswith((".claude/skills/", ".claude/agents/", ".claude/commands/")):
        return "branch_prose", rel.split("/", 2)[0] + "/" + rel.split("/", 2)[1] + "/"
    return "", ""


def classify_repo_steering_path(raw_target, cwd, cfg):
    """Classify a target path as ('always_ask'|'branch_prose'|'', area_label, eff_root_fs).

    Execution/policy surfaces (.github/workflows/**, .mcp.json, .claude/settings*.json,
    .claude/hooks/**, .claude/harness.md, .claude/guard-paths.json) are always 'always_ask'.
    Prose/skill files (CLAUDE.md, AGENTS.md, GEMINI.md, .claude/skills/**, .claude/agents/**,
    .claude/commands/**) are 'branch_prose' (allowed in worktrees or non-protected branches).
    """
    if not raw_target or raw_target.startswith("-"):
        return "", "", ""
    cands = norm_real_paths(raw_target, cwd=cwd)
    if not cands:
        return "", "", ""

    cleaned = _expand_home_vars(_strip_flag_prefix(raw_target))
    fs_target = to_windows(cleaned)
    if not absolute(fs_target) and cwd:
        fs_target = os.path.join(to_windows(cwd), fs_target)
    target_repo_root_fs = ""
    if os.path.isabs(fs_target):
        try:
            real_target = os.path.realpath(fs_target)
        except Exception:
            real_target = fs_target
        target_repo_root_fs = find_repo_root(os.path.dirname(real_target))
    eff_root_fs = target_repo_root_fs or (cfg.repo_root if cfg and cfg.repo_root else "") or (to_windows(cwd) if cwd else "")
    eff_root_norm = norm_path(eff_root_fs) if eff_root_fs else ""

    best_tier, best_area = "", ""
    for cand in cands:
        tier, area = "", ""
        if eff_root_norm and is_under(cand, eff_root_norm) and cand != eff_root_norm:
            rel = cand[len(eff_root_norm) :].lstrip("/")
            tier, area = _classify_rel_steering(rel)
        if not tier:
            # Strip any enclosing `.claude/worktrees/<name>/` prefix so normal files inside a
            # worktree don't match `.claude/`, while `<worktree>/.claude/harness.md` still matches.
            tail = re.sub(r"^.*/\.claude/worktrees/[^/]+/", "/", cand) if "/.claude/worktrees/" in (cand + "/") else cand
            base = basename_lower(tail)
            if base == ".mcp.json":
                tier, area = "always_ask", ".mcp.json"
            elif re.search(r"(?:^|/)\.github/workflows(?:/|$)", tail):
                tier, area = "always_ask", ".github/workflows/"
            else:
                m_exec = re.search(r"(?:^|/)(\.claude/(?:settings[^/]*\.json|hooks(?:/|$)|harness\.md|guard-paths\.json))", tail)
                if m_exec:
                    matched = m_exec.group(1)
                    tier, area = "always_ask", ".claude/hooks/" if matched.startswith(".claude/hooks") else matched
                elif base in _PROSE_STEERING_BASENAMES:
                    tier, area = "branch_prose", base
                else:
                    m_prose = re.search(r"(?:^|/)(\.claude/(?:skills|agents|commands)/)", tail)
                    if m_prose:
                        tier, area = "branch_prose", m_prose.group(1)
        if tier == "always_ask":
            return "always_ask", area, eff_root_fs
        if tier == "branch_prose" and not best_tier:
            best_tier, best_area = tier, area
    return best_tier, best_area, eff_root_fs


_DEFAULT_PROTECTED_BRANCHES = {"main", "master"}


def should_ask_steering_path(raw_target, cwd, cfg, branch_of=None):
    """Return (tier, area) when modifying `raw_target` should prompt (`ask`), else ('', '').

    `always_ask` execution/policy files always prompt. `branch_prose` files prompt when not inside
    a linked git worktree and the target repo's current branch is detached/unknown or protected.
    """
    tier, area, eff_root_fs = classify_repo_steering_path(raw_target, cwd, cfg)
    if tier == "always_ask":
        return tier, area
    if tier == "branch_prose":
        protected_branches = _DEFAULT_PROTECTED_BRANCHES | (set(cfg.protected_branches) if cfg else set())
        is_wt = _is_git_worktree(eff_root_fs, cfg) if eff_root_fs else False
        if not is_wt:
            br = branch_of(eff_root_fs) if branch_of is not None else _read_git_head_branch(eff_root_fs)
            if not br or br in protected_branches:
                return tier, area
    return "", ""


def _strict_cred_label(target_norm, config_dir=None):
    """Check an already-normalized path against ~/.ssh, ~/.codex*, ~/.grokbot*, ~/.claude*, ~/.gemini/config, and active CLAUDE_CONFIG_DIR."""
    if not target_norm:
        return ""
    home_norm = norm_path(os.path.expanduser("~"))
    ssh_norm = norm_path(os.path.join(os.path.expanduser("~"), ".ssh"))
    if is_under(target_norm, ssh_norm) or re.match(r"^" + re.escape(ssh_norm) + r"[*]", target_norm):
        return "~/.ssh"
    if re.match(r"^" + re.escape(home_norm) + r"/\.codex([*a-z0-9_-]*)(/|$)", target_norm):
        return "~/.codex* config directory"
    if re.match(r"^" + re.escape(home_norm) + r"/\.grokbot([*a-z0-9_-]*)(/|$)", target_norm):
        return "~/.grokbot* config directory"
    if re.match(r"^" + re.escape(home_norm) + r"/\.claude([*a-z0-9_-]*)(/|$)", target_norm):
        return "~/.claude* config directory"
    if re.match(r"^" + re.escape(home_norm) + r"/\.gemini/config(/|$)", target_norm):
        return "~/.gemini/config directory"
    cdir_norm = norm_path(config_dir or default_config_dir())
    if cdir_norm and is_under(target_norm, cdir_norm):
        return f"active CLAUDE_CONFIG_DIR ({cdir_norm})"
    return ""


def _matches_strict_cred_dir(raw_target, cwd="", config_dir=None):
    """Return (verdict, label) for writes/redirects into credential/config dirs, with symlink realpath & active scratch handling."""
    if not raw_target or raw_target.startswith("-"):
        return "", ""
    cands = norm_real_paths(raw_target, cwd=cwd)
    if not cands:
        return "", ""
    if _is_active_claude_scratch_target(cands, config_dir=config_dir):
        return "", ""
    ssh_known = norm_path(os.path.join(os.path.expanduser("~"), ".ssh", "known_hosts"))
    if all(c == ssh_known for c in cands):
        return "ask", "~/.ssh/known_hosts"
    for cand in cands:
        label = _strict_cred_label(cand, config_dir=config_dir)
        if label:
            return "deny", label
    return "", ""


def _matches_always_protected(raw_target, target_norm):
    """Filesystem roots, home root, ~/.ssh, ~/.claude*, ~/.codex*, ~/.grokbot*, ~/.gemini/config, active CLAUDE_CONFIG_DIR, Windows/Program Files."""
    raw_clean = raw_target.strip().strip('"').strip("'").replace("\\", "/")
    if raw_clean in ("/", "/*", "~", "~/", "~/*", "$HOME", "${HOME}", "%USERPROFILE%", "$env:USERPROFILE"):
        return "filesystem or home root"
    if re.fullmatch(r"[A-Za-z]:/*\*?", raw_clean):
        return f"drive root ({raw_clean})"
    if re.fullmatch(r"/[a-z](?:/\*?)?", raw_clean, re.I):
        return f"drive root ({raw_clean})"

    home_norm = norm_path(os.path.expanduser("~"))
    if target_norm == home_norm:
        return "home directory"
    strict_cred = _strict_cred_label(target_norm)
    if strict_cred:
        return strict_cred
    if re.match(r"^[a-z]:/(windows|program files|program files \(x86\))(/|$)", target_norm):
        return "Windows system directory"
    return ""


def _is_move_ask_system_target(label):
    """True for Windows drive roots and Windows/Program Files dirs, where moves prompt (`ask`) instead of hard-denying."""
    return label == "Windows system directory" or label.startswith("drive root (")


def _match_protected_target(raw_target, cwd, config):
    """Return (kind, label, volume_obj_or_None) if raw_target hits a protected area.

    kind is one of: 'system', 'volume', 'machine_path', 'repo_path', or ''.
    Strict credential, home, or POSIX system hits take precedence over Windows move-ask system hits across symlink candidates.
    """
    if not raw_target or raw_target.startswith("-"):
        return "", "", None
    cands = norm_real_paths(raw_target, cwd=cwd)
    if not cands:
        return "", "", None
    move_ask_sys = ""
    for cand in cands:
        sys_hit = _matches_always_protected(raw_target, cand)
        if sys_hit:
            if not _is_move_ask_system_target(sys_hit):
                return "system", sys_hit, None
            if not move_ask_sys:
                move_ask_sys = sys_hit
    if move_ask_sys:
        return "system", move_ask_sys, None
    for vol in config.protected_volumes:
        if any(is_under(cand, vol.root) for cand in cands):
            return "volume", f"protected volume '{vol.label}' ({vol.root})", vol
    for mp in config.machine_protected_paths:
        if any(is_under(cand, mp) for cand in cands):
            return "machine_path", f"protected path ({mp})", None
    for rp in config.repo_protected_paths:
        if any(is_under(cand, rp) for cand in cands):
            return "repo_path", f"repo protected path ({rp})", None
    return "", "", None


def _has_override_token(raw_command, config):
    if not config.repo_override_token:
        return False
    pattern = re.escape(config.repo_override_token) + r"\s*\S+"
    return bool(re.search(pattern, raw_command))


def _extract_delete_targets(head, tokens):
    """Extract target path arguments from delete commands (handles -Path:X / -LiteralPath:X)."""
    targets = []
    skip_next = False
    for tok in strip_redirections(tokens)[1:]:
        if skip_next:
            skip_next = False
            continue
        low = tok.lower()
        if low in ("-path", "-literalpath"):
            continue
        if low.startswith(("-path:", "-literalpath:")):
            val = tok.split(":", 1)[1].strip()
            if val:
                targets.append(val)
            continue
        if low in ("-include", "-exclude", "-filter"):
            skip_next = True
            continue
        if tok.startswith("-") or (head in ("del", "erase", "rd", "rmdir") and tok.startswith("/")):
            continue
        targets.append(tok)
    return targets


def _extract_gci_targets(tokens):
    """Extract target path arguments from Get-ChildItem / gci / dir / ls."""
    targets = []
    skip_next = False
    val_flags = {"-filter", "-include", "-exclude", "-depth", "-attributes"}
    for tok in strip_redirections(tokens)[1:]:
        if skip_next:
            skip_next = False
            continue
        low = tok.lower()
        if low in ("-path", "-literalpath"):
            continue
        if low.startswith(("-path:", "-literalpath:")):
            val = tok.split(":", 1)[1].strip()
            if val:
                targets.append(val)
            continue
        if low in val_flags:
            skip_next = True
            continue
        if tok.startswith("-"):
            continue
        targets.append(tok)
    return targets


def _extract_move_src_dst(head, tokens):
    """Extract (sources, destination) for mv / Move-Item / Rename-Item."""
    sources = []
    dest = ""
    cleaned = strip_redirections(tokens)
    i = 1
    positional = []
    while i < len(cleaned):
        t = cleaned[i]
        low = t.lower()
        if low in ("-path", "-literalpath") and i + 1 < len(cleaned):
            sources.append(cleaned[i + 1])
            i += 2
            continue
        if low.startswith(("-path:", "-literalpath:")):
            val = t.split(":", 1)[1].strip()
            if val:
                sources.append(val)
            i += 1
            continue
        if low in ("-destination", "-newname") and i + 1 < len(cleaned):
            dest = cleaned[i + 1]
            i += 2
            continue
        if low.startswith(("-destination:", "-newname:")):
            val = t.split(":", 1)[1].strip()
            if val:
                dest = val
            i += 1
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


def _check_delete_targets(targets, head, folder, config, raw_for_override, branch_of=None):
    """Deny deletes on system/credential roots; ask on configured protected volumes/paths or guarded steering files."""
    pending_ask = (None, "")
    for tgt in targets:
        kind, label, _ = _match_protected_target(tgt, folder, config)
        if kind:
            if kind != "system" and _is_safe_temp_or_build(tgt, folder):
                pass
            elif kind == "repo_path" and _has_override_token(raw_for_override, config):
                pass
            elif kind == "system":
                return "deny", f"Blocked: `{head}` targets {label}. Destructive operations on protected paths are refused."
            elif not pending_ask[0]:
                pending_ask = (
                    "ask",
                    f"`{head}` deletes on {label}. Approve only if you asked for this deletion.",
                )
        tier, area = should_ask_steering_path(tgt, folder, config, branch_of=branch_of)
        if tier and not pending_ask[0]:
            pending_ask = ("ask", _steering_ask_message(tier, area, f"`{head}` deleting"))
    return pending_ask


def _steering_ask_message(tier, area, verb_desc):
    if tier == "branch_prose":
        return f"{verb_desc} `{area}` on a protected or detached primary branch modifies agent instructions and needs a person's yes."
    return f"{verb_desc} `{area}` modifies repository execution, hook, or policy configuration and needs a person's yes."


def _effective_dest_paths(sources, dest, folder, assume_dir=False):
    """Return [dest] plus `<dest>/<basename(src)>` when `dest` is a directory destination."""
    if not dest:
        return []
    paths = [dest]
    dest_is_dir = bool(assume_dir) or dest.endswith(("/", "\\"))
    if not dest_is_dir:
        cleaned = _expand_home_vars(_strip_flag_prefix(dest))
        fs_dest = to_windows(cleaned)
        if not absolute(fs_dest) and folder:
            fs_dest = os.path.join(to_windows(folder), fs_dest)
        try:
            dest_is_dir = os.path.isdir(fs_dest)
        except Exception:
            dest_is_dir = False
    if dest_is_dir:
        base_dest = dest.rstrip("/\\")
        for src in sources or []:
            src_clean = src.rstrip("/\\").replace("\\", "/")
            if re.match(r"^[A-Za-z0-9_.@-]{2,}:", src_clean):
                src_clean = src_clean.split(":", 1)[1]
            src_base = os.path.basename(src_clean)
            if src_base and src_base not in (".", ".."):
                paths.append(f"{base_dest}/{src_base}")
    return paths


def _match_repo_protected_path(raw_target, cwd, config):
    """Return label string when `raw_target` falls under `config.repo_protected_paths`, else ''."""
    if not raw_target or raw_target.startswith("-") or not config or not config.repo_protected_paths:
        return ""
    cands = norm_real_paths(raw_target, cwd=cwd)
    for rp in config.repo_protected_paths:
        if any(is_under(cand, rp) for cand in cands):
            return f"repo protected path ({rp})"
    return ""


def _check_move_pair(
    sources, dest, head, folder, config, raw_for_override, branch_of=None, dest_name_sources=None, dest_assume_dir=False
):
    """Deny moves touching credential, home, or POSIX roots; ask on Windows drive/system dirs, ~/.ssh/known_hosts, repo-protected paths (unless overridden), or guarded steering files; allow active Claude scratch and protected volumes/machine paths."""
    pending_ask = (None, "")
    ssh_known = norm_path(os.path.join(os.path.expanduser("~"), ".ssh", "known_hosts"))

    def _check_one_move_target(tgt, direction_word):
        nonlocal pending_ask
        cands = norm_real_paths(tgt, cwd=folder)
        if cands and _is_active_claude_scratch_target(cands):
            return None
        if cands and all(c == ssh_known for c in cands):
            if not pending_ask[0]:
                pending_ask = (
                    "ask",
                    f"`{head}` moves/modifies ~/.ssh/known_hosts; confirm before modifying SSH known hosts.",
                )
            return None
        kind, label, _ = _match_protected_target(tgt, folder, config)
        if kind == "system":
            if _is_move_ask_system_target(label):
                if not pending_ask[0]:
                    pending_ask = (
                        "ask",
                        f"`{head}` moves/renames {direction_word} {label}. Approve only if you asked for this move.",
                    )
            else:
                if direction_word == "into":
                    return "deny", f"Blocked: `{head}` destination targets {label}."
                return "deny", f"Blocked: `{head}` moves/renames {direction_word} {label}."
        rp_label = _match_repo_protected_path(tgt, folder, config)
        if rp_label and not _has_override_token(raw_for_override, config) and not pending_ask[0]:
            pending_ask = (
                "ask",
                f"`{head}` moves/renames {direction_word} {rp_label}. Approve only if you asked for this move (or include the repo override token).",
            )
        tier, area = should_ask_steering_path(tgt, folder, config, branch_of=branch_of)
        if tier and not pending_ask[0]:
            verb = f"`{head}` replacing" if direction_word == "into" else f"`{head}` moving"
            pending_ask = ("ask", _steering_ask_message(tier, area, verb))
        return None

    for src in sources:
        denied = _check_one_move_target(src, "from")
        if denied:
            return denied
    eff_name_srcs = dest_name_sources if dest_name_sources is not None else sources
    for eff_dest in _effective_dest_paths(eff_name_srcs, dest, folder, assume_dir=dest_assume_dir):
        denied = _check_one_move_target(eff_dest, "into")
        if denied:
            return denied
    return pending_ask


def _is_remote_rclone_spec(target):
    """True for `remote:bucket` (multi-char name before `:`), False for Windows `C:/...`."""
    return bool(re.match(r"^[A-Za-z0-9_.-]{2,}:", target))


def check_destructive_and_protected(command, cwd, config, raw_original_command=None, branch_of=None):
    """Return ('deny'|'ask'|None, reason) for destructive/move/write ops on system, credential, or protected targets."""
    raw_for_override = raw_original_command if raw_original_command is not None else command
    folder = to_windows(cwd)
    pipe_gci_targets = []
    pending_ask = (None, "")

    def _record_ask(verdict):
        nonlocal pending_ask
        if verdict[0] == "ask" and not pending_ask[0]:
            pending_ask = verdict

    def _check_shell_write_steering(tgt, verb_desc):
        tier, area = should_ask_steering_path(tgt, folder, config, branch_of=branch_of)
        if tier:
            _record_ask(("ask", _steering_ask_message(tier, area, verb_desc)))

    for seg, next_op in iter_expanded_segments(command):
        tokens = strip_command_prefixes(tokenize_cmd(seg))
        if not tokens:
            pipe_gci_targets = []
            continue
        head = basename_lower(tokens[0])

        # Track cd / pushd / Set-Location within compound commands (expanding home and CLAUDE_CONFIG_DIR vars)
        if head in ("cd", "pushd", "set-location", "sl") and len(tokens) > 1:
            tgt = to_windows(_expand_home_vars(_strip_flag_prefix(tokens[-1])))
            folder = tgt if absolute(tgt) else os.path.join(folder, tgt)
            pipe_gci_targets = []
            continue

        # Block shell redirections (`>`, `>>`, `>|`, `1>`, `2>`, `&>`, etc.) into strict credential dirs and ask on execution/policy surfaces
        for idx_tok, tok in enumerate(tokens[:-1]):
            if tok in WRITE_REDIR_OPS:
                redir_tgt = tokens[idx_tok + 1]
                cred_verdict, cred_hit = _matches_strict_cred_dir(redir_tgt, folder)
                if cred_verdict == "deny":
                    return (
                        "deny",
                        f"Blocked: shell redirection writes into {cred_hit}, which holds human-owned credentials or tool-approval state.",
                    )
                if cred_verdict == "ask":
                    _record_ask(
                        (
                            "ask",
                            f"This command appends/writes to {cred_hit}; confirm before modifying SSH known hosts.",
                        )
                    )
                _check_shell_write_steering(redir_tgt, "Shell redirection to")

        # Skip non-wrapper text/search segments unless piped to a shell
        if head in NON_WRAPPER_TEXT_HEADS and next_op != "|":
            pipe_gci_targets = []
            continue
        if head in ("git", "git.exe") and len(tokens) > 1 and tokens[1] in NON_WRAPPER_GIT_SUBS:
            pipe_gci_targets = []
            continue

        # Block PowerShell write cmdlets, tee, cp/Copy-Item, sed -i, or dd of=... targeting strict credential dirs or execution/policy surfaces
        if head in WRITE_CMDLET_HEADS:
            for tgt in _extract_delete_targets(head, tokens):
                cred_verdict, cred_hit = _matches_strict_cred_dir(tgt, folder)
                if cred_verdict == "deny":
                    return (
                        "deny",
                        f"Blocked: `{head}` writes into {cred_hit}, which holds human-owned credentials or tool-approval state.",
                    )
                if cred_verdict == "ask":
                    _record_ask(("ask", f"This command writes to {cred_hit}; confirm before modifying SSH known hosts."))
                _check_shell_write_steering(tgt, f"`{head}` writing")
        elif head in COPY_HEADS:
            copy_srcs, copy_dest = _extract_move_src_dst(head, tokens)
            for eff_dest in _effective_dest_paths(copy_srcs, copy_dest, folder):
                cred_verdict, cred_hit = _matches_strict_cred_dir(eff_dest, folder)
                if cred_verdict == "deny":
                    return (
                        "deny",
                        f"Blocked: `{head}` overwrites {cred_hit}, which holds human-owned credentials or tool-approval state.",
                    )
                if cred_verdict == "ask":
                    _record_ask(("ask", f"This command copies over {cred_hit}; confirm before modifying SSH known hosts."))
                _check_shell_write_steering(eff_dest, f"`{head}` copying to")
        elif head in ("sed", "sed.exe", "gsed"):
            if any(t == "--in-place" or t.startswith("--in-place=") or (t.startswith("-") and not t.startswith("--") and "i" in t[1:]) for t in tokens[1:]):
                for tgt in [t for t in strip_redirections(tokens)[1:] if not t.startswith("-")]:
                    cred_verdict, cred_hit = _matches_strict_cred_dir(tgt, folder)
                    if cred_verdict == "deny":
                        return (
                            "deny",
                            f"Blocked: `sed -i` modifies {cred_hit}, which holds human-owned credentials or tool-approval state.",
                        )
                    if cred_verdict == "ask":
                        _record_ask(
                            (
                                "ask",
                                f"This command modifies {cred_hit}; confirm before modifying SSH known hosts.",
                            )
                        )
                    _check_shell_write_steering(tgt, "`sed -i` editing")
        elif head in ("dd", "dd.exe"):
            for tok in strip_redirections(tokens)[1:]:
                if tok.lower().startswith("of="):
                    dd_tgt = tok[3:]
                    cred_verdict, cred_hit = _matches_strict_cred_dir(dd_tgt, folder)
                    if cred_verdict == "deny":
                        return (
                            "deny",
                            f"Blocked: `dd` writes into {cred_hit}, which holds human-owned credentials or tool-approval state.",
                        )
                    if cred_verdict == "ask":
                        _record_ask(
                            (
                                "ask",
                                f"This command writes to {cred_hit}; confirm before modifying SSH known hosts.",
                            )
                        )
                    _check_shell_write_steering(dd_tgt, "`dd` writing")

        # Track PowerShell Get-ChildItem | ... | Remove-Item pipelines (X5)
        if head in ("get-childitem", "gci", "dir", "ls") and next_op == "|":
            pipe_gci_targets = _extract_gci_targets(tokens)
            continue
        if head in ("where-object", "where", "?", "sort-object", "sort", "select-object", "select") and next_op == "|":
            continue
        if head in ("foreach-object", "foreach", "%") and pipe_gci_targets:
            if any(d in seg.lower() for d in ("remove-item", "delete(", "unlink", "rmdir", "ri ")):
                verdict = _check_delete_targets(
                    pipe_gci_targets, "Remove-Item", folder, config, raw_for_override, branch_of=branch_of
                )
                if verdict[0] == "deny":
                    return verdict
                _record_ask(verdict)
            if next_op != "|":
                pipe_gci_targets = []
            continue

        # .NET static File/Directory Delete, Move, Copy, or Write calls in PowerShell (balanced parens for paths like Program Files (x86), backslash is literal in PS)
        dotnet_io_re = re.compile(
            r"\[(?:System\.)?IO\.(File|Directory)\]::(Delete|Move|Copy|WriteAllText|WriteAllBytes|WriteAllLines|AppendAllText|AppendAllLines)\s*\(",
            re.I,
        )
        for pos, arg_str in _iter_call_args(seg, dotnet_io_re, backslash_escapes=False):
            m = dotnet_io_re.match(seg, pos)
            if not m:
                continue
            io_type = m.group(1)
            io_op = m.group(2).lower()
            args = [
                a.strip().strip('"').strip("'")
                for a in _split_top_level_args(arg_str, backslash_escapes=False)
                if a.strip()
            ]
            if io_op == "move":
                sources = args[:-1] if len(args) >= 2 else args
                dest = args[-1] if len(args) >= 2 else ""
                verdict = _check_move_pair(
                    sources, dest, f"[IO.{io_type}]::Move", folder, config, raw_for_override, branch_of=branch_of
                )
                if verdict[0] == "deny":
                    return verdict
                _record_ask(verdict)
            elif io_op == "delete":
                verdict = _check_delete_targets(
                    args, f"[IO.{io_type}]::Delete", folder, config, raw_for_override, branch_of=branch_of
                )
                if verdict[0] == "deny":
                    return verdict
                _record_ask(verdict)
            elif io_op == "copy" and len(args) >= 2:
                for eff_dest in _effective_dest_paths([args[0]], args[1], folder):
                    cred_verdict, cred_hit = _matches_strict_cred_dir(eff_dest, folder)
                    if cred_verdict == "deny":
                        return (
                            "deny",
                            f"Blocked: `[IO.{io_type}]::Copy` overwrites {cred_hit}, which holds human-owned credentials or tool-approval state.",
                        )
                    if cred_verdict == "ask":
                        _record_ask(("ask", f"This command copies over {cred_hit}; confirm before modifying SSH known hosts."))
                    _check_shell_write_steering(eff_dest, f"`[IO.{io_type}]::Copy` copying to")
            elif args:
                write_tgt = args[0]
                cred_verdict, cred_hit = _matches_strict_cred_dir(write_tgt, folder)
                if cred_verdict == "deny":
                    return (
                        "deny",
                        f"Blocked: `[IO.{io_type}]::{m.group(2)}` writes into {cred_hit}, which holds human-owned credentials or tool-approval state.",
                    )
                if cred_verdict == "ask":
                    _record_ask(("ask", f"This command writes to {cred_hit}; confirm before modifying SSH known hosts."))
                _check_shell_write_steering(write_tgt, f"`[IO.{io_type}]::{m.group(2)}` writing")

        # Delete commands (direct or via Get-ChildItem pipeline)
        if head in DELETE_HEADS:
            targets = _extract_delete_targets(head, tokens)
            if pipe_gci_targets:
                targets = targets + pipe_gci_targets
            verdict = _check_delete_targets(targets, head, folder, config, raw_for_override, branch_of=branch_of)
            if verdict[0] == "deny":
                return verdict
            _record_ask(verdict)

        # Move / rename commands (allowed on protected volumes/paths; ask on Windows drive/system dirs; denied on credential, home, or POSIX roots)
        elif head in MOVE_HEADS:
            sources, dest = _extract_move_src_dst(head, tokens)
            if (
                head in ("rename-item", "rni", "ren", "rename")
                and dest
                and "/" not in dest
                and "\\" not in dest
                and sources
            ):
                src_dir = os.path.dirname(sources[0].replace("\\", "/"))
                if src_dir:
                    dest = f"{src_dir}/{dest}"
            verdict = _check_move_pair(sources, dest, head, folder, config, raw_for_override, branch_of=branch_of)
            if verdict[0] == "deny":
                return verdict
            _record_ask(verdict)

        # find ... -delete / -exec rm (F4)
        elif head in ("find", "find.exe"):
            has_delete = "-delete" in tokens[1:]
            has_exec_del = False
            for idx, tok in enumerate(tokens[1:], start=1):
                if tok in ("-exec", "-execdir", "-ok", "-okdir") and idx + 1 < len(tokens):
                    if basename_lower(tokens[idx + 1]) in DELETE_HEADS:
                        has_exec_del = True
                        break
            if has_delete or has_exec_del:
                find_paths = _extract_find_paths(tokens)
                verdict = _check_delete_targets(find_paths, "find", folder, config, raw_for_override, branch_of=branch_of)
                if verdict[0] == "deny":
                    return verdict
                _record_ask(verdict)

        # rclone purge / delete / deletefile / sync / move (X5)
        elif head in ("rclone", "rclone.exe"):
            rclone_val_flags = {
                "--config", "--filter", "--include", "--exclude", "--files-from",
                "--transfers", "--checkers", "--bwlimit", "--log-file", "--log-level",
            }
            pos = []
            i = 1
            while i < len(tokens):
                t = tokens[i]
                if t in rclone_val_flags and i + 1 < len(tokens):
                    i += 2
                    continue
                if t.startswith("-"):
                    i += 1
                    continue
                pos.append(t)
                i += 1
            if pos:
                rsub = pos[0].lower()
                rargs = [a for a in pos[1:] if not _is_remote_rclone_spec(a)]
                if rsub in ("purge", "delete", "deletefile", "rmdir", "rmdirs"):
                    verdict = _check_delete_targets(
                        rargs, f"rclone {rsub}", folder, config, raw_for_override, branch_of=branch_of
                    )
                    if verdict[0] == "deny":
                        return verdict
                    _record_ask(verdict)
                elif rsub == "sync" and len(pos) >= 3 and not _is_remote_rclone_spec(pos[2]):
                    verdict = _check_delete_targets(
                        [pos[2]], "rclone sync", folder, config, raw_for_override, branch_of=branch_of
                    )
                    if verdict[0] == "deny":
                        return verdict
                    _record_ask(verdict)
                elif rsub == "move" and len(pos) >= 3:
                    src_l = [] if _is_remote_rclone_spec(pos[1]) else [pos[1]]
                    dst_l = "" if _is_remote_rclone_spec(pos[2]) else pos[2]
                    verdict = _check_move_pair(
                        src_l,
                        dst_l,
                        "rclone move",
                        folder,
                        config,
                        raw_for_override,
                        branch_of=branch_of,
                        dest_name_sources=[pos[1]],
                        dest_assume_dir=True,
                    )
                    if verdict[0] == "deny":
                        return verdict
                    _record_ask(verdict)
                elif rsub in ("copy", "copyto") and len(pos) >= 3 and not _is_remote_rclone_spec(pos[2]):
                    for eff_dest in _effective_dest_paths([pos[1]], pos[2], folder, assume_dir=(rsub == "copy")):
                        cred_verdict, cred_hit = _matches_strict_cred_dir(eff_dest, folder)
                        if cred_verdict == "deny":
                            return (
                                "deny",
                                f"Blocked: `rclone {rsub}` overwrites {cred_hit}, which holds human-owned credentials or tool-approval state.",
                            )
                        if cred_verdict == "ask":
                            _record_ask(("ask", f"This command copies over {cred_hit}; confirm before modifying SSH known hosts."))
                        _check_shell_write_steering(eff_dest, f"`rclone {rsub}` copying to")

        # git -C <protected> clean -f... (F4)
        elif head in ("git", "git.exe"):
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
            if i < len(tokens) and tokens[i] == "clean":
                rest = tokens[i + 1 :]
                if any(a == "--force" or (a.startswith("-") and not a.startswith("--") and "f" in a[1:]) for a in rest):
                    clean_paths = []
                    k = 0
                    after_dd = False
                    while k < len(rest):
                        tok = rest[k]
                        if not after_dd and tok == "--":
                            after_dd = True
                            k += 1
                            continue
                        if not after_dd and tok in ("-e", "--exclude") and k + 1 < len(rest):
                            k += 2
                            continue
                        if not after_dd and tok.startswith("-"):
                            k += 1
                            continue
                        clean_paths.append(tok)
                        k += 1
                    clean_targets = [where] + [
                        p if absolute(to_windows(p)) else os.path.join(where, p) for p in clean_paths
                    ]
                    verdict = _check_delete_targets(
                        clean_targets, "git clean -f", folder, config, raw_for_override, branch_of=branch_of
                    )
                    if verdict[0] == "deny":
                        return verdict
                    _record_ask(verdict)

        # robocopy (destination write/steering checks for all copies, plus /MIR|/PURGE delete checks and /MOV|/MOVE source checks)
        elif head in ("robocopy", "robocopy.exe"):
            low_toks = [t.lower() for t in tokens[1:]]
            pos = [t for t in strip_redirections(tokens)[1:] if not t.startswith("/")]
            if "/mir" in low_toks or "/purge" in low_toks:
                verdict = _check_delete_targets(pos[:2], "robocopy /MIR|/PURGE", folder, config, raw_for_override, branch_of=branch_of)
                if verdict[0] == "deny":
                    return verdict
                _record_ask(verdict)
            if len(pos) >= 2:
                rc_dst = pos[1]
                rc_files = pos[2:] if len(pos) >= 3 else [pos[0]]
                for eff_dest in _effective_dest_paths(rc_files, rc_dst, folder, assume_dir=True):
                    cred_verdict, cred_hit = _matches_strict_cred_dir(eff_dest, folder)
                    if cred_verdict == "deny":
                        return (
                            "deny",
                            f"Blocked: `robocopy` overwrites {cred_hit}, which holds human-owned credentials or tool-approval state.",
                        )
                    if cred_verdict == "ask":
                        _record_ask(("ask", f"This command copies over {cred_hit}; confirm before modifying SSH known hosts."))
                    _check_shell_write_steering(eff_dest, "`robocopy` copying to")
                if "/mov" in low_toks or "/move" in low_toks:
                    verdict = _check_move_pair([pos[0]], rc_dst, "robocopy /MOV|/MOVE", folder, config, raw_for_override, branch_of=branch_of, dest_name_sources=rc_files, dest_assume_dir=True)
                    if verdict[0] == "deny":
                        return verdict
                    _record_ask(verdict)
        elif head in ("rsync", "rsync.exe"):
            pos = [t for t in strip_redirections(tokens)[1:] if not t.startswith("-")]
            if any(t == "--delete" or t.startswith("--delete-") for t in tokens[1:]):
                verdict = _check_delete_targets(pos, "rsync --delete", folder, config, raw_for_override)
                if verdict[0] == "deny":
                    return verdict
                _record_ask(verdict)
            if len(pos) >= 2 and not _is_remote_rclone_spec(pos[-1]):
                for eff_dest in _effective_dest_paths(pos[:-1], pos[-1], folder):
                    cred_verdict, cred_hit = _matches_strict_cred_dir(eff_dest, folder)
                    if cred_verdict == "deny":
                        return (
                            "deny",
                            f"Blocked: `rsync` overwrites {cred_hit}, which holds human-owned credentials or tool-approval state.",
                        )
                    if cred_verdict == "ask":
                        _record_ask(("ask", f"This command copies over {cred_hit}; confirm before modifying SSH known hosts."))
                    _check_shell_write_steering(eff_dest, "`rsync` copying to")

        if next_op != "|":
            pipe_gci_targets = []

    return pending_ask


_PURE_STR_LIT_RE = re.compile(r"""^\s*[rRuUbB]?(?:'([^']{1,300})'|"([^"]{1,300})")\s*$""")
_VAR_ASSIGN_RE = re.compile(
    r"""\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*[rRuUbB]?(?:'([^']{1,300})'|"([^"]{1,300})")"""
)
_PATH_VAR_ASSIGN_OPEN_RE = re.compile(
    r"\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*((?:pathlib\.)?Path|(?:os\.)?path\.(?:join|resolve))\s*\("
)


_PATH_SLASH_PART_RE = re.compile(
    r"""^\s*/\s*(?:(?:pathlib\.)?Path\s*\(\s*)?[rRuUbB]?(?:'([^']{1,300})'|"([^"]{1,300})")(?:\s*\))?"""
)
_VAR_SLASH_ASSIGN_RE = re.compile(
    r"""\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*([A-Za-z_][A-Za-z0-9_]*)\s*/\s*[rRuUbB]?(?:'([^']{1,300})'|"([^"]{1,300})")"""
)


def _consume_path_slash_parts(code, idx):
    """Consume chained `/ 'segment'` suffixes starting at `idx`, returning `(extra_parts, new_idx)`."""
    parts = []
    cur = idx
    while True:
        m = _PATH_SLASH_PART_RE.match(code[cur:])
        if not m:
            break
        seg = (m.group(1) or m.group(2)).strip("/\\")
        if seg:
            parts.append(seg)
        cur += m.end()
    return parts, cur


_ANY_ASSIGN_RE = re.compile(r"(?<![=!<>])(?<!\.)\b([A-Za-z_][A-Za-z0-9_]*)\s*(?:\+|-)?=(?![=>])")


def _extract_snippet_assignments(code):
    """Return ordered list of `(pos, var_name, literal_val_or_None, is_path)` for string, `Path(...)`, `path.join(...)`, and `/` assignments.

    Unresolved assignments emit `literal_val=None` BEFORE dependent `path.join()`/`/` joins resolve
    so stale bindings never leak through unresolved reassignments.
    """
    assigns = []
    known_positions = set()
    for m in _VAR_ASSIGN_RE.finditer(code):
        val = m.group(2) or m.group(3)
        if val:
            assigns.append((m.start(), m.group(1), val, False))
            known_positions.add((m.group(1), m.start()))
    path_ctor_starts = set()
    path_ctor_calls = []
    for pos, arg_str in _iter_call_args(code, _PATH_VAR_ASSIGN_OPEN_RE):
        m_pa = _PATH_VAR_ASSIGN_OPEN_RE.match(code, pos)
        if m_pa:
            path_ctor_starts.add((m_pa.group(1), pos))
            path_ctor_calls.append((pos, m_pa.group(1), "Path" in m_pa.group(2), arg_str))
    slash_starts = {(m.group(1), m.start()) for m in _VAR_SLASH_ASSIGN_RE.finditer(code)}

    # Emit unknown-value sentinels for all non-literal, non-ctor, non-slash assignments first
    lit_strip_re = re.compile(r"""(?:'(?:\\.|[^'])*'|"(?:\\.|[^"])*")""")
    masked = lit_strip_re.sub(lambda mm: " " * len(mm.group(0)), code)
    for m in _ANY_ASSIGN_RE.finditer(masked):
        vname = m.group(1)
        if vname in ("let", "const", "var", "my", "our", "local"):
            continue
        key = (vname, m.start(1))
        if key not in known_positions and key not in path_ctor_starts and key not in slash_starts:
            assigns.append((m.start(1), vname, None, False))
    assigns.sort(key=lambda item: item[0])

    # Resolve path.join/path.resolve/Path(...) in source order (emitting None if any arg is unresolved)
    for pos, var_name, is_path_ctor, arg_str in sorted(path_ctor_calls, key=lambda x: x[0]):
        base_map = _var_map_before(assigns, pos)
        parts = []
        for raw_arg in _split_top_level_args(arg_str):
            m_lit = _PURE_STR_LIT_RE.match(raw_arg)
            if m_lit:
                parts.append((m_lit.group(1) or m_lit.group(2)).rstrip("/\\"))
            elif raw_arg.strip() in base_map and len(base_map[raw_arg.strip()]) == 1:
                parts.append(base_map[raw_arg.strip()][0].rstrip("/\\"))
            else:
                parts = []
                break
        if parts:
            close_idx = code.find("(", pos) + 1 + len(arg_str) + 1
            if is_path_ctor:
                extra, _ = _consume_path_slash_parts(code, close_idx)
                parts.extend(extra)
            assigns.append((pos, var_name, _join_path_parts(parts), is_path_ctor))
        else:
            assigns.append((pos, var_name, None, False))
        assigns.sort(key=lambda item: item[0])

    # Resolve simple `q = p / 'child'` assignments in source order
    for m in _VAR_SLASH_ASSIGN_RE.finditer(code):
        lhs, rhs_var, lit = m.group(1), m.group(2), (m.group(3) or m.group(4)).strip("/\\")
        base_map, base_paths = _var_state_before(assigns, m.start())
        if rhs_var in base_paths and rhs_var in base_map and len(base_map[rhs_var]) == 1 and lit:
            tail, _ = _consume_path_slash_parts(code, m.end())
            joined = _join_path_parts([base_map[rhs_var][0], lit] + tail)
            assigns.append((m.start(), lhs, joined, True))
        else:
            assigns.append((m.start(), lhs, None, False))
        assigns.sort(key=lambda item: item[0])
    return assigns


def _var_state_before(assigns, call_pos):
    """Return `(var_map, path_vars)` accumulating all values assigned to each variable before `call_pos`.

    Variables with any unresolved assignment (`val is None`) before `call_pos` are omitted from `var_map`
    so callers conservatively fall back to all snippet literals.
    """
    vals = {}
    unknown = set()
    path_vars = set()
    for pos, name, val, is_path in assigns:
        if pos < call_pos:
            if val is None:
                unknown.add(name)
                vals.pop(name, None)
                path_vars.discard(name)
                continue
            if name in unknown:
                continue
            bucket = vals.setdefault(name, [])
            if val not in bucket:
                bucket.append(val)
            if is_path:
                path_vars.add(name)
    return vals, path_vars


def _var_map_before(assigns, call_pos):
    """Build `{var_name: [latest_literal]}` using only assignments occurring before `call_pos`."""
    return _var_state_before(assigns, call_pos)[0]


def _iter_call_args(code, open_paren_re, backslash_escapes=True):
    """Yield `(match_start, arg_str)` for every balanced `callee(...)` call matching `open_paren_re`.

    `open_paren_re` must end at the opening `(` of the call; nested parentheses and quoted strings
    are scanned to arbitrary depth. Set `backslash_escapes=False` for PowerShell strings.
    """
    n = len(code)
    for m in open_paren_re.finditer(code):
        start = m.start()
        i = m.end()
        depth = 1
        quote = None
        while i < n and depth > 0:
            ch = code[i]
            if quote:
                if backslash_escapes and ch == "\\" and i + 1 < n:
                    i += 2
                    continue
                if not backslash_escapes and quote == '"' and ch == "`" and i + 1 < n:
                    i += 2
                    continue
                if ch == quote:
                    if not backslash_escapes and i + 1 < n and code[i + 1] == quote:
                        i += 2
                        continue
                    quote = None
            else:
                if ch in ("'", '"'):
                    quote = ch
                elif ch == "(":
                    depth += 1
                elif ch == ")":
                    depth -= 1
                    if depth == 0:
                        yield start, code[m.end() : i]
                        break
            i += 1


def _is_writable_open_mode(call_args, lit_re, positional_index=1):
    """True when `open(...)` (positional_index=1) or `Path.open(...)` (positional_index=0) uses a writable mode."""
    mode_expr = ""
    pos_idx = 0
    for arg in call_args:
        m_kw = re.match(r"^\s*mode\s*=\s*(.+)$", arg)
        if m_kw:
            mode_expr = m_kw.group(1).strip()
            break
        if not re.match(r"^\s*[A-Za-z_][A-Za-z0-9_]*\s*=", arg):
            if pos_idx == positional_index:
                mode_expr = arg.strip()
                break
            pos_idx += 1
    if not mode_expr:
        return False
    lits = [a or b for a, b in lit_re.findall(mode_expr) if (a or b)]
    if not lits:
        return True  # variable mode: inspect conservatively
    return any(any(ch in lit for ch in "wax+") for lit in lits)


_PURE_PATH_JOIN_CALL_RE = re.compile(r"^\s*(?:(?:os\.)?path\.(?:join|resolve)|Path)\s*\(")


def _resolve_call_arg_targets(arg_expr, var_map, all_lits, lit_re):
    """Resolve one non-Python call argument expression to candidate target path strings.

    Returns exact targets ONLY for pure string literals, unambiguously bound bare identifiers, or
    pure `path.join`/`path.resolve`/`Path(...)` calls whose arguments are all statically resolved.
    All other expressions (e.g. `files['target']`, `fn('k')`, concatenation) fall back conservatively
    to `all_lits` so no protected literal in the snippet is ever suppressed.
    """
    if not arg_expr or not arg_expr.strip():
        return list(all_lits)
    m_pure = _PURE_STR_LIT_RE.match(arg_expr)
    if m_pure:
        val = m_pure.group(1) or m_pure.group(2)
        return [val] if val else []
    ident = arg_expr.strip()
    if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", ident):
        if ident in var_map:
            return list(var_map[ident])
        return list(all_lits)
    stripped = arg_expr.strip()
    m_join = _PURE_PATH_JOIN_CALL_RE.match(stripped)
    if m_join:
        calls = list(_iter_call_args(stripped, _PURE_PATH_JOIN_CALL_RE))
        if calls and (stripped.find("(") + 1 + len(calls[0][1]) + 1) == len(stripped):
            comp_parts = []
            for raw_c in _split_top_level_args(calls[0][1]):
                c_vals = _resolve_call_arg_targets(raw_c, var_map, [], lit_re)
                if len(c_vals) == 1:
                    comp_parts.append(c_vals[0])
                else:
                    comp_parts = []
                    break
            if comp_parts:
                return [_join_path_parts(comp_parts)]
    return list(all_lits)


def _split_top_level_args(arg_str, backslash_escapes=True):
    """Split a call's argument string on top-level commas, respecting quotes and nested brackets."""
    args = []
    buf = []
    depth = 0
    quote = None
    i = 0
    n = len(arg_str)
    while i < n:
        ch = arg_str[i]
        if quote:
            buf.append(ch)
            if backslash_escapes and ch == "\\" and i + 1 < n:
                buf.append(arg_str[i + 1])
                i += 2
                continue
            if not backslash_escapes and quote == '"' and ch == "`" and i + 1 < n:
                buf.append(arg_str[i + 1])
                i += 2
                continue
            if ch == quote:
                if not backslash_escapes and i + 1 < n and arg_str[i + 1] == quote:
                    buf.append(arg_str[i + 1])
                    i += 2
                    continue
                quote = None
        else:
            if ch in ("'", '"'):
                quote = ch
                buf.append(ch)
            elif ch in "([{":
                depth += 1
                buf.append(ch)
            elif ch in ")]}":
                depth = max(0, depth - 1)
                buf.append(ch)
            elif ch == "," and depth == 0:
                part = "".join(buf).strip()
                if part:
                    args.append(part)
                buf = []
            else:
                buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        args.append(tail)
    return args


def _ast_dotted_name(node, aliases=None):
    """Return dotted attribute/name string for simple AST expressions, resolving import aliases."""
    if isinstance(node, ast.Name):
        return (aliases or {}).get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        base = _ast_dotted_name(node.value, aliases=aliases)
        return f"{base}.{node.attr}" if base else ""
    return ""


def _join_path_parts(parts):
    """Join path components honoring absolute-path replacement semantics (like `os.path.join` / `Path`)."""
    acc = []
    for raw in parts:
        if not raw:
            continue
        p = raw.replace("\\", "/")
        if absolute(p) or p.startswith("~"):
            acc = [p.rstrip("/") if p not in ("/",) and not re.fullmatch(r"[A-Za-z]:/", p) else p]
        else:
            clean = p.strip("/")
            if clean:
                acc.append(clean)
    if not acc:
        return ""
    if len(acc) == 1:
        res = acc[0]
    else:
        head = acc[0].rstrip("/") if acc[0] != "/" else ""
        res = head + "/" + "/".join(acc[1:])
    return res if len(res) <= 4096 else ""


def _ast_eval_path(node, env, aliases=None, cwd=""):
    """Evaluate a Python AST path expression to `(str_or_None, is_path_bool)`."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
        return os.fsdecode(node.value), False
    if isinstance(node, ast.Name):
        return env.get(node.id, (None, False))
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
        lv, lp = _ast_eval_path(node.left, env, aliases=aliases, cwd=cwd)
        rv, rp = _ast_eval_path(node.right, env, aliases=aliases, cwd=cwd)
        if lv is not None and rv is not None and (lp or rp):
            joined = _join_path_parts([lv, rv])
            return (joined if joined else None), True
        return None, bool(lp or rp)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        lv, lp = _ast_eval_path(node.left, env, aliases=aliases, cwd=cwd)
        rv, rp = _ast_eval_path(node.right, env, aliases=aliases, cwd=cwd)
        if lv is not None and rv is not None and not lp and not rp and (len(lv) + len(rv) <= 4096):
            return lv + rv, False
        return None, False
    if isinstance(node, ast.JoinedStr):
        parts = []
        total_len = 0
        for v in node.values:
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                total_len += len(v.value)
                if total_len > 4096:
                    return None, False
                parts.append(v.value)
            elif isinstance(v, ast.FormattedValue):
                ev, _ = _ast_eval_path(v.value, env, aliases=aliases, cwd=cwd)
                if ev is None:
                    return None, False
                total_len += len(ev)
                if total_len > 4096:
                    return None, False
                parts.append(ev)
            else:
                return None, False
        return "".join(parts), False
    if isinstance(node, ast.Attribute) and node.attr == "parent":
        rv, rp = _ast_eval_path(node.value, env, aliases=aliases, cwd=cwd)
        if rv and rp:
            clean = rv.replace("\\", "/")
            if clean == "/" or re.fullmatch(r"[A-Za-z]:/?", clean):
                return clean, True
            parent_dir = os.path.dirname(clean.rstrip("/"))
            return (parent_dir or "."), True
        return None, rp
    if isinstance(node, ast.Call):
        cname = _ast_dotted_name(node.func, aliases=aliases)
        if cname in ("Path", "pathlib.Path", "PurePath", "pathlib.PurePath", "PosixPath", "WindowsPath"):
            parts = []
            for a in node.args:
                av, _ = _ast_eval_path(a, env, aliases=aliases, cwd=cwd)
                if av is None:
                    return None, True
                parts.append(av)
            if not parts:
                return ".", True
            joined = _join_path_parts(parts)
            return (joined if joined else None), True
        if cname in ("Path.home", "pathlib.Path.home"):
            return "~", True
        if cname in ("Path.cwd", "pathlib.Path.cwd"):
            return (cwd or "."), True
        if cname in ("os.getcwd", "getcwd"):
            return (cwd or "."), False
        if cname in ("os.path.join", "posixpath.join", "ntpath.join", "join"):
            parts = []
            for a in node.args:
                av, _ = _ast_eval_path(a, env, aliases=aliases, cwd=cwd)
                if av is None:
                    return None, False
                parts.append(av)
            joined = _join_path_parts(parts) if parts else ""
            return (joined if joined else None), False
        if cname in ("os.path.expanduser", "os.path.abspath", "os.path.realpath", "os.path.normpath", "str", "os.fspath") and node.args:
            av, _ = _ast_eval_path(node.args[0], env, aliases=aliases, cwd=cwd)
            return av, False
        if isinstance(node.func, ast.Attribute):
            if node.func.attr in ("expanduser", "resolve"):
                return _ast_eval_path(node.func.value, env, aliases=aliases, cwd=cwd)
            if node.func.attr == "joinpath":
                rv, rp = _ast_eval_path(node.func.value, env, aliases=aliases, cwd=cwd)
                if rv is None:
                    return None, True
                parts = [rv]
                for a in node.args:
                    av, _ = _ast_eval_path(a, env, aliases=aliases, cwd=cwd)
                    if av is None:
                        return None, True
                    parts.append(av)
                joined = _join_path_parts(parts)
                return (joined if joined else None), True
            if node.func.attr == "with_name" and node.args:
                rv, rp = _ast_eval_path(node.func.value, env, aliases=aliases, cwd=cwd)
                av, _ = _ast_eval_path(node.args[0], env, aliases=aliases, cwd=cwd)
                if rv and av and rp:
                    pdir = os.path.dirname(rv.rstrip("/\\"))
                    cand = f"{pdir}/{av}" if pdir else av
                    return (cand if len(cand) <= 4096 else None), True
    return None, False


def _ast_open_is_writable(call_node, positional_index):
    """True when an AST `open(...)` or `Path.open(...)` call has a writable mode."""
    mode_node = None
    for kw in call_node.keywords:
        if kw.arg == "mode":
            mode_node = kw.value
            break
    if mode_node is None and len(call_node.args) > positional_index:
        mode_node = call_node.args[positional_index]
    if mode_node is None:
        return False
    if isinstance(mode_node, ast.Constant) and isinstance(mode_node.value, str):
        return any(ch in mode_node.value for ch in "wax+")
    return True


def _check_python_ast_snippet(code, cwd, config, raw_original_command, branch_of, check_write_targets):
    """Evaluate a Python inline snippet via stdlib `ast`. Returns `(parsed_ok, (verdict, reason))`."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return False, (None, "")

    all_lits = [
        os.fsdecode(n.value)
        for n in ast.walk(tree)
        if isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes)) and n.value
    ]
    env = {}
    aliases = {}
    handled_call_funcs = set()
    alias_rhs_nodes = set()
    verdict = [None, ""]

    def _record(v):
        if v[0] == "deny":
            verdict[0], verdict[1] = v[0], v[1]
        elif v[0] == "ask" and not verdict[0]:
            verdict[0], verdict[1] = v[0], v[1]

    def _ast_arg(call_node, idx, *kw_names):
        for kw in call_node.keywords:
            if kw.arg in kw_names:
                return kw.value
        return call_node.args[idx] if len(call_node.args) > idx else None

    def _resolve_arg_list(arg_node):
        if arg_node is None:
            return list(all_lits)
        val, _ = _ast_eval_path(arg_node, env, aliases=aliases, cwd=cwd)
        return [val] if val else list(all_lits)

    def _invalidate_targets(target_node):
        if target_node is None:
            return
        for sub in ast.walk(target_node):
            if isinstance(sub, ast.Name):
                env.pop(sub.id, None)

    def _invalidate_assigned_in(stmts):
        for stmt in stmts:
            for sub in ast.walk(stmt):
                if isinstance(sub, ast.Assign):
                    for t in sub.targets:
                        _invalidate_targets(t)
                elif isinstance(sub, (ast.AnnAssign, ast.AugAssign, ast.NamedExpr, ast.For, ast.AsyncFor)):
                    _invalidate_targets(sub.target)

    def _merge_env_set(envs):
        if not envs:
            return {}
        merged = {}
        common = set(envs[0])
        for e in envs[1:]:
            common &= set(e)
        for k in common:
            if all(e[k] == envs[0][k] for e in envs[1:]):
                merged[k] = envs[0][k]
        return merged

    def _merge_aliases(pre_a, branch_as):
        merged = dict(pre_a)
        all_keys = set()
        for ba in branch_as:
            all_keys.update(ba.keys())
        for k in all_keys:
            vals = [ba[k] for ba in branch_as if k in ba]
            if vals and len(vals) == len(branch_as) and all(v == vals[0] for v in vals):
                merged[k] = vals[0]
            elif k not in merged and k not in ("open", "os", "io", "shutil", "pathlib", "Path") and vals:
                merged[k] = vals[0]
        return merged

    def _visit(node):
        if verdict[0] == "deny":
            return
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.asname:
                    aliases[alias.asname] = alias.name
                else:
                    top = alias.name.split(".", 1)[0]
                    aliases[top] = top
            return
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            for alias in node.names:
                if alias.name == "*":
                    continue
                local = alias.asname or alias.name
                aliases[local] = f"{mod}.{alias.name}" if mod else alias.name
            return
        if isinstance(node, ast.Assign):
            _visit(node.value)
            val, is_p = _ast_eval_path(node.value, env, aliases=aliases, cwd=cwd)
            rhs_dotted = _ast_dotted_name(node.value, aliases=aliases) if (val is None and not is_p) else ""
            for tgt in node.targets:
                if isinstance(tgt, ast.Name):
                    if val is not None or is_p:
                        env[tgt.id] = (val, is_p)
                        aliases.pop(tgt.id, None)
                    elif rhs_dotted:
                        aliases[tgt.id] = rhs_dotted
                        alias_rhs_nodes.add(node.value)
                        env.pop(tgt.id, None)
                    else:
                        env.pop(tgt.id, None)
                        aliases.pop(tgt.id, None)
                else:
                    _invalidate_targets(tgt)
            return
        if isinstance(node, ast.AnnAssign):
            if node.value is not None:
                _visit(node.value)
                val, is_p = _ast_eval_path(node.value, env, aliases=aliases, cwd=cwd)
                if isinstance(node.target, ast.Name) and (val is not None or is_p):
                    env[node.target.id] = (val, is_p)
                else:
                    _invalidate_targets(node.target)
            else:
                _invalidate_targets(node.target)
            return
        if isinstance(node, ast.AugAssign):
            _visit(node.value)
            _invalidate_targets(node.target)
            return
        if isinstance(node, ast.NamedExpr):
            _visit(node.value)
            val, is_p = _ast_eval_path(node.value, env, aliases=aliases, cwd=cwd)
            if isinstance(node.target, ast.Name) and (val is not None or is_p):
                env[node.target.id] = (val, is_p)
            else:
                _invalidate_targets(node.target)
            return
        if isinstance(node, (ast.For, ast.AsyncFor)):
            _visit(node.iter)
            pre_env = dict(env)
            pre_al = dict(aliases)
            _invalidate_targets(node.target)
            _invalidate_assigned_in(node.body)
            for stmt in node.body:
                _visit(stmt)
            body_env = dict(env)
            body_al = dict(aliases)
            env.clear()
            env.update(_merge_env_set([pre_env, body_env]))
            aliases.clear()
            aliases.update(_merge_aliases(pre_al, [pre_al, body_al]))
            for stmt in node.orelse:
                _visit(stmt)
            else_env = dict(env)
            else_al = dict(aliases)
            env.clear()
            env.update(_merge_env_set([pre_env, body_env, else_env]))
            aliases.clear()
            aliases.update(_merge_aliases(pre_al, [pre_al, body_al, else_al]))
            return
        if isinstance(node, ast.While):
            pre_env = dict(env)
            pre_al = dict(aliases)
            _invalidate_assigned_in(node.body)
            _visit(node.test)
            for stmt in node.body:
                _visit(stmt)
            body_env = dict(env)
            body_al = dict(aliases)
            env.clear()
            env.update(_merge_env_set([pre_env, body_env]))
            aliases.clear()
            aliases.update(_merge_aliases(pre_al, [pre_al, body_al]))
            for stmt in node.orelse:
                _visit(stmt)
            else_env = dict(env)
            else_al = dict(aliases)
            env.clear()
            env.update(_merge_env_set([pre_env, body_env, else_env]))
            aliases.clear()
            aliases.update(_merge_aliases(pre_al, [pre_al, body_al, else_al]))
            return
        if isinstance(node, ast.Try):
            pre_env = dict(env)
            pre_al = dict(aliases)
            for stmt in node.body:
                _visit(stmt)
            body_env = dict(env)
            body_al = dict(aliases)
            branch_envs = [pre_env, body_env]
            branch_als = [pre_al, body_al]
            for h in node.handlers:
                env.clear()
                env.update(pre_env)
                aliases.clear()
                aliases.update(pre_al)
                _invalidate_assigned_in(node.body)
                if h.name:
                    env.pop(h.name, None)
                for stmt in h.body:
                    _visit(stmt)
                branch_envs.append(dict(env))
                branch_als.append(dict(aliases))
            if node.orelse:
                env.clear()
                env.update(body_env)
                aliases.clear()
                aliases.update(body_al)
                for stmt in node.orelse:
                    _visit(stmt)
                branch_envs.append(dict(env))
                branch_als.append(dict(aliases))
            env.clear()
            env.update(_merge_env_set(branch_envs))
            aliases.clear()
            aliases.update(_merge_aliases(pre_al, branch_als))
            for stmt in node.finalbody:
                _visit(stmt)
            return
        if isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                _visit(item.context_expr)
                _invalidate_targets(item.optional_vars)
            for stmt in node.body:
                _visit(stmt)
            return
        if isinstance(node, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            for gen in node.generators:
                _visit(gen)
            if isinstance(node, ast.DictComp):
                _visit(node.key)
                _visit(node.value)
            else:
                _visit(node.elt)
            return
        if isinstance(node, ast.comprehension):
            _visit(node.iter)
            _invalidate_targets(node.target)
            for cond in node.ifs:
                _visit(cond)
            return
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            saved_env = dict(env)
            saved_al = dict(aliases)
            # Clear outer env so deferred references to mutable globals fall back conservatively to all literals,
            # while local assignments inside the body still resolve cleanly and never leak back out.
            env.clear()
            for child in ast.iter_child_nodes(node):
                _visit(child)
                if verdict[0] == "deny":
                    break
            env.clear()
            env.update(saved_env)
            aliases.clear()
            aliases.update(saved_al)
            return
        if isinstance(node, ast.If):
            _visit(node.test)
            pre_env = dict(env)
            pre_al = dict(aliases)
            for stmt in node.body:
                _visit(stmt)
            body_env = dict(env)
            body_al = dict(aliases)
            env.clear()
            env.update(pre_env)
            aliases.clear()
            aliases.update(pre_al)
            for stmt in node.orelse:
                _visit(stmt)
            else_env = dict(env)
            else_al = dict(aliases)
            env.clear()
            env.update(_merge_env_set([body_env, else_env]))
            aliases.clear()
            aliases.update(_merge_aliases(pre_al, [body_al, else_al]))
            return
        if isinstance(node, ast.ExceptHandler) and node.name:
            env.pop(node.name, None)
        if isinstance(node, ast.Call):
            _visit(node.func)
            for a in node.args:
                _visit(a)
            for kw in node.keywords:
                _visit(kw.value)
            if verdict[0] == "deny":
                return
            cname = _ast_dotted_name(node.func, aliases=aliases)
            if cname in ("open", "io.open", "builtins.open"):
                if _ast_open_is_writable(node, 1):
                    tgts = _resolve_arg_list(_ast_arg(node, 0, "file"))
                    _record(check_write_targets("python", tgts))
            elif cname in (
                "shutil.copy", "shutil.copy2", "shutil.copyfile", "shutil.copytree",
                "shutil.copymode", "shutil.copystat",
                "copy", "copy2", "copyfile", "copytree", "copymode", "copystat",
            ):
                src_node = _ast_arg(node, 0, "src")
                dst_node = _ast_arg(node, 1, "dst")
                if src_node is not None and dst_node is not None:
                    srcs = _resolve_arg_list(src_node)
                    dsts = _resolve_arg_list(dst_node)
                    eff = []
                    for d in dsts:
                        eff.extend(_effective_dest_paths(srcs, d, cwd))
                    _record(check_write_targets("python", eff))
                else:
                    _record(check_write_targets("python", list(all_lits)))
            elif cname in ("shutil.rmtree", "os.remove", "os.unlink", "os.rmdir", "rmtree", "remove", "unlink", "rmdir"):
                handled_call_funcs.add(node.func)
                tgts = _resolve_arg_list(_ast_arg(node, 0, "path"))
                _record(_check_delete_targets(tgts, "python", cwd, config, raw_original_command, branch_of=branch_of))
            elif cname in ("shutil.move", "os.rename", "os.replace", "move", "rename", "replace"):
                handled_call_funcs.add(node.func)
                src_node = _ast_arg(node, 0, "src")
                dst_node = _ast_arg(node, 1, "dst")
                if src_node is not None and dst_node is not None:
                    srcs = _resolve_arg_list(src_node)
                    dsts = _resolve_arg_list(dst_node)
                    for d in dsts or [""]:
                        _record(
                            _check_move_pair(
                                srcs, d, "inline `python`", cwd, config, raw_original_command, branch_of=branch_of
                            )
                        )
                else:
                    _record(
                        _check_move_pair(
                            list(all_lits), "", "inline `python`", cwd, config, raw_original_command, branch_of=branch_of
                        )
                    )
            elif isinstance(node.func, ast.Attribute):
                attr = node.func.attr
                rv, r_is_path = _ast_eval_path(node.func.value, env, aliases=aliases, cwd=cwd)
                if attr in ("write_text", "write_bytes"):
                    tgts = [rv] if rv else list(all_lits)
                    _record(check_write_targets("python", tgts))
                elif attr == "open" and r_is_path:
                    if _ast_open_is_writable(node, 0):
                        tgts = [rv] if rv else list(all_lits)
                        _record(check_write_targets("python", tgts))
                elif attr in ("unlink", "rmdir") and cname not in ("os.unlink", "os.rmdir"):
                    tgts = [rv] if rv else list(all_lits)
                    _record(_check_delete_targets(tgts, "python", cwd, config, raw_original_command, branch_of=branch_of))
                elif (attr == "rename" and cname != "os.rename") or (attr == "replace" and r_is_path):
                    srcs = [rv] if rv else list(all_lits)
                    tgt_node = _ast_arg(node, 0, "target")
                    dsts = _resolve_arg_list(tgt_node) if tgt_node is not None else [""]
                    for d in dsts or [""]:
                        _record(
                            _check_move_pair(
                                srcs, d, "inline `python`", cwd, config, raw_original_command, branch_of=branch_of
                            )
                        )
            return
        for child in ast.iter_child_nodes(node):
            _visit(child)
            if verdict[0] == "deny":
                return

    _visit(tree)
    # Conservatively check indirect references to destructive/move callables (e.g., map(os.remove, [...]))
    if verdict[0] != "deny":
        unhandled_del = False
        unhandled_move = False
        for n in ast.walk(tree):
            if n in handled_call_funcs or n in alias_rhs_nodes:
                continue
            if isinstance(n, (ast.Name, ast.Attribute)):
                dn = _ast_dotted_name(n, aliases=aliases)
                if dn in ("shutil.rmtree", "os.remove", "os.unlink", "os.rmdir"):
                    unhandled_del = True
                elif dn in ("shutil.move", "os.rename", "os.replace"):
                    unhandled_move = True
        if unhandled_del:
            _record(_check_delete_targets(all_lits, "python", cwd, config, raw_original_command, branch_of=branch_of))
        if unhandled_move and verdict[0] != "deny":
            _record(_check_move_pair(all_lits, "", "inline `python`", cwd, config, raw_original_command, branch_of=branch_of))
    return True, (verdict[0], verdict[1])


def _resolve_snippet_cwds(all_cmds, snippets, cwd):
    """Map each `(lang, code)` snippet in `snippets` to the `cd`-tracked working directory active at its invocation."""
    if not snippets:
        return []
    default_cwd = cwd or ""
    if not all_cmds:
        return [default_cwd for _ in snippets]
    # Walk all_cmds in execution order tracking `cd`/`pushd`/`Set-Location`, delegating snippet extraction
    # to `extract_wrapped_commands` so `-c`, `-Ic`, heredocs, and wrapper shells all match identically.
    found = []
    for cmd in all_cmds:
        stripped_cmd, heredoc_entries = extract_heredocs(cmd)
        hd_by_line = {}
        for hdr, body in heredoc_entries:
            hd_by_line.setdefault(hdr.strip(), []).append(body)
        folder = to_windows(default_cwd) if default_cwd else ""
        for seg, _ in iter_expanded_segments(cmd):
            tokens = strip_command_prefixes(tokenize_cmd(seg))
            if not tokens:
                continue
            head = basename_lower(tokens[0])
            if head in ("cd", "pushd", "set-location", "sl") and len(tokens) > 1:
                tgt = _expand_home_vars(_strip_flag_prefix(tokens[-1]))
                if tgt and not tgt.startswith(("$", "%")):
                    win_tgt = to_windows(tgt)
                    folder = win_tgt if (absolute(win_tgt) or not folder) else os.path.join(folder, win_tgt)
                continue
            matching_bodies = []
            for hdr_line, bodies in list(hd_by_line.items()):
                if bodies and (seg.strip() in hdr_line or hdr_line in seg.strip()):
                    if _find_unquoted_heredoc(seg):
                        matching_bodies.append(bodies.pop(0))
                        if not bodies:
                            hd_by_line.pop(hdr_line, None)
                        break
            for body in matching_bodies:
                if _is_python_bin(head):
                    found.append((("python", body), folder or default_cwd))
                elif head in NODE_BINS:
                    found.append((("node", body), folder or default_cwd))
                elif head in SCRIPT_BINS:
                    found.append(((head, body), folder or default_cwd))
            _, seg_snips, _ = extract_wrapped_commands(seg)
            for pair in seg_snips:
                found.append((pair, folder or default_cwd))
    result = []
    used = [False] * len(found)
    for pair in snippets:
        matched_dir = default_cwd
        for idx, (fpair, fdir) in enumerate(found):
            if not used[idx] and fpair == pair:
                used[idx] = True
                matched_dir = fdir
                break
        result.append(matched_dir)
    return result


def check_interpreter_snippets(snippets, cwd, config, raw_original_command="", branch_of=None, all_cmds=None):
    """Inspect python/node/perl/ruby code for direct destructive FS, move, or strict-credential write calls."""
    fs_del_re = re.compile(
        r"(?:\bshutil\.rmtree|\bos\.remove|\bos\.unlink|\bos\.rmdir|\bunlink\s*\(|\brmdir\s*\(|"
        r"\.(?:promises\.)?(?:rm|rmSync|unlink|unlinkSync|rmdir|rmdirSync)\s*\(|"
        r"\brimraf\b|\bFileUtils\.rm_rf\b|\bremove_tree\b)"
    )
    fs_move_re = re.compile(
        r"(?:\bshutil\.move|\bos\.rename|\bos\.replace|\.(?:promises\.)?rename(?:Sync)?\s*\(|\bFileUtils\.mv\b)"
    )
    fs_del_open_re = re.compile(
        r"(?:\bshutil\.rmtree|\bos\.remove|\bos\.unlink|\bos\.rmdir|\bunlink|\brmdir|"
        r"\.(?:promises\.)?(?:rm|rmSync|unlink|unlinkSync|rmdir|rmdirSync)|"
        r"\brimraf|\bFileUtils\.rm_rf|\bremove_tree)\s*\("
    )
    fs_move_open_re = re.compile(
        r"(?:\bshutil\.move|\bos\.rename|\bos\.replace|\.(?:promises\.)?rename(?:Sync)?|\bFileUtils\.mv)\s*\("
    )
    open_call_re = re.compile(
        r"(?:(?<!\.)\bopen|\b(?:io|File|IO)\.open|\bfs\.(?:promises\.)?open(?:Sync)?|"
        r"\brequire\s*\(\s*['\"](?:node:)?fs(?:/promises)?['\"]\s*\)\.(?:promises\.)?open(?:Sync)?)\s*\("
    )
    path_write_re = re.compile(r"\bPath\s*\(")
    path_chain_method_re = re.compile(r"\s*\.\s*(write_text|write_bytes|open|rename|replace|unlink|rmdir)\s*\(")
    js_write_re = re.compile(
        r"(?:\.(?:promises\.)?(?:writeFile|writeFileSync|appendFile|appendFileSync)|\b(?:File|IO)\.write)\s*\("
    )
    copy_open_re = re.compile(r"(?:\bshutil\.copy\w*|\.(?:promises\.)?(?:copyFile|copyFileSync))\s*\(")
    lit_re = re.compile(r"""(?:'([^']{1,300})'|"([^"]{1,300})")""")
    pending_ask = (None, "")
    snippet_cwds = _resolve_snippet_cwds(all_cmds, snippets, cwd)

    for (lang, code), snip_cwd in zip(snippets, snippet_cwds):
        def _check_write_targets(lang, target_lits, _cwd=snip_cwd):
            nonlocal pending_ask
            for lit in target_lits:
                cred_verdict, cred_hit = _matches_strict_cred_dir(lit, _cwd)
                if cred_verdict == "deny":
                    return (
                        "deny",
                        f"Blocked: inline `{lang}` file write targets {cred_hit}, which holds human-owned credentials or tool-approval state.",
                    )
                if cred_verdict == "ask" and not pending_ask[0]:
                    pending_ask = (
                        "ask",
                        f"This inline `{lang}` write targets {cred_hit}; confirm before modifying SSH known hosts.",
                    )
                tier, area = should_ask_steering_path(lit, _cwd, config, branch_of=branch_of)
                if tier and not pending_ask[0]:
                    pending_ask = ("ask", _steering_ask_message(tier, area, f"Inline `{lang}` write to"))
            return None, ""

        if lang == "python":
            parsed_ok, py_verdict = _check_python_ast_snippet(
                code, snip_cwd, config, raw_original_command, branch_of, _check_write_targets
            )
            if parsed_ok:
                if py_verdict[0] == "deny":
                    return py_verdict
                if py_verdict[0] == "ask" and not pending_ask[0]:
                    pending_ask = py_verdict
                continue
        all_lits = [a or b for a, b in lit_re.findall(code) if (a or b)]
        assigns = _extract_snippet_assignments(code)

        # Python Path(...)[ / '...'].write_text/write_bytes/open/rename/replace/unlink/rmdir
        path_handled_method_positions = set()
        for pos, arg_str in _iter_call_args(code, path_write_re):
            close_idx = code.find("(", pos) + 1 + len(arg_str) + 1
            slash_extra, after_slash = _consume_path_slash_parts(code, close_idx)
            chain_start = after_slash
            if chain_start < len(code) and code[chain_start] == ")":
                chain_start += 1
            m_chain = path_chain_method_re.match(code[chain_start:])
            if not m_chain:
                continue
            method_name = m_chain.group(1)
            method_start = chain_start + m_chain.start(1)
            path_handled_method_positions.add(method_start)
            vmap = _var_map_before(assigns, pos)
            path_args = _split_top_level_args(arg_str)
            if not path_args:
                recv_targets = list(all_lits)
            elif len(path_args) == 1:
                recv_targets = _resolve_call_arg_targets(path_args[0], vmap, all_lits, lit_re)
            else:
                comp_lists = [_resolve_call_arg_targets(pa, vmap, all_lits, lit_re) for pa in path_args]
                if all(len(cl) == 1 for cl in comp_lists):
                    joined = "/".join(cl[0].rstrip("/\\") for cl in comp_lists)
                    recv_targets = [joined]
                else:
                    recv_targets = [item for cl in comp_lists for item in cl]
            if slash_extra:
                recv_targets = ["/".join([r.rstrip("/\\")] + slash_extra) for r in recv_targets]
            # Extract balanced arguments of the chained method call
            chain_tail = code[chain_start:]
            chain_calls = list(_iter_call_args(chain_tail, re.compile(r"^\s*\.\s*" + re.escape(method_name) + r"\s*\(")))
            method_arg_str = chain_calls[0][1] if chain_calls else ""
            method_args = _split_top_level_args(method_arg_str)

            if method_name in ("write_text", "write_bytes"):
                v_w = _check_write_targets(lang, recv_targets)
                if v_w[0] == "deny":
                    return v_w
            elif method_name == "open":
                if _is_writable_open_mode(method_args, lit_re, positional_index=0):
                    v_w = _check_write_targets(lang, recv_targets)
                    if v_w[0] == "deny":
                        return v_w
            elif method_name in ("unlink", "rmdir"):
                v_d = _check_delete_targets(recv_targets, lang, snip_cwd, config, raw_original_command, branch_of=branch_of)
                if v_d[0] == "deny":
                    return v_d
                if v_d[0] == "ask" and not pending_ask[0]:
                    pending_ask = v_d
            elif method_name in ("rename", "replace"):
                dst_targets = (
                    _resolve_call_arg_targets(method_args[0], vmap, all_lits, lit_re)
                    if method_args
                    else [""]
                )
                for dst_cand in dst_targets or [""]:
                    v_m = _check_move_pair(
                        recv_targets, dst_cand, f"inline `{lang}`", snip_cwd, config, raw_original_command, branch_of=branch_of
                    )
                    if v_m[0] == "deny":
                        return v_m
                    if v_m[0] == "ask" and not pending_ask[0]:
                        pending_ask = v_m

        # Variable-bound pathlib receiver methods (`p = Path(...); p.write_text/write_bytes/open/replace/unlink/rmdir(...)`)
        var_path_method_re = re.compile(
            r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\.\s*(write_text|write_bytes|open|replace|unlink|rmdir)\s*\("
        )
        for pos, arg_str in _iter_call_args(code, var_path_method_re):
            m_vm = var_path_method_re.match(code, pos)
            if not m_vm:
                continue
            recv_var, method_name = m_vm.group(1), m_vm.group(2)
            if recv_var in ("io", "os", "fs", "promises", "shutil", "FileUtils"):
                continue
            vmap, path_vars = _var_state_before(assigns, pos)
            if recv_var not in path_vars:
                continue
            recv_targets = list(vmap[recv_var])
            method_args = _split_top_level_args(arg_str)
            if method_name in ("write_text", "write_bytes"):
                v_w = _check_write_targets(lang, recv_targets)
                if v_w[0] == "deny":
                    return v_w
            elif method_name == "open":
                if _is_writable_open_mode(method_args, lit_re, positional_index=0):
                    v_w = _check_write_targets(lang, recv_targets)
                    if v_w[0] == "deny":
                        return v_w
            elif method_name in ("unlink", "rmdir"):
                path_handled_method_positions.add(m_vm.start(2))
                v_d = _check_delete_targets(recv_targets, lang, snip_cwd, config, raw_original_command, branch_of=branch_of)
                if v_d[0] == "deny":
                    return v_d
                if v_d[0] == "ask" and not pending_ask[0]:
                    pending_ask = v_d
            elif method_name == "replace":
                dst_targets = (
                    _resolve_call_arg_targets(method_args[0], vmap, all_lits, lit_re)
                    if method_args
                    else [""]
                )
                for dst_cand in dst_targets or [""]:
                    v_m = _check_move_pair(
                        recv_targets, dst_cand, f"inline `{lang}`", snip_cwd, config, raw_original_command, branch_of=branch_of
                    )
                    if v_m[0] == "deny":
                        return v_m
                    if v_m[0] == "ask" and not pending_ask[0]:
                        pending_ask = v_m

        # open / io.open / File.open / IO.open / fs.open / fs.openSync(..., 'w'|'a'|'x'|'r+'|mode='w')
        for pos, arg_str in _iter_call_args(code, open_call_re):
            if any(abs(pos - mp) <= 1 for mp in path_handled_method_positions):
                continue
            call_args = _split_top_level_args(arg_str)
            if not call_args or not _is_writable_open_mode(call_args, lit_re, positional_index=1):
                continue
            v_w = _check_write_targets(lang, _resolve_call_arg_targets(call_args[0], _var_map_before(assigns, pos), all_lits, lit_re))
            if v_w[0] == "deny":
                return v_w

        # Node fs.writeFile / writeFileSync / appendFile / appendFileSync and Ruby File.write / IO.write
        for pos, arg_str in _iter_call_args(code, js_write_re):
            call_args = _split_top_level_args(arg_str)
            v_w = _check_write_targets(
                lang,
                _resolve_call_arg_targets(call_args[0], _var_map_before(assigns, pos), all_lits, lit_re) if call_args else all_lits,
            )
            if v_w[0] == "deny":
                return v_w

        # Python shutil.copy* and Node fs.copyFile* (resolving directory destinations via source basename)
        for pos, arg_str in _iter_call_args(code, copy_open_re):
            call_args = _split_top_level_args(arg_str)
            vmap = _var_map_before(assigns, pos)
            if len(call_args) >= 2:
                srcs = _resolve_call_arg_targets(call_args[0], vmap, all_lits, lit_re)
                dsts = _resolve_call_arg_targets(call_args[1], vmap, all_lits, lit_re)
                eff_dsts = []
                for d in dsts:
                    eff_dsts.extend(_effective_dest_paths(srcs, d, snip_cwd))
                v_w = _check_write_targets(lang, eff_dsts)
            else:
                v_w = _check_write_targets(
                    lang,
                    _resolve_call_arg_targets(call_args[0], vmap, all_lits, lit_re) if call_args else all_lits,
                )
            if v_w[0] == "deny":
                return v_w

        has_del = bool(fs_del_re.search(code))
        has_move = bool(fs_move_re.search(code))
        if not has_del and not has_move:
            continue
        if has_del:
            del_calls = [
                (p, a)
                for p, a in _iter_call_args(code, fs_del_open_re)
                if not any(abs(p - mp) <= 1 for mp in path_handled_method_positions)
            ]
            del_lits = []
            if not del_calls and not path_handled_method_positions:
                del_lits = list(all_lits)
            else:
                for pos, arg_str in del_calls:
                    call_args = _split_top_level_args(arg_str)
                    if not call_args:
                        del_lits.extend(all_lits)
                    else:
                        vmap = _var_map_before(assigns, pos)
                        for ca in call_args:
                            ca_s = ca.strip()
                            if ca_s.startswith("{") or "=>" in ca_s or re.match(r"^[A-Za-z_][A-Za-z0-9_]*\s*=", ca_s):
                                continue
                            del_lits.extend(_resolve_call_arg_targets(ca, vmap, all_lits, lit_re))
            if del_lits:
                verdict = _check_delete_targets(del_lits, lang, snip_cwd, config, raw_original_command, branch_of=branch_of)
                if verdict[0] == "deny":
                    return verdict
                if verdict[0] == "ask" and not pending_ask[0]:
                    pending_ask = verdict
        if has_move:
            move_calls = [
                (p, a)
                for p, a in _iter_call_args(code, fs_move_open_re)
                if not any(abs(p - mp) <= 1 for mp in path_handled_method_positions)
            ]
            if not move_calls and not path_handled_method_positions:
                verdict = _check_move_pair(
                    all_lits, "", f"inline `{lang}`", snip_cwd, config, raw_original_command, branch_of=branch_of
                )
                if verdict[0] == "deny":
                    return verdict
                if verdict[0] == "ask" and not pending_ask[0]:
                    pending_ask = verdict
            else:
                for pos, arg_str in move_calls:
                    call_args = _split_top_level_args(arg_str)
                    vmap = _var_map_before(assigns, pos)
                    if len(call_args) < 2:
                        m_recv = re.search(r"([A-Za-z_][A-Za-z0-9_]*)\s*$", code[:pos])
                        recv_name = m_recv.group(1) if m_recv else ""
                        mv_srcs = list(vmap[recv_name]) if recv_name and recv_name in vmap else list(all_lits)
                        mv_dsts = _resolve_call_arg_targets(call_args[0], vmap, all_lits, lit_re) if call_args else [""]
                        verdict = (None, "")
                        for dst_cand in mv_dsts or [""]:
                            v_pair = _check_move_pair(
                                mv_srcs, dst_cand, f"inline `{lang}`", snip_cwd, config, raw_original_command, branch_of=branch_of
                            )
                            if v_pair[0] == "deny":
                                verdict = v_pair
                                break
                            if v_pair[0] == "ask" and not verdict[0]:
                                verdict = v_pair
                    else:
                        mv_srcs = _resolve_call_arg_targets(call_args[0], vmap, all_lits, lit_re)
                        mv_dsts = _resolve_call_arg_targets(call_args[1], vmap, all_lits, lit_re)
                        verdict = (None, "")
                        for dst_cand in mv_dsts or [""]:
                            v_pair = _check_move_pair(
                                mv_srcs, dst_cand, f"inline `{lang}`", snip_cwd, config, raw_original_command, branch_of=branch_of
                            )
                            if v_pair[0] == "deny":
                                verdict = v_pair
                                break
                            if v_pair[0] == "ask" and not verdict[0]:
                                verdict = v_pair
                    if verdict[0] == "deny":
                        return verdict
                    if verdict[0] == "ask" and not pending_ask[0]:
                        pending_ask = verdict
    return pending_ask


# ------------------------------------------------------------------ shared-checkout guard (R7, A2)


def _is_git_worktree(repo_root, config):
    if config.is_worktree_fn is not None:
        return bool(config.is_worktree_fn(repo_root))
    if not repo_root:
        return False
    dot_git = os.path.join(repo_root, ".git")
    return os.path.isfile(dot_git)


def _is_shared_checkout_dir(target_dir, config):
    target_norm = norm_path(target_dir)
    if not target_norm:
        return False
    for sc in config.shared_checkouts:
        if is_under(target_norm, sc):
            return not _is_git_worktree(sc, config)
    if config.repo_is_shared_checkout and config.repo_root:
        repo_norm = norm_path(config.repo_root)
        if is_under(target_norm, repo_norm):
            return not _is_git_worktree(config.repo_root, config)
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


def get_repo_merge_mode(target_dir, config, base_cwd=""):
    """Return effective merge mode ('owner-only', 'validated-auto', or '') for `target_dir`.

    Compares working-tree `.claude/harness.md` against local `refs/remotes/origin/<default>:.claude/harness.md`
    when inside a real git repo and returns the stricter mode (`owner-only` > `validated-auto` > '').
    """
    wt_mode = ""
    repo_root = ""

    def _cfg_mode(cfg):
        if not cfg:
            return ""
        if cfg.repo_owner_only_merge:
            return "owner-only"
        return cfg.repo_merge_mode or ""

    if not target_dir:
        wt_mode = _cfg_mode(config)
        repo_root = config.repo_root if config else ""
    else:
        t_norm = norm_path(target_dir)
        cfg_applies = False
        if config:
            if config.repo_root and is_under(t_norm, norm_path(config.repo_root)):
                cfg_applies = True
                repo_root = config.repo_root
            elif not config.repo_root and (not base_cwd or is_under(t_norm, norm_path(base_cwd))):
                cfg_applies = True
        if cfg_applies:
            wt_mode = _stricter_merge_mode(wt_mode, _cfg_mode(config))
        other_root = find_repo_root(target_dir)
        if other_root:
            repo_root = other_root
            if not config or not config.repo_root or norm_path(other_root) != norm_path(config.repo_root):
                hmd = os.path.join(other_root, ".claude", "harness.md")
                try:
                    if os.path.isfile(hmd):
                        with open(hmd, encoding="utf-8", errors="ignore") as f:
                            wt_mode = _stricter_merge_mode(wt_mode, parse_merge_policy(f.read())[0])
                except Exception:
                    pass

    if repo_root and os.path.exists(os.path.join(repo_root, ".git")):
        base_mode = _read_base_ref_merge_mode(repo_root)
        wt_mode = _stricter_merge_mode(wt_mode, base_mode)
    return wt_mode


def is_owner_only_merge_dir(target_dir, config, base_cwd=""):
    """True when target_dir belongs to a repo whose .claude/harness.md requires owner approval to merge."""
    return get_repo_merge_mode(target_dir, config, base_cwd=base_cwd) == "owner-only"


def check_shared_checkout(command, cwd, config):
    """Deny branch/working-tree mutation inside an opted-in shared checkout (never in a worktree)."""
    folder = to_windows(cwd)
    for seg, _ in iter_expanded_segments(command):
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


# ------------------------------------------------------------------ lane binding & noAccessPaths (0.6.1)


def _single_norm_lane(cand_norm, lane_roots):
    """Return longest matching prefix's lane ID for one normalized candidate path."""
    if not cand_norm or not lane_roots:
        return ""
    best_prefix = ""
    best_lane = ""
    for prefix, lane in lane_roots.items():
        if is_under(cand_norm, prefix) and len(prefix) > len(best_prefix):
            best_prefix = prefix
            best_lane = lane
    return best_lane


def resolve_path_lanes(raw_target, cwd, lane_roots):
    """Return ordered list of distinct non-empty lane IDs resolved across logical + realpath candidates."""
    if not raw_target or not lane_roots:
        return []
    lanes = []
    for cand in norm_real_paths(raw_target, cwd=cwd):
        ln = _single_norm_lane(cand, lane_roots)
        if ln and ln not in lanes:
            lanes.append(ln)
    return lanes


def resolve_path_lane(raw_target, cwd, lane_roots):
    """Return single longest-prefix lane ID for `raw_target` (or '' if unmapped)."""
    lanes = resolve_path_lanes(raw_target, cwd, lane_roots)
    return lanes[0] if lanes else ""


def _read_other_repo_lane(raw_target, cwd, current_repo_root):
    """If `raw_target` points into a different Git repo, read its `.claude/harness.md` Lane tag."""
    if not raw_target:
        return ""
    cleaned = _expand_home_vars(_strip_flag_prefix(raw_target))
    if not cleaned or cleaned.startswith(("$", "%", "-")):
        return ""
    fs_cand = to_windows(cleaned)
    if not absolute(fs_cand) and cwd:
        fs_cand = os.path.join(to_windows(cwd), fs_cand)
    probe_cands = []
    try:
        real_cand = os.path.realpath(fs_cand)
        if real_cand:
            probe_cands.append(real_cand)
    except Exception:
        pass
    if fs_cand not in probe_cands:
        probe_cands.append(fs_cand)
    for cand in probe_cands:
        probe_dir = cand if os.path.isdir(cand) else os.path.dirname(cand)
        other_root = find_repo_root(probe_dir)
        if not other_root:
            continue
        if current_repo_root and norm_path(other_root) == norm_path(current_repo_root):
            continue
        hmd = os.path.join(other_root, ".claude", "harness.md")
        try:
            if os.path.isfile(hmd):
                with open(hmd, encoding="utf-8", errors="ignore") as f:
                    m_lane = re.search(r"-\s*\*\*Lane:\*\*\s*`([^`]+)`", f.read(), re.I)
                if m_lane:
                    ln = m_lane.group(1).strip().lower()
                    if ln and not any(ch in ln for ch in "<> "):
                        return ln
        except Exception:
            pass
    return ""


def resolve_effective_lane(cwd, target_paths, config):
    """Return (effective_lane, conflict_reason) comparing `laneRoots` and `.claude/harness.md`."""
    cwd_lanes = resolve_path_lanes(cwd, "", config.lane_roots) if cwd else []
    if len(cwd_lanes) > 1:
        return "", f"Lane conflict on working directory: symlink crosses {cwd_lanes}"
    root_lane = cwd_lanes[0] if cwd_lanes else ""
    repo_lane = (config.repo_lane or "").strip().lower()

    if root_lane and repo_lane and root_lane != repo_lane:
        return (
            "",
            f"Lane conflict: path root is '{root_lane}' while .claude/harness.md declares '{repo_lane}'",
        )

    eff_lane = repo_lane or root_lane

    for tp in target_paths or []:
        tp_lanes = resolve_path_lanes(tp, cwd, config.lane_roots)
        if len(tp_lanes) > 1:
            return "", f"Lane conflict on target '{tp}': symlink crosses {tp_lanes}"
        tp_root_lane = tp_lanes[0] if tp_lanes else ""
        tp_repo_lane = _read_other_repo_lane(tp, cwd, config.repo_root)
        if tp_root_lane and tp_repo_lane and tp_root_lane != tp_repo_lane:
            return (
                "",
                f"Lane conflict on target '{tp}': path root is '{tp_root_lane}' while target .claude/harness.md declares '{tp_repo_lane}'",
            )
        tp_lane = tp_repo_lane or tp_root_lane
        if tp_lane and config.lane_check_enabled and tp_lane not in config.allowed_lanes:
            return tp_lane, ""

    return eff_lane, ""


def _matches_nap_entry(cand_norm, nap_pattern):
    """True when `cand_norm` is equal to or inside `nap_pattern` (supporting `*` single-segment wildcards)."""
    if not cand_norm or not nap_pattern:
        return False
    if "*" not in nap_pattern:
        return is_under(cand_norm, nap_pattern)
    pat_clean = nap_pattern.rstrip("/")
    regex = "^" + "[^/]+".join(re.escape(part) for part in pat_clean.split("*")) + r"(?:/|$)"
    return bool(re.match(regex, cand_norm))


def _is_ancestor_of_pattern(cand_norm, pattern_norm):
    """True when directory `cand_norm` equals or is a parent directory containing `pattern_norm`."""
    if not cand_norm or not pattern_norm:
        return False
    if _matches_nap_entry(cand_norm, pattern_norm):
        return True
    if cand_norm == "/" and pattern_norm.startswith("/"):
        return True
    c_segs = [s for s in cand_norm.rstrip("/").split("/") if s]
    p_segs = [s for s in pattern_norm.rstrip("/").split("/") if s]
    if not c_segs or len(c_segs) > len(p_segs):
        return False
    return all(ps == "*" or cs == ps for cs, ps in zip(c_segs, p_segs))


def match_no_access_path(raw_target, cwd, config):
    """Return the matched normalized `noAccessPaths` pattern for `raw_target`, or ''."""
    if not raw_target or not config or not config.no_access_paths:
        return ""
    for cand in norm_real_paths(raw_target, cwd=cwd):
        for nap in config.no_access_paths:
            if _matches_nap_entry(cand, nap):
                return nap
    return ""


def match_ancestor_no_access_path(raw_search_root, cwd, config):
    """Return a `noAccessPaths` entry located inside `raw_search_root` (parent-folder recursive search check)."""
    if not raw_search_root or not config or not config.no_access_paths:
        return ""
    for cand in norm_real_paths(raw_search_root, cwd=cwd):
        for nap in config.no_access_paths:
            if _is_ancestor_of_pattern(cand, nap):
                return nap
    return ""


def check_no_access_paths(targets, cwd, config, search_roots=None):
    """Return ('deny', reason) if `cwd`, `targets`, or recursive `search_roots` hit `config.no_access_paths`."""
    if not config or not config.no_access_paths:
        return None, ""
    if cwd:
        hit_cwd = match_no_access_path(cwd, "", config)
        if hit_cwd:
            return (
                "deny",
                f"Blocked (noAccessPaths): working directory is inside restricted path ({hit_cwd}).",
            )
    for tgt in targets or []:
        hit = match_no_access_path(tgt, cwd, config)
        if hit:
            return (
                "deny",
                f"Blocked (noAccessPaths): target '{tgt}' resolves inside restricted path ({hit}).",
            )
    for sroot in search_roots or []:
        hit_anc = match_ancestor_no_access_path(sroot, cwd, config)
        if hit_anc:
            return (
                "deny",
                f"Blocked (noAccessPaths): recursive search root '{sroot}' contains restricted path ({hit_anc}). "
                "Narrow the search path or glob to a non-restricted subdirectory.",
            )
    return None, ""


def check_search_roots_lane_isolation(search_roots, cwd, config):
    """Deny recursive searches starting above any disallowed `laneRoots` directory."""
    if not config or not config.lane_check_enabled or not config.lane_roots:
        return None, ""
    for sroot in search_roots or []:
        for cand in norm_real_paths(sroot, cwd=cwd):
            # Check if search root itself resolves to a disallowed lane
            own_lane = _single_norm_lane(cand, config.lane_roots)
            if own_lane and own_lane not in config.allowed_lanes:
                return (
                    "deny",
                    f"Blocked (lane isolation): search root '{sroot}' belongs to lane '{own_lane}' "
                    f"(allowedLanes={config.allowed_lanes}).",
                )
            # Check if search root is an ancestor of any disallowed lane root
            for prefix, lane in config.lane_roots.items():
                if lane not in config.allowed_lanes and is_under(prefix, cand):
                    return (
                        "deny",
                        f"Blocked (lane isolation): recursive search root '{sroot}' spans disallowed lane '{lane}' ({prefix}). "
                        "Narrow the search path to an allowed repository.",
                    )
    return None, ""


_ALWAYS_RECURSIVE_SEARCH_HEADS = {
    "rg", "rg.exe", "ripgrep", "ag", "ack", "fd", "fd.exe", "fdfind", "find", "find.exe", "tree", "tree.com", "tree.exe",
}
_RG_VALUE_FLAGS = {
    "-g", "--glob", "--iglob", "-t", "--type", "-T", "--type-not", "-m", "--max-count",
    "-A", "-B", "-C", "--context", "--max-depth", "-d", "--threads", "-j", "-e", "--regexp",
    "-f", "--file", "--encoding", "-E", "--max-filesize", "--pre",
}
_GREP_VALUE_FLAGS = {
    "-e", "--regexp", "-f", "--file", "-m", "--max-count", "-A", "-B", "-C",
    "--include", "--exclude", "--exclude-dir", "--exclude-from", "-d", "--directories",
}


def non_wildcard_dir_prefix(glob_str):
    """Return literal leading directory segments ONLY when a single positive glob narrows to a subdirectory.

    Returns '' for bare filenames (`package.json`), negations (`!foo/**`), parent traversal (`..`),
    brace/multi-pattern globs (`{a,b}/**`, `a/**,b/**`, `a/** b/**`), or wildcard first segments.
    """
    if not isinstance(glob_str, str):
        return ""
    s = glob_str.strip()
    if not s or s.startswith("!") or any(ch in s for ch in "{},;"):
        return ""
    ws_parts = s.split()
    if len(ws_parts) > 1 and sum(1 for w in ws_parts if any(c in w for c in "/*?[")) > 1:
        return ""
    p_clean = s.replace("\\", "/")
    if "/" not in p_clean:
        return ""
    raw_parts = p_clean.split("/")
    if any(part == ".." for part in raw_parts):
        return ""
    dir_candidates = raw_parts[:-1]
    parts = []
    for idx, part in enumerate(dir_candidates):
        if idx == 0 and part == "" and p_clean.startswith("/"):
            parts.append("")
            continue
        if not part or part in (".", "..") or any(ch in part for ch in "*?[{]!"):
            break
        parts.append(part)
    if not parts or parts == [""]:
        return ""
    return "/".join(parts)


def _trim_wildcard_search_root(raw_root, folder):
    """Strip wildcard suffixes from shell search targets (e.g. `C:/docs/*` -> `C:/docs`, `*` -> `folder`)."""
    if not raw_root:
        return folder or "."
    cleaned = _strip_flag_prefix(raw_root)
    if not cleaned:
        return folder or "."
    if not any(ch in cleaned for ch in "*?["):
        return cleaned
    norm_sl = cleaned.replace("\\", "/")
    segs = norm_sl.split("/")
    kept = []
    for idx, seg in enumerate(segs):
        if idx == 0 and seg == "" and norm_sl.startswith("/"):
            kept.append("")
            continue
        if any(ch in seg for ch in "*?["):
            break
        kept.append(seg)
    if not kept or kept == ["."]:
        return folder or "."
    if kept == [""]:
        return "/"
    if len(kept) == 1 and re.fullmatch(r"[A-Za-z]:", kept[0]):
        return kept[0] + "/"
    return "/".join(kept)


def update_git_env_state(seg, raw_tokens, git_env):
    """Track standalone `$env:GIT_DIR=...` / `export GIT_DIR=...` / `GIT_DIR=...` across statements."""
    s = seg.strip()
    m_ps = re.match(r"^\$(?:\{)?env:(GIT_DIR|GIT_WORK_TREE)(?:\})?\s*=\s*(.+)$", s, re.I)
    if m_ps:
        git_env[m_ps.group(1).upper()] = _unquote_literal(m_ps.group(2))
        return True
    if raw_tokens and basename_lower(raw_tokens[0]) == "export":
        for tok in raw_tokens[1:]:
            if "=" in tok:
                k, v = tok.split("=", 1)
                if k in ("GIT_DIR", "GIT_WORK_TREE"):
                    git_env[k] = _unquote_literal(v)
        return True
    if len(raw_tokens) == 1 and "=" in raw_tokens[0]:
        k, v = raw_tokens[0].split("=", 1)
        if k in ("GIT_DIR", "GIT_WORK_TREE"):
            git_env[k] = _unquote_literal(v)
            return True
    return False


def resolve_git_Invocation_dirs(raw_tokens, stripped_tokens, folder, git_env=None):
    """Resolve `(repo_dir, work_dir, sub)` honoring cumulative `-C`, `--git-dir`, `--work-tree`, and `GIT_DIR`.

    Real `git` applies all `-C` flags first and resolves relative `--git-dir`, `--work-tree`, `GIT_DIR`,
    and `GIT_WORK_TREE` values against the resulting `cur_c` directory.
    """
    env_git_dir = (git_env or {}).get("GIT_DIR", "")
    env_work_tree = (git_env or {}).get("GIT_WORK_TREE", "")
    for rt in raw_tokens:
        if rt.startswith("GIT_DIR="):
            env_git_dir = _unquote_literal(rt.split("=", 1)[1])
        elif rt.startswith("GIT_WORK_TREE="):
            env_work_tree = _unquote_literal(rt.split("=", 1)[1])

    cur_c = folder
    raw_git_dir = ""
    raw_work_tree = ""
    i = 1
    while i < len(stripped_tokens) and stripped_tokens[i].startswith("-"):
        opt = stripped_tokens[i]
        if opt == "-C" and i + 1 < len(stripped_tokens):
            c_val = to_windows(_expand_home_vars(stripped_tokens[i + 1]))
            cur_c = c_val if (absolute(c_val) or not cur_c) else os.path.join(cur_c, c_val)
            i += 2
            continue
        if opt.startswith("-C") and len(opt) > 2:
            c_val = to_windows(_expand_home_vars(opt[2:]))
            cur_c = c_val if (absolute(c_val) or not cur_c) else os.path.join(cur_c, c_val)
            i += 1
            continue
        if opt == "--git-dir" and i + 1 < len(stripped_tokens):
            raw_git_dir = stripped_tokens[i + 1]
            i += 2
            continue
        if opt.startswith("--git-dir="):
            raw_git_dir = opt.split("=", 1)[1]
            i += 1
            continue
        if opt == "--work-tree" and i + 1 < len(stripped_tokens):
            raw_work_tree = stripped_tokens[i + 1]
            i += 2
            continue
        if opt.startswith("--work-tree="):
            raw_work_tree = opt.split("=", 1)[1]
            i += 1
            continue
        if opt in ("-c", "--namespace", "--super-prefix") and i + 1 < len(stripped_tokens):
            i += 2
            continue
        i += 1

    sub = stripped_tokens[i] if i < len(stripped_tokens) else ""

    eff_git_raw = raw_git_dir or env_git_dir
    eff_wt_raw = raw_work_tree or env_work_tree

    if eff_git_raw:
        g_val = to_windows(_expand_home_vars(eff_git_raw))
        resolved_gd = g_val if (absolute(g_val) or not cur_c) else os.path.join(cur_c, g_val)
        gd_norm = os.path.normpath(resolved_gd)
        if basename_lower(gd_norm) == ".git":
            repo_dir = os.path.dirname(gd_norm) or gd_norm
        else:
            repo_dir = gd_norm
    else:
        repo_dir = cur_c

    if eff_wt_raw:
        w_val = to_windows(_expand_home_vars(eff_wt_raw))
        resolved_wt = w_val if (absolute(w_val) or not cur_c) else os.path.join(cur_c, w_val)
        work_dir = os.path.normpath(resolved_wt)
    else:
        work_dir = ""

    return repo_dir, work_dir, sub


def _extract_recursive_shell_search_roots(head, tokens, folder):
    """Return list of search root paths if `(head, tokens)` performs a recursive directory search, else []."""
    cleaned = strip_redirections(tokens)
    args = cleaned[1:]
    if head in ("find", "find.exe"):
        return [_trim_wildcard_search_root(p, folder) for p in _extract_find_paths(cleaned)]
    if head in ("tree", "tree.com", "tree.exe"):
        pos = [a for a in args if not a.startswith("-") and not re.fullmatch(r"/[A-Za-z?]", a)]
        return [_trim_wildcard_search_root(p, folder) for p in (pos or [folder or "."])]
    if head in ("ls", "ls.exe"):
        is_rec = any(
            a == "--recursive"
            or (a.startswith("-") and not a.startswith("--") and "R" in a[1:])
            or re.fullmatch(r"-(?:r|re|rec|recu|recur|recurs|recurse)(?::\$?true)?", a, re.I)
            or re.fullmatch(r"-depth(?::\d+)?", a, re.I)
            for a in args
        )
        if not is_rec:
            return []
        return [_trim_wildcard_search_root(p, folder) for p in (_extract_gci_targets(cleaned) or [folder or "."])]
    if head in ("get-childitem", "gci", "dir"):
        is_rec = any(
            re.fullmatch(r"-(?:r|re|rec|recu|recur|recurs|recurse|s)(?::\$?true)?", a, re.I)
            or re.fullmatch(r"-depth(?::\d+)?", a, re.I)
            or a.lower() == "/s"
            for a in args
        )
        if not is_rec:
            return []
        return [_trim_wildcard_search_root(p, folder) for p in (_extract_gci_targets(cleaned) or [folder or "."])]
    if head in ("grep", "grep.exe", "egrep", "fgrep"):
        is_rec = False
        for idx, a in enumerate(args):
            if a in ("--recursive", "--dereference-recursive"):
                is_rec = True
            elif a.startswith("--directories=") and a.split("=", 1)[1] == "recurse":
                is_rec = True
            elif a == "-d" and idx + 1 < len(args) and args[idx + 1] == "recurse":
                is_rec = True
            elif a.startswith("-") and not a.startswith("--") and ("r" in a[1:] or "R" in a[1:]):
                is_rec = True
        if not is_rec:
            return []
        has_explicit_pat = any(
            a in ("-e", "-f", "--regexp", "--file")
            or a.startswith(("--regexp=", "--file=", "-e", "-f"))
            or bool(re.match(r"^-[inrvRlLwxcqhsbHoFEGPaU]+[ef]", a))
            for a in args
        )
        pos = []
        i = 0
        while i < len(args):
            a = args[i]
            if a == "--":
                pos.extend(args[i + 1 :])
                break
            if a in _GREP_VALUE_FLAGS and i + 1 < len(args):
                i += 2
                continue
            if a.startswith("-"):
                i += 1
                continue
            pos.append(a)
            i += 1
        paths = pos if has_explicit_pat else pos[1:]
        return [_trim_wildcard_search_root(p, folder) for p in (paths or [folder or "."])]
    if head in _ALWAYS_RECURSIVE_SEARCH_HEADS:
        if head in ("fd", "fd.exe", "fdfind"):
            val_flags = {"-E", "--exclude", "-e", "--extension", "-t", "--type", "-d", "--max-depth", "--search-path"}
            pos = []
            search_paths = []
            i = 0
            while i < len(args):
                a = args[i]
                if a == "--":
                    pos.extend(args[i + 1 :])
                    break
                if a == "--search-path" and i + 1 < len(args):
                    search_paths.append(args[i + 1])
                    i += 2
                    continue
                if a in val_flags and i + 1 < len(args):
                    i += 2
                    continue
                if a.startswith("-"):
                    i += 1
                    continue
                pos.append(a)
                i += 1
            paths = search_paths + (pos[1:] if len(pos) >= 2 else [])
            return [_trim_wildcard_search_root(p, folder) for p in (paths or [folder or "."])]
        # rg / ag / ack
        has_explicit_pat = any(
            a in ("-e", "-f", "--regexp", "--file")
            or a.startswith(("--regexp=", "--file=", "-e", "-f"))
            or bool(re.match(r"^-[invlLwxcqhsbHoFPaUS.]+[ef]", a))
            for a in args
        )
        is_files_mode = "--files" in args
        pos = []
        globs = []
        i = 0
        while i < len(args):
            a = args[i]
            if a == "--":
                pos.extend(args[i + 1 :])
                break
            if a in ("-g", "--glob", "--iglob") and i + 1 < len(args):
                globs.append(args[i + 1])
                i += 2
                continue
            if a.startswith(("--glob=", "--iglob=")):
                globs.append(a.split("=", 1)[1])
                i += 1
                continue
            if a in _RG_VALUE_FLAGS and i + 1 < len(args):
                i += 2
                continue
            if a.startswith("-"):
                i += 1
                continue
            pos.append(a)
            i += 1
        paths = pos if (has_explicit_pat or is_files_mode) else pos[1:]
        base_roots = [_trim_wildcard_search_root(p, folder) for p in (paths or [folder or "."])]
        if len(globs) == 1 and len(base_roots) == 1:
            sub = non_wildcard_dir_prefix(globs[0].strip().strip("'\""))
            if sub:
                return [os.path.join(base_roots[0], sub)]
        return base_roots
    return []


def _check_shell_candidate_path(raw_cand, base_dir, config):
    """Check one shell/interpreter path candidate against `noAccessPaths` and `allowedLanes`."""
    hit = match_no_access_path(raw_cand, base_dir, config)
    if hit:
        return (
            "deny",
            f"Blocked (noAccessPaths): command target '{raw_cand}' resolves inside restricted path ({hit}).",
        )
    if config.lane_check_enabled:
        if config.lane_roots:
            lanes = resolve_path_lanes(raw_cand, base_dir, config.lane_roots)
            if len(lanes) > 1:
                return (
                    "deny",
                    f"Blocked (lane isolation): command target '{raw_cand}' crosses lanes {lanes}.",
                )
            if lanes and lanes[0] not in config.allowed_lanes:
                return (
                    "deny",
                    f"Blocked (lane isolation): command target '{raw_cand}' resolves to lane '{lanes[0]}' "
                    f"(allowedLanes={config.allowed_lanes}).",
                )
        other_lane = _read_other_repo_lane(raw_cand, base_dir, config.repo_root)
        if other_lane and other_lane not in config.allowed_lanes:
            return (
                "deny",
                f"Blocked (lane isolation): command target '{raw_cand}' belongs to repo lane '{other_lane}' "
                f"(allowedLanes={config.allowed_lanes}).",
            )
    return None, ""


def _extract_snippet_composed_paths(lang, code, cwd):
    """Extract statically composed path candidates from inline interpreter snippets."""
    results = []
    seen = set()

    def _add(val):
        if val and len(val) <= 4096 and val not in seen:
            seen.add(val)
            results.append(val)

    if lang == "python":
        try:
            tree = ast.parse(code)
        except SyntaxError:
            tree = None
        if tree is not None:
            _MAX_CANDS = 64

            def _dedup_vals(items):
                out = []
                for it in items:
                    if it not in out:
                        out.append(it)
                        if len(out) >= _MAX_CANDS:
                            break
                return out

            def _dotted_names_multi(node, aliases_m):
                if isinstance(node, ast.Name):
                    targets = aliases_m.get(node.id)
                    return list(targets) if targets else [node.id]
                if isinstance(node, ast.Attribute):
                    bases = _dotted_names_multi(node.value, aliases_m)
                    return [f"{b}.{node.attr}" for b in bases if b]
                return []

            def _eval_multi(node, env_m, aliases_m):
                if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
                    s = os.fsdecode(node.value)
                    return [(s, False)] if len(s) <= 4096 else []
                if isinstance(node, ast.Name):
                    return list(env_m.get(node.id, ()))
                if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
                    lvals = _eval_multi(node.left, env_m, aliases_m)
                    rvals = _eval_multi(node.right, env_m, aliases_m)
                    out = []
                    for lv, lp in lvals:
                        for rv, rp in rvals:
                            if lp or rp:
                                j = _join_path_parts([lv, rv])
                                if j and len(j) <= 4096:
                                    out.append((j, True))
                    return _dedup_vals(out)
                if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
                    lvals = _eval_multi(node.left, env_m, aliases_m)
                    rvals = _eval_multi(node.right, env_m, aliases_m)
                    out = []
                    for lv, lp in lvals:
                        for rv, rp in rvals:
                            if not lp and not rp and (len(lv) + len(rv) <= 4096):
                                out.append((lv + rv, False))
                    return _dedup_vals(out)
                if isinstance(node, ast.JoinedStr):
                    combos = [""]
                    for v in node.values:
                        if isinstance(v, ast.Constant) and isinstance(v.value, str):
                            nxt = [c + v.value for c in combos if len(c) + len(v.value) <= 4096]
                        elif isinstance(v, ast.FormattedValue):
                            evs = _eval_multi(v.value, env_m, aliases_m)
                            nxt = [c + ev for c in combos for ev, _ in evs if len(c) + len(ev) <= 4096]
                        else:
                            return []
                        combos = nxt[:_MAX_CANDS]
                        if not combos:
                            return []
                    return [(c, False) for c in combos]
                if isinstance(node, ast.Attribute) and node.attr == "parent":
                    out = []
                    for rv, rp in _eval_multi(node.value, env_m, aliases_m):
                        if rv and rp:
                            clean = rv.replace("\\", "/")
                            if clean == "/" or re.fullmatch(r"[A-Za-z]:/?", clean):
                                out.append((clean, True))
                            else:
                                out.append((os.path.dirname(clean.rstrip("/")) or ".", True))
                    return _dedup_vals(out)
                if isinstance(node, ast.Call):
                    cnames = _dotted_names_multi(node.func, aliases_m)
                    out_call = []
                    for cname in cnames:
                        if cname in ("Path.home", "pathlib.Path.home"):
                            out_call.append(("~", True))
                        elif cname in ("Path.cwd", "pathlib.Path.cwd"):
                            out_call.append((cwd or ".", True))
                        elif cname in ("os.getcwd", "getcwd"):
                            out_call.append((cwd or ".", False))
                        elif cname in (
                            "Path", "pathlib.Path", "PurePath", "pathlib.PurePath", "PosixPath", "WindowsPath",
                            "os.path.join", "posixpath.join", "ntpath.join", "join",
                        ):
                            is_p = cname in ("Path", "pathlib.Path", "PurePath", "pathlib.PurePath", "PosixPath", "WindowsPath")
                            if not node.args:
                                if is_p:
                                    out_call.append((".", True))
                                continue
                            seqs = [[]]
                            ok_args = True
                            for a in node.args:
                                avs = _eval_multi(a, env_m, aliases_m)
                                if not avs:
                                    ok_args = False
                                    break
                                seqs = [s + [av] for s in seqs for av, _ in avs][:_MAX_CANDS]
                            if ok_args:
                                for s in seqs:
                                    j = _join_path_parts(s)
                                    if j and len(j) <= 4096:
                                        out_call.append((j, is_p))
                        elif cname in ("os.path.expanduser", "os.path.abspath", "os.path.realpath", "os.path.normpath", "str", "os.fspath") and node.args:
                            out_call.extend((av, False) for av, _ in _eval_multi(node.args[0], env_m, aliases_m))
                    if out_call:
                        return _dedup_vals(out_call)
                    if isinstance(node.func, ast.Attribute):
                        if node.func.attr in ("expanduser", "resolve"):
                            return _eval_multi(node.func.value, env_m, aliases_m)
                        if node.func.attr == "joinpath":
                            rvs = _eval_multi(node.func.value, env_m, aliases_m)
                            if not rvs:
                                return []
                            seqs = [[rv] for rv, _ in rvs][:_MAX_CANDS]
                            for a in node.args:
                                avs = _eval_multi(a, env_m, aliases_m)
                                if not avs:
                                    return []
                                seqs = [s + [av] for s in seqs for av, _ in avs][:_MAX_CANDS]
                            return _dedup_vals([(_join_path_parts(s), True) for s in seqs if _join_path_parts(s)])
                        if node.func.attr == "with_name" and node.args:
                            rvs = _eval_multi(node.func.value, env_m, aliases_m)
                            avs = _eval_multi(node.args[0], env_m, aliases_m)
                            out = []
                            for rv, rp in rvs:
                                for av, _ in avs:
                                    if rv and av and rp:
                                        pdir = os.path.dirname(rv.rstrip("/\\"))
                                        cand = f"{pdir}/{av}" if pdir else av
                                        if len(cand) <= 4096:
                                            out.append((cand, True))
                            return _dedup_vals(out)
                return []

            def _scan_expr(expr, env_m, aliases_m):
                if expr is None or isinstance(expr, ast.stmt):
                    return
                if isinstance(expr, ast.expr):
                    for val, _ in _eval_multi(expr, env_m, aliases_m):
                        _add(val)
                for child in ast.iter_child_nodes(expr):
                    _scan_expr(child, env_m, aliases_m)

            def _merge_maps(maps):
                merged = {}
                keys = set()
                for m in maps:
                    keys.update(m.keys())
                for k in keys:
                    combined = []
                    for m in maps:
                        for it in m.get(k, ()):
                            if it not in combined:
                                combined.append(it)
                                if len(combined) >= _MAX_CANDS:
                                    break
                    if combined:
                        merged[k] = combined
                return merged

            def _walk_stmts(stmts, env_m, aliases_m):
                cur = {k: list(v) for k, v in env_m.items()}
                cur_al = {k: list(v) for k, v in aliases_m.items()}
                for st in stmts:
                    if isinstance(st, ast.Import):
                        for al in st.names:
                            cur_al[al.asname or al.name] = [al.name]
                    elif isinstance(st, ast.ImportFrom):
                        mod = st.module or ""
                        for al in st.names:
                            cur_al[al.asname or al.name] = [f"{mod}.{al.name}" if mod else al.name]
                    elif isinstance(st, ast.Assign):
                        _scan_expr(st.value, cur, cur_al)
                        vals = _eval_multi(st.value, cur, cur_al)
                        for tgt in st.targets:
                            if isinstance(tgt, ast.Name):
                                if vals:
                                    cur[tgt.id] = vals
                                else:
                                    cur.pop(tgt.id, None)
                    elif isinstance(st, ast.AnnAssign):
                        if st.value is not None:
                            _scan_expr(st.value, cur, cur_al)
                            vals = _eval_multi(st.value, cur, cur_al)
                            if isinstance(st.target, ast.Name):
                                if vals:
                                    cur[st.target.id] = vals
                                else:
                                    cur.pop(st.target.id, None)
                    elif isinstance(st, ast.If):
                        _scan_expr(st.test, cur, cur_al)
                        e_then, a_then = _walk_stmts(st.body, cur, cur_al)
                        e_else, a_else = _walk_stmts(st.orelse, cur, cur_al) if st.orelse else (cur, cur_al)
                        cur = _merge_maps([e_then, e_else])
                        cur_al = _merge_maps([a_then, a_else])
                    elif isinstance(st, (ast.For, ast.AsyncFor, ast.While)):
                        for child in ast.iter_child_nodes(st):
                            if not isinstance(child, ast.stmt):
                                _scan_expr(child, cur, cur_al)
                        e_body, a_body = _walk_stmts(st.body, cur, cur_al)
                        e_else, a_else = _walk_stmts(st.orelse, cur, cur_al) if st.orelse else (cur, cur_al)
                        cur = _merge_maps([cur, e_body, e_else])
                        cur_al = _merge_maps([cur_al, a_body, a_else])
                    elif isinstance(st, ast.Try):
                        e_body, a_body = _walk_stmts(st.body, cur, cur_al)
                        ebranches = [cur, e_body]
                        abranches = [cur_al, a_body]
                        pre_h_e = _merge_maps([cur, e_body])
                        pre_h_a = _merge_maps([cur_al, a_body])
                        for h in st.handlers:
                            he, ha = _walk_stmts(h.body, pre_h_e, pre_h_a)
                            ebranches.append(he)
                            abranches.append(ha)
                        if st.orelse:
                            oe, oa = _walk_stmts(st.orelse, e_body, a_body)
                            ebranches.append(oe)
                            abranches.append(oa)
                        cur = _merge_maps(ebranches)
                        cur_al = _merge_maps(abranches)
                        if st.finalbody:
                            cur, cur_al = _walk_stmts(st.finalbody, cur, cur_al)
                    else:
                        for child in ast.iter_child_nodes(st):
                            if not isinstance(child, ast.stmt):
                                _scan_expr(child, cur, cur_al)
                        for attr in ("body", "orelse", "finalbody"):
                            sub = getattr(st, attr, None)
                            if isinstance(sub, list):
                                se, sa = _walk_stmts(sub, cur, cur_al)
                                cur = _merge_maps([cur, se])
                                cur_al = _merge_maps([cur_al, sa])
                return cur, cur_al

            _walk_stmts(tree.body, {}, {})
            return results

    # Non-Python (node/ruby/perl) or Python syntax fallback
    lit_re = re.compile(r"""(?:'([^']{1,400})'|"([^"]{1,400})")""")
    assigns = _extract_snippet_assignments(code)
    for _, _, val, _ in assigns:
        if val:
            _add(val)
    join_re = re.compile(r"\b(?:(?:os\.)?path\.(?:join|resolve)|File\.join|Path)\s*\(")
    for pos, arg_str in _iter_call_args(code, join_re):
        vmap = _var_map_before(assigns, pos)
        parts = []
        for raw_a in _split_top_level_args(arg_str):
            cands = _resolve_call_arg_targets(raw_a, vmap, [], lit_re)
            if len(cands) == 1:
                parts.append(cands[0])
            else:
                parts = []
                break
        if parts:
            _add(_join_path_parts(parts))
    # Simple `'a' + 'b'` literal concatenation (and `var + 'b'`)
    concat_re = re.compile(
        r"""(?:'([^']{1,200})'|"([^"]{1,200})"|\b([A-Za-z_][A-Za-z0-9_]*)\b)"""
        r"""(?:\s*\+\s*(?:'([^']{1,200})'|"([^"]{1,200})"|\b([A-Za-z_][A-Za-z0-9_]*)\b))+"""
    )
    part_re = re.compile(r"""'([^']{1,200})'|"([^"]{1,200})"|\b([A-Za-z_][A-Za-z0-9_]*)\b""")
    for m in concat_re.finditer(code):
        vmap = _var_map_before(assigns, m.start())
        pieces = []
        for pm in part_re.finditer(m.group(0)):
            lit_v = pm.group(1) or pm.group(2)
            if lit_v is not None:
                pieces.append(lit_v)
            else:
                var_v = pm.group(3)
                if var_v in vmap and len(vmap[var_v]) == 1:
                    pieces.append(vmap[var_v][0])
                else:
                    pieces = []
                    break
        if len(pieces) >= 2:
            _add("".join(pieces))
    return results


def check_no_access_in_shell(all_cmds, interp_snippets, cwd, config, raw_original_command=""):
    """Check `noAccessPaths` (and disallowed `laneRoots` / repo lanes) across shell commands and inline code."""
    if not config or (not config.no_access_paths and not config.lane_check_enabled):
        return None, ""

    if config.lane_check_enabled and config.repo_lane and config.repo_lane not in config.allowed_lanes:
        return (
            "deny",
            f"Blocked (lane isolation): current repo declares lane '{config.repo_lane}' "
            f"(allowedLanes={config.allowed_lanes}).",
        )

    if cwd:
        v_cwd = _check_shell_candidate_path(cwd, "", config)
        if v_cwd[0]:
            return v_cwd

    lit_re = re.compile(r"""(?:'([^']{1,400})'|"([^"]{1,400})")""")
    home_dir = to_windows(os.path.expanduser("~"))

    for cmd in all_cmds or []:
        folder = to_windows(cwd) if cwd else ""
        for seg, _ in iter_expanded_segments(cmd):
            raw_tokens = tokenize_cmd(seg)
            tokens = strip_command_prefixes(raw_tokens)
            if not tokens:
                continue
            head = basename_lower(tokens[0])
            if head in ("cd", "pushd", "set-location", "sl") and len(tokens) > 1:
                tgt = _expand_home_vars(_strip_flag_prefix(tokens[-1]))
                if tgt and not tgt.startswith(("$", "%")):
                    win_tgt = to_windows(tgt)
                    folder = win_tgt if (absolute(win_tgt) or not folder) else os.path.join(folder, win_tgt)
                    v_dir = _check_shell_candidate_path(folder, "", config)
                    if v_dir[0]:
                        return v_dir
            rec_roots = _extract_recursive_shell_search_roots(head, tokens, folder)
            if rec_roots:
                v_rec = check_no_access_paths([], folder, config, search_roots=rec_roots)
                if v_rec[0]:
                    return v_rec
                v_lane_rec = check_search_roots_lane_isolation(rec_roots, folder, config)
                if v_lane_rec[0]:
                    return v_lane_rec
            for tok in raw_tokens:
                candidates = [tok]
                if "," in tok and not tok.startswith(("{", "[")):
                    candidates.extend(p for p in tok.split(",") if p)
                for part in candidates:
                    v_tok = _check_shell_candidate_path(part, folder, config)
                    if v_tok[0]:
                        return v_tok

    snippet_cwds = _resolve_snippet_cwds(all_cmds, interp_snippets or [], cwd)
    for (lang, code), snip_cwd in zip(interp_snippets or [], snippet_cwds):
        uses_home = bool(re.search(r"expanduser|Path\.home|USERPROFILE|\bHOME\b", code, re.I))
        cands = [m.group(1) or m.group(2) for m in lit_re.finditer(code) if (m.group(1) or m.group(2))]
        cands.extend(_extract_snippet_composed_paths(lang, code, snip_cwd))
        for cand in cands:
            v_lit = _check_shell_candidate_path(cand, snip_cwd, config)
            if v_lit[0]:
                return v_lit
            if uses_home and not absolute(cand):
                v_home = _check_shell_candidate_path(cand, home_dir, config)
                if v_home[0]:
                    return v_home

    if config.no_access_paths:
        texts = [raw_original_command] + list(all_cmds or []) + [code for _, code in (interp_snippets or [])]
        for txt in texts:
            if not txt:
                continue
            norm_txt = _expand_home_anywhere(txt).replace("\\\\", "/").replace("\\", "/")
            norm_txt = re.sub(r"/+", "/", norm_txt)
            if os.name == "nt" or any(re.match(r"^[a-z]:/", p) for p in config.no_access_paths):
                norm_txt = norm_txt.lower()
            for nap in config.no_access_paths:
                if "*" in nap:
                    pat = re.escape(nap).replace(r"\*", r"[^/'\"\s);,\]}]+") + r"(?=[/'\"\s);,\]}]|$)"
                else:
                    pat = re.escape(nap) + r"(?=[/'\"\s);,\]}]|$)"
                if re.search(pat, norm_txt):
                    return (
                        "deny",
                        f"Blocked (noAccessPaths): shell command references restricted path ({nap}).",
                    )

    return None, ""
