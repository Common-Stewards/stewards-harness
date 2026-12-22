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
    ):
        calls = []
        meta_iter = iter(pr_meta_seq) if pr_meta_seq is not None else None
        if validator_verdict is None:
            validator_verdict = {
                "sha": HEAD_SHA,
                "verdict": "READY",
                "blockers": [],
                "summary": "Looks good.",
            }
        if which_map is None:
            which_map = {"codex": "C:/Program Files/codex/codex.cmd"}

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

            # Validator invocation (codex or claude)
            if "--output-last-message" in cmd:
                if validator_rc != 0:
                    return _cp(cmd, validator_rc, stderr=validator_stderr or "validator error")
                out_idx = cmd.index("--output-last-message") + 1
                out_text = validator_stdout if validator_stdout else json.dumps(validator_verdict)
                Path(cmd[out_idx]).write_text(out_text, encoding="utf-8")
                return _cp(cmd, 0, stdout="")
            # claude CLI
            if validator_rc != 0:
                return _cp(cmd, validator_rc, stderr=validator_stderr or "claude error")
            out_text = validator_stdout if validator_stdout else json.dumps({"structured_output": validator_verdict})
            return _cp(cmd, 0, stdout=out_text)

        clean_env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CODEX_CI", "CODEX_THREAD_ID", "ANTIGRAVITY_AGENT", "GH_TOKEN", "GITHUB_TOKEN")
        }
        if extra_env:
            clean_env.update(extra_env)

        with tempfile.TemporaryDirectory() as cfg_dir:
            if guard_json is not None:
                (Path(cfg_dir) / "guard.json").write_text(json.dumps(guard_json), encoding="utf-8")
            full_argv = list(argv) + ["--config-dir", cfg_dir]
            with mock.patch.dict(os.environ, clean_env, clear=True), \
                 mock.patch.object(vm, "_run_cmd", side_effect=fake_run), \
                 mock.patch.object(vm.shutil, "which", side_effect=lambda n: which_map.get(n)), \
                 mock.patch.object(vm, "_is_untrusted_binary_location", return_value=False), \
                 mock.patch.object(vm.time, "sleep", return_value=None):
                args = vm.parse_args(full_argv)
                result = vm.run_gatekeeper(args)
        return result, calls

    def test_happy_path_unstable_merges_and_posts_comment(self):
        canary = "CANARY_UNTRUSTED_SUMMARY_TEXT_DO_NOT_POST"
        res, calls = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "antigravity"],
            validator_verdict={"sha": HEAD_SHA, "verdict": "READY", "blockers": [], "summary": f"OK {canary}"},
        )
        self.assertEqual(res["exit_code"], 0)
        self.assertEqual(res["status"], "MERGED")
        self.assertTrue(res["merged"])
        self.assertTrue(res["comment_posted"])
        self.assertEqual(res["validator"], "codex")
        merge_calls = [c for c in calls if c["cmd"][:3] == ["gh", "pr", "merge"]]
        self.assertEqual(len(merge_calls), 1)
        self.assertIn("--squash", merge_calls[0]["cmd"])
        self.assertIn("--match-head-commit", merge_calls[0]["cmd"])
        self.assertIn(HEAD_SHA, merge_calls[0]["cmd"])
        self.assertNotIn("--admin", merge_calls[0]["cmd"])
        self.assertNotIn("--delete-branch", merge_calls[0]["cmd"])
        self.assertTrue(merge_calls[0]["cwd"])
        # Public PR receipt comment must never echo untrusted validator free text
        cmt_calls = [c for c in calls if c["cmd"][:3] == ["gh", "pr", "comment"]]
        self.assertEqual(len(cmt_calls), 1)
        self.assertNotIn(canary, " ".join(cmt_calls[0]["cmd"]))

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
        val_call = next(c for c in calls if "--output-last-message" in c["cmd"])
        for stripped in ("GH_TOKEN", "GITHUB_TOKEN", "CLAUDECODE", "CODEX_CI"):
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
            val_calls = [c for c in calls if "--output-last-message" in c["cmd"]]
            self.assertEqual(val_calls, [], expected_code)

    def test_owner_gated_path_position_105_and_renamed_source(self):
        many_files = "\n".join(f"docs/file_{i}.md" for i in range(104)) + "\nplugins/team-harness/scripts/unwrap.py\n"
        res_no_flag, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            files_stdout=many_files,
        )
        self.assertEqual(res_no_flag["exit_code"], 2)
        self.assertEqual(res_no_flag["reason_code"], "OWNER_GATED_PATHS_READY_FOR_APPROVAL")
        self.assertEqual(res_no_flag["validator"], "codex")
        self.assertIn("plugins/team-harness/scripts/unwrap.py", res_no_flag["matched_owner_paths"])

        # Renamed owner-gated file (previous_filename returned by jq)
        renamed_files = "docs/moved.txt\n.github/workflows/check.yml\n"
        res_ren, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            files_stdout=renamed_files,
        )
        self.assertEqual(res_ren["exit_code"], 2)
        self.assertIn(".github/workflows/check.yml", res_ren["matched_owner_paths"])

        # With --owner-approved -> merges cleanly
        res_ok, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--owner-approved"],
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

    def test_lockfile_omission_and_diff_size_limits(self):
        huge_lock = (
            "diff --git a/package-lock.json b/package-lock.json\n"
            "+  \"resolved\": \"https://registry.example.test/pkg-1.0.0.tgz\",\n"
            + ("+line\n" * 30_000)
        )
        res_lock, calls = self._run_with_mocks(["9", "--repo", "example-org/example-repo"], diff_stdout=huge_lock)
        self.assertEqual(res_lock["exit_code"], 0)
        val_call = next(c for c in calls if "--output-last-message" in c["cmd"])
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

        # HTTP 406 from GitHub compare API
        res_406, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            diff_rc=1,
            diff_stderr="gh: Sorry, the diff exceeded the maximum number of files (HTTP 406)",
        )
        self.assertEqual(res_406["exit_code"], 2)
        self.assertEqual(res_406["reason_code"], "DIFF_TOO_LARGE_FOR_AUTO_MERGE")

    def test_author_env_override_and_validator_selection(self):
        # CLAUDECODE=1 overrides --author codex so Claude cannot self-review
        res_self, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "codex", "--validator", "claude"],
            extra_env={"CLAUDECODE": "1"},
            which_map={"claude": "C:/Program Files/claude/claude.exe"},
        )
        self.assertEqual(res_self["exit_code"], 4)
        self.assertEqual(res_self["reason_code"], "VALIDATOR_MATCHES_AUTHOR")
        self.assertEqual(res_self["author"], "claude")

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
            fake_exe = Path(td) / "codex.cmd"
            fake_exe.write_text("echo fake", encoding="utf-8")
            self.assertTrue(vm._is_untrusted_binary_location(str(fake_exe)))

        # Claude validator works when codex is unavailable
        res_claude, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo", "--author", "codex"],
            which_map={"claude": "C:/Program Files/claude/claude.exe"},
        )
        self.assertEqual(res_claude["exit_code"], 0)
        self.assertEqual(res_claude["validator"], "claude")

    def test_validator_verdicts_errors_dry_run_and_comment_failure(self):
        res_blk, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            validator_verdict={"sha": HEAD_SHA, "verdict": "BLOCKED", "blockers": ["a.py:1 bug"], "summary": "Bug found"},
        )
        self.assertEqual(res_blk["exit_code"], 3)
        self.assertEqual(res_blk["blockers"], ["a.py:1 bug"])

        res_own, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            validator_verdict={"sha": HEAD_SHA, "verdict": "NEEDS_OWNER", "blockers": [], "summary": "Needs judgment"},
        )
        self.assertEqual(res_own["exit_code"], 2)

        res_sha, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            validator_verdict={"sha": "c" * 40, "verdict": "READY", "blockers": [], "summary": "Wrong SHA"},
        )
        self.assertEqual(res_sha["exit_code"], 4)

        res_bad_json, _ = self._run_with_mocks(
            ["9", "--repo", "example-org/example-repo"],
            validator_stdout="not valid json {{{",
        )
        self.assertEqual(res_bad_json["exit_code"], 4)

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


if __name__ == "__main__":
    unittest.main()
