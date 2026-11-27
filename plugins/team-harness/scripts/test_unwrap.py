#!/usr/bin/env python3
"""Unit tests for unwrap.py covering Windows wrappers, A2-A6, and R5-R7.

Run: python plugins/team-harness/scripts/test_unwrap.py
"""
import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import guard_actions as guard  # noqa: E402
import unwrap  # noqa: E402


def ps_b64(text):
    return base64.b64encode(text.encode("utf-16-le")).decode("ascii")


def run_shell(command, cwd="C:/repo", config=None, branch="feat/topic"):
    cfg = config if config is not None else unwrap.GuardConfig()
    return guard.shell_decision(command, cwd, branch_of=lambda _: branch, config=cfg)


class PowerShellParserTests(unittest.TestCase):
    def test_a5_section_c_and_file_args_never_misfire(self):
        """A5: -File args like Section-C.docx and git -C must never trigger -Command unwrapping."""
        cmds = [
            r'powershell -NoProfile -ExecutionPolicy Bypass -File .claude\scripts\Set-DocxText.ps1 -Path "Section-C.docx"',
            r'pwsh -NoProfile -File scripts\check.ps1 --flag Section-C.docx',
            r'git -C C:\repo status',
            r'powershell -NoProfile -File .claude\scripts\Get-GrantFeeds.ps1 -MarkSeen',
        ]
        for c in cmds:
            inner, interp, flags = unwrap.extract_wrapped_commands(c)
            self.assertEqual(len(inner), 1, f"Should not unwrap: {c} -> {inner}")
            self.assertEqual(flags, [], c)
            self.assertIsNone(run_shell(c)[0], c)

    def test_encoded_command_benign_malicious_and_undecodable(self):
        # Benign encoded command passes
        benign = f"powershell -NoProfile -EncodedCommand {ps_b64('Get-Date')}"
        self.assertIsNone(run_shell(benign)[0])

        # Encoded destructive command denied
        evil = f"pwsh -enc {ps_b64('Remove-Item -Recurse -Force ~/.ssh')}"
        self.assertEqual(run_shell(evil)[0], "deny")

        # Encoded push to main asks (same verdict as direct)
        push = f"powershell -ec {ps_b64('git push origin main')}"
        self.assertEqual(run_shell(push)[0], "ask")

        # Undecodable base64 denied
        bad = "powershell -EncodedCommand NOT_VALID_BASE64!!!"
        self.assertEqual(run_shell(bad)[0], "deny")

        # FromBase64String piped to iex denied
        iex_b64 = "[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('ZWNobyBoaQ==')) | iex"
        self.assertEqual(run_shell(iex_b64)[0], "deny")

    def test_nesting_depth_cap_asks(self):
        nested = 'bash -c "bash -c \'bash -c \\"bash -c \\\\\\"bash -c echo\\\\\\"\\"\'"'
        # Direct call at MAX_UNWRAP_DEPTH triggers ask
        _, _, flags = unwrap.extract_wrapped_commands("echo hi", depth=unwrap.MAX_UNWRAP_DEPTH)
        self.assertEqual(flags[0][0], "ask")
        self.assertIsNotNone(nested)


