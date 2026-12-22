#!/usr/bin/env python3
"""PreToolUse hook: hold back actions that can't be taken back until a person says yes.

Claude Code runs this before every connector (MCP), Bash and PowerShell call in a project that enables the
team-harness plugin (see `hooks/hooks.json`). It reads the hook's JSON on stdin and prints one decision:

- **ask**: the call waits for a person to approve it in the chat. In a run nobody is watching (a scheduled
  task, `claude -p`, an unattended worker) there is no one to ask, so Claude Code refuses the call. Used for
  sending, posting, publishing, sharing, inviting, deleting, pushing to the default branch, production
  deploys, making a repository public, `gh auth switch`, and wrapped forms of those commands.
- **deny**: refused everywhere. Used for ad-platform writes (no spend cap), destructive filesystem operations
  on system roots or config-declared protected paths/volumes, undecodable `-EncodedCommand` / base64 `iex`,
  and branch mutations inside an opted-in shared checkout (never inside a worktree).
- nothing: the call goes ahead. Reads, drafts and ordinary edits are not slowed down.

Fails closed (`deny`) when `guard.json` or `STEWARDS_FAIL_CLOSED=1` is present (and fails open on
unconfigured single-org machines so broken stdin never halts unconfigured chats).
Needs Python 3.9+ and no third-party packages.
"""
import json
import os
import re
import shlex
import subprocess
import sys

# Ensure sibling module `unwrap` is importable regardless of cwd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import unwrap  # noqa: E402

# ---------------------------------------------------------------- connectors (MCP tools)

# The first word of a tool's name says what it does. These only read or work out an answer.
READ_VERBS = {
    "get", "list", "search", "read", "fetch", "query", "inspect", "analyze", "analyse", "describe", "view",
    "lookup", "resolve", "download", "export", "discover", "browse", "compare", "diagnose", "detect",
    "explain", "validate", "suggest", "research", "audit", "help", "ping", "check", "find", "preview",
    "count", "start", "monitoring", "select", "infer",
}
# These reach other people or can't be undone, on any connector.
ASK_VERBS = {
    "send", "forward", "reply", "blast", "publish", "share", "invite", "submit", "trash", "delete", "remove",
    "cancel", "unsubscribe", "deploy", "transfer", "revert", "restore", "approve", "reject", "respond",
    "purchase", "pay", "refund", "charge", "request",
}
# Words that mark a destructive or outward call wherever they sit in the name ("kv_namespace_delete").
ASK_ANYWHERE = {"delete", "trash", "publish", "deploy", "send", "share", "blast", "invite"}
# Names that start with an ask verb but only change our own files.
SAFE_TOOLS = {"remove-background", "request-outline-review", "report_missing_capability", "send_feedback@tally",
              "remove_blocks@tally", "remove_pages@tally", "remove_questions@tally"}   # Tally edits stay unpublished
# Connectors where almost any write reaches people outside the team: email, invitations, event pages,
# campaigns. Here every call that isn't a read waits for a yes, except the drafting and filing listed.
OUTWARD = {
    "gmail": {"create_draft", "update_draft", "create_label", "update_label", "label_message", "label_thread",
              "unlabel_message", "unlabel_thread", "update_message_labels", "untrash_message", "untrash_thread",
              "mark_message_spam", "mark_thread_spam", "unmark_message_spam", "unmark_thread_spam",
              "apply_sensitive_message_label", "apply_sensitive_thread_label"},
    "google_calendar": set(),
    "mailchimp": {"set_active_campaign", "campaign_planner"},
    "luma": {"create_image_upload_url"},
}
# Single tools that act at once on something people already see.
ASK_TOOLS = {
    "tally": {"update_settings", "update_styling", "update_custom_css", "create_webhook", "update_webhook"},
    "airtable": {"create_automation", "update_automation", "test_automation_webhook_trigger"},
    "notion": {"notion-calendar-create-events", "notion-calendar-update-events", "notion-calendar-cancel-events"},
}
# Tools that move money or wipe shared data, whatever server they come from (connector server names can
# be opaque ids, so these match on the tool name alone).
ASK_ANY_SERVER = {"create_refund", "create_payment_link", "batch_clear_values", "clear_values"}
# SQL that can't be undone, in a connector's query tool (e.g. Cloudflare D1 `d1_database_query`).
DESTRUCTIVE_SQL = re.compile(
    r"\b(drop\s+(table|database|index|view|trigger|schema)\b|truncate\s+(table\s+)?\w|alter\s+table\s+\S+\s+drop\b)",
    re.I,
)
SQL_TOOLS = {"d1_database_query"}


