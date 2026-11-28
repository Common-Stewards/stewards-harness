#!/usr/bin/env python3
"""Tests for guard_actions.py (v0.2.0 baseline + v0.3.0 wrapper & scheduled-digest tests).

Run: python plugins/team-harness/scripts/test_guard_actions.py
"""
import base64
import io
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import guard_actions as guard  # noqa: E402
import unwrap  # noqa: E402


def mcp(server, tool, tool_input=None):
    return guard.decide({"tool_name": f"mcp__{server}__{tool}", "tool_input": tool_input or {}})[0]


def shell(command, branch="feat/topic", config=None):
    cfg = config if config is not None else unwrap.GuardConfig()
    return guard.shell_decision(command, "C:/repo", branch_of=lambda folder: branch, config=cfg)[0]


def ps_b64(text):
    return base64.b64encode(text.encode("utf-16-le")).decode("ascii")


class Connectors(unittest.TestCase):
    def test_sends_and_shares_wait_for_a_yes(self):
        for server, tool in [("claude_ai_Gmail", "send_message"), ("claude_ai_Gmail", "forward"),
                             ("claude_ai_Gmail", "reply"), ("claude_ai_Luma", "create_blast"),
                             ("claude_ai_Luma", "invite_guests"), ("claude_ai_Luma", "update_event"),
                             ("claude_ai_Intuit_Mailchimp", "save_to_mailchimp"),
                             ("claude_ai_Intuit_Mailchimp", "edit_campaign"),
                             ("claude_ai_Google_Calendar", "create_event"),
                             ("claude_ai_Google_Drive", "share_file"), ("claude_ai_Google_Drive", "trash_file"),
                             ("claude_ai_Google_Drive", "request_access"),
                             ("claude_ai_Notion", "notion-delete-pages"),
                             ("claude_ai_Notion", "notion-calendar-create-events"),
                             ("claude_ai_Airtable", "delete_records_for_table"),
                             ("claude_ai_Airtable", "create_automation"),
                             ("claude_ai_Tally", "publish_form"), ("claude_ai_Tally", "update_settings"),
                             ("claude_ai_Canva", "publish-brand-template"),
                             ("claude_ai_Claude_Docs", "delete"), ("cloudflare", "workers_delete")]:
            self.assertEqual(mcp(server, tool), "ask", f"{server} {tool}")

    def test_reads_drafts_and_edits_go_ahead(self):
        for server, tool in [("claude_ai_Gmail", "search_threads"), ("claude_ai_Gmail", "create_draft"),
                             ("claude_ai_Gmail", "label_thread"), ("claude_ai_Luma", "get_event"),
                             ("claude_ai_Luma", "list_guests"), ("claude_ai_Intuit_Mailchimp", "get_analytics"),
                             ("claude_ai_Google_Calendar", "list_events"),
                             ("claude_ai_Google_Calendar", "suggest_time"),
                             ("claude_ai_Canva", "list-folder-items"), ("claude_ai_Canva", "edit-design"),
                             ("claude_ai_Canva", "remove-background"), ("claude_ai_Notion", "notion-search"),
                             ("claude_ai_Notion", "notion-update-page"), ("claude_ai_Airtable", "list_records_for_table"),
                             ("claude_ai_Tally", "create_blocks"), ("claude_ai_Tally", "remove_blocks"),
                             ("claude_ai_Tally", "send_feedback"), ("claude_ai_Google_Docs", "update_doc"),
                             ("claude_ai_OpenRush", "audit_site")]:
            self.assertIsNone(mcp(server, tool), f"{server} {tool}")

    def test_ad_spend_is_refused(self):
        ads = "claude_ai_Adspirer_Ads_Performance_Marketing_Agent"
        for tool in ("create_search_campaign", "update_bid_strategy", "resume_campaign", "pause_campaign",
                     "optimize_budget_allocation", "bulk_update_campaign_status", "add_keywords"):
            self.assertEqual(mcp(ads, tool), "deny", tool)
        self.assertEqual(mcp(ads, "tiktok_ads", {"action": "execute", "tool_name": "create_campaign"}), "deny")
        self.assertEqual(mcp(ads, "meta_ads", {"action": "execute"}), "deny")

    def test_ad_reads_go_ahead(self):
        ads = "claude_ai_Adspirer_Ads_Performance_Marketing_Agent"
        for tool in ("get_campaign_performance", "list_campaigns", "analyze_wasted_spend", "search_tools",
                     "get_tool_schema", "start_here", "research_keywords", "explain_performance_anomaly"):
            self.assertIsNone(mcp(ads, tool), tool)
        self.assertIsNone(mcp(ads, "google_ads", {"action": "execute", "tool_name": "get_campaign_performance"}))
        self.assertIsNone(mcp(ads, "linkedin_ads", {"action": "list_tools"}))