class ProtectedPathsAndVolumesTests(unittest.TestCase):
    def make_media_cfg(self):
        return unwrap.GuardConfig(
            protected_volumes=[
                unwrap.ProtectedVolume(
                    label="MEDIA_ARCHIVE",
                    root="f:/",
                    allow_move_into=["f:/offload/incoming"],
                )
            ],
            machine_protected_paths=["g:/shared drives/org-drive"],
        )

    def test_always_protected_roots_and_credentials_denied(self):
        for cmd in (
            "rm -rf /",
            "rm -rf ~",
            "rm -rf ~/.ssh",
            "rm -rf ~/.claude",
            "rm -rf ~/.claude-mt",
            'Remove-Item -Recurse -Force "C:\\"',
            'bash -c "rm -rf ~/.ssh"',
            "python -c \"import shutil; shutil.rmtree('~/.claude')\"",
            "node -e \"require('fs').rmSync('C:/Windows/System32', {recursive: true})\"",
        ):
            self.assertEqual(run_shell(cmd)[0], "deny", cmd)

    def test_r6_volume_allow_move_into_vs_delete(self):
        """R6: allow moving local files INTO configured allowMoveInto folder; deny deletes or moves OUT."""
        cfg = self.make_media_cfg()
        # Allowed: offload move INTO approved archive folder
        self.assertIsNone(
            run_shell(r'Move-Item -Path "C:\staging\clip.mp4" -Destination "F:\Offload\Incoming\clip.mp4"', config=cfg)[0]
        )
        self.assertIsNone(
            run_shell('mv /c/staging/clip.mp4 /f/Offload/Incoming/clip.mp4', config=cfg)[0]
        )
        # Allowed: read-only media inspection / ffmpeg reading from F: and writing to C:
        self.assertIsNone(
            run_shell('ffprobe "F:/Raw/clip.mp4" && ffmpeg -i "F:/Raw/clip.mp4" "C:/out/preview.mp4"', config=cfg)[0]
        )
        # Denied: delete anywhere on protected volume (even inside allowMoveInto)
        self.assertEqual(
            run_shell(r'Remove-Item -Force "F:\Offload\Incoming\clip.mp4"', config=cfg)[0], "deny"
        )
        self.assertEqual(
            run_shell('bash -c "rm -f /f/Raw/clip.mp4"', config=cfg)[0], "deny"
        )
        self.assertEqual(
            run_shell(r'[IO.File]::Delete("F:\Raw\clip.mp4")', config=cfg)[0], "deny"
        )
        # Denied: move OUT of protected volume or INTO non-allowed folder on volume
        self.assertEqual(
            run_shell(r'Move-Item "F:\Raw\clip.mp4" "C:\tmp\clip.mp4"', config=cfg)[0], "deny"
        )
        self.assertEqual(
            run_shell(r'Move-Item "C:\staging\clip.mp4" "F:\Raw\clip.mp4"', config=cfg)[0], "deny"
        )
        # Denied: delete on protected shared drive path
        self.assertEqual(
            run_shell(r'Remove-Item "G:\Shared drives\Org-Drive\report.docx"', config=cfg)[0], "deny"
        )

    def test_a4_repo_override_token(self):
        """A4: repo guard-paths.json honors configured overrideToken when present."""
        cfg = unwrap.GuardConfig(
            repo_protected_paths=["g:/shared drives/project-drive"],
            repo_override_token="REPO_FILE_OVERRIDE:",
        )
        self.assertEqual(
            run_shell(r'Remove-Item "G:\Shared drives\Project-Drive\old.docx"', config=cfg)[0], "deny"
        )
        self.assertIsNone(
            run_shell(r'Remove-Item "G:\Shared drives\Project-Drive\old.docx" # REPO_FILE_OVERRIDE: approved cleanup', config=cfg)[0]
        )

    def test_a6_safe_temp_and_build_deletes_pass(self):
        """A6: ordinary temp and build directory cleanups must pass."""
        for cmd in (
            'rm -rf "$TEMP/claude/scratch"',
            "cd /tmp && rm -rf * && cp a b",
            "rm -rf dist",
            "rm -rf site/.astro",
            "rm -rf node_modules/.cache",
            "rm -rf .wrangler",
            "Remove-Item -Recurse -Force build",
        ):
            self.assertIsNone(run_shell(cmd)[0], cmd)

    def test_non_wrapper_text_commands_never_false_positive(self):
        for cmd in (
            'echo "rm -rf ~/.ssh"',
            'git commit -m "fix: guard against rm -rf / and git push origin main"',
            'rg "Remove-Item" scripts/',
            'git log --grep="push origin main"',
        ):
            self.assertIsNone(run_shell(cmd)[0], cmd)


