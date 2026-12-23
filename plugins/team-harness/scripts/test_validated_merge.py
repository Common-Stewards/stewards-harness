#!/usr/bin/env python3
"""Unit tests for validated_merge.py (all subprocesses mocked, isolated config-dir).

Run: python plugins/team-harness/scripts/test_validated_merge.py
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
import validated_merge as vm  # noqa: E402

HEAD_SHA = "a" * 40
BASE_SHA = "b" * 40
HARNESS_VALIDATED = (
    "## Merge policy\n\n"
    "- **Mode:** `validated-auto`\n"
    "- **Owner-gated paths:** `plugins/team-harness/scripts/`, `plugins/*/hooks/`\n\n"
    "## Review\n\n"
    "- **Blockers specific to this project:** zero secrets.\n"
)


def _cp(cmd, rc=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(cmd, rc, stdout=stdout, stderr=stderr)


def _make_harness_payload(text):
    b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
    return json.dumps({"content": b64, "encoding": "base64"})


def _base_pr_meta(**overrides):
    meta = {
        "number": 9,
        "title": "feat: example change",
        "url": "https://github.com/example-org/example-repo/pull/9",
        "state": "OPEN",
        "isDraft": False,
        "headRefOid": HEAD_SHA,
        "baseRefOid": BASE_SHA,
        "headRefName": "feat/example",
        "baseRefName": "main",
        "headRepositoryOwner": {"login": "example-org"},
        "mergeStateStatus": "UNSTABLE",
    }
    meta.update(overrides)
    return meta


def _verdict(**overrides):
    v = {
        "sha": HEAD_SHA,
        "verdict": "READY",
        "confidence": "high",
        "escalate": False,
        "blockers": [],
        "summary": "Looks good.",
    }
    v.update(overrides)
    return v


class ValidatedMergeTests(unittest.TestCase):
    def _run_with_mocks(
        self,
        argv,
        *,
        pr_meta=None,
        pr_meta_seq=None,
        harness_text=HARNESS_VALIDATED,
        harness_rc=0,
        harness_stderr="",
        files_stdout="docs/guide.md\n",
        checks_rc=0,
        checks_stdout="check\tpass\t10s\thttps://example.com\n",
        diff_rc=0,
        diff_stdout="diff --git a/docs/guide.md b/docs/guide.md\n+hello\n",
        diff_stderr="",
        validator_verdict=None,
        validator_verdict_seq=None,
        validator_rc=0,
        validator_stdout="",
        validator_stderr="",
        merge_rc=0,
        comment_rc=0,
        which_map=None,
        guard_json=None,
        extra_env=None,
        auth_token_stdout="ghp_test_token_123\n",
        api_user_stdout="example-bot\n",
        config_dir_override=None,
    ):
        calls = []
        meta_iter = iter(pr_meta_seq) if pr_meta_seq is not None else None
        verdict_iter = iter(validator_verdict_seq) if validator_verdict_seq is not None else None
        if validator_verdict is None:
            validator_verdict = _verdict()
        if which_map is None:
            which_map = {
                "claude": "C:/Program Files/claude/claude.exe",
                "gemini": "C:/Program Files/gemini/gemini.cmd",
                "codex": "C:/Program Files/codex/codex.cmd",
            }

        def _next_verdict():
            if verdict_iter is not None:
                return next(verdict_iter)
            return validator_verdict

        def fake_run(cmd, env=None, cwd=None, input_text=None, timeout=60):
            calls.append({"cmd": list(cmd), "env": dict(env or {}), "cwd": cwd, "input": input_text})
            head = cmd[0]
            if head == "gh":
                sub = cmd[1:3]
                if sub == ["auth", "token"]:
                    return _cp(cmd, 0, stdout=auth_token_stdout)
                if sub == ["api", "user"]:
                    return _cp(cmd, 0, stdout=api_user_stdout)
                if sub == ["repo", "view"]:
                    return _cp(cmd, 0, stdout="main\n")
                if sub == ["pr", "view"]:
                    cur = next(meta_iter) if meta_iter is not None else (pr_meta or _base_pr_meta())
                    return _cp(cmd, 0, stdout=json.dumps(cur))
                if cmd[1] == "api" and any("/contents/.claude/harness.md" in c for c in cmd):
                    if harness_rc != 0:
                        return _cp(cmd, harness_rc, stderr=harness_stderr)
                    return _cp(cmd, 0, stdout=_make_harness_payload(harness_text))
                if cmd[1] == "api" and any("/pulls/" in c and c.endswith("/files") for c in cmd):
                    return _cp(cmd, 0, stdout=files_stdout)
                if sub == ["pr", "checks"]:
                    return _cp(cmd, checks_rc, stdout=checks_stdout)
                if cmd[1] == "api" and any("/compare/" in c for c in cmd):
                    return _cp(cmd, diff_rc, stdout=diff_stdout, stderr=diff_stderr)
                if sub == ["pr", "merge"]:
                    return _cp(cmd, merge_rc, stdout="" if merge_rc == 0 else "merge failed")
                if sub == ["pr", "comment"]:
                    return _cp(cmd, comment_rc, stdout="" if comment_rc == 0 else "comment failed")
                raise AssertionError(f"Unexpected gh command: {cmd}")

            # Codex CLI
            if "--output-last-message" in cmd:
                if validator_rc != 0:
                    return _cp(cmd, validator_rc, stderr=validator_stderr or "validator error")
                out_idx = cmd.index("--output-last-message") + 1
                out_text = validator_stdout if validator_stdout else json.dumps(_next_verdict())
                Path(cmd[out_idx]).write_text(out_text, encoding="utf-8")
                return _cp(cmd, 0, stdout="")

            # Gemini CLI
            if "--approval-mode" in cmd:
                if validator_rc != 0:
                    return _cp(cmd, validator_rc, stderr=validator_stderr or "gemini error")
                if validator_stdout:
                    return _cp(cmd, 0, stdout=validator_stdout)
                fenced = "```json\n" + json.dumps(_next_verdict()) + "\n```"
                return _cp(cmd, 0, stdout=json.dumps({"response": fenced}))

            # Claude CLI
            if validator_rc != 0:
                return _cp(cmd, validator_rc, stderr=validator_stderr or "claude error")
            out_text = validator_stdout if validator_stdout else json.dumps({"structured_output": _next_verdict()})
            return _cp(cmd, 0, stdout=out_text)

        clean_env = {
            k: v
            for k, v in os.environ.items()
            if k
            not in (
                "CLAUDECODE",
                "CLAUDE_CODE_ENTRYPOINT",
                "CODEX_CI",
                "CODEX_THREAD_ID",
                "ANTIGRAVITY_AGENT",
                "GEMINI_CLI",
                "GH_TOKEN",
                "GITHUB_TOKEN",
            )
        }
        if extra_env:
            clean_env.update(extra_env)

        def _exec_in_dir(cfg_dir):
            if guard_json is not None:
                (Path(cfg_dir) / "guard.json").write_text(json.dumps(guard_json), encoding="utf-8")
            full_argv = list(argv) + ["--config-dir", cfg_dir]
            with mock.patch.dict(os.environ, clean_env, clear=True), \
                 mock.patch.object(vm, "_run_cmd", side_effect=fake_run), \
                 mock.patch.object(vm.shutil, "which", side_effect=lambda n: which_map.get(n)), \
                 mock.patch.object(vm, "_is_untrusted_binary_location", return_value=False), \
                 mock.patch.object(vm.time, "sleep", return_value=None):
                args = vm.parse_args(full_argv)
                return vm.run_gatekeeper(args)

        if config_dir_override is not None:
            result = _exec_in_dir(config_dir_override)
        else:
            with tempfile.TemporaryDirectory() as cfg_dir:
                result = _exec_in_dir(cfg_dir)
        return result, calls

    def test_happy_path_routine_uses_claude_sonnet_and_excludes_free_text_from_comment(self):
        canary = "CANARY_UNTRUSTED_SUMMARY_TEXT_DO_NOT_POST"
        res, calls = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "antigravity"],
            validator_verdict=_verdict(summary=f"OK {canary}"),
        )
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(res["status"], "MERGED")
        self.assertTrue(res["merged"])
        self.assertTrue(res["comment_posted"])
        self.assertEqual(res["validator"], "claude")
        self.assertEqual(res["validator_model"], "sonnet")
        self.assertEqual(res["validator_effort"], "medium")
        self.assertEqual(res["risk_tier"], "routine")
        self.assertFalse(res["escalated"])
        # Verify claude was invoked with --model sonnet --effort medium (codex skipped even though on PATH)
        val_calls = [c for c in calls if c["cmd"][0].endswith("claude.exe")]
        self.assertEqual(len(val_calls), 1)
        self.assertIn("--model", val_calls[0]["cmd"])
        self.assertEqual(val_calls[0]["cmd"][val_calls[0]["cmd"].index("--model") + 1], "sonnet")
        self.assertIn("--effort", val_calls[0]["cmd"])
        self.assertEqual(val_calls[0]["cmd"][val_calls[0]["cmd"].index("--effort") + 1], "medium")
        merge_calls = [c for c in calls if c["cmd"][:3] == ["gh", "pr", "merge"]]
        self.assertEqual(len(merge_calls), 1)
        self.assertIn("--squash", merge_calls[0]["cmd"])
        self.assertIn("--match-head-commit", merge_calls[0]["cmd"])
        self.assertIn(HEAD_SHA, merge_calls[0]["cmd"])
        self.assertNotIn("--admin", merge_calls[0]["cmd"])
        self.assertNotIn("--delete-branch", merge_calls[0]["cmd"])
        # Public PR receipt comment must never echo untrusted validator free text
        cmt_calls = [c for c in calls if c["cmd"][:3] == ["gh", "pr", "comment"]]
        self.assertEqual(len(cmt_calls), 1)
        self.assertNotIn(canary, " ".join(cmt_calls[0]["cmd"]))

    def test_claude_authored_pr_routes_to_gemini_and_codex_is_opt_in_only(self):
        # CLAUDECODE=1 -> routes automatically to gemini (never claude, never codex)
        res_gem, calls_gem = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            extra_env={"CLAUDECODE": "1"},
        )
        self.assertEqual(res_gem["exit_code"], 0)
        self.assertEqual(res_gem["author"], "claude")
        self.assertEqual(res_gem["validator"], "gemini")
        self.assertIsNone(res_gem["validator_effort"])
        gem_calls = [c for c in calls_gem if "--approval-mode" in c["cmd"]]
        self.assertEqual(len(gem_calls), 1)
        self.assertIn("--extensions", gem_calls[0]["cmd"])
        self.assertNotIn("--effort", gem_calls[0]["cmd"])

        # When only codex is installed, default routing does NOT auto-select codex
        res_no_auto, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "antigravity"],
            which_map={"codex": "C:/Program Files/codex/codex.cmd"},
        )
        self.assertEqual(res_no_auto["exit_code"], 4)
        self.assertEqual(res_no_auto["reason_code"], "NO_INDEPENDENT_VALIDATOR")

        # Explicit opt-in --validator codex still works when distinct from author
        res_opt, calls_opt = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "antigravity", "--validator", "codex"],
            which_map={"codex": "C:/Program Files/codex/codex.cmd"},
        )
        self.assertEqual(res_opt["exit_code"], 0)
        self.assertEqual(res_opt["validator"], "codex")
        self.assertTrue(any("--output-last-message" in c["cmd"] for c in calls_opt))

    def test_risk_tiered_starting_model_and_sonnet_to_opus_escalation(self):
        # 1. Routine PR where Sonnet flags escalate=True -> auto-escalates once to Opus
        res_esc, calls_esc = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "antigravity"],
            validator_verdict_seq=[
                _verdict(verdict="READY", confidence="low", escalate=True, summary="Tricky edge case"),
                _verdict(verdict="READY", confidence="high", escalate=False, summary="Opus verified OK"),
            ],
        )
        self.assertEqual(res_esc["exit_code"], 0)
        self.assertTrue(res_esc["escalated"])
        self.assertEqual(res_esc["validator_model"], "opus")
        self.assertEqual(res_esc["validator_effort"], "high")
        cl_calls = [c for c in calls_esc if c["cmd"][0].endswith("claude.exe")]
        self.assertEqual(len(cl_calls), 2)
        self.assertEqual(cl_calls[0]["cmd"][cl_calls[0]["cmd"].index("--model") + 1], "sonnet")
        self.assertEqual(cl_calls[0]["cmd"][cl_calls[0]["cmd"].index("--effort") + 1], "medium")
        self.assertEqual(cl_calls[1]["cmd"][cl_calls[1]["cmd"].index("--model") + 1], "opus")
        self.assertEqual(cl_calls[1]["cmd"][cl_calls[1]["cmd"].index("--effort") + 1], "high")

        # 2. Routine PR where Sonnet returns high-confidence BLOCKED -> does NOT escalate to Opus
        res_blk, calls_blk = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "antigravity"],
            validator_verdict=_verdict(verdict="BLOCKED", confidence="high", escalate=False, blockers=["a.py:1 bug"]),
        )
        self.assertEqual(res_blk["exit_code"], 3)
        self.assertFalse(res_blk["escalated"])
        self.assertEqual(len([c for c in calls_blk if c["cmd"][0].endswith("claude.exe")]), 1)

        # 3. High-risk PR (diff >= 50KB) starts directly at Opus with 1 call
        big_diff = "diff --git a/app.py b/app.py\n" + ("+x = 1234567890\n" * 4000)
        res_hi, calls_hi = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "antigravity"],
            diff_stdout=big_diff,
        )
        self.assertEqual(res_hi["exit_code"], 0)
        self.assertEqual(res_hi["risk_tier"], "high")
        self.assertEqual(res_hi["validator_model"], "opus")
        self.assertEqual(res_hi["validator_effort"], "high")
        self.assertFalse(res_hi["escalated"])
        cl_hi = [c for c in calls_hi if c["cmd"][0].endswith("claude.exe")]
        self.assertEqual(len(cl_hi), 1)
        self.assertEqual(cl_hi[0]["cmd"][cl_hi[0]["cmd"].index("--model") + 1], "opus")
        self.assertEqual(cl_hi[0]["cmd"][cl_hi[0]["cmd"].index("--effort") + 1], "high")

        # 3b. Explicit --validator-effort override pins Claude effort level
        res_eff, calls_eff = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "antigravity", "--validator-effort", "low"],
        )
        self.assertEqual(res_eff["exit_code"], 0)
        self.assertEqual(res_eff["validator_effort"], "low")
        cl_eff = [c for c in calls_eff if c["cmd"][0].endswith("claude.exe")]
        self.assertEqual(cl_eff[0]["cmd"][cl_eff[0]["cmd"].index("--effort") + 1], "low")

        # 4. Pinned --validator-model sonnet disables auto-escalation and routes low-confidence/escalate READY to NEEDS_OWNER
        res_pin, calls_pin = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "antigravity", "--validator-model", "sonnet"],
            validator_verdict=_verdict(verdict="READY", confidence="low", escalate=True),
        )
        self.assertEqual(res_pin["exit_code"], 2)
        self.assertEqual(res_pin["reason_code"], "VALIDATOR_LOW_CONFIDENCE_OR_ESCALATE")
        self.assertFalse(res_pin["escalated"])
        self.assertEqual(len([c for c in calls_pin if c["cmd"][0].endswith("claude.exe")]), 1)

        # 5. Final low-confidence/escalate READY from Gemini or direct Opus pauses with NEEDS_OWNER (exit 2)
        res_gem_low, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            extra_env={"CLAUDECODE": "1"},
            validator_verdict=_verdict(verdict="READY", confidence="low", escalate=False),
        )
        self.assertEqual(res_gem_low["exit_code"], 2)
        self.assertEqual(res_gem_low["reason_code"], "VALIDATOR_LOW_CONFIDENCE_OR_ESCALATE")

        res_opus_esc, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "antigravity"],
            diff_stdout=big_diff,
            validator_verdict=_verdict(verdict="READY", confidence="high", escalate=True),
        )
        self.assertEqual(res_opus_esc["exit_code"], 2)
        self.assertEqual(res_opus_esc["reason_code"], "VALIDATOR_LOW_CONFIDENCE_OR_ESCALATE")

        # 6. Missing required 'confidence' or 'escalate' fields fail closed with INVALID_VALIDATOR_OUTPUT (exit 4)
        for missing_key in ("confidence", "escalate"):
            bad_v = _verdict()
            bad_v.pop(missing_key)
            res_miss, _ = self._run_with_mocks(
                ["9", "--repo", "example-org/example-repo"],
                extra_env={"CLAUDECODE": "1"},
                validator_verdict=bad_v,
            )
            self.assertEqual(res_miss["exit_code"], 4, missing_key)
            self.assertEqual(res_miss["reason_code"], "INVALID_VALIDATOR_OUTPUT", missing_key)

    def test_max_rounds_guardrail_and_bounded_telemetry_rotation(self):
        with tempfile.TemporaryDirectory() as cfg_dir:
            # Run 2 blocked passes -> 3rd pass pauses with MAX_VALIDATION_ROUNDS_EXCEEDED without invoking validator
            for _ in range(2):
                r, _ = self._run_with_mocks(
                    ["9", "--repo", "example-org/example-repo", "--author", "antigravity", "--max-rounds", "2"],
                    validator_verdict=_verdict(verdict="BLOCKED", blockers=["bug"]),
                    config_dir_override=cfg_dir,
                )
                self.assertEqual(r["exit_code"], 3)

            r3, calls3 = self._run_with_mocks(
                ["9", "--repo", "example-org/example-repo", "--author", "antigravity", "--max-rounds", "2"],
                config_dir_override=cfg_dir,
            )
            self.assertEqual(r3["exit_code"], 2)
            self.assertEqual(r3["reason_code"], "MAX_VALIDATION_ROUNDS_EXCEEDED")
            self.assertEqual([c for c in calls3 if c["cmd"][0].endswith("claude.exe")], [])

            # Telemetry file rotation enforces MAX_TELEMETRY_LINES and MAX_TELEMETRY_BYTES without free text
            tel_file = Path(cfg_dir) / vm.TELEMETRY_FILENAME
            self.assertTrue(tel_file.is_file())
            for i in range(520):
                vm._record_telemetry(
                    {"ts": "2026-12-22T00:00:00Z", "ts_epoch": 1000.0 + i, "repo": "o/r", "pr": i, "validator": "claude"},
                    config_dir=cfg_dir,
                )
            lines = [ln for ln in tel_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertLessEqual(len(lines), vm.MAX_TELEMETRY_LINES)
            self.assertLessEqual(tel_file.stat().st_size, vm.MAX_TELEMETRY_BYTES)

    def test_multi_account_routing_env_sanitization_and_mismatch(self):
        res, calls = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "antigravity"],
            guard_json={"ghAccountByOwner": {"example-org": "example-bot"}},
            extra_env={"GITHUB_TOKEN": "ambient_leak_should_be_stripped"},
            api_user_stdout="example-bot\n",
        )
        self.assertEqual(res["exit_code"], 0)
        tok_call = next(c for c in calls if c["cmd"][:3] == ["gh", "auth", "token"])
        self.assertNotIn("GH_TOKEN", tok_call["env"])
        self.assertNotIn("GITHUB_TOKEN", tok_call["env"])
        merge_call = next(c for c in calls if c["cmd"][:3] == ["gh", "pr", "merge"])
        self.assertEqual(merge_call["env"].get("GH_TOKEN"), "ghp_test_token_123")
        val_call = next(c for c in calls if c["cmd"][0].endswith("claude.exe"))
        for stripped in ("GH_TOKEN", "GITHUB_TOKEN", "CLAUDECODE", "CODEX_CI", "ANTIGRAVITY_AGENT", "GEMINI_CLI"):
            self.assertNotIn(stripped, val_call["env"])

        res_bad, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            guard_json={"ghAccountByOwner": {"example-org": "example-bot"}},
            api_user_stdout="wrong-user\n",
        )
        self.assertEqual(res_bad["exit_code"], 3)
        self.assertEqual(res_bad["reason_code"], "ACCOUNT_MISMATCH")

    def test_precondition_gates_without_invoking_validator(self):
        cases = [
            (["9", "--repo", "bad repo"], {}, 2, "INVALID_REPO"),
            (["9", "--repo", "example-org/example-repo"], {"pr_meta": _base_pr_meta(headRepositoryOwner={"login": "fork-user"})}, 2, "FORK_PR"),
            (["9", "--repo", "example-org/example-repo"], {"pr_meta": _base_pr_meta(baseRefName="release/1.0")}, 2, "NON_DEFAULT_BASE"),
            (["9", "--repo", "example-org/example-repo"], {"harness_rc": 1, "harness_stderr": "gh: Not Found (HTTP 404)"}, 2, "MISSING_HARNESS_PROFILE"),
            (["9", "--repo", "example-org/example-repo"], {"harness_rc": 1, "harness_stderr": "gh: Internal Server Error (HTTP 500)"}, 3, "GH_API_ERROR"),
            (["9", "--repo", "example-org/example-repo"], {"harness_text": "- **Mode:** `owner-only`\n"}, 2, "POLICY_NOT_VALIDATED_AUTO"),
            (["9", "--repo", "example-org/example-repo"], {"pr_meta": _base_pr_meta(isDraft=True)}, 3, "PR_IS_DRAFT"),
            (["9", "--repo", "example-org/example-repo"], {"pr_meta": _base_pr_meta(state="CLOSED")}, 3, "PR_NOT_OPEN"),
        ]
        for argv, kwargs, expected_rc, expected_code in cases:
            res, calls = self._run_with_mocks(argv, **kwargs)
            self.assertEqual(res["exit_code"], expected_rc, expected_code)
            self.assertEqual(res["reason_code"], expected_code)
            val_calls = [c for c in calls if c["cmd"][0] != "gh"]
            self.assertEqual(val_calls, [], expected_code)

    def test_owner_gated_path_position_105_and_renamed_source_start_at_opus(self):
        many_files = "\n".join(f"docs/file_{i}.md" for i in range(104)) + "\nplugins/team-harness/scripts/unwrap.py\n"
        res_no_flag, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "antigravity"],
            files_stdout=many_files,
        )
        self.assertEqual(res_no_flag["exit_code"], 2)
        self.assertEqual(res_no_flag["reason_code"], "OWNER_GATED_PATHS_READY_FOR_APPROVAL")
        self.assertEqual(res_no_flag["validator"], "claude")
        self.assertEqual(res_no_flag["validator_model"], "opus")
        self.assertEqual(res_no_flag["risk_tier"], "high")
        self.assertIn("plugins/team-harness/scripts/unwrap.py", res_no_flag["matched_owner_paths"])

        renamed_files = "docs/moved.txt\n.github/workflows/check.yml\n"
        res_ren, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "antigravity"],
            files_stdout=renamed_files,
        )
        self.assertEqual(res_ren["exit_code"], 2)
        self.assertIn(".github/workflows/check.yml", res_ren["matched_owner_paths"])

        res_ok, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "antigravity", "--owner-approved"],
            files_stdout=renamed_files,
        )
        self.assertEqual(res_ok["exit_code"], 0)
        self.assertTrue(res_ok["merged"])

    def test_required_checks_and_unknown_retry(self):
        res_fail, _ = self._run_with_mocks(["9", "--repo", "example-org/example-repo"], checks_rc=1, checks_stdout="check\tfail\n")
        self.assertEqual(res_fail["exit_code"], 3)
        self.assertEqual(res_fail["reason_code"], "REQUIRED_CHECKS_NOT_PASSING")

        res_empty, _ = self._run_with_mocks(["9", "--repo", "example-org/example-repo"], checks_rc=0, checks_stdout="   \n")
        self.assertEqual(res_empty["exit_code"], 3)

        res_retry, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            pr_meta_seq=[_base_pr_meta(mergeStateStatus="UNKNOWN"), _base_pr_meta(mergeStateStatus="CLEAN")],
        )
        self.assertEqual(res_retry["exit_code"], 0)

    def test_lockfile_omission_and_configurable_diff_size_limits(self):
        huge_lock = (
            "diff --git a/package-lock.json b/package-lock.json\n"
            '+  "resolved": "https://registry.example.test/pkg-1.0.0.tgz",\n'
            + ("+line\n" * 30_000)
        )
        res_lock, calls = self._run_with_mocks(["9", "--repo", "example-org/example-repo"], diff_stdout=huge_lock)
        self.assertEqual(res_lock["exit_code"], 0)
        val_call = next(c for c in calls if c["cmd"][0].endswith("claude.exe"))
        self.assertIn("[lockfile omitted: 30001 lines]", val_call["input"])
        self.assertIn("https://registry.example.test/pkg-1.0.0.tgz", val_call["input"])

        # Abbreviated --owner flag must be rejected (allow_abbrev=False)
        with self.assertRaises(SystemExit):
            vm.parse_args(["9", "--repo", "example-org/example-repo", "--owner"])

        # Renaming evil.py -> package-lock.json MUST NOT be omitted
        rename_diff = "diff --git a/evil.py b/package-lock.json\n" + ("+x = 1\n" * 25_000)
        res_ren, _ = self._run_with_mocks(["9", "--repo", "example-org/example-repo"], diff_stdout=rename_diff)
        self.assertEqual(res_ren["exit_code"], 2)
        self.assertEqual(res_ren["reason_code"], "DIFF_TOO_LARGE_FOR_AUTO_MERGE")

        # Configurable Max auto-merge diff: 200KB in base harness.md allows a 150KB diff
        med_diff = "diff --git a/data.txt b/data.txt\n" + ("+123456789012345\n" * 9_500)
        res_default_cap, _ = self._run_with_mocks(["9", "--repo", "example-org/example-repo"], diff_stdout=med_diff)
        self.assertEqual(res_default_cap["exit_code"], 2)
        harness_200k = HARNESS_VALIDATED + "- **Max auto-merge diff:** `200KB`\n"
        res_200k, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            harness_text=harness_200k,
            diff_stdout=med_diff,
        )
        self.assertEqual(res_200k["exit_code"], 0)
        self.assertEqual(res_200k["max_diff_bytes"], 200_000)

        # HTTP 406 from GitHub compare API
        res_406, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            diff_rc=1,
            diff_stderr="gh: Sorry, the diff exceeded the maximum number of files (HTTP 406)",
        )
        self.assertEqual(res_406["exit_code"], 2)
        self.assertEqual(res_406["reason_code"], "DIFF_TOO_LARGE_FOR_AUTO_MERGE")

    def test_author_env_override_same_family_blocking_and_untrusted_exe(self):
        # CLAUDECODE=1 overrides --author codex so Claude cannot self-review
        res_self, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "codex", "--validator", "claude"],
            extra_env={"CLAUDECODE": "1"},
        )
        self.assertEqual(res_self["exit_code"], 4)
        self.assertEqual(res_self["reason_code"], "VALIDATOR_MATCHES_AUTHOR")
        self.assertEqual(res_self["author"], "claude")

        # Antigravity shares family with gemini -> --validator gemini blocked
        res_fam, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--validator", "gemini"],
            extra_env={"ANTIGRAVITY_AGENT": "1"},
        )
        self.assertEqual(res_fam["exit_code"], 4)
        self.assertEqual(res_fam["reason_code"], "VALIDATOR_MATCHES_AUTHOR")

        # Explicit same-family codex -> exit 4
        res_same, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "codex", "--validator", "codex"]
        )
        self.assertEqual(res_same["exit_code"], 4)

        # No secondary CLI on PATH -> exit 4
        res_none, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            which_map={},
        )
        self.assertEqual(res_none["exit_code"], 4)
        self.assertEqual(res_none["reason_code"], "NO_INDEPENDENT_VALIDATOR")

        # Untrusted binary inside cwd/tempdir rejected
        with tempfile.TemporaryDirectory() as td:
            fake_exe = Path(td) / "claude.exe"
            fake_exe.write_text("echo fake", encoding="utf-8")
            self.assertTrue(vm._is_untrusted_binary_location(str(fake_exe)))

    def test_validator_verdicts_errors_dry_run_and_comment_failure(self):
        res_own, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--validator-model", "opus"],
            validator_verdict=_verdict(verdict="NEEDS_OWNER", summary="Needs judgment"),
        )
        self.assertEqual(res_own["exit_code"], 2)

        # READY with non-empty blockers must be rejected as INVALID_VALIDATOR_OUTPUT (exit 4)
        res_inconsistent, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            validator_verdict=_verdict(verdict="READY", blockers=["leftover blocker"]),
        )
        self.assertEqual(res_inconsistent["exit_code"], 4)
        self.assertEqual(res_inconsistent["reason_code"], "INVALID_VALIDATOR_OUTPUT")

        res_sha, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            validator_verdict=_verdict(sha="c" * 40),
        )
        self.assertEqual(res_sha["exit_code"], 4)

        res_bad_json, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            validator_stdout="not valid json {{{",
        )
        self.assertEqual(res_bad_json["exit_code"], 4)

        # Claude CLI is_error=True envelope (e.g. schema_enforcement_failed or refusal) must fail closed
        err_envelope = json.dumps({"is_error": True, "subtype": "error_max_structured_output_retries", "result": json.dumps(_verdict())})
        res_is_err, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            validator_stdout=err_envelope,
        )
        self.assertEqual(res_is_err["exit_code"], 4)
        self.assertEqual(res_is_err["reason_code"], "INVALID_VALIDATOR_OUTPUT")

        res_rc, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            validator_rc=124,
        )
        self.assertEqual(res_rc["exit_code"], 4)

        # Comment failure still returns exit 0 with comment_posted=False
        res_cmt, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            comment_rc=1,
        )
        self.assertEqual(res_cmt["exit_code"], 0)
        self.assertTrue(res_cmt["merged"])
        self.assertFalse(res_cmt["comment_posted"])

        # --dry-run exits 0 without calling gh pr merge
        res_dry, calls = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--dry-run"]
        )
        self.assertEqual(res_dry["exit_code"], 0)
        self.assertEqual(res_dry["status"], "DRY_RUN_READY")
        self.assertFalse(res_dry["merged"])
        self.assertTrue(res_dry["dry_run"])
        self.assertEqual([c for c in calls if c["cmd"][:3] == ["gh", "pr", "merge"]], [])

    def test_audit_only_mode_draft_and_non_auto_repos(self):
        # Draft PR without .claude/harness.md (404) and touching owner-gated paths still runs independent audit
        res_ok, calls = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--audit-only"],
            pr_meta=_base_pr_meta(isDraft=True, mergeStateStatus="DIRTY"),
            harness_rc=1,
            harness_stderr="HTTP 404 Not Found",
            files_stdout=".github/workflows/check.yml\n",
            checks_rc=1,
            checks_stdout="",
        )
        self.assertEqual(res_ok["exit_code"], 0)
        self.assertEqual(res_ok["status"], "AUDIT_READY")
        self.assertEqual(res_ok["reason_code"], "AUDIT_READY")
        self.assertTrue(res_ok["audit_only"])
        self.assertTrue(res_ok["dry_run"])
        self.assertFalse(res_ok["merged"])
        self.assertIn(".github/workflows/check.yml", res_ok["matched_owner_paths"])
        self.assertEqual([c for c in calls if c["cmd"][:3] == ["gh", "pr", "merge"]], [])
        self.assertEqual([c for c in calls if c["cmd"][:3] == ["gh", "pr", "checks"]], [])

        # BLOCKED verdict under --audit-only returns AUDIT_BLOCKED (exit 3)
        res_blk, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--audit-only"],
            pr_meta=_base_pr_meta(isDraft=True),
            validator_verdict=_verdict(verdict="BLOCKED", blockers=["missing error check"]),
        )
        self.assertEqual(res_blk["exit_code"], 3)
        self.assertEqual(res_blk["status"], "AUDIT_BLOCKED")
        self.assertTrue(res_blk["audit_only"])
        self.assertEqual(res_blk["blockers"], ["missing error check"])

        # NEEDS_OWNER verdict under --audit-only returns AUDIT_NEEDS_OWNER (exit 2)
        res_own, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--audit-only"],
            validator_verdict=_verdict(verdict="NEEDS_OWNER", summary="Needs owner check"),
        )
        self.assertEqual(res_own["exit_code"], 2)
        self.assertEqual(res_own["status"], "AUDIT_NEEDS_OWNER")
        self.assertTrue(res_own["audit_only"])


if __name__ == "__main__":
    unittest.main()