class Shell(unittest.TestCase):
    def test_push_to_default_branch_waits(self):
        for command in ("git push origin main", "git push origin HEAD:master", "git push --all origin",
                        "gh whoami && git push -u origin +x:refs/heads/main", "git -C ../site push origin main"):
            self.assertEqual(shell(command), "ask", command)
        self.assertEqual(shell("git push", branch="main"), "ask")

    def test_wrapped_push_matches_direct_ask_verdict(self):
        """R2: wrapped pushes must return the same `ask` verdict as direct pushes."""
        wrapped = [
            'bash -c "git push origin main"',
            'sh -lc "git push origin HEAD:master"',
            'cmd /c "git push origin main"',
            'powershell -NoProfile -Command "git push origin main"',
            f'pwsh -EncodedCommand {ps_b64("git push origin main")}',
            'echo "git push origin main" | bash',
            'bash <<< "git push origin main"',
            "python -c \"import subprocess; subprocess.run(['git', 'push', 'origin', 'main'])\"",
            "node -e \"require('child_process').execSync('git push origin main')\"",
        ]
        for command in wrapped:
            self.assertEqual(shell(command), "ask", command)

    def test_branch_pushes_go_ahead(self):
        for command in ("git push -u origin kb/topic", "git push", "git push origin HEAD:feat/main-menu",
                        "git log --oneline", "echo push to main",
                        'bash -c "git push -u origin feat/safe"'):
            self.assertIsNone(shell(command), command)

    def test_production_waits_direct_and_wrapped(self):
        for command in ("npm run prod:deploy", "npm run prod:seed", "node scripts/prod-deploy.mjs",
                        "npx wrangler d1 migrations apply DB --remote --env production",
                        "wrangler deploy --env=prod", "gh repo edit example/repo --visibility public",
                        "gh repo create example/x --public",
                        'bash -c "npm run prod:deploy"',
                        'powershell -c "wrangler deploy --env production"'):
            self.assertEqual(shell(command), "ask", command)

    def test_gh_auth_switch_asks_direct_and_wrapped(self):
        """R5: gh auth switch -> ask (not deny), direct or wrapped."""
        for command in ("gh auth switch", "gh auth switch --user someone",
                        'bash -c "gh auth switch"', 'cmd /c gh auth switch'):
            self.assertEqual(shell(command), "ask", command)
        # Reading token without switching goes ahead
        self.assertIsNone(shell("gh auth token --user example"))
        self.assertIsNone(shell("gh auth status"))

    def test_preview_and_demo_go_ahead(self):
        for command in ("npm run build:local", "npm run demo:deploy", "wrangler dev",
                        "npx wrangler d1 migrations apply DB --remote --env demo", "gh repo view"):
            self.assertIsNone(shell(command), command)

    def test_scheduled_digest_must_pass_cases(self):
        """B1: a scheduled feed-digest task's calls must never be held or refused."""
        self.assertIsNone(mcp("claude_ai_Gmail", "create_draft", {"to": "team@example.org", "subject": "Digest"}))
        for tool_name in ("Bash", "PowerShell"):
            for cmd in (
                r"powershell -NoProfile -ExecutionPolicy Bypass -File .claude\scripts\Get-Feeds.ps1 -MarkSeen",
                r"powershell -NoProfile -ExecutionPolicy Bypass -File .claude\scripts\Get-Feeds.ps1",
                r'powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".claude\scripts\Get-Feeds.ps1" -MarkSeen',
            ):
                decision, reason = guard.decide(
                    {"tool_name": tool_name, "tool_input": {"command": cmd}, "cwd": "C:/repo"},
                    branch_of=lambda _: "feat/digest",
                    config=unwrap.GuardConfig(),
                )
                self.assertIsNone(decision, f"{tool_name} {cmd} -> {decision}: {reason}")


class ConnectorGaps031(unittest.TestCase):
    """0.3.1 (X6): money movement, destructive SQL and bulk clears wait for a yes on any server."""

    def test_held(self):
        self.assertEqual(mcp("plugin_small-business_stripe", "create_refund", {"payment_intent": "pi_x"}), "ask")
        self.assertEqual(mcp("0a1b2c3d-0000", "create_payment_link", {}), "ask")
        self.assertEqual(mcp("0a1b2c3d-0000", "batch_clear_values", {"ranges": ["A1:Z"]}), "ask")
        for sql in ("DROP TABLE users", "truncate table logs", "DELETE FROM events",
                    "SELECT 1; drop index i", "ALTER TABLE t DROP COLUMN c"):
            self.assertEqual(mcp("cloudflare", "d1_database_query", {"database_id": "x", "sql": sql}), "ask", sql)

    def test_reads_and_scoped_writes_pass(self):
        for sql in ("SELECT * FROM events", "DELETE FROM events WHERE id = 3",
                    "INSERT INTO t VALUES (1)", "UPDATE t SET a = 1 WHERE id = 2"):
            self.assertIsNone(mcp("cloudflare", "d1_database_query", {"database_id": "x", "sql": sql}), sql)
        self.assertIsNone(mcp("0a1b2c3d-0000", "get_values", {}))


class Main(unittest.TestCase):
    def run_main(self, payload):
        old_in, old_out = sys.stdin, sys.stdout
        sys.stdin, sys.stdout = io.StringIO(payload), io.StringIO()
        try:
            code = guard.main()
            return code, sys.stdout.getvalue()
        finally:
            sys.stdin, sys.stdout = old_in, old_out

    def test_prints_ask_decision(self):
        code, out = self.run_main(json.dumps({"tool_name": "mcp__claude_ai_Gmail__send_message", "tool_input": {}}))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "ask")

    def test_prints_deny_decision_on_protected_root(self):
        code, out = self.run_main(json.dumps({"tool_name": "Bash", "tool_input": {"command": "rm -rf ~/.ssh"}}))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_silent_and_fail_open_on_reads_and_bad_input(self):
        """R1/A1: fail open on malformed stdin so broken hooks never halt chats."""
        self.assertEqual(self.run_main(json.dumps({"tool_name": "Read", "tool_input": {}})), (0, ""))
        self.assertEqual(self.run_main("not json"), (0, ""))
        self.assertEqual(self.run_main(""), (0, ""))


if __name__ == "__main__":
    unittest.main()