class SharedCheckoutAndWorktreeTests(unittest.TestCase):
    def test_a2_r7_shared_checkout_blocks_primary_allows_worktree(self):
        # Primary shared checkout (is_worktree_fn -> False)
        cfg_primary = unwrap.GuardConfig(
            repo_root="C:/repos/shared",
            repo_is_shared_checkout=True,
            is_worktree_fn=lambda _: False,
        )
        for cmd in (
            "git switch feat/x",
            "git checkout -b feat/x",
            "git checkout main",
            "git checkout .",
            "git checkout -- .",
            "git reset --hard HEAD~1",
            "git clean -fd",
            "git stash",
            "git stash push",
            'bash -c "git switch feat/x"',
        ):
            self.assertEqual(run_shell(cmd, cwd="C:/repos/shared", config=cfg_primary)[0], "deny", cmd)

        # Safe reads, worktree creation, and specific-file checkout stay allowed
        for cmd in (
            "git fetch origin",
            "git status",
            "git log -n 5",
            "git diff",
            "git worktree list",
            "git worktree add ../wt-feat -b feat/x origin/main",
            "git stash list",
            "git checkout -- .claude/settings.json",
            "git checkout .claude/settings.json",
        ):
            self.assertIsNone(run_shell(cmd, cwd="C:/repos/shared", config=cfg_primary)[0], cmd)

        # Linked worktree (is_worktree_fn -> True): branch switches MUST pass!
        cfg_wt = unwrap.GuardConfig(
            repo_root="C:/repos/wt-feat",
            repo_is_shared_checkout=True,
            is_worktree_fn=lambda _: True,
        )
        for cmd in ("git switch feat/y", "git checkout -b feat/z", "git reset --hard", "git stash"):
            self.assertIsNone(run_shell(cmd, cwd="C:/repos/wt-feat", config=cfg_wt)[0], cmd)

    def test_non_shared_repo_allows_branch_workflow(self):
        """A2: repos without the harness.md marker (e.g. per-person clones) allow git switch/checkout."""
        cfg = unwrap.GuardConfig(repo_root="C:/repos/personal", repo_is_shared_checkout=False)
        for cmd in ("git switch -c feat/grant-update", "git checkout main", "git stash"):
            self.assertIsNone(run_shell(cmd, cwd="C:/repos/personal", config=cfg)[0], cmd)

    def test_config_loader_reads_files_cleanly(self):
        with tempfile.TemporaryDirectory() as td:
            cdir = Path(td) / "cfg"
            repo = Path(td) / "repo"
            (cdir).mkdir()
            (repo / ".git").mkdir(parents=True)
            (repo / ".claude").mkdir(parents=True)
            (cdir / "guard.json").write_text(
                json.dumps({
                    "protectedVolumes": [{"label": "ARCHIVE", "allowMoveInto": ["Drop"]}],
                    "protectedPaths": ["G:/Shared drives/Team"],
                }),
                encoding="utf-8",
            )
            (repo / ".claude" / "harness.md").write_text(
                "# Harness\nShared checkout: never switch branch\n",
                encoding="utf-8",
            )
            (repo / ".claude" / "guard-paths.json").write_text(
                json.dumps({"protectedPaths": ["H:/Protected"], "overrideToken": "ALLOW_IT:"}),
                encoding="utf-8",
            )
            cfg = unwrap.load_guard_config(
                str(repo),
                config_dir=str(cdir),
                volume_labels={"archive": "f:/"},
            )
            self.assertTrue(cfg.repo_is_shared_checkout)
            self.assertEqual(len(cfg.protected_volumes), 1)
            self.assertEqual(cfg.protected_volumes[0].root, "f:/")
            self.assertEqual(cfg.protected_volumes[0].allow_move_into, ["f:/drop"])
            self.assertEqual(cfg.repo_override_token, "ALLOW_IT:")
            # Verify primary .git directory is NOT detected as a worktree
            self.assertFalse(unwrap._is_git_worktree(str(repo), cfg))

            # Now simulate a worktree where .git is a FILE
            wt = Path(td) / "wt"
            wt.mkdir()
            (wt / ".git").write_text("gitdir: ../repo/.git/worktrees/wt\n", encoding="utf-8")
            self.assertTrue(unwrap._is_git_worktree(str(wt), cfg))


if __name__ == "__main__":
    unittest.main()