def destructive_sql(text):
    """True for DROP / TRUNCATE / ALTER ... DROP, or a DELETE with no WHERE clause."""
    if DESTRUCTIVE_SQL.search(text):
        return True
    for stmt in text.split(";"):
        if re.search(r"\bdelete\s+from\b", stmt, re.I) and not re.search(r"\bwhere\b", stmt, re.I):
            return True
    return False


def _input_text(value):
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return " ".join(_input_text(v) for v in value.values())
    if isinstance(value, list):
        return " ".join(_input_text(v) for v in value)
    return ""
# Connectors that spend money. Every call that isn't a read is refused.
SPEND = ("adspirer",)
# Optional local-only orchestration MCP servers exempted from outward-send checks.
IGNORE = ()


def server_key(server):
    s = server.lower()
    for prefix in ("claude_ai_", "plugin_"):
        if s.startswith(prefix):
            s = s[len(prefix):]
    for known in list(OUTWARD) + list(ASK_TOOLS) + ["intuit_mailchimp"]:
        if known in s:
            return "mailchimp" if known == "intuit_mailchimp" else known
    return s


def verb(tool):
    words_list = [w for w in re.split(r"[-_]", tool.lower()) if w]
    while words_list and words_list[0] in ("notion", "bulk"):         # "notion-delete-pages", "bulk_update_..."
        words_list = words_list[1:]
    return words_list[0] if words_list else ""


def is_read(tool):
    return verb(tool) in READ_VERBS


def mcp_decision(tool_name, tool_input):
    """('ask' | 'deny' | None, reason) for one connector call."""
    parts = tool_name.split("__")
    if len(parts) < 3:
        return None, ""
    server, tool = parts[1], "__".join(parts[2:])
    low = server.lower()
    if any(i in low for i in IGNORE):
        return None, ""
    key = server_key(server)
    label = f"{server.replace('claude_ai_', '').replace('_', ' ')} `{tool}`"

    if any(s in low for s in SPEND):
        inner = tool
        if isinstance(tool_input, dict) and tool_input.get("tool_name"):   # platform routers: google_ads, meta_ads, ...
            inner = str(tool_input["tool_name"])
        elif isinstance(tool_input, dict) and tool_input.get("action") not in (None, "", "execute"):
            inner = str(tool_input["action"])
        if is_read(inner) or inner in ("search_tools", "get_tool_schema", "start_here"):
            return None, ""
        return "deny", (f"Blocked: {label} ({inner}) can change ad spend, and the team harness refuses ad-platform "
                        "writes because there is no spend cap. Make the change in the ad platform yourself, or "
                        "ask the admin to allow it in the plugin's guard (scripts/guard_actions.py, SPEND).")

    if tool in SAFE_TOOLS or f"{tool}@{key}" in SAFE_TOOLS:
        return None, ""
    reason = (f"{label} reaches people outside this chat or can't be undone, so it needs a person's yes "
              "in this conversation. If nobody is watching this run, it stays blocked: put the step on the "
              "status board for the owner instead.")
    if tool.lower() in ASK_ANY_SERVER:
        return "ask", reason
    if tool.lower() in SQL_TOOLS and destructive_sql(_input_text(tool_input)):
        return "ask", (f"{label} runs SQL that drops or empties data and can't be undone, so it needs a "
                       "person's yes in this conversation.")
    names = set(re.split(r"[-_]", tool.lower()))
    if verb(tool) in ASK_VERBS or names & ASK_ANYWHERE or tool in ASK_TOOLS.get(key, set()):
        return "ask", reason
    if key in OUTWARD and not is_read(tool) and tool not in OUTWARD[key]:
        return "ask", reason
    return None, ""


# ---------------------------------------------------------------- shell commands

PROTECTED = {"main", "master"}


def to_windows(path):
    return unwrap.to_windows(path)


def absolute(path):
    return unwrap.absolute(path)


