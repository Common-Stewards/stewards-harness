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

Fails open on any unexpected bug in the guard itself, so a broken guard never locks out chats.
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


def pushes_to_default(command, cwd, branch_of=current_branch):
    """True when `command` holds a git push that would update main or master of any repository."""
    folder = cwd
    for seg, next_op in unwrap.split_segments(command):
        raw = unwrap.tokenize_cmd(seg)
        w = unwrap.strip_command_prefixes(raw)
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
        if "push" not in w[1:]:
            continue
        push_idx = w.index("push", 1)
        where = folder
        pre = w[1:push_idx]
        if "-C" in pre and pre.index("-C") + 1 < len(pre):
            where = to_windows(pre[pre.index("-C") + 1])
            where = where if absolute(where) else os.path.join(folder, where)
        args = w[push_idx + 1:]
        flags = [a for a in args if a.startswith("-")]
        plain = [a for a in args if not a.startswith("-")]
        if any(f in ("--all", "--mirror") for f in flags):
            return True
        refspecs = plain[1:]
        if not refspecs:                                      # a bare push sends the current branch
            if branch_of(where) in PROTECTED:
                return True
            continue
        for spec in refspecs:
            dest = spec.lstrip("+").split(":")[-1].replace("refs/heads/", "")
            if dest in PROTECTED or (dest == "HEAD" and branch_of(where) in PROTECTED):
                return True
    return False


PRODUCTION = [
    (re.compile(r"\b(npm|pnpm|yarn)\s+(run\s+)?prod:"), "a production script (prod:*)"),
    (re.compile(r"\bscripts[/\\]prod-[\w-]+\.m?js\b"), "a production script"),
    (re.compile(r"\bwrangler\b.*--env[ =](production|prod)\b"), "a wrangler command against production"),
    (re.compile(r"\bgh\s+repo\s+(edit|create)\b.*--(visibility[ =])?public\b"), "making a repository public"),
]


def _check_production_segments(command):
    for seg, next_op in unwrap.split_segments(command):
        tokens = unwrap.strip_command_prefixes(unwrap.tokenize_cmd(seg))
        if not tokens:
            continue
        head = unwrap.basename_lower(tokens[0])
        if head in unwrap.NON_WRAPPER_TEXT_HEADS and next_op != "|":
            continue
        if head in ("git", "git.exe") and len(tokens) > 1 and tokens[1] in unwrap.NON_WRAPPER_GIT_SUBS:
            continue
        for pattern, what in PRODUCTION:
            if pattern.search(seg):
                return (
                    "ask",
                    f"This runs {what}, which the project's merge policy keeps for the owner. It needs a "
                    "person's yes in this conversation.",
                )
    return None, ""


_GH_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_GH_FIELD_FLAGS = {"-f", "-F", "--field", "--raw-field", "--input"}
_GH_PROTECTED_API = [
    (re.compile(r"(^|/)branches/[^/\s]+/protection\b"), "changes branch protection"),
    (re.compile(r"(^|/)rulesets\b"), "changes repository rulesets"),
    (re.compile(r"(^|/)git/refs/heads/(main|master)\b"), "moves the default branch"),
]


def _check_github_writes(command):
    """`gh pr merge --admin` and `gh api` writes that touch the default branch or its protection (X4)."""
    for seg, next_op in unwrap.split_segments(command):
        t = unwrap.strip_command_prefixes(unwrap.tokenize_cmd(seg))
        if len(t) < 2 or unwrap.basename_lower(t[0]) not in ("gh", "gh.exe"):
            continue
        if t[1] == "pr" and len(t) > 2 and t[2] == "merge" and "--admin" in t[3:]:
            return ("ask", "`gh pr merge --admin` skips the branch's required checks and reviews. It needs a "
                           "person's yes in this conversation.")
        if t[1] != "api":
            continue
        args = t[2:]
        method = None
        for k, a in enumerate(args):
            if a in ("-X", "--method") and k + 1 < len(args):
                method = args[k + 1].upper()
            elif a.startswith("--method="):
                method = a.split("=", 1)[1].upper()
            elif a.startswith("-X") and len(a) > 2:
                method = a[2:].upper()
        if method is None and any(a in _GH_FIELD_FLAGS or a.split("=", 1)[0] in _GH_FIELD_FLAGS for a in args):
            method = "POST"
        if method not in _GH_WRITE_METHODS:
            continue
        endpoint = next((a for a in args if not a.startswith("-") and "/" in a), "")
        for pattern, what in _GH_PROTECTED_API:
            if pattern.search(endpoint):
                return ("ask", f"This GitHub API call {what}, which skips review. It needs a person's yes in "
                               "this conversation.")
        if re.search(r"(^|/)contents/", endpoint) and any(
                re.fullmatch(r"branch=(main|master)", a) for a in args):
            return ("ask", "This GitHub API call writes a file straight to the default branch, which skips "
                           "review. It needs a person's yes in this conversation.")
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

    if interp_snippets:
        try:
            verdict = _pick_stricter(
                verdict,
                unwrap.check_interpreter_snippets(interp_snippets, cwd, cfg, raw_original_command=command),
            )
        except Exception:
            pass

    for cmd in all_cmds:
        if "push" in cmd and "git" in cmd:
            try:
                if pushes_to_default(cmd, cwd, branch_of=branch_of):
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
            verdict = _pick_stricter(verdict, _check_github_writes(cmd))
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


# ---------------------------------------------------------------- hook entry point

def decide(event, branch_of=current_branch, config=None):
    tool = event.get("tool_name") or ""
    tool_input = event.get("tool_input") or {}
    if tool.startswith("mcp__"):
        return mcp_decision(tool, tool_input)
    if tool in ("Bash", "PowerShell"):
        return shell_decision(
            str(tool_input.get("command") or ""),
            event.get("cwd") or os.getcwd(),
            branch_of=branch_of,
            config=config,
        )
    return None, ""


def main():
    try:
        event = json.load(sys.stdin)
        decision, reason = decide(event)
    except Exception:
        return 0
    if decision:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": decision,
                                                 "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
