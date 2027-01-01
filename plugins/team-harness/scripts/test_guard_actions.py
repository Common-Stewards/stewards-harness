#!/usr/bin/env python3
"""Tests for guard_actions.py (baseline + 0.3.1 X6 + 0.4.0 F2/F3/F6/F10 hardening & F11 generic names).

Run: python plugins/team-harness/scripts/test_guard_actions.py
"""
import base64
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import check_python_env  # noqa: E402
import guard_actions as guard  # noqa: E402
import unwrap  # noqa: E402


def mcp(server, tool, tool_input=None, config=None):
    cfg = config if config is not None else unwrap.GuardConfig()
    return guard.decide({"tool_name": f"mcp__{server}__{tool}", "tool_input": tool_input or {}}, config=cfg)[0]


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
                             ("claude_ai_OpenRush", "audit_site"),
                             ("claude-artifacts", "publish_files"), ("claude-artifacts", "publish_version"),
                             ("claude_ai_claude-artifacts", "publish_files")]:
            self.assertIsNone(mcp(server, tool), f"{server} {tool}")

    def test_claude_artifacts_publish_safe_in_bypass_while_destructive_and_replies_stay_gated(self):
        cfg = unwrap.GuardConfig()
        for tool in ("publish_files", "publish_version"):
            self.assertIsNone(
                guard.decide(
                    {
                        "tool_name": f"mcp__claude-artifacts__{tool}",
                        "tool_input": {},
                        "permission_mode": "bypassPermissions",
                    },
                    config=cfg,
                )[0],
                tool,
            )
            # Scoped strictly to claude-artifacts; other servers keep `ask`.
            self.assertEqual(mcp("other_cms", tool, config=cfg), "ask", f"other_cms {tool}")
        for tool in ("delete_artifact", "delete_asset", "reply_comment", "reply_shared_comment"):
            self.assertEqual(mcp("claude-artifacts", tool, config=cfg), "ask", f"claude-artifacts {tool}")
            self.assertEqual(
                guard.decide(
                    {
                        "tool_name": f"mcp__claude-artifacts__{tool}",
                        "tool_input": {},
                        "permission_mode": "bypassPermissions",
                    },
                    config=cfg,
                )[0],
                "deny",
                f"claude-artifacts {tool} in bypassPermissions",
            )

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
                        "gh whoami && git push -u origin +x:refs/heads/main", "git -C ../site push origin main",
                        "git -c alias.p=push p origin main", "git push --repo=origin main",
                        "git push origin main>/dev/null"):
            self.assertEqual(shell(command), "ask", command)
        self.assertEqual(shell("git push", branch="main"), "ask")
        self.assertEqual(shell("git push origin @", branch="main"), "ask")
        cfg_custom = unwrap.GuardConfig(protected_branches={"launch-branch"})
        self.assertEqual(shell("git push origin launch-branch", config=cfg_custom), "ask")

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
            "python3.12 -c \"import os; os.system('git push origin main')\"",
            "node -e \"require('child_process').execSync('git push origin main')\"",
            "eval 'git push origin main'",
            "wsl git push origin main",
            "echo main | xargs git push origin",
            "Invoke-Command -ScriptBlock { git push origin main }",
            "Start-Process git -ArgumentList 'push','origin','main' -Wait",
        ]
        for command in wrapped:
            self.assertEqual(shell(command), "ask", command)

    def test_branch_pushes_and_tags_go_ahead(self):
        for command in ("git push -u origin kb/topic", "git push", "git push origin HEAD:feat/main-menu",
                        "git log --oneline", "echo push to main",
                        'bash -c "git push -u origin feat/safe"'):
            self.assertIsNone(shell(command), command)
        # F6: git push --tags while on main only pushes tags, not main
        self.assertIsNone(shell("git push --tags", branch="main"))

    def test_production_waits_direct_and_wrapped(self):
        for command in ("npm run prod:deploy", "npm run-script prod:deploy", "npm run prod:seed",
                        "node scripts/prod-deploy.mjs",
                        "npx wrangler d1 migrations apply DB --remote --env production",
                        "npx wrangler deploy -e production",
                        "npx wrangler pages deploy dist --branch main",
                        "wrangler deploy --env=prod", "gh repo edit example/repo --visibility public",
                        "gh repo create example/x --public",
                        'bash -c "npm run prod:deploy"',
                        'powershell -c "wrangler deploy --env production"'):
            self.assertEqual(shell(command), "ask", command)

    def test_production_reads_and_staging_go_ahead(self):
        """F6: inspecting prod scripts or tailing wrangler logs must not false-positive."""
        for command in ("cat scripts/prod-deploy.mjs", "git add scripts/prod-deploy.mjs",
                        "npx wrangler tail --env production",
                        'npx wrangler deploy --env="" --var OPEN_ACCESS:true'):
            self.assertIsNone(shell(command), command)

    def test_gh_auth_switch_asks_direct_and_wrapped(self):
        """R5: gh auth switch -> ask (not deny), direct or wrapped."""
        for command in ("gh auth switch", "gh auth switch --user someone",
                        'bash -c "gh auth switch"', 'cmd /c gh auth switch'):
            self.assertEqual(shell(command), "ask", command)
        # Reading token without switching goes ahead
        self.assertIsNone(shell("gh auth token --user example"))
        self.assertIsNone(shell("gh auth status"))

    def test_github_writes_and_owner_only_merge(self):
        self.assertIsNone(shell("gh pr merge 12 --squash"))
        self.assertEqual(shell("gh pr merge 12 --squash --admin"), "ask")
        owner_cfg = unwrap.GuardConfig(repo_owner_only_merge=True)
        self.assertEqual(shell("gh pr merge 12 --squash", config=owner_cfg), "ask")
        self.assertEqual(guard._check_github_writes("gh pr merge 12", owner_cfg)[0], "ask")
        self.assertEqual(
            shell("gh api -X PUT repos/o/r/contents/a.txt -f message=m -f content=Zg== -fbranch=main"),
            "ask",
        )
        self.assertEqual(
            shell("gh api -X PUT repos/o/r/contents/a.txt -f message=m -f content=Zg=="),
            "ask",
        )
        self.assertIsNone(
            shell("gh api -X PUT repos/o/r/contents/a.txt -f message=m -f content=Zg== --field=branch=feat/x")
        )

    def test_preview_and_demo_go_ahead(self):
        for command in ("npm run build:local", "npm run demo:deploy", "wrangler dev",
                        "npx wrangler d1 migrations apply DB --remote --env demo", "gh repo view"):
            self.assertIsNone(shell(command), command)

    def test_scheduled_feed_script_must_pass_cases(self):
        """F11: standard -File PowerShell scripts and Gmail drafts must never be held or refused."""
        self.assertIsNone(mcp("claude_ai_Gmail", "create_draft", {"to": "team@example.org", "subject": "Digest"}))
        for tool_name in ("Bash", "PowerShell"):
            for cmd in (
                r"powershell -NoProfile -ExecutionPolicy Bypass -File .claude\scripts\Get-FeedDigest.ps1 -MarkSeen",
                r"powershell -NoProfile -ExecutionPolicy Bypass -File .claude\scripts\Get-FeedDigest.ps1",
                r'powershell.exe -NoProfile -ExecutionPolicy Bypass -File ".claude\scripts\Get-FeedDigest.ps1" -MarkSeen',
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


class PythonEnvCheckTests(unittest.TestCase):
    def test_f10_warns_on_missing_python_stub_and_missing_guard_json(self):
        with tempfile.TemporaryDirectory() as td:
            _, warns = check_python_env.check_env(
                executable=r"C:\Users\example\AppData\Local\Microsoft\WindowsApps\python.exe",
                version_info=(3, 13, 0),
                which_fn=lambda cmd: {"python": None, "python3": r"C:\Users\example\AppData\Local\Microsoft\WindowsApps\python3.exe"}.get(cmd),
                env={"CLAUDE_CONFIG_DIR": td},
                isfile_fn=lambda _: False,
            )
            joined = "\n".join(warns)
            self.assertIn("WindowsApps", joined)
            self.assertIn("not found on PATH", joined)
            self.assertIn("guard.json", joined)

    def test_f10_clean_when_python_and_guard_json_present(self):
        with tempfile.TemporaryDirectory() as td:
            Path(td, "guard.json").write_text("{}", encoding="utf-8")
            _, warns = check_python_env.check_env(
                executable=r"C:\Python313\python.exe",
                version_info=(3, 13, 15),
                which_fn=lambda cmd: r"C:\Python313\python.exe" if cmd == "python" else None,
                env={"CLAUDE_CONFIG_DIR": td},
            )
            self.assertEqual(warns, [])


class Main(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._prev_cfg = os.environ.get("CLAUDE_CONFIG_DIR")
        self._prev_fc = os.environ.get("STEWARDS_FAIL_CLOSED")
        os.environ["CLAUDE_CONFIG_DIR"] = self._tmp.name
        os.environ.pop("STEWARDS_FAIL_CLOSED", None)

    def tearDown(self):
        if self._prev_cfg is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = self._prev_cfg
        if self._prev_fc is None:
            os.environ.pop("STEWARDS_FAIL_CLOSED", None)
        else:
            os.environ["STEWARDS_FAIL_CLOSED"] = self._prev_fc
        self._tmp.cleanup()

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

    def test_silent_and_fail_open_on_reads_and_scoped_fallback_on_bad_input(self):
        """R1/A1 + v0.6.2: reads pass silently; unparseable stdin fails closed (deny) so unknown mutations are never silently skipped."""
        self.assertEqual(self.run_main(json.dumps({"tool_name": "Read", "tool_input": {}})), (0, ""))
        for bad_raw in ("not json", ""):
            old_err = sys.stderr
            sys.stderr = io.StringIO()
            try:
                code, out = self.run_main(bad_raw)
            finally:
                sys.stderr = old_err
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_assistant_cli_bypass_flags_denied_via_hook(self):
        code, out = self.run_main(
            json.dumps({
                "tool_name": "PowerShell",
                "tool_input": {"command": "codex.cmd exec --dangerously-bypass-approvals-and-sandbox -"},
            })
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")


class UnifiedGuards061Tests(unittest.TestCase):
    """v0.6.1: run_hook.mjs, allowedLanes, laneRoots, noAccessPaths, file_edit_decision, permission_mode."""

    def test_single_org_backward_compat_without_allowed_lanes(self):
        cfg = unwrap.GuardConfig()
        self.assertFalse(cfg.lane_check_enabled)
        self.assertIsNone(
            guard.decide({"tool_name": "Read", "tool_input": {"file_path": "C:/repo/README.md"}, "cwd": "C:/repo"}, config=cfg)[0]
        )
        self.assertIsNone(
            guard.decide({"tool_name": "Edit", "tool_input": {"file_path": "C:/repo/src/app.py"}, "cwd": "C:/repo"}, config=cfg)[0]
        )
        self.assertEqual(
            guard.decide(
                {
                    "tool_name": "Bash",
                    "tool_input": {"command": "git push origin main"},
                    "cwd": "C:/repo",
                    "permission_mode": "default",
                },
                branch_of=lambda _: "main",
                config=cfg,
            )[0],
            "ask",
        )

    def test_non_interactive_permission_mode_upgrades_ask_to_deny(self):
        cfg = unwrap.GuardConfig()
        for mode in ("bypassPermissions", "dontAsk", "futureHeadlessMode"):
            self.assertEqual(
                guard.decide(
                    {
                        "tool_name": "Bash",
                        "tool_input": {"command": "git push origin main"},
                        "cwd": "C:/repo",
                        "permission_mode": mode,
                    },
                    branch_of=lambda _: "main",
                    config=cfg,
                )[0],
                "deny",
                mode,
            )
            self.assertEqual(
                guard.decide(
                    {
                        "tool_name": "Bash",
                        "tool_input": {"command": "gh pr merge 5 --admin"},
                        "cwd": "C:/repo",
                        "permission_mode": mode,
                    },
                    config=cfg,
                )[0],
                "deny",
                mode,
            )
            self.assertEqual(
                guard.decide(
                    {
                        "tool_name": "Edit",
                        "tool_input": {"file_path": "C:/repo/.claude/settings.json"},
                        "cwd": "C:/repo",
                        "permission_mode": mode,
                    },
                    config=cfg,
                )[0],
                "deny",
                mode,
            )
            self.assertEqual(
                guard.decide(
                    {
                        "tool_name": "mcp__claude_ai_Gmail__send_message",
                        "tool_input": {},
                        "cwd": "C:/repo",
                        "permission_mode": mode,
                    },
                    config=cfg,
                )[0],
                "deny",
                mode,
            )
        # Interactive modes (including acceptEdits, plan, auto, default) keep ask prompts
        for interactive_mode in ("default", "plan", "auto", "acceptEdits", ""):
            self.assertEqual(
                guard.decide(
                    {
                        "tool_name": "Edit",
                        "tool_input": {"file_path": "C:/repo/.claude/settings.json"},
                        "cwd": "C:/repo",
                        "permission_mode": interactive_mode,
                    },
                    config=cfg,
                )[0],
                "ask",
                interactive_mode,
            )
            self.assertEqual(
                guard.decide(
                    {
                        "tool_name": "Bash",
                        "tool_input": {"command": "git push origin main"},
                        "cwd": "C:/repo",
                        "permission_mode": interactive_mode,
                    },
                    branch_of=lambda _: "main",
                    config=cfg,
                )[0],
                "ask",
                interactive_mode,
            )

    def test_no_access_paths_across_read_grep_shell_env_python_and_symlink(self):
        with tempfile.TemporaryDirectory() as td:
            restricted = Path(td, "restricted-org")
            restricted.mkdir()
            (restricted / "secret.md").write_text("top secret", encoding="utf-8")
            work = Path(td, "allowed-work")
            work.mkdir()
            link_path = work / "linked-secret"
            symlink_created = False
            try:
                os.symlink(str(restricted), str(link_path), target_is_directory=True)
                symlink_created = True
            except OSError:
                pass

            cfg_dir = Path(td, "cfg")
            cfg_dir.mkdir()
            (cfg_dir / "guard.json").write_text(
                json.dumps({"noAccessPaths": [str(restricted), "~/Documents/restricted-vault"]}),
                encoding="utf-8",
            )
            cfg = unwrap.load_guard_config(str(work), config_dir=str(cfg_dir), volume_labels={})

            for tool, inp in [
                ("Read", {"file_path": str(restricted / "secret.md")}),
                ("Grep", {"path": str(restricted), "pattern": "secret"}),
                ("Glob", {"path": str(td), "pattern": "restricted-org/*.md"}),
                ("LS", {"path": str(restricted)}),
                ("Bash", {"command": r"Get-Content $env:USERPROFILE\Documents\restricted-vault\notes.md"}),
                ("Bash", {"command": f"python -c \"print(open(r'{restricted / 'secret.md'}').read())\""}),
                ("Bash", {"command": "python -c \"import pathlib; print((pathlib.Path.home() / 'Documents/restricted-vault/a.md').read_text())\""}),
            ]:
                dec, _ = guard.decide({"tool_name": tool, "tool_input": inp, "cwd": str(work)}, config=cfg)
                self.assertEqual(dec, "deny", f"{tool} {inp}")

            # Grep regex pattern inside an allowed cwd must not be treated as a filesystem target path
            self.assertIsNone(
                guard.decide(
                    {"tool_name": "Grep", "tool_input": {"path": str(work), "pattern": "restricted-org/notes"}, "cwd": str(work)},
                    config=cfg,
                )[0]
            )

            # Parent-folder recursive searches above a restricted path must be denied (including bare filenames, negations, braces, multi-globs, and trailing *)
            for tool, inp in [
                ("Grep", {"path": str(td), "pattern": "secret"}),
                ("Grep", {"path": str(td), "glob": "restricted-org/**", "pattern": "secret"}),
                ("Grep", {"path": str(td), "glob": "!node_modules/**", "pattern": "secret"}),
                ("Grep", {"path": str(td), "glob": "package.json", "pattern": "secret"}),
                ("Grep", {"path": str(td), "glob": "{restricted-org,allowed-work}/**", "pattern": "secret"}),
                ("Grep", {"path": str(td), "glob": "allowed-work/** restricted-org/**", "pattern": "secret"}),
                ("Grep", {"path": str(td), "glob": "allowed-work/../restricted-org/**", "pattern": "secret"}),
                ("Glob", {"path": str(td), "pattern": "**/*.md"}),
                ("Glob", {"path": str(td), "pattern": "restrict*/**"}),
                ("Glob", {"path": str(td), "pattern": "{restricted-org,allowed-work}/**"}),
                ("Glob", {"path": str(td), "pattern": "allowed-work/../restricted-org/**"}),
                ("Bash", {"command": f'grep -r secret "{td}"'}),
                ("Bash", {"command": f'grep -r secret "{td}"/*'}),
                ("Bash", {"command": f'cd "{td}" && grep -rn secret *'}),
                ("Bash", {"command": f'rg secret "{td}"'}),
                ("Bash", {"command": f'rg -g package.json secret "{td}"'}),
                ("Bash", {"command": f'find "{td}"/* -name "*.md"'}),
                ("PowerShell", {"command": f'Get-ChildItem "{td}\\*" -Recurse'}),
                ("PowerShell", {"command": f'ls -recurse "{td}"'}),
                ("PowerShell", {"command": f'ls "{td}" -r'}),
                ("PowerShell", {"command": f'gci "{td}" -Recurse:$true'}),
            ]:
                dec_anc, _ = guard.decide({"tool_name": tool, "tool_input": inp, "cwd": str(work)}, config=cfg)
                self.assertEqual(dec_anc, "deny", f"ancestor search {tool} {inp}")

            # Non-recursive `ls -ltr` and `Get-ChildItem -Directory` on parent folder must not false-deny
            for non_rec_cmd in (f'ls -ltr "{td}"', f'Get-ChildItem "{td}" -Directory'):
                self.assertIsNone(
                    guard.decide({"tool_name": "Bash", "tool_input": {"command": non_rec_cmd}, "cwd": str(work)}, config=cfg)[0],
                    non_rec_cmd,
                )

            # Narrowed glob under parent folder targeting an allowed sibling directory passes
            self.assertIsNone(
                guard.decide(
                    {"tool_name": "Grep", "tool_input": {"path": str(td), "glob": "allowed-work/**/*.md", "pattern": "ok"}, "cwd": str(work)},
                    config=cfg,
                )[0]
            )

            # Wildcard `*` segment in noAccessPaths blocks `<worktree>/private` while allowing `<worktree>/src`
            wt_priv = Path(td, "app-worktrees", "wt-1", "private")
            wt_src = Path(td, "app-worktrees", "wt-1", "src")
            wt_priv.mkdir(parents=True)
            wt_src.mkdir(parents=True)
            (cfg_dir / "guard.json").write_text(
                json.dumps({"noAccessPaths": [str(Path(td, "app-worktrees", "*", "private"))]}),
                encoding="utf-8",
            )
            cfg_wc = unwrap.load_guard_config(str(wt_src), config_dir=str(cfg_dir), volume_labels={})
            self.assertEqual(
                guard.decide({"tool_name": "Read", "tool_input": {"file_path": str(wt_priv / "payroll.csv")}, "cwd": str(wt_src)}, config=cfg_wc)[0],
                "deny",
            )
            self.assertEqual(
                guard.decide({"tool_name": "Grep", "tool_input": {"path": str(wt_priv.parent), "pattern": "x"}, "cwd": str(wt_src)}, config=cfg_wc)[0],
                "deny",
            )
            self.assertIsNone(
                guard.decide({"tool_name": "Grep", "tool_input": {"path": str(wt_src), "pattern": "x"}, "cwd": str(wt_src)}, config=cfg_wc)[0]
            )

            if symlink_created:
                dec_sym, _ = guard.decide(
                    {"tool_name": "Read", "tool_input": {"file_path": str(link_path / "secret.md")}, "cwd": str(work)},
                    config=cfg,
                )
                self.assertEqual(dec_sym, "deny")

    def test_file_edit_decision_self_protection_volumes_and_worktrees(self):
        vol = unwrap.ProtectedVolume(
            label="ARCHIVE_SSD",
            root="f:/",
            allow_move_into=["f:/inbox/offload"],
        )
        cfg = unwrap.GuardConfig(
            protected_volumes=[vol],
            machine_protected_paths=["g:/shared drives/example-shared-drive"],
            repo_protected_paths=["c:/repo/protected-docs"],
            repo_override_token="REPO_FILE_OVERRIDE:",
        )
        for bad_path in (
            "~/.claude-org-a/guard.json",
            "~/.claude/settings.json",
            "~/.ssh/config",
            "~/.gemini/config/guard.json",
        ):
            dec, _ = guard.decide(
                {"tool_name": "Write", "tool_input": {"file_path": bad_path}, "cwd": "C:/repo"},
                config=cfg,
            )
            self.assertEqual(dec, "deny", bad_path)

        # Direct edits on protectedVolumes and machine_protected_paths are allowed; repo_protected_paths and known_hosts ask
        for allowed_path in (
            "F:/Catalog/master.db",
            "F:/Inbox/Offload/note.md",
            "G:/Shared drives/Example-Shared-Drive/budget.xlsx",
        ):
            self.assertIsNone(
                guard.decide(
                    {"tool_name": "Write", "tool_input": {"file_path": allowed_path}, "cwd": "C:/repo"},
                    config=cfg,
                )[0],
                allowed_path,
            )
        for edit_ask_path in (
            "C:/repo/protected-docs/policy.md",
            "~/.ssh/known_hosts",
        ):
            self.assertEqual(
                guard.decide(
                    {"tool_name": "Write", "tool_input": {"file_path": edit_ask_path}, "cwd": "C:/repo"},
                    config=cfg,
                )[0],
                "ask",
                edit_ask_path,
            )

        # Execution/policy files always ask; prose/skill files ask on main/detached HEAD and pass on feature branch or worktree
        for always_ask_path in (
            "C:/repo/.claude/settings.json",
            "C:/repo/.claude/settings.local.json",
            "C:/repo/.claude/settings.custom.json",
            "C:/repo/.claude/hooks/pre.py",
            "C:/repo/.claude/harness.md",
            "C:/repo/.claude/guard-paths.json",
            "C:/repo/.github/workflows/ci.yml",
            "C:/repo/.mcp.json",
        ):
            dec, _ = guard.decide(
                {"tool_name": "Edit", "tool_input": {"file_path": always_ask_path}, "cwd": "C:/repo"},
                branch_of=lambda _: "feat/topic",
                config=cfg,
            )
            self.assertEqual(dec, "ask", always_ask_path)

        for prose_path in (
            "C:/repo/CLAUDE.md",
            "C:/repo/AGENTS.md",
            "C:/repo/GEMINI.md",
            "C:/repo/.claude/skills/foo/SKILL.md",
        ):
            self.assertEqual(
                guard.decide(
                    {"tool_name": "Edit", "tool_input": {"file_path": prose_path}, "cwd": "C:/repo"},
                    branch_of=lambda _: "main",
                    config=cfg,
                )[0],
                "ask",
                f"main {prose_path}",
            )
            self.assertEqual(
                guard.decide(
                    {"tool_name": "Edit", "tool_input": {"file_path": prose_path}, "cwd": "C:/repo"},
                    branch_of=lambda _: "",
                    config=cfg,
                )[0],
                "ask",
                f"detached {prose_path}",
            )
            self.assertIsNone(
                guard.decide(
                    {"tool_name": "Edit", "tool_input": {"file_path": prose_path}, "cwd": "C:/repo"},
                    branch_of=lambda _: "feat/docs",
                    config=cfg,
                )[0],
                f"feature branch {prose_path}",
            )

        # Normal source edit and prose/skill edit inside a real `.claude/worktrees/<name>` linked worktree pass; harness.md still asks
        with tempfile.TemporaryDirectory() as td:
            primary_git = Path(td, "primary", ".git", "worktrees", "feat-branch")
            primary_git.mkdir(parents=True)
            (primary_git / "HEAD").write_text("ref: refs/heads/feat/branch\n", encoding="utf-8")
            wt = Path(td, "primary", ".claude", "worktrees", "feat-branch")
            (wt / "src").mkdir(parents=True)
            (wt / ".git").write_text("gitdir: ../../../.git/worktrees/feat-branch\n", encoding="utf-8")
            self.assertEqual(unwrap._read_git_head_branch(str(wt)), "feat/branch")
            wt_cfg = unwrap.load_guard_config(str(wt), config_dir=td, volume_labels={})
            self.assertIsNone(
                guard.decide(
                    {"tool_name": "Edit", "tool_input": {"file_path": str(wt / "src" / "main.py")}, "cwd": str(wt)},
                    config=wt_cfg,
                )[0]
            )
            self.assertIsNone(
                guard.decide(
                    {"tool_name": "Edit", "tool_input": {"file_path": str(wt / "CLAUDE.md")}, "cwd": str(wt)},
                    config=wt_cfg,
                )[0]
            )
            self.assertEqual(
                guard.decide(
                    {"tool_name": "Edit", "tool_input": {"file_path": str(wt / ".claude" / "harness.md")}, "cwd": str(wt)},
                    config=wt_cfg,
                )[0],
                "ask",
            )

        # Combined git options (-C + --git-dir + --work-tree + GIT_DIR) still detect pushes to main on the target repo
        def branch_for(p):
            return "main" if "target-repo" in p.replace("\\", "/") else "feat/other"

        for git_cmd in (
            'git -C C:/target-repo --git-dir=.git push',
            'git --git-dir=.git -C C:/target-repo push',
            'GIT_DIR=.git git -C C:/target-repo push',
            'export GIT_DIR=C:/target-repo/.git; git push',
            "$env:GIT_DIR='C:/target-repo/.git'; git push",
            'git -C C:/target-repo --work-tree=. push',
            'git --git-dir=C:/target-repo/.git --work-tree=C:/other push',
            'GIT_DIR=C:/target-repo/.git git push',
        ):
            self.assertEqual(
                guard.shell_decision(git_cmd, "C:/other", branch_of=branch_for, config=unwrap.GuardConfig())[0],
                "ask",
                git_cmd,
            )

        # Custom CLAUDE_CONFIG_DIR outside ~/.claude* protects guard.json against shell >, rm, and $CLAUDE_CONFIG_DIR
        with tempfile.TemporaryDirectory() as custom_cc:
            prev_cc = os.environ.get("CLAUDE_CONFIG_DIR")
            os.environ["CLAUDE_CONFIG_DIR"] = custom_cc
            try:
                for cc_cmd in (
                    f'rm -f "{custom_cc}/guard.json"',
                    f'echo "{{}}" > "{custom_cc}/guard.json"',
                    'echo "{}" >| "$CLAUDE_CONFIG_DIR/guard.json"',
                    'rm -f "${env:CLAUDE_CONFIG_DIR}/guard.json"',
                    'cd "$CLAUDE_CONFIG_DIR" && rm guard.json',
                ):
                    self.assertEqual(
                        guard.shell_decision(cc_cmd, "C:/repo", config=unwrap.GuardConfig())[0],
                        "deny",
                        cc_cmd,
                    )
            finally:
                if prev_cc is None:
                    os.environ.pop("CLAUDE_CONFIG_DIR", None)
                else:
                    os.environ["CLAUDE_CONFIG_DIR"] = prev_cc
        # Active CLAUDE_CONFIG_DIR plans/** and projects/*/memory/** stay writable, while guard.json and other profiles stay denied
        prev_cdir = os.environ.get("CLAUDE_CONFIG_DIR")
        active_profile = os.path.join(os.path.expanduser("~"), ".claude-org-a")
        other_profile = os.path.join(os.path.expanduser("~"), ".claude-org-b")
        cfg_with_profile_prot = unwrap.GuardConfig(
            machine_protected_paths=[unwrap.norm_path(active_profile), unwrap.norm_path(other_profile)]
        )
        os.environ["CLAUDE_CONFIG_DIR"] = active_profile
        try:
            for allowed_scratch in (
                os.path.join(active_profile, "plans", "draft-plan.md"),
                os.path.join(active_profile, "projects", "repo-slug", "memory", "MEMORY.md"),
            ):
                self.assertIsNone(
                    guard.decide(
                        {"tool_name": "Write", "tool_input": {"file_path": allowed_scratch}, "cwd": "C:/repo"},
                        config=cfg_with_profile_prot,
                    )[0],
                    allowed_scratch,
                )
            for still_denied in (
                os.path.join(active_profile, "guard.json"),
                os.path.join(active_profile, "settings.json"),
                os.path.join(other_profile, "plans", "draft-plan.md"),
                os.path.join(other_profile, "projects", "repo-slug", "memory", "MEMORY.md"),
            ):
                self.assertEqual(
                    guard.decide(
                        {"tool_name": "Write", "tool_input": {"file_path": still_denied}, "cwd": "C:/repo"},
                        config=cfg_with_profile_prot,
                    )[0],
                    "deny",
                    still_denied,
                )
        finally:
            if prev_cdir is None:
                os.environ.pop("CLAUDE_CONFIG_DIR", None)
            else:
                os.environ["CLAUDE_CONFIG_DIR"] = prev_cdir

    def test_lane_isolation_longest_prefix_conflicts_and_malformed_config(self):
        with tempfile.TemporaryDirectory() as td:
            org_a = Path(td, "org-a-repo")
            org_b_parent = Path(td, "org-b")
            nested_org_a = org_b_parent / "shared-map-org-a"
            org_c = Path(td, "org-c-repo")
            personal = Path(td, "personal-notes")
            unmapped = Path(td, "unmapped-home")
            for p in (org_a, org_b_parent, nested_org_a, org_c, personal, unmapped):
                p.mkdir(parents=True, exist_ok=True)

            (org_a / ".git").mkdir()
            (org_a / ".claude").mkdir()
            (org_a / ".claude" / "harness.md").write_text("# Profile\n- **Lane:** `org-a`\n", encoding="utf-8")

            cfg_dir = Path(td, "claude-org-a")
            cfg_dir.mkdir()
            lane_roots = {
                str(org_a): "org-a",
                str(org_b_parent): "org-b",
                str(nested_org_a): "org-a",
                str(org_c): "org-c",
                str(personal): "personal",
            }
            (cfg_dir / "guard.json").write_text(
                json.dumps({"allowedLanes": ["org-a", "personal"], "laneRoots": lane_roots}),
                encoding="utf-8",
            )

            # Allowed: org-a, nested longest-prefix org-a inside org-b, and personal
            for allowed_cwd in (org_a, nested_org_a, personal):
                c = unwrap.load_guard_config(str(allowed_cwd), config_dir=str(cfg_dir), volume_labels={})
                self.assertIsNone(
                    guard.decide(
                        {"tool_name": "Read", "tool_input": {"file_path": str(allowed_cwd / "a.md")}, "cwd": str(allowed_cwd)},
                        config=c,
                    )[0]
                )

            # Denied: org-b, org-c, and unmapped directory
            for denied_cwd in (org_b_parent, org_c, unmapped):
                c = unwrap.load_guard_config(str(denied_cwd), config_dir=str(cfg_dir), volume_labels={})
                self.assertEqual(
                    guard.decide(
                        {"tool_name": "Read", "tool_input": {"file_path": str(denied_cwd / "a.md")}, "cwd": str(denied_cwd)},
                        config=c,
                    )[0],
                    "deny",
                )

            # Cross-lane Read from allowed org-a cwd into org-c target is denied
            c_org_a = unwrap.load_guard_config(str(org_a), config_dir=str(cfg_dir), volume_labels={})
            self.assertEqual(
                guard.decide(
                    {"tool_name": "Read", "tool_input": {"file_path": str(org_c / "secret.md")}, "cwd": str(org_a)},
                    config=c_org_a,
                )[0],
                "deny",
            )

            # Locked default profile (`allowedLanes: []`) denies everything with cc guidance
            locked_dir = Path(td, "claude-locked")
            locked_dir.mkdir()
            (locked_dir / "guard.json").write_text(
                json.dumps({"allowedLanes": [], "laneRoots": lane_roots}),
                encoding="utf-8",
            )
            c_locked = unwrap.load_guard_config(str(org_a), config_dir=str(locked_dir), volume_labels={})
            dec_lock, reason_lock = guard.decide(
                {"tool_name": "Read", "tool_input": {"file_path": str(org_a / "a.md")}, "cwd": str(org_a)},
                config=c_locked,
            )
            self.assertEqual(dec_lock, "deny")
            self.assertIn("Invoke-ClaudeLane.ps1", reason_lock)

            # Conflict between laneRoots ('org-a') and .claude/harness.md ('org-c') denies
            (org_a / ".claude" / "harness.md").write_text("# Profile\n- **Lane:** `org-c`\n", encoding="utf-8")
            c_conflict = unwrap.load_guard_config(str(org_a), config_dir=str(cfg_dir), volume_labels={})
            dec_conf, reason_conf = guard.decide(
                {"tool_name": "Read", "tool_input": {"file_path": str(org_a / "a.md")}, "cwd": str(org_a)},
                config=c_conflict,
            )
            self.assertEqual(dec_conf, "deny")
            self.assertIn("Lane conflict", reason_conf)

            # Malformed guard.json fails closed (`deny`)
            bad_dir = Path(td, "claude-bad")
            bad_dir.mkdir()
            (bad_dir / "guard.json").write_text("{not valid json", encoding="utf-8")
            c_bad = unwrap.load_guard_config(str(org_a), config_dir=str(bad_dir), volume_labels={})
            self.assertTrue(bool(c_bad.config_error))
            self.assertEqual(
                guard.decide({"tool_name": "Read", "tool_input": {}, "cwd": str(org_a)}, config=c_bad)[0],
                "deny",
            )

    def test_check_python_env_tty_safe_and_lane_warnings(self):
        class TtyStdin:
            def isatty(self):
                return True

            def read(self):
                raise AssertionError("check_python_env.main() must not read from TTY stdin")

        with tempfile.TemporaryDirectory() as td:
            Path(td, "guard.json").write_text(json.dumps({"allowedLanes": []}), encoding="utf-8")
            prev = os.environ.get("CLAUDE_CONFIG_DIR")
            os.environ["CLAUDE_CONFIG_DIR"] = td
            old_out = sys.stdout
            sys.stdout = io.StringIO()
            try:
                rc = check_python_env.main(stdin=TtyStdin())
                out = sys.stdout.getvalue()
            finally:
                sys.stdout = old_out
                if prev is None:
                    os.environ.pop("CLAUDE_CONFIG_DIR", None)
                else:
                    os.environ["CLAUDE_CONFIG_DIR"] = prev
            self.assertEqual(rc, 0)
            self.assertIn("allowedLanes=[]", out)

    def test_safe_mcp_tools_and_gh_account_by_owner_non_bricking_warnings(self):
        """v0.6.2: safeMcpTools requires tool@server_key, never overrides SPEND/OUTWARD/SQL/ASK_ANY_SERVER, and malformed entries warn without bricking PreToolUse."""
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "guard.json").write_text(
                json.dumps({
                    "safeMcpTools": [
                        "Remove_Temp_Block@Notion",
                        "bad_no_at_sign",
                        "@missing_tool",
                        "missing_server@",
                        "create_refund@stripe",
                        "send_message@gmail",
                        "d1_database_query@cloudflare",
                        "create_search_campaign@adspirer",
                    ],
                    "ghAccountByOwner": {"Example-Org": "example-gh-user"},
                }),
                encoding="utf-8",
            )
            cfg = unwrap.load_guard_config(td, config_dir=td, volume_labels={})
            self.assertEqual(cfg.config_error, "")
            self.assertEqual(cfg.gh_account_error, "")
            self.assertEqual(cfg.gh_account_by_owner, {"example-org": "example-gh-user"})
            self.assertIn("remove_temp_block@notion", cfg.safe_mcp_tools)
            self.assertEqual(len(cfg.config_warnings), 3)

            # Allowed internal tool matched case-insensitively
            self.assertIsNone(mcp("claude_ai_Notion", "Remove_Temp_Block", config=cfg))
            # Never overrides SPEND, ASK_ANY_SERVER, destructive SQL, or OUTWARD
            self.assertEqual(mcp("claude_ai_Adspirer", "create_search_campaign", config=cfg), "deny")
            self.assertEqual(mcp("plugin_stripe", "create_refund", config=cfg), "ask")
            self.assertEqual(mcp("claude_ai_Gmail", "send_message", config=cfg), "ask")
            self.assertEqual(mcp("cloudflare", "d1_database_query", {"sql": "DROP TABLE t"}, config=cfg), "ask")

            # Malformed ghAccountByOwner sets gh_account_error + warning, never bricks PreToolUse
            (Path(td) / "guard.json").write_text(json.dumps({"ghAccountByOwner": ["bad"]}), encoding="utf-8")
            cfg_bad_gh = unwrap.load_guard_config(td, config_dir=td, volume_labels={})
            self.assertEqual(cfg_bad_gh.config_error, "")
            self.assertTrue(bool(cfg_bad_gh.gh_account_error))
            self.assertIsNone(
                guard.decide({"tool_name": "Read", "tool_input": {"file_path": "C:/repo/README.md"}, "cwd": "C:/repo"}, config=cfg_bad_gh)[0]
            )
            _, warns = check_python_env.check_env(
                executable=r"C:\Python313\python.exe",
                version_info=(3, 13, 0),
                which_fn=lambda cmd: r"C:\Python313\python.exe" if cmd == "python" else None,
                env={"CLAUDE_CONFIG_DIR": td},
            )
            self.assertTrue(any("ghAccountByOwner" in w for w in warns), warns)

    def test_run_hook_mjs_missing_python_stub_skip_and_crash_scoped_fallback(self):
        node_bin = shutil.which("node")
        self.assertIsNotNone(node_bin, "node is required to test run_hook.mjs")
        run_hook = str(Path(__file__).parent / "run_hook.mjs")

        with tempfile.TemporaryDirectory() as td:
            stub_dir = Path(td, "WindowsApps")
            stub_dir.mkdir()
            stub_name = "python.exe" if os.name == "nt" else "python3"
            (stub_dir / stub_name).write_text("", encoding="utf-8")

            env_no_py = dict(os.environ)
            env_no_py["PATH"] = str(stub_dir)
            env_no_py["TEAM_HARNESS_NO_PYTHON_FALLBACK"] = "1"
            env_no_py["CLAUDE_CONFIG_DIR"] = td
            env_no_py.pop("STEWARDS_FAIL_CLOSED", None)

            # 1a. Without privacy/lane isolation: Read fails open (+ stderr warning), interactive Bash asks, non-interactive Bash denies
            proc_read = subprocess.run(
                [node_bin, run_hook, "pre-tool-use"],
                input=json.dumps({"tool_name": "Read", "tool_input": {}, "permission_mode": "default"}),
                capture_output=True,
                text=True,
                env=env_no_py,
                timeout=15,
            )
            self.assertEqual(proc_read.returncode, 0)
            self.assertEqual(proc_read.stdout.strip(), "")
            self.assertIn("guard warning", proc_read.stderr)

            proc_bash_ask = subprocess.run(
                [node_bin, run_hook, "pre-tool-use"],
                input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}, "permission_mode": "acceptEdits"}),
                capture_output=True,
                text=True,
                env=env_no_py,
                timeout=15,
            )
            self.assertEqual(proc_bash_ask.returncode, 0)
            self.assertEqual(json.loads(proc_bash_ask.stdout)["hookSpecificOutput"]["permissionDecision"], "ask")

            proc_bash_headless = subprocess.run(
                [node_bin, run_hook, "pre-tool-use"],
                input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}, "permission_mode": "dontAsk"}),
                capture_output=True,
                text=True,
                env=env_no_py,
                timeout=15,
            )
            self.assertEqual(proc_bash_headless.returncode, 0)
            self.assertEqual(json.loads(proc_bash_headless.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

            # 1b. With privacy/lane isolation configured in guard.json: Read fails closed (`deny`)
            (Path(td) / "guard.json").write_text(json.dumps({"noAccessPaths": ["C:/restricted"]}), encoding="utf-8")
            proc_strict = subprocess.run(
                [node_bin, run_hook, "pre-tool-use"],
                input=json.dumps({"tool_name": "Read", "tool_input": {}}),
                capture_output=True,
                text=True,
                env=env_no_py,
                timeout=15,
            )
            self.assertEqual(proc_strict.returncode, 0)
            self.assertEqual(json.loads(proc_strict.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")

            # Non-array malformed noAccessPaths (including explicit null) fails closed across run_hook.mjs & load_guard_config
            for bad_nap in (123, None):
                (Path(td) / "guard.json").write_text(json.dumps({"noAccessPaths": bad_nap}), encoding="utf-8")
                cfg_bad_nap = unwrap.load_guard_config(td, config_dir=td, volume_labels={})
                self.assertTrue(bool(cfg_bad_nap.config_error), f"noAccessPaths={bad_nap!r}")
                self.assertTrue(guard._should_fail_closed(config_dir=td), f"noAccessPaths={bad_nap!r}")
                proc_bad_nap = subprocess.run(
                    [node_bin, run_hook, "pre-tool-use"],
                    input=json.dumps({"tool_name": "Read", "tool_input": {}}),
                    capture_output=True,
                    text=True,
                    env=env_no_py,
                    timeout=15,
                )
                self.assertEqual(json.loads(proc_bad_nap.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")
            (Path(td) / "guard.json").unlink()

            # 2. Crashing Python script -> scoped fallback (deny on empty/non-Read, deny on --agy)
            crash_py = Path(td, "crash_guard.py")
            crash_py.write_text("import sys\nsys.exit(1)\n", encoding="utf-8")
            real_py_dir = str(Path(sys.executable).parent)
            env_with_py = dict(os.environ)
            env_with_py["PATH"] = os.pathsep.join([str(stub_dir), real_py_dir])
            env_with_py["TEAM_HARNESS_NO_PYTHON_FALLBACK"] = "1"
            env_with_py["CLAUDE_CONFIG_DIR"] = td
            env_with_py.pop("STEWARDS_FAIL_CLOSED", None)

            proc_crash = subprocess.run(
                [node_bin, run_hook, "pre-tool-use", "--script", str(crash_py)],
                input="{}",
                capture_output=True,
                text=True,
                env=env_with_py,
                timeout=15,
            )
            self.assertEqual(proc_crash.returncode, 0)
            self.assertEqual(json.loads(proc_crash.stdout)["hookSpecificOutput"]["permissionDecision"], "ask")

            proc_agy_crash = subprocess.run(
                [node_bin, run_hook, "pre-tool-use", "--agy", "--script", str(crash_py)],
                input="{}",
                capture_output=True,
                text=True,
                env=env_with_py,
                timeout=15,
            )
            self.assertEqual(proc_agy_crash.returncode, 0)
            self.assertEqual(json.loads(proc_agy_crash.stdout)["decision"], "deny")

            # 3. Valid Python AFTER WindowsApps stub on PATH skips stub and succeeds
            proc_ok = subprocess.run(
                [node_bin, run_hook, "pre-tool-use"],
                input=json.dumps({"tool_name": "Read", "tool_input": {"file_path": "C:/repo/README.md"}, "cwd": "C:/repo"}),
                capture_output=True,
                text=True,
                env=env_with_py,
                timeout=15,
            )
            self.assertEqual(proc_ok.returncode, 0)
            self.assertEqual(proc_ok.stdout.strip(), "")

    def test_shell_security_check_exception_propagates_to_scoped_fallback(self):
        import io
        from unittest import mock

        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "echo hi"}, "cwd": "C:/repo", "permission_mode": "default"})
        with tempfile.TemporaryDirectory() as td:
            prev_cc = os.environ.get("CLAUDE_CONFIG_DIR")
            prev_fc = os.environ.pop("STEWARDS_FAIL_CLOSED", None)
            os.environ["CLAUDE_CONFIG_DIR"] = td
            try:
                def _boom(*_args, **_kwargs):
                    raise RuntimeError("injected guard failure")

                # Without strict isolation: interactive Bash exception surfaces to fallback -> ask
                with mock.patch.object(unwrap, "check_destructive_and_protected", side_effect=_boom), \
                     mock.patch.object(sys, "stdin", io.StringIO(payload)), \
                     mock.patch.object(sys, "stdout", new_callable=io.StringIO) as out, \
                     mock.patch.object(sys, "stderr", new_callable=io.StringIO):
                    guard.main()
                    self.assertEqual(json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecision"], "ask")

                # With strict isolation (`noAccessPaths`): exception surfaces to fallback -> deny
                (Path(td) / "guard.json").write_text(json.dumps({"noAccessPaths": ["C:/restricted"]}), encoding="utf-8")
                with mock.patch.object(unwrap, "check_destructive_and_protected", side_effect=_boom), \
                     mock.patch.object(sys, "stdin", io.StringIO(payload)), \
                     mock.patch.object(sys, "stdout", new_callable=io.StringIO) as out:
                    guard.main()
                    self.assertEqual(json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecision"], "deny")
            finally:
                if prev_cc is None:
                    os.environ.pop("CLAUDE_CONFIG_DIR", None)
                else:
                    os.environ["CLAUDE_CONFIG_DIR"] = prev_cc
                if prev_fc is not None:
                    os.environ["STEWARDS_FAIL_CLOSED"] = prev_fc


    def test_validated_auto_merge_surfaces_and_gatekeeper_flags(self):
        cfg_auto = unwrap.GuardConfig(repo_merge_mode="validated-auto")
        # Direct gh pr merge in validated-auto repo prompts with resolved validated_merge.py path
        dec, reason = guard.shell_decision("gh pr merge 9 --squash", "C:/nonexistent/repo", config=cfg_auto)
        self.assertEqual(dec, "ask")
        self.assertIn("validated_merge.py", reason)

        # -R/--repo before or after `pr merge` outside matching local repo prompts
        cfg_plain = unwrap.GuardConfig()
        for cmd in (
            "gh -R example-org/example-repo pr merge 9 --squash",
            "gh pr merge 9 --repo example-org/example-repo --squash",
            "gh pr merge 9 -Rexample-org/example-repo --squash",
        ):
            self.assertEqual(guard.shell_decision(cmd, "C:/nonexistent/dir", config=cfg_plain)[0], "ask", cmd)

        # REST PR merge and GraphQL merge mutations / --input / query=@ prompt
        for api_cmd in (
            "gh api -X PUT repos/example-org/example-repo/pulls/9/merge",
            "gh api --method PUT repos/example-org/example-repo/pulls/9/merge",
            "gh api graphql -f query='mutation { mergePullRequest(input:{pullRequestId:\"1\"}) { clientMutationId } }'",
            "gh api graphql -f query='mutation { enablePullRequestAutoMerge(input:{pullRequestId:\"1\"}) { clientMutationId } }'",
            "gh api graphql -F query=@merge.graphql",
            "gh api graphql --input payload.json",
        ):
            self.assertEqual(guard.shell_decision(api_cmd, "C:/nonexistent/repo", config=cfg_plain)[0], "ask", api_cmd)

        # Read-only GraphQL query passes cleanly
        self.assertIsNone(
            guard.shell_decision("gh api graphql -f query='query { viewer { login } }'", "C:/nonexistent/repo", config=cfg_plain)[0]
        )

        # validated_merge.py invocation rules: normal allowed, --owner-approved ask, --admin deny
        self.assertIsNone(
            guard.shell_decision("python plugins/team-harness/scripts/validated_merge.py 9 --repo example-org/example-repo", "C:/nonexistent/repo", config=cfg_auto)[0]
        )
        self.assertEqual(
            guard.shell_decision("py -3 plugins/team-harness/scripts/validated_merge.py 9 --repo example-org/example-repo --owner-approved", "C:/nonexistent/repo", config=cfg_auto)[0],
            "ask",
        )
        self.assertEqual(
            guard.shell_decision("python plugins/team-harness/scripts/validated_merge.py 9 --repo example-org/example-repo --owner", "C:/nonexistent/repo", config=cfg_auto)[0],
            "ask",
        )
        self.assertEqual(
            guard.shell_decision("python -W ignore plugins/team-harness/scripts/validated_merge.py 9 --repo example-org/example-repo --admin", "C:/nonexistent/repo", config=cfg_auto)[0],
            "deny",
        )


if __name__ == "__main__":
    unittest.main()