def git(folder, *args):
    try:
        out = subprocess.run(["git", "-C", folder, *args], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def current_branch(folder):
    return git(folder, "branch", "--show-current")


def words(segment):
    try:
        return shlex.split(segment, posix=True)
    except ValueError:                                        # unbalanced quotes, PowerShell syntax
        return segment.split()


def segments(command):
    return [seg for seg, _ in unwrap.split_segments(command)]


_PUSH_VAL_FLAGS = {"--repo", "--receive-pack", "--exec", "-o", "--push-option", "--upload-pack"}


def pushes_to_default(command, cwd, branch_of=current_branch, config=None):
    """True when `command` holds a git push that would update main/master or configured protected branches."""
    protected_branches = PROTECTED | (set(config.protected_branches) if config else set())
    folder = cwd
    for seg, next_op in unwrap.iter_expanded_segments(command):
        raw = unwrap.tokenize_cmd(seg)
        w = unwrap.strip_command_prefixes(raw)
        if not w:
            continue
        w = unwrap.strip_redirections(w)
        if not w:
            continue
        head = unwrap.basename_lower(w[0])
        if head in ("git", "git.exe") and "push" in w[1:] and unwrap.ran_through_xargs(raw):
            return True                                       # refspecs arrive on stdin; can't tell
        if head in ("cd", "pushd", "set-location", "sl") and len(w) > 1:
            target = to_windows(w[-1])
            folder = target if absolute(target) else os.path.join(folder, target)
            continue
        if head in unwrap.NON_WRAPPER_TEXT_HEADS and next_op != "|":
            continue
        if head not in ("git", "git.exe"):
            continue

        # Parse global git options before subcommand (-C, -c alias.<x>=..., --git-dir, etc.)
        where = folder
        aliases = {}
        i = 1
        while i < len(w) and w[i].startswith("-"):
            opt = w[i]
            if opt == "-C" and i + 1 < len(w):
                target = to_windows(w[i + 1])
                where = target if absolute(target) else os.path.join(folder, target)
                i += 2
                continue
            if opt == "-c" and i + 1 < len(w):
                kv = w[i + 1]
                if kv.lower().startswith("alias.") and "=" in kv:
                    aname, aval = kv[6:].split("=", 1)
                    aliases[aname.strip()] = aval.strip()
                i += 2
                continue
            if opt.startswith("-c") and "=" in opt:
                kv = opt[2:]
                if kv.lower().startswith("alias."):
                    aname, aval = kv[6:].split("=", 1)
                    aliases[aname.strip()] = aval.strip()
                i += 1
                continue
            if opt in ("--git-dir", "--work-tree") and i + 1 < len(w):
                g_tgt = to_windows(w[i + 1])
                if opt == "--git-dir" and unwrap.basename_lower(g_tgt) == ".git":
                    g_tgt = os.path.dirname(g_tgt) or g_tgt
                where = g_tgt if absolute(g_tgt) else os.path.join(folder, g_tgt)
                i += 2
                continue
            if opt.startswith(("--git-dir=", "--work-tree=")):
                g_tgt = to_windows(opt.split("=", 1)[1])
                if opt.startswith("--git-dir=") and unwrap.basename_lower(g_tgt) == ".git":
                    g_tgt = os.path.dirname(g_tgt) or g_tgt
                where = g_tgt if absolute(g_tgt) else os.path.join(folder, g_tgt)
                i += 1
                continue
            if opt in ("--namespace", "--super-prefix") and i + 1 < len(w):
                i += 2
                continue
            i += 1
        if i >= len(w):
            continue

        sub = w[i]
        rest = w[i + 1 :]
        if sub in aliases:
            aval = aliases[sub]
            if aval.startswith("!"):
                if pushes_to_default(aval[1:], where, branch_of=branch_of, config=config):
                    return True
                continue
            expanded_alias = unwrap.tokenize_cmd(aval)
            if expanded_alias:
                sub = expanded_alias[0]
                rest = expanded_alias[1:] + rest
        if sub != "push":
            continue

        flags = []
        plain = []
        has_repo_flag = False
        j = 0
        while j < len(rest):
            a = rest[j]
            if a == "--":
                plain.extend(rest[j + 1 :])
                break
            if a.startswith("--repo=") or a == "--repo":
                has_repo_flag = True
            if a in _PUSH_VAL_FLAGS and j + 1 < len(rest):
                flags.append(a)
                j += 2
                continue
            if a.startswith("-"):
                flags.append(a)
            else:
                plain.append(a)
            j += 1

        if any(f in ("--all", "--mirror") for f in flags):
            return True
        refspecs = plain if has_repo_flag else plain[1:]
        if not refspecs:                                      # bare push sends the current branch unless --tags only
            if "--tags" in flags:
                continue
            if branch_of(where) in protected_branches:
                return True
            continue
        for spec in refspecs:
            dest = spec.lstrip("+").split(":")[-1].replace("refs/heads/", "")
            if dest in protected_branches or (dest in ("HEAD", "@") and branch_of(where) in protected_branches):
                return True
    return False


PRODUCTION = [
    (re.compile(r"\b(npm|pnpm|yarn|bun)\s+(?:(?:run|run-script)\s+)?prod:"), "a production script (prod:*)"),
    (re.compile(r"\bscripts[/\\]prod-[\w-]+\.m?js\b"), "a production script"),
    (re.compile(r"\bwrangler\b.*(?:-e|--env)[ =](production|prod)\b"), "a wrangler command against production"),
    (re.compile(r"\bwrangler\s+pages\s+(?:deploy|publish)\b.*--branch[ =](main|master)\b"), "a wrangler pages deploy to main/master"),
    (re.compile(r"\bgh\s+repo\s+(edit|create)\b.*--(visibility[ =])?public\b"), "making a repository public"),
]

_NON_EXEC_INSPECT_HEADS = {
    "cat", "head", "tail", "less", "more", "bat", "type", "get-content", "gc",
    "ls", "dir", "stat", "wc", "file", "test-path", "split-path", "resolve-path",
}
_NON_EXEC_GIT_SUBS = unwrap.NON_WRAPPER_GIT_SUBS | {
    "add", "stage", "reset", "restore", "status", "blame", "ls-files", "check-ignore", "rm", "mv",
}
_WRANGLER_READONLY_SUBS = {"tail", "whoami", "dev", "types", "version", "list"}


def _is_readonly_wrangler(tokens):
    if "wrangler" not in [unwrap.basename_lower(t) for t in tokens]:
        return False
    idx = [unwrap.basename_lower(t) for t in tokens].index("wrangler")
    rest = [t.lower() for t in tokens[idx + 1 :] if not t.startswith("-")]
    if not rest:
        return False
    if rest[0] in _WRANGLER_READONLY_SUBS:
        return True
    if rest[:2] in (["deployments", "list"], ["d1", "info"], ["queues", "list"]):
        return True
    if rest[:3] in (["kv", "key", "get"], ["kv", "key", "list"], ["r2", "object", "get"], ["pages", "deployment", "list"], ["pages", "project", "list"]):
        return True
    return False


def _check_production_segments(command):
    for seg, next_op in unwrap.iter_expanded_segments(command):
        tokens = unwrap.strip_command_prefixes(unwrap.tokenize_cmd(seg))
        if not tokens:
            continue
        head = unwrap.basename_lower(tokens[0])
        if head in unwrap.NON_WRAPPER_TEXT_HEADS and next_op != "|":
            continue
        if head in _NON_EXEC_INSPECT_HEADS:
            continue
        if head in ("git", "git.exe") and len(tokens) > 1 and tokens[1] in _NON_EXEC_GIT_SUBS:
            continue
        for pattern, what in PRODUCTION:
            if pattern.search(seg):
                if "wrangler" in what and _is_readonly_wrangler(tokens):
                    continue
                return (
                    "ask",
                    f"This runs {what}, which the project's merge policy keeps for the owner. It needs a "
                    "person's yes in this conversation.",
                )
    return None, ""


_GH_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_GH_API_FIELD_FLAGS = {"-f", "-F", "--field", "--raw-field"}
_GH_API_VAL_FLAGS = {
    "-H", "--header", "-q", "--jq", "-t", "--template",
    "--hostname", "--cache", "-p", "--preview",
}
_GH_PROTECTED_API = [
    (re.compile(r"(^|/)branches/[^/\s]+/protection\b"), "changes branch protection"),
    (re.compile(r"(^|/)rulesets\b"), "changes repository rulesets"),
    (re.compile(r"(^|/)git/refs/heads/(main|master)\b"), "moves the default branch"),
]


def _check_github_writes(command, config=None, cwd=""):
    """Hold `gh pr merge --admin`, owner-only `gh pr merge`, and `gh api` default-branch/protection writes."""
    protected_branches = PROTECTED | (set(config.protected_branches) if config else set())
    folder = unwrap.to_windows(cwd) if cwd else ""
    for seg, next_op in unwrap.iter_expanded_segments(command):
        t = unwrap.strip_command_prefixes(unwrap.tokenize_cmd(seg))
        if not t:
            continue
        head = unwrap.basename_lower(t[0])
        if head in ("cd", "pushd", "set-location", "sl") and len(t) > 1:
            target = to_windows(t[-1])
            folder = target if absolute(target) or not folder else os.path.join(folder, target)
            continue
        if head in unwrap.NON_WRAPPER_TEXT_HEADS and next_op != "|":
            continue
        if head not in ("gh", "gh.exe"):
            continue

        # Skip leading gh global flags such as -R/--repo/-h/--hostname before the subcommand.
        idx = 1
        while idx < len(t) and t[idx].startswith("-"):
            if t[idx] in ("-R", "--repo", "-h", "--hostname") and idx + 1 < len(t):
                idx += 2
            else:
                idx += 1
        if idx >= len(t):
            continue

        if t[idx] == "pr" and idx + 1 < len(t) and t[idx + 1] == "merge":
            merge_args = t[idx + 2 :]
            if "--admin" in merge_args:
                return ("ask", "`gh pr merge --admin` skips the branch's required checks and reviews. It needs a "
                               "person's yes in this conversation.")
            if unwrap.is_owner_only_merge_dir(folder, config, base_cwd=cwd):
                return ("ask", "This repository's `.claude/harness.md` requires the owner/admin to approve every "
                               "merge. `gh pr merge` needs a person's yes in this conversation.")
            continue

        if t[idx] != "api":
            continue
        args = t[idx + 1 :]
        method = None
        endpoint = ""
        branch_fields = []
        has_write_flag = False
        k = 0
        while k < len(args):
            a = args[k]
            if a == "--":
                k += 1
                continue
            if a in ("-X", "--method") and k + 1 < len(args):
                method = args[k + 1].upper()
                k += 2
                continue
            if a.startswith("--method="):
                method = a.split("=", 1)[1].upper()
                k += 1
                continue
            if a.startswith("-X") and len(a) > 2:
                method = a[2:].upper()
                k += 1
                continue
            if a in _GH_API_FIELD_FLAGS and k + 1 < len(args):
                has_write_flag = True
                val = args[k + 1]
                if val.startswith("branch="):
                    branch_fields.append(val.split("=", 1)[1])
                k += 2
                continue
            if a.startswith(("-f", "-F")) and len(a) > 2:
                has_write_flag = True
                val = a[2:]
                if val.startswith("branch="):
                    branch_fields.append(val.split("=", 1)[1])
                k += 1
                continue
            if a.startswith(("--field=", "--raw-field=")):
                has_write_flag = True
                val = a.split("=", 1)[1]
                if val.startswith("branch="):
                    branch_fields.append(val.split("=", 1)[1])
                k += 1
                continue
            if a == "--input" and k + 1 < len(args):
                has_write_flag = True
                k += 2
                continue
            if a.startswith("--input="):
                has_write_flag = True
                k += 1
                continue
            if a in _GH_API_VAL_FLAGS and k + 1 < len(args):
                k += 2
                continue
            if a.startswith("-"):
                k += 1
                continue
            if not endpoint and "/" in a and "=" not in a:
                endpoint = a
            elif a.startswith("branch="):
                branch_fields.append(a.split("=", 1)[1])
            k += 1

        if method is None and has_write_flag:
            method = "POST"
        if method not in _GH_WRITE_METHODS:
            continue
        for pattern, what in _GH_PROTECTED_API:
            if pattern.search(endpoint):
                return ("ask", f"This GitHub API call {what}, which skips review. It needs a person's yes in "
                               "this conversation.")
        m_ref = re.search(r"(^|/)git/refs/heads/([^/\s]+)", endpoint)
        if m_ref and m_ref.group(2) in protected_branches:
            return ("ask", "This GitHub API call moves a protected branch, which skips review. It needs a "
                           "person's yes in this conversation.")
        if re.search(r"(^|/)contents/", endpoint):
            if any(b.strip().replace("refs/heads/", "") in protected_branches or not b.strip() for b in branch_fields):
                return ("ask", "This GitHub API call writes a file straight to the default branch, which skips "
                               "review. It needs a person's yes in this conversation.")
            if method in ("PUT", "DELETE") and not branch_fields:
                return ("ask", "This GitHub API call writes to `contents/` without specifying a non-default "
                               "`branch=<name>`, so it writes straight to the default branch. It needs a person's "
                               "yes in this conversation.")
    return None, ""


_RANK = {None: 0, "ask": 1, "deny": 2}


def _pick_stricter(current, candidate):
    if _RANK[candidate[0]] > _RANK[current[0]]:
        return candidate
    return current


def shell_decision(command, cwd, branch_of=current_branch, config=None):
    """Evaluate direct command AND any unwrapped inner commands through one decision path.

    Strictest verdict wins: deny > ask > None. Wrapped commands get the exact same verdict
    as their direct equivalents.

    The command is parsed twice: once keeping `$(...)` and backtick substitutions whole (and inspecting
    their contents), once with the plain 0.3.0 parse. The stricter result wins, so the substitution-aware
    parse can add verdicts but never remove one.
    """
    if not command:
        return None, ""

    cfg = config if config is not None else unwrap.load_guard_config(cwd)
    previous = unwrap.SUBST_AWARE
    try:
        unwrap.SUBST_AWARE = True
        verdict = _shell_decision_pass(command, cwd, branch_of, cfg)
        if verdict[0] != "deny":
            unwrap.SUBST_AWARE = False
            verdict = _pick_stricter(verdict, _shell_decision_pass(command, cwd, branch_of, cfg))
    finally:
        unwrap.SUBST_AWARE = previous
    return verdict


def _shell_decision_pass(command, cwd, branch_of, cfg):
    verdict = (None, "")

    try:
        all_cmds, interp_snippets, unwrap_flags = unwrap.extract_wrapped_commands(command)
    except Exception:
        all_cmds, interp_snippets, unwrap_flags = [command], [], []

    for fl in unwrap_flags:
        verdict = _pick_stricter(verdict, fl)

    if cfg.no_access_paths or (cfg.lane_check_enabled and cfg.lane_roots):
        try:
            verdict = _pick_stricter(
                verdict,
                unwrap.check_no_access_in_shell(
                    all_cmds, interp_snippets, cwd, cfg, raw_original_command=command
                ),
            )
        except Exception as exc:
            verdict = _pick_stricter(
                verdict,
                ("deny", f"Blocked (fail-closed): shell path check failed ({type(exc).__name__})."),
            )
        if verdict[0] == "deny":
            return verdict

    if interp_snippets:
        try:
            verdict = _pick_stricter(
                verdict,
                unwrap.check_interpreter_snippets(interp_snippets, cwd, cfg, raw_original_command=command),
            )
        except Exception:
            pass

    for cmd in all_cmds:
        if "git" in cmd or "$" in cmd:
            try:
                if pushes_to_default(cmd, cwd, branch_of=branch_of, config=cfg):
                    verdict = _pick_stricter(
                        verdict,
                        (
                            "ask",
                            "This pushes straight to the default branch, which skips review and, in the site "
                            "repos, deploys. It needs a person's yes in this conversation. Otherwise push "
                            "your own branch and open a pull request.",
                        ),
                    )
            except Exception:
                pass

        try:
            verdict = _pick_stricter(verdict, _check_production_segments(cmd))
        except Exception:
            pass

        try:
            verdict = _pick_stricter(verdict, unwrap.check_gh_auth_switch(cmd))
        except Exception:
            pass

        try:
            verdict = _pick_stricter(verdict, unwrap.check_assistant_cli_safety(cmd))
        except Exception:
            pass

        try:
            verdict = _pick_stricter(verdict, _check_github_writes(cmd, cfg, cwd))
        except Exception:
            pass

        try:
            verdict = _pick_stricter(
                verdict,
                unwrap.check_destructive_and_protected(cmd, cwd, cfg, raw_original_command=command),
            )
        except Exception:
            pass

        try:
            verdict = _pick_stricter(verdict, unwrap.check_shared_checkout(cmd, cwd, cfg))
        except Exception:
            pass

        if verdict[0] == "deny":
            break

    return verdict


# ---------------------------------------------------------------- direct file tools & hook entry point

STEERING_BASENAMES = {"claude.md", "agents.md", "gemini.md", ".mcp.json"}


def _non_wildcard_prefix(glob_str):
    """Extract leading non-wildcard directory segments from a glob string (e.g. 'src/**/*.ts' -> 'src')."""
    if not isinstance(glob_str, str) or not glob_str.strip():
        return ""
    p_clean = glob_str.strip().replace("\\", "/")
    parts = []
    for part in p_clean.split("/"):
        if any(ch in part for ch in "*?["):
            break
        if part:
            parts.append(part)
    return "/".join(parts)


def extract_tool_search_roots(tool_name, tool_input, cwd):
    """Return effective recursive search root directories for `Glob` and `Grep`."""
    if tool_name not in ("Glob", "Grep") or not isinstance(tool_input, dict):
        return []
    base = (
        tool_input.get("path").strip()
        if isinstance(tool_input.get("path"), str) and tool_input.get("path").strip()
        else (cwd or ".")
    )
    sub = ""
    if tool_name == "Glob":
        sub = _non_wildcard_prefix(tool_input.get("pattern"))
    elif tool_name == "Grep":
        sub = _non_wildcard_prefix(tool_input.get("glob"))
    return [os.path.join(base, sub) if sub else base]


def extract_tool_target_paths(tool_name, tool_input):
    """Extract target file/directory path arguments across Claude Code read, search, and edit tools."""
    if not isinstance(tool_input, dict):
        return []
    paths = []
    for key in ("file_path", "notebook_path", "path"):
        val = tool_input.get(key)
        if isinstance(val, str) and val.strip():
            paths.append(val.strip())
    edits = tool_input.get("edits")
    if isinstance(edits, list):
        for item in edits:
            if isinstance(item, dict):
                for key in ("file_path", "path"):
                    val = item.get(key)
                    if isinstance(val, str) and val.strip():
                        paths.append(val.strip())
    if tool_name == "Glob":
        sub = _non_wildcard_prefix(tool_input.get("pattern"))
        if sub:
            base_dir = (
                tool_input.get("path").strip()
                if isinstance(tool_input.get("path"), str) and tool_input.get("path").strip()
                else ""
            )
            paths.append(os.path.join(base_dir, sub) if base_dir else sub)
    elif tool_name == "Grep":
        sub = _non_wildcard_prefix(tool_input.get("glob"))
        if sub:
            base_dir = (
                tool_input.get("path").strip()
                if isinstance(tool_input.get("path"), str) and tool_input.get("path").strip()
                else ""
            )
            paths.append(os.path.join(base_dir, sub) if base_dir else sub)
    return paths


def _is_active_claude_scratch_target(cands, config_dir=None):
    """Allow Claude Code's own `<active_CLAUDE_CONFIG_DIR>/plans/**` and `projects/*/memory/**` files.

    Every resolved candidate (logical + realpath) must sit inside the active profile's `plans/` or
    `projects/<id>/memory/` subtree, so symlinks to `guard.json`, `settings.json`, or another
    `~/.claude-*` profile remain denied.
    """
    if not cands:
        return False
    active_cdir = unwrap.norm_path(config_dir or unwrap.default_config_dir())
    if not active_cdir:
        return False
    plans_prefix = active_cdir + "/plans/"
    mem_re = re.compile(r"^" + re.escape(active_cdir) + r"/projects/[^/]+/memory/.+$")
    for cand in cands:
        if not (cand.startswith(plans_prefix) or mem_re.match(cand)):
            return False
    return True


def file_edit_decision(tool_name, tool_input, cwd, cfg, config_dir=None):
    """Enforce self-protection, protectedPaths, protectedVolumes, and steering-file `ask` on direct file edits."""
    targets = extract_tool_target_paths(tool_name, tool_input)
    verdict = (None, "")

    active_cdir = unwrap.norm_path(config_dir or unwrap.default_config_dir())

    for raw_target in targets:
        cands = unwrap.norm_real_paths(raw_target, cwd=cwd)
        active_scratch = _is_active_claude_scratch_target(cands, config_dir=config_dir)
        for cand in cands:
            if not active_scratch:
                if active_cdir and unwrap.is_under(cand, active_cdir):
                    return "deny", f"Blocked: `{tool_name}` targets active CLAUDE_CONFIG_DIR ({active_cdir})."
                sys_hit = unwrap._matches_always_protected(raw_target, cand)
                if sys_hit:
                    return "deny", f"Blocked: `{tool_name}` targets {sys_hit}, which is protected."
            for nap in cfg.no_access_paths:
                if unwrap._matches_nap_entry(cand, nap):
                    return (
                        "deny",
                        f"Blocked (noAccessPaths): `{tool_name}` target '{raw_target}' resolves inside restricted path ({nap}).",
                    )
            for vol in cfg.protected_volumes:
                if unwrap.is_under(cand, vol.root):
                    if not any(unwrap.is_under(cand, allowed) for allowed in vol.allow_move_into):
                        return (
                            "deny",
                            f"Blocked: `{tool_name}` targets protected volume '{vol.label}' ({vol.root}) outside configured allowMoveInto folders.",
                        )
            if not active_scratch:
                for mp in cfg.machine_protected_paths:
                    if unwrap.is_under(cand, mp):
                        return "deny", f"Blocked: `{tool_name}` targets protected path ({mp})."
            for rp in cfg.repo_protected_paths:
                if unwrap.is_under(cand, rp):
                    return "deny", f"Blocked: `{tool_name}` targets repo-protected path ({rp})."

        if active_scratch:
            continue

        for cand in cands:
            base = unwrap.basename_lower(cand)
            if base in STEERING_BASENAMES:
                verdict = _pick_stricter(
                    verdict,
                    (
                        "ask",
                        f"Editing `{base}` modifies agent instructions or MCP configuration and needs a person's yes in this conversation.",
                    ),
                )
                continue

            cleaned = unwrap._expand_home_vars(unwrap._strip_flag_prefix(raw_target))
            fs_target = unwrap.to_windows(cleaned)
            if not unwrap.absolute(fs_target) and cwd:
                fs_target = os.path.join(unwrap.to_windows(cwd), fs_target)
            if os.path.isabs(fs_target):
                try:
                    real_target = os.path.realpath(fs_target)
                except Exception:
                    real_target = fs_target
                target_repo_root = unwrap.norm_path(unwrap.find_repo_root(os.path.dirname(real_target)))
            else:
                target_repo_root = ""
            eff_root = target_repo_root or unwrap.norm_path(cfg.repo_root or cwd)

            in_repo_claude = bool(eff_root and unwrap.is_under(cand, eff_root + "/.claude"))
            in_repo_workflows = bool(eff_root and unwrap.is_under(cand, eff_root + "/.github/workflows"))
            if not target_repo_root and "/.claude/worktrees/" not in (cand + "/"):
                if re.search(r"/(?:\.claude|\.github/workflows)(?:/|$)", cand):
                    in_repo_claude = True
            if in_repo_claude or in_repo_workflows:
                area = ".github/workflows/" if in_repo_workflows else ".claude/"
                verdict = _pick_stricter(
                    verdict,
                    (
                        "ask",
                        f"Editing `{area}` modifies repository harness or workflow configuration and needs a person's yes in this conversation.",
                    ),
                )

    return verdict


def decide(event, branch_of=current_branch, config=None):
    tool = event.get("tool_name") or ""
    tool_input = event.get("tool_input") or {}
    cwd = event.get("cwd") or os.getcwd()
    cfg = config if config is not None else unwrap.load_guard_config(cwd)

    if cfg.config_error:
        return "deny", f"Blocked (fail-closed): {cfg.config_error}"

    target_paths = extract_tool_target_paths(tool, tool_input)
    search_roots = extract_tool_search_roots(tool, tool_input, cwd)
    nap_decision, nap_reason = unwrap.check_no_access_paths(target_paths, cwd, cfg, search_roots=search_roots)
    if nap_decision:
        return nap_decision, nap_reason

    if cfg.lane_check_enabled:
        if not cfg.allowed_lanes:
            return (
                "deny",
                "Blocked (lane isolation): default ~/.claude profile has allowedLanes=[]. "
                "Launch Claude inside a project repo via Invoke-ClaudeLane.ps1 (cc).",
            )
        eff_lane, conflict = unwrap.resolve_effective_lane(cwd, target_paths, cfg)
        if conflict:
            return "deny", f"Blocked (lane isolation): {conflict}"
        if not eff_lane or eff_lane not in cfg.allowed_lanes:
            return (
                "deny",
                f"Blocked (lane isolation): effective lane '{eff_lane or 'unmapped'}' is not permitted "
                f"under active CLAUDE_CONFIG_DIR (allowedLanes={cfg.allowed_lanes}). Launch via cc.",
            )
        sr_dec, sr_reason = unwrap.check_search_roots_lane_isolation(search_roots, cwd, cfg)
        if sr_dec:
            return sr_dec, sr_reason

    decision, reason = None, ""
    if tool in ("Read", "Glob", "Grep", "LS"):
        decision, reason = None, ""
    elif tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        decision, reason = file_edit_decision(tool, tool_input, cwd, cfg)
    elif tool.startswith("mcp__"):
        decision, reason = mcp_decision(tool, tool_input)
    elif tool in ("Bash", "PowerShell"):
        decision, reason = shell_decision(
            str(tool_input.get("command") or ""),
            cwd,
            branch_of=branch_of,
            config=cfg,
        )

    perm_mode = str(event.get("permission_mode") or "").strip()
    if decision == "ask" and perm_mode not in ("default", "plan", "auto", ""):
        decision = "deny"
        reason = f"Blocked (non-interactive permission_mode='{perm_mode}'): {reason}"

    return decision, reason


def _emit_decision(decision, reason):
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": decision,
                    "permissionDecisionReason": reason,
                }
            }
        )
    )


def _should_fail_closed():
    if os.environ.get("STEWARDS_FAIL_CLOSED") == "1":
        return True
    try:
        guard_json = os.path.join(unwrap.default_config_dir(), "guard.json")
        return os.path.isfile(guard_json)
    except Exception:
        return True


def main():
    if sys.version_info < (3, 9):
        _emit_decision(
            "deny",
            f"Blocked (fail-closed): Python {sys.version_info[0]}.{sys.version_info[1]} is below required 3.9.",
        )
        return 0
    try:
        event = json.load(sys.stdin)
        if not isinstance(event, dict):
            raise ValueError("PreToolUse payload must be a JSON object")
        decision, reason = decide(event)
    except Exception as exc:
        if _should_fail_closed():
            _emit_decision(
                "deny",
                f"Blocked (fail-closed): PreToolUse guard encountered an error ({type(exc).__name__}).",
            )
        return 0
    if decision:
        _emit_decision(decision, reason)
    return 0


if __name__ == "__main__":
    sys.exit(main())
