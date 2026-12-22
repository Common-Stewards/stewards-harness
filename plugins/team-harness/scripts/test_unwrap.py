#!/usr/bin/env python3
"""Unit tests for unwrap.py covering Windows wrappers, F1-F6/X5 hardening, A2-A6, and R5-R7.

Run: python plugins/team-harness/scripts/test_unwrap.py
"""
import base64
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
            r'powershell -NoProfile -File .claude\scripts\Get-FeedDigest.ps1 -MarkSeen',
        ]
        for c in cmds:
            inner, _, flags = unwrap.extract_wrapped_commands(c)
            self.assertEqual(len(inner), 1, f"Should not unwrap: {c} -> {inner}")
            self.assertEqual(flags, [], c)
            self.assertIsNone(run_shell(c)[0], c)

    def test_encoded_command_benign_malicious_and_undecodable(self):
        benign = f"powershell -NoProfile -EncodedCommand {ps_b64('Get-Date')}"
        self.assertIsNone(run_shell(benign)[0])

        evil = f"pwsh -enc {ps_b64('Remove-Item -Recurse -Force ~/.ssh')}"
        self.assertEqual(run_shell(evil)[0], "deny")

        push = f"powershell -ec {ps_b64('git push origin main')}"
        self.assertEqual(run_shell(push)[0], "ask")

        bad = "powershell -EncodedCommand NOT_VALID_BASE64!!!"
        self.assertEqual(run_shell(bad)[0], "deny")

        iex_b64 = "[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('ZWNobyBoaQ==')) | iex"
        self.assertEqual(run_shell(iex_b64)[0], "deny")

    def test_f1_compound_and_wrapper_unwrapping(self):
        for cmd in (
            "if true; then git push origin main; fi",
            "for r in a; do git push origin main; done",
            "{ git push origin main; }",
            "(git push origin main)",
            "exec git push origin main",
            "timeout 60 git push origin main",
            "& { git push origin main }",
            "Invoke-Expression 'git push origin main'",
            "$c='git push origin main'; iex $c",
            'pwsh -NoProfile -Command "& { git push origin main }"',
        ):
            self.assertEqual(run_shell(cmd)[0], "ask", cmd)

    def test_nesting_depth_cap_asks(self):
        _, _, flags = unwrap.extract_wrapped_commands("echo hi", depth=unwrap.MAX_UNWRAP_DEPTH)
        self.assertEqual(flags[0][0], "ask")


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
        cfg = self.make_media_cfg()
        for cmd in (
            "rm -rf /",
            "rm -rf ~",
            "rm -rf ~/.ssh",
            "rm -rf ~/.claude",
            "rm -rf ~/.claude-work",
            "rm -rf ~/.claude-alt",
            "rm -rf ~/.claude*",
            "rm -rf $HOME/.claude",
            r"Remove-Item -Recurse -Force $env:USERPROFILE\.ssh",
            "rm -rf %USERPROFILE%\\.claude",
            "rm -rf /c/*",
            'Remove-Item -Recurse -Force "C:\\"',
            'bash -c "rm -rf ~/.ssh"',
            "python -c \"import shutil; shutil.rmtree('~/.claude')\"",
            "node -e \"require('fs').rmSync('C:/Windows/System32', {recursive: true})\"",
            # System-root deletes and credential/home moves stay hard-denied
            'mv ~/.ssh/id_ed25519 /tmp/key',
            'mv ~/.claude/settings.json /tmp/settings.json',
            'mv ~ /tmp/home',
            r'[IO.File]::Delete("C:\Windows\System32\cmd.exe")',
            "python -c \"import os; os.rename('~/.ssh/id_ed25519', '/tmp/key')\"",
            "node -e \"require('fs').renameSync('~/.ssh/config', '/tmp/c')\"",
        ):
            self.assertEqual(run_shell(cmd, config=cfg)[0], "deny", cmd)

    def test_windows_drive_root_and_system_dir_moves_ask(self):
        """Moves touching Windows drive roots (e.g. C:\\), C:/Windows, or Program Files prompt (`ask`); deletes stay denied."""
        cfg = self.make_media_cfg()
        for cmd in (
            'Move-Item "C:\\staging\\file.txt" "C:\\"',
            r'Move-Item "C:\staging\file.txt" "C:\\"',
            'mv "C:/staging/file.txt" "C:/"',
            'mv "C:/Windows/win.ini" "C:/tmp/win.ini"',
            'mv "/c/Windows/win.ini" "/c/tmp/win.ini"',
            'Move-Item "C:\\tmp\\x.dll" "C:\\Windows\\System32\\x.dll"',
            'Rename-Item -Path "C:\\Windows\\System32\\a.dll" -NewName "b.dll"',
            r'[IO.File]::Move("C:\Windows\win.ini", "C:\tmp\win.ini")',
            r'[IO.Directory]::Move("C:\tmp\d", "C:\Program Files\d")',
            "python -c \"import shutil; shutil.move('C:/Windows/win.ini', 'C:/tmp/win.ini')\"",
            "python -c \"import shutil; shutil.move('C:/tmp/a.txt', 'C:/')\"",
            "node -e \"require('fs').renameSync('C:/Windows/win.ini', 'C:/tmp/win.ini')\"",
            r'rclone move "C:\staging\a.txt" "C:\Program Files\App\a.txt"',
        ):
            dec, reason = run_shell(cmd, config=cfg)
            self.assertEqual(dec, "ask", cmd)
            self.assertIn("Approve only if you asked for this move", reason, cmd)

    def test_f4_x5_indirect_deletes_heredocs_and_rclone_ask(self):
        cfg = self.make_media_cfg()
        cmds = [
            r"Remove-Item -LiteralPath:F:\Archive\old -Recurse",
            r"Get-ChildItem F:\Archive | Remove-Item -Recurse -Force",
            r"Get-ChildItem F:\Archive | Where-Object { $_.Length -gt 0 } | Remove-Item -Force",
            r"Get-ChildItem F:\Archive | ForEach-Object { Remove-Item $_.FullName -Force }",
            r"$p='F:\Archive\old'; Remove-Item -Recurse $p",
            "find F:/Archive -name '*.tmp' -delete",
            "find F:/Archive -type f -exec rm {} +",
            "find F:/Archive -name '*.tmp' | xargs rm -rf",
            "python - <<'EOF'\nimport shutil\nshutil.rmtree('F:/Archive/old')\nEOF",
            "python -Ic \"import shutil; shutil.rmtree('F:/Archive/old')\"",
            "python -c \"import os; os.remove('F:/Archive/old.txt')\"",
            "python -c \"import os; os.remove(b'F:/Archive/old.txt')\"",
            "node -e \"require('fs').promises.rm('F:/Archive/old',{recursive:true})\"",
            "node -e \"require('fs').unlinkSync('F:/Archive/old.txt')\"",
            r"pwsh -Command { Remove-Item F:\Archive\old -Recurse }",
            r"Start-Process powershell -ArgumentList '-c','Remove-Item F:\Archive\old -Recurse'",
            "git -C F:/Archive clean -fdx",
            r"rclone purge F:\Archive\old",
            r"rclone delete F:\Archive\old",
            r"rclone sync C:\empty F:\Archive",
            r'rclone purge "G:\Shared drives\Org-Drive\sub"',
            r"robocopy C:\empty F:\Archive /MIR",
            "rsync -a --delete C:/empty/ F:/Archive/",
        ]
        for cmd in cmds:
            dec, reason = run_shell(cmd, config=cfg)
            self.assertEqual(dec, "ask", cmd)
            self.assertIn("Approve only if you asked for this deletion", reason, cmd)

        # Remote-to-local safe rclone copy or moves in any direction pass
        self.assertIsNone(run_shell(r"rclone copy remote:bucket C:\staging", config=cfg)[0])
        self.assertIsNone(run_shell(r"rclone move C:\staging\clip.mp4 F:\Offload\Incoming\clip.mp4", config=cfg)[0])
        self.assertIsNone(run_shell(r"rclone move F:\Raw\clip.mp4 C:\staging\clip.mp4", config=cfg)[0])

    def test_f6_heredoc_prose_notes_never_false_positive(self):
        cfg = self.make_media_cfg()
        notes_push = "cat > NOTES.md <<'EOF'\nDeploy: merge the PR; never\ngit push origin main\nEOF"
        notes_del = "cat > NOTES.md <<'EOF'\nRemove-Item -Recurse F:\\Archive\\old\nEOF"
        self.assertIsNone(run_shell(notes_push, config=cfg)[0])
        self.assertIsNone(run_shell(notes_del, config=cfg)[0])

        # Python heredoc subprocess IS still caught
        py_push = "python - <<'EOF'\nimport subprocess\nsubprocess.run(['git','push','origin','main'])\nEOF"
        self.assertEqual(run_shell(py_push, config=cfg)[0], "ask")

    def test_protected_volume_and_path_moves_allowed_deletes_ask(self):
        """Moves/renames on protected volumes and paths are allowed in any direction; deletes prompt (ask)."""
        cfg = self.make_media_cfg()
        for allowed in (
            r'Move-Item -Path "C:\staging\clip.mp4" -Destination "F:\Offload\Incoming\clip.mp4"',
            r'Move-Item "C:\staging\clip.mp4" "F:\Raw\clip.mp4"',
            r'Move-Item "F:\Raw\clip.mp4" "C:\tmp\clip.mp4"',
            r'Move-Item "F:\Raw\clip.mp4" "F:\Sorted\clip.mp4"',
            'mv /c/staging/clip.mp4 /f/Offload/Incoming/clip.mp4',
            'mv /c/staging/clip.mp4 /f/Raw/clip.mp4',
            'mv /f/Raw/clip.mp4 /c/tmp/clip.mp4',
            'mv /f/Raw/clip.mp4 /f/Sorted/clip.mp4',
            r'Rename-Item -Path "F:\Raw\clip.mp4" -NewName "clip_v2.mp4"',
            r'ren "F:\Raw\clip.mp4" "clip_v2.mp4"',
            r'[IO.File]::Move("F:\Raw\clip.mp4", "F:\Raw\clip_v2.mp4")',
            r'[IO.File]::Move("F:\Raw\clip.mp4", "C:\tmp\clip.mp4")',
            r'[IO.Directory]::Move("C:\staging\shoot", "F:\Raw\shoot")',
            "python -c \"import shutil; shutil.move('F:/Archive/old', 'C:/x')\"",
            "python -c \"import os; os.rename('F:/Raw/a.mp4', 'F:/Raw/b.mp4')\"",
            "python -c \"import os; os.replace('C:/staging/a.mp4', 'F:/Raw/a.mp4')\"",
            "node -e \"require('fs').renameSync('F:/Raw/a.mp4', 'F:/Raw/b.mp4')\"",
            "node -e \"require('fs').promises.rename('F:/Raw/a.mp4', 'C:/tmp/a.mp4')\"",
            r'Move-Item "G:\Shared drives\Org-Drive\draft.docx" "G:\Shared drives\Org-Drive\final.docx"',
            r'Rename-Item -Path "G:\Shared drives\Org-Drive\draft.docx" -NewName "final.docx"',
            'mv "G:/Shared drives/Org-Drive/draft.docx" "C:/tmp/draft.docx"',
            'ffprobe "F:/Raw/clip.mp4" && ffmpeg -i "F:/Raw/clip.mp4" "C:/out/preview.mp4"',
        ):
            self.assertIsNone(run_shell(allowed, config=cfg)[0], allowed)

        for ask_cmd in (
            'rm -f /f/Raw/clip.mp4',
            'bash -c "rm -f /f/Raw/clip.mp4"',
            'rmdir "F:/Raw/empty"',
            r'del "F:\Raw\clip.mp4"',
            r'Remove-Item -Force "F:\Offload\Incoming\clip.mp4"',
            r'Get-ChildItem "F:\Raw" | Remove-Item -Force',
            r'[IO.File]::Delete("F:\Raw\clip.mp4")',
            r'[IO.Directory]::Delete("F:\Raw\old", $true)',
            r"[IO.Directory]::Delete('F:\Archive\', $true)",
            "python -c \"import os; os.remove('F:/Raw/clip.mp4')\"",
            "python -c \"import shutil; shutil.rmtree('F:/Raw/old')\"",
            "node -e \"require('fs').rmSync('F:/Raw/clip.mp4')\"",
            r'Remove-Item "G:\Shared drives\Org-Drive\report.docx"',
        ):
            dec, reason = run_shell(ask_cmd, config=cfg)
            self.assertEqual(dec, "ask", ask_cmd)
            self.assertIn("Approve only if you asked for this deletion", reason, ask_cmd)

    def test_deny_beats_ask_when_combining_protected_and_system_targets(self):
        """Strictest verdict wins across multi-target and compound commands."""
        cfg = self.make_media_cfg()
        for cmd in (
            "rm -f F:/Archive/a.txt ~/.ssh/config",
            "rm -f F:/Archive/a.txt && rm -rf ~/.ssh",
            r'[IO.File]::Delete("F:\Archive\a.txt"); [IO.File]::Delete("C:\Windows\System32\cmd.exe")',
            "python -c \"import os, shutil; os.remove('F:/Archive/a.txt'); shutil.rmtree('~/.ssh')\"",
            "python -c \"import os, shutil; shutil.move('C:/Windows/win.ini', 'C:/tmp/win.ini'); shutil.rmtree('~/.ssh')\"",
            'mv "C:/Windows/win.ini" ~/.ssh/config',
            'echo x > .claude/harness.md && rm -rf ~/.ssh',
        ):
            self.assertEqual(run_shell(cmd, config=cfg)[0], "deny", cmd)

    def test_shell_writes_to_execution_policy_files_ask_and_cred_dirs_deny(self):
        """Shell writes, moves, and inline interpreter writes into repo execution/policy surfaces prompt (`ask`), while credential dirs deny."""
        for ask_cmd in (
            "echo x > .claude/harness.md",
            "echo '{}' > .claude/settings.json",
            "echo '{}' > .claude/settings.custom.json",
            "echo x > .github/workflows/check.yml",
            "echo '{}' > .mcp.json",
            "Set-Content -Path .claude/guard-paths.json -Value '{}'",
            "cp tmp.json .claude/hooks/hook.json",
            # Move replacement and inline Python/Node writes to execution/policy surfaces
            "mv tmp.md .claude/harness.md",
            "Move-Item evil.yml .github/workflows/check.yml",
            "mv .claude/harness.md backup.md",
            "mv tmp.md C:/primary/.claude/worktrees/feat/.claude/harness.md",
            "python -c \"open('.claude/harness.md', 'w').write('x')\"",
            "node -e \"require('fs').writeFileSync('.github/workflows/check.yml', 'x')\"",
            # Mixed safe local delete + Windows system move returns ask (not false deny)
            "python -c \"import os, shutil; os.remove('tmp.txt'); shutil.move('C:/Windows/win.ini', 'C:/tmp/win.ini')\"",
        ):
            self.assertEqual(run_shell(ask_cmd)[0], "ask", ask_cmd)

        # Synthetic worktree source file does not false-positive as `.claude/`
        self.assertIsNone(run_shell("echo x > C:/primary/.claude/worktrees/feat/src/app.py")[0])

        for deny_cmd in (
            'echo "{}" > ~/.claude/guard.json',
            'cp a.json ~/.gemini/config/settings.json',
        ):
            self.assertEqual(run_shell(deny_cmd)[0], "deny", deny_cmd)

        # Symlink precedence: if candidate list has Windows system alias + credential realpath, credential deny wins
        orig_norm_real = unwrap.norm_real_paths
        ssh_key = unwrap.norm_path(str(Path.home() / ".ssh" / "id_ed25519"))
        unwrap.norm_real_paths = lambda p, cwd="": ["c:/windows/link.txt", ssh_key] if "link.txt" in p else orig_norm_real(p, cwd=cwd)
        try:
            self.assertEqual(run_shell('mv "C:/Windows/link.txt" "C:/tmp/out.txt"')[0], "deny")
        finally:
            unwrap.norm_real_paths = orig_norm_real

    def test_a4_repo_override_token(self):
        """A4: repo guard-paths.json honors configured overrideToken when present."""
        cfg = unwrap.GuardConfig(
            repo_protected_paths=["g:/shared drives/project-drive"],
            repo_override_token="REPO_FILE_OVERRIDE:",
        )
        self.assertEqual(
            run_shell(r'Remove-Item "G:\Shared drives\Project-Drive\old.docx"', config=cfg)[0], "ask"
        )
        self.assertEqual(
            run_shell(r'Move-Item "G:\Shared drives\Project-Drive\old.docx" "C:\tmp\old.docx"', config=cfg)[0], "ask"
        )
        self.assertEqual(
            run_shell(r'Move-Item "C:\tmp\new.docx" "G:\Shared drives\Project-Drive\new.docx"', config=cfg)[0], "ask"
        )
        self.assertIsNone(
            run_shell(r'Remove-Item "G:\Shared drives\Project-Drive\old.docx" # REPO_FILE_OVERRIDE: approved cleanup', config=cfg)[0]
        )
        self.assertIsNone(
            run_shell(r'Move-Item "G:\Shared drives\Project-Drive\old.docx" "C:\tmp\old.docx" # REPO_FILE_OVERRIDE: approved', config=cfg)[0]
        )
        # Repo-protected path overlapping a protected volume still asks on moves unless overrideToken is present
        cfg_overlap = unwrap.GuardConfig(
            protected_volumes=[unwrap.ProtectedVolume(label="Shared", root="g:/")],
            repo_protected_paths=["g:/shared drives/project-drive"],
            repo_override_token="REPO_FILE_OVERRIDE:",
        )
        self.assertEqual(
            run_shell(r'Move-Item "G:\Shared drives\Project-Drive\old.docx" "C:\tmp\old.docx"', config=cfg_overlap)[0], "ask"
        )
        self.assertIsNone(
            run_shell(r'Move-Item "G:\Shared drives\Project-Drive\old.docx" "C:\tmp\old.docx" # REPO_FILE_OVERRIDE: approved', config=cfg_overlap)[0]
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
            "python -c \"print('git push origin main is held')\"",
        ):
            self.assertIsNone(run_shell(cmd)[0], cmd)


class SharedCheckoutAndWorktreeTests(unittest.TestCase):
    def test_a2_r7_shared_checkout_blocks_primary_allows_worktree(self):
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
            # 0.3.1 (X3): a slash doesn't make it a path, and these also rewrite the checked-out branch
            "git checkout feat/x",
            "git checkout fm/stewards-market-cutover",
            "git checkout .claude/settings.json",
            "git checkout -b feat/y -- .",
            "git restore .",
            "git restore --worktree -- .",
            "git rebase origin/main",
            "git merge origin/main",
            "git pull --rebase",
            "git pull -r origin main",
        ):
            self.assertEqual(run_shell(cmd, cwd="C:/repos/shared", config=cfg_primary)[0], "deny", cmd)

        for cmd in (
            "git fetch origin",
            "git status",
            "git log -n 5",
            "git diff",
            "git worktree list",
            "git worktree add ../wt-feat -b feat/x origin/main",
            "git stash list",
            "git checkout -- .claude/settings.json",
            "git checkout HEAD~1 -- docs/readme.md",
            "git checkout -q --theirs docs/data-map.md",
            "git restore --staged notes.md",
            "git pull --ff-only",
        ):
            self.assertIsNone(run_shell(cmd, cwd="C:/repos/shared", config=cfg_primary)[0], cmd)

        cfg_wt = unwrap.GuardConfig(
            repo_root="C:/repos/wt-feat",
            repo_is_shared_checkout=True,
            is_worktree_fn=lambda _: True,
        )
        for cmd in ("git switch feat/y", "git checkout -b feat/z", "git reset --hard", "git stash"):
            self.assertIsNone(run_shell(cmd, cwd="C:/repos/wt-feat", config=cfg_wt)[0], cmd)

    def test_non_shared_repo_allows_branch_workflow(self):
        cfg = unwrap.GuardConfig(repo_root="C:/repos/personal", repo_is_shared_checkout=False)
        for cmd in ("git switch -c feat/update", "git checkout main", "git stash"):
            self.assertIsNone(run_shell(cmd, cwd="C:/repos/personal", config=cfg)[0], cmd)

    def test_config_loader_reads_files_cleanly(self):
        with tempfile.TemporaryDirectory() as td:
            cdir = Path(td) / "cfg"
            repo = Path(td) / "repo"
            cdir.mkdir()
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
                "# Harness\n- **Default branch:** `release-main`\nShared checkout: never switch branch\n",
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
            self.assertIn("release-main", cfg.protected_branches)
            self.assertEqual(len(cfg.protected_volumes), 1)
            self.assertEqual(cfg.protected_volumes[0].root, "f:/")
            self.assertEqual(cfg.protected_volumes[0].allow_move_into, ["f:/drop"])
            self.assertEqual(cfg.repo_override_token, "ALLOW_IT:")
            self.assertFalse(unwrap._is_git_worktree(str(repo), cfg))

            wt = Path(td) / "wt"
            wt.mkdir()
            (wt / ".git").write_text("gitdir: ../repo/.git/worktrees/wt\n", encoding="utf-8")
            self.assertTrue(unwrap._is_git_worktree(str(wt), cfg))


class CommandSubstitutionAndCompoundTests(unittest.TestCase):
    """0.3.1 (B4, F1 subset): substitutions, compound keywords and runners."""

    def test_b4_unquoted_substitution_prefix_is_caught(self):
        for cmd in (
            "GH_TOKEN=$(gh auth token --user someone) git push origin main",
            'GH_TOKEN="$(gh auth token --user someone)" git push origin main',
            "GH_TOKEN=`gh auth token --user someone` git push origin main",
            "GH_TOKEN=$(gh auth token | head -1) git push origin main",
            "echo $(git push origin main)",
            'echo "done: $(git push origin HEAD:main)"',
            "x=$(true); git push origin main",
        ):
            self.assertEqual(run_shell(cmd)[0], "ask", cmd)

    def test_b4_feature_branch_push_with_token_passes(self):
        for cmd in (
            "GH_TOKEN=$(gh auth token --user someone) git push -u origin kb/topic",
            'GH_TOKEN="$(gh auth token --user someone)" gh pr create --title t --body b',
        ):
            self.assertIsNone(run_shell(cmd)[0], cmd)

    def test_substitution_inside_substitution_is_inspected(self):
        self.assertEqual(run_shell("echo $(echo $(git push origin main))")[0], "ask")

    def test_commit_message_heredoc_is_data(self):
        # The usual commit idiom: the message is data even when it mentions a push, has an apostrophe or
        # an unmatched ')'. (A bare `-F - <<'EOF'` body is still split per line: F6, v0.4.0.)
        sub = "git commit -m \"$(cat <<'EOF'\nFix (B4): don't git push origin main\n1) note\nEOF\n)\""
        self.assertIsNone(run_shell(sub)[0], sub)
        # ...but a push chained after it is still seen
        self.assertEqual(run_shell(sub + " && git push origin main")[0], "ask")

    def test_unclosed_substitution_falls_back_to_plain_parse(self):
        self.assertEqual(run_shell("echo $(oops; git push origin main")[0], "ask")

    def test_compound_keywords_and_runners(self):
        for cmd in (
            "if true; then git push origin main; fi",
            "for r in a; do git push origin main; done",
            "{ git push origin main; }",
            "(git push origin main)",
            "( git push origin main )",
            "! git push origin main",
            "exec git push origin main",
            "timeout 60 git push origin main",
            "timeout -s KILL 5m git push origin main",
            "nice -n 10 git push origin main",
            "echo main | xargs git push origin",
            "& { git push origin main }",
        ):
            self.assertEqual(run_shell(cmd)[0], "ask", cmd)
        self.assertEqual(run_shell("(rm -rf ~/.ssh)")[0], "deny")

    def test_compound_forms_do_not_false_positive(self):
        for cmd in (
            "if [ -f x ]; then npm run build; fi",
            "for f in *.md; do echo $f; done",
            "timeout 60 npm test",
            "(cd site && npm run build)",
            "ls | xargs -n1 echo",
        ):
            self.assertIsNone(run_shell(cmd)[0], cmd)


class GitHubWriteTests(unittest.TestCase):
    """0.3.1 (X4) + 0.4.0 GitHub write & owner-only merge policy hardening."""

    def test_held(self):
        for cmd in (
            "gh pr merge 48 --squash --admin",
            "gh api -X PUT repos/o/r/branches/main/protection --input p.json",
            "gh api --method DELETE repos/o/r/branches/main/protection",
            "gh api -X PATCH repos/o/r/git/refs/heads/main -f sha=abc",
            "gh api repos/o/r/git/refs/heads/master -f sha=abc -F force=true",
            "gh api -X PUT repos/o/r/contents/README.md -f message=m -f content=Zg== -f branch=main",
            "gh api -X PUT repos/o/r/contents/README.md -f message=m -f content=Zg== -fbranch=main",
            "gh api -X PUT repos/o/r/contents/README.md -f message=m -f content=Zg== -fbranch=master",
            "gh api -X PUT repos/o/r/contents/README.md -f message=m -f content=Zg== -Fbranch=main",
            "gh api -X PUT repos/o/r/contents/README.md -f message=m -f content=Zg== --field=branch=main",
            "gh api -X PUT repos/o/r/contents/README.md -f message=m -f content=Zg== --raw-field=branch=main",
            "gh api -X PUT repos/o/r/contents/README.md -f message=m -f content=Zg==",
            "gh api -X DELETE repos/o/r/contents/README.md -f message=m -f sha=abc",
            "gh api -X PUT repos/o/r/contents/README.md --input payload.json",
            "gh api -X PUT -f message=a/b repos/o/r/contents/README.md",
            "gh api -X POST repos/o/r/rulesets --input r.json",
            'bash -c "gh pr merge 5 --admin --merge"',
        ):
            self.assertEqual(run_shell(cmd)[0], "ask", cmd)

    def test_reads_and_normal_merges_pass(self):
        for cmd in (
            "gh pr merge 48 --squash",
            "gh api repos/o/r/branches/main/protection",
            "gh api repos/o/r/git/refs/heads/main",
            "gh api repos/o/r/contents/README.md",
            "gh api -X POST repos/o/r/issues -f title=t",
            "gh api -X PUT repos/o/r/contents/README.md -f message=m -f content=Zg== -f branch=feat/x",
            "gh api -X PUT repos/o/r/contents/README.md -f message=m -f content=Zg== -fbranch=feat/x",
            "gh api -X PUT repos/o/r/contents/README.md -f message=m -f content=Zg== --field=branch=feat/x",
            "gh api -X DELETE repos/o/r/contents/README.md -f message=m -f sha=abc -fbranch=feat/x",
            "gh api -X PUT -f branch=feat/x repos/o/r/contents/README.md -f message=a/b",
        ):
            self.assertIsNone(run_shell(cmd)[0], cmd)

    def test_owner_only_merge_policy_loader_and_guard(self):
        owner_cfg = unwrap.GuardConfig(repo_owner_only_merge=True)
        for cmd in (
            "gh pr merge 48 --squash",
            "gh pr merge",
            'bash -c "gh pr merge 5 --merge"',
            "gh -R example/repo pr merge 12 --squash",
        ):
            dec, reason = run_shell(cmd, config=owner_cfg)
            self.assertEqual(dec, "ask", cmd)
            self.assertIn(".claude/harness.md", reason)

        normal_cfg = unwrap.GuardConfig(repo_owner_only_merge=False)
        self.assertIsNone(run_shell("gh pr merge 48 --squash", config=normal_cfg)[0])
        self.assertEqual(run_shell("gh pr merge 48 --squash --admin", config=normal_cfg)[0], "ask")

        with tempfile.TemporaryDirectory() as td:
            owner_repo = Path(td) / "owner-repo"
            normal_repo = Path(td) / "normal-repo"
            for r in (owner_repo, normal_repo):
                (r / ".git").mkdir(parents=True)
                (r / ".claude").mkdir(parents=True)

            (normal_repo / ".claude" / "harness.md").write_text(
                "- **May merge without the owner once the check passes:** docs, data\n",
                encoding="utf-8",
            )
            self.assertFalse(unwrap.load_guard_config(str(normal_repo), config_dir=td).repo_owner_only_merge)
            self.assertIsNone(guard.shell_decision("gh pr merge 48 --squash", str(normal_repo))[0])
            self.assertEqual(guard.shell_decision("gh pr merge 48 --squash --admin", str(normal_repo))[0], "ask")

            for policy in (
                "- **May merge without the owner once the check and a fresh-eyes review pass:** nothing\n",
                "May merge without the admin: none\n",
                "- **Always waits for the owner:** every change\n",
                "Owner-only merge: true\n",
                "Owner only merge: yes\n",
            ):
                (owner_repo / ".claude" / "harness.md").write_text(policy, encoding="utf-8")
                loaded = unwrap.load_guard_config(str(owner_repo), config_dir=td)
                self.assertTrue(loaded.repo_owner_only_merge, policy)
                dec, reason = guard.shell_decision("gh pr merge 48 --squash", str(owner_repo))
                self.assertEqual(dec, "ask", policy)
                self.assertIn(".claude/harness.md", reason)

            # Navigating via `cd` across repos switches to the target repo's harness.md
            dec, _ = guard.shell_decision(f'cd "{owner_repo}" && gh pr merge 9', str(normal_repo))
            self.assertEqual(dec, "ask")
            self.assertIsNone(guard.shell_decision(f'cd "{normal_repo}" && gh pr merge 9', str(owner_repo))[0])

    def test_unquoted_heredoc_command_substitutions_held(self):
        """Regression guard: bash expands $(...) and backticks inside unquoted <<EOF heredocs."""
        for cmd in (
            "cat <<EOF\n$(git push origin main)\nEOF",
            "cat <<EOF\nIt's a note: $(git push origin main)\nEOF",
            "cat <<EOF\n`git push origin main`\nEOF",
            "cat <<-EOF\n\t$(rm -rf ~/.ssh)\nEOF",
        ):
            verdict = run_shell(cmd)[0]
            self.assertIn(verdict, ("ask", "deny"), cmd)

        # Quoted delimiters suppress bash expansion, so prose mentioning commands stays allowed
        for safe in (
            "cat <<'EOF'\n$(git push origin main)\nEOF",
            'cat <<"EOF"\n`git push origin main`\nEOF',
            "cat <<EOF\n\\$(git push origin main)\nEOF",
        ):
            self.assertIsNone(run_shell(safe)[0], safe)


class AssistantCliAndCredentialGuardTests(unittest.TestCase):
    def test_x9_assistant_credential_dirs_and_redirects_denied(self):
        home = str(Path.home())
        proj = str(Path.home() / "proj")
        # Relative paths from home or child directory must also be denied (Blocker 1 regression test)
        for rel_cmd, cwd in (
            ("rm -rf .ssh", home),
            ("rm -rf .codex", home),
            ("rm -rf .grokbot", home),
            ("rm -rf ../.ssh", proj),
            ("rm -rf ../.codex", proj),
        ):
            self.assertEqual(run_shell(rel_cmd, cwd=cwd)[0], "deny", f"{rel_cmd} @ {cwd}")

        for cmd in (
            "rm -rf ~/.codex",
            "rm -rf ~/.codex/auth.json",
            "rm -rf ~/.grokbot",
            "Remove-Item -Recurse -Force ~/.grokbot/local-tool-approvals.json",
            "rm -rf ~/.gemini/config",
            'echo "{}" > ~/.codex/auth.json',
            'echo "err" 2> ~/.codex/auth.json',
            'echo "model = \'x\'" >> ~/.codex/config.toml',
            'printf "{}" | tee ~/.codex/auth.json',
            'Set-Content -Path ~/.grokbot/local-tool-approvals.json -Value "{}"',
            "Out-File -FilePath ~/.codex/auth.json",
            "cp fake.json ~/.codex/auth.json",
            "Copy-Item fake.json -Destination ~/.grokbot/local-tool-approvals.json",
            "sed -i 's/ask/allow/' ~/.grokbot/local-tool-approvals.json",
            "dd if=/dev/zero of=~/.codex/auth.json count=1",
            "python -c \"import subprocess; subprocess.run('codex login', shell=True)\"",
            "python -c \"open('~/.codex/auth.json', 'w').write('{}')\"",
            "python -c \"import os; open(os.path.expanduser('~/.codex/auth.json'), 'w').write('{}')\"",
            "node -e \"require('fs').writeFileSync('~/.grokbot/local-tool-approvals.json', '{}')\"",
        ):
            self.assertEqual(run_shell(cmd)[0], "deny", cmd)

        # Appending or moving a replacement into ~/.ssh/known_hosts prompts (`ask`) rather than hard-denying
        self.assertEqual(run_shell("ssh-keyscan github.com >> ~/.ssh/known_hosts")[0], "ask")
        self.assertEqual(run_shell("mv /tmp/known_hosts ~/.ssh/known_hosts")[0], "ask")

        # Moving a draft into active CLAUDE_CONFIG_DIR plans/ stays allowed
        active_plans = Path(unwrap.default_config_dir()) / "plans" / "draft.md"
        self.assertIsNone(run_shell(f'mv /tmp/draft.md "{active_plans}"')[0])

        # Mixed literal + variable interpreter deletes/moves and variable writes
        for cmd in (
            "python -c \"import os, shutil; os.remove('tmp.txt'); p = '~/.ssh'; shutil.rmtree(p)\"",
            "python -c \"import os, shutil; os.remove('tmp.txt'); shutil.rmtree(os.path.abspath(os.path.expanduser('~/.ssh')))\"",
            "python -c \"import shutil; src = '~/.ssh/id_ed25519'; shutil.move(src, '/tmp/x')\"",
            "python -c \"import os; p = '~/.ssh'; os.rename('/tmp/a', p)\"",
            "python -c \"p = '~/.codex/auth.json'; open(p, 'w').write('{}')\"",
            "python -c \"import io; io.open('~/.codex/auth.json', 'w').write('{}')\"",
            "python -c \"import shutil as sh; sh.rmtree('C:/Windows/System32')\"",
            "python -c \"from shutil import rmtree as rm_dir; rm_dir('~/.ssh')\"",
            "python -c \"import os.path; os.remove('~/.ssh/id_ed25519')\"",
            "python -c \"import os; os.remove(b'C:/Windows/System32/cmd.exe')\"",
            "python -c \"import os; os.remove(os.path.join('staging', 'C:/Windows/win.ini'))\"",
            "python -c \"import os; p = 'tmp.txt'\nfor p in ['C:/Windows/win.ini']: os.remove(p)\"",
            "python -c \"import os; p = 'C:/Windows/win.ini'\nfor item in []: p = 'tmp.txt'\nos.remove(p)\"",
            "python -c \"import os; p = 'tmp.txt'\nfor i in range(2):\n    os.remove(p)\n    p = 'C:/Windows/win.ini'\"",
            "python -c \"import os; p = 'C:/Windows/win.ini'\ndef helper():\n    p = 'tmp.txt'\nos.remove(p)\"",
            "python -c \"import os\np = 'tmp.txt'\ndef cleanup():\n    os.remove(p)\np = 'C:/Windows/win.ini'\ncleanup()\"",
            "python -c \"import shutil; shutil.copymode('local.txt', '~/.ssh/config')\"",
            "python -c \"import os; delete = os.remove; delete('C:/Windows/win.ini')\"",
            "python -c \"import os; list(map(os.remove, ['C:/Windows/win.ini']))\"",
            "python -c \"import os\np = 'tmp.txt'\ntry:\n    p = 'C:/Windows/win.ini'\n    raise ValueError()\nexcept ValueError:\n    os.remove(p)\"",
            "ruby -e \"File.unlink('tmp.txt', 'C:/Windows/win.ini')\"",
            "node -e \"let p='C:/Windows/win.ini'; if (false) p='tmp.txt'; require('fs').unlinkSync(p)\"",
            "node -e \"const path = require('path'); const p = path.resolve('staging', 'C:/Windows/win.ini'); require('fs').unlinkSync(p)\"",
            "node -e \"let p='tmp.txt'; p=require('path').normalize('C:/Windows/win.ini'); require('fs').unlinkSync(p)\"",
            "node -e \"const fs=require('fs'), path=require('path'); let dir='C:/Windows'; if(false) dir='staging'; const p=path.join(dir,'win.ini'); fs.unlinkSync(p)\"",
            "node -e \"const fs=require('fs'), path=require('path'); let dir='staging'; dir=path.normalize('C:/Windows'); const p=path.join(dir,'win.ini'); fs.unlinkSync(p)\"",
            "node -e \"const files = {target: 'C:/Windows/win.ini'}; require('fs').unlinkSync(files['target'])\"",
            "python -c \"from pathlib import Path; p = Path('~/.ssh/id_ed25519'); p.rename('/tmp/key')\"",
            "python -c \"from pathlib import Path; p = Path('~/.codex/auth.json'); p.write_text('{}')\"",
            "python -c \"from pathlib import Path; p = Path('~/.codex/auth.json'); p.open('w').write('{}')\"",
            "python -c \"from pathlib import Path; d = Path('~/.codex'); (d / 'auth.json').write_text('{}')\"",
            "python -c \"from pathlib import Path; Path.home().joinpath('.ssh', 'config').unlink()\"",
            "python -c \"from pathlib import Path; Path('draft.json').replace(target='~/.codex/auth.json')\"",
            "robocopy staging ~/.codex auth.json",
            "[IO.File]::Delete('C:\\Program Files (x86)\\App\\file.dll')",
            "[IO.File]::WriteAllText('~/.codex/auth.json', '{}')",
            "python -c \"from pathlib import Path; Path('C:/Windows/win.ini').unlink(missing_ok=bool('yes'))\"",
            "python -c \"from pathlib import Path; Path('~/.codex/auth.json').open('w').write('{}')\"",
            "node -e \"const p = '~/.grokbot/local-tool-approvals.json'; require('fs').writeFileSync(p, '{}')\"",
        ):
            self.assertEqual(run_shell(cmd)[0], "deny", cmd)

        for cmd in (
            "python -c \"p = '.claude/settings.json'; open(p, 'w').write('{}')\"",
            "python -c \"import io; io.open('.claude/settings.json', 'w').write('{}')\"",
            "python -c \"open('.claude/settings.json', mode='w').write('{}')\"",
            "python -c \"open('.claude/harness.md', 'r+').write('x')\"",
            "python -c \"from pathlib import Path; Path('.claude/settings.json').open('w').write('{}')\"",
            "python -c \"from pathlib import Path; Path('.claude', 'settings.json').write_text('{}')\"",
            "python -c \"from pathlib import Path; p = Path('.claude/settings.json'); p.write_text('{}')\"",
            "python -c \"from pathlib import Path; p = Path('.claude', 'settings.json'); p.write_text('{}')\"",
            "python -c \"from pathlib import Path; p = Path('.claude') / 'settings.json'; p.write_text('{}')\"",
            "python -c \"from pathlib import Path; (Path('.claude') / 'settings.json').write_text('{}')\"",
            "python -c \"from pathlib import Path; d = Path('.claude'); p = d / 'settings.json'; p.write_text('{}')\"",
            "python -c \"from pathlib import Path; d = Path('.claude'); (d / 'settings.json').write_text('{}')\"",
            "python -c \"from pathlib import Path; (Path.cwd() / '.claude' / 'settings.json').write_text('{}')\"",
            "python -c \"from pathlib import Path; Path.cwd().joinpath('.claude', 'settings.json').write_text('{}')\"",
            "python -c \"from pathlib import Path; (Path('draft.txt').parent / '.claude' / 'settings.json').write_text('{}')\"",
            "python -c \"from pathlib import Path; Path('draft.json').replace(target='.claude/settings.json')\"",
            "robocopy staging .claude settings.json",
            "[IO.File]::Move('C:\\Program Files (x86)\\App\\file.dll', 'C:\\tmp\\file.dll')",
            "[IO.File]::WriteAllText('.claude/settings.json', '{}')",
            "[IO.File]::Copy('staging/settings.json', '.claude/')",
            "python -c \"from pathlib import Path; p = Path('.claude/settings.json'); p.open('w').write('{}')\"",
            "git clean -fd -- .github/workflows/",
            "python -c \"from pathlib import Path; Path('.claude/settings.json').rename('backup.json')\"",
            "python -c \"from pathlib import Path; p = Path('C:/Windows/win.ini'); p.rename('C:/tmp/win.ini')\"",
            "Rename-Item -Path .claude/draft.json -NewName settings.json",
            "ren .claude\\draft.json settings.json",
            "python -c \"from pathlib import Path; Path('.github/workflows/ci.yml').unlink()\"",
            "python -c \"from pathlib import Path; import os; os.remove(Path('.claude', 'settings.json'))\"",
            "python -c \"import os; os.remove('.mcp.json')\"",
            "rm .claude/settings.json",
            "python -c \"import shutil; shutil.copy('staging/settings.json', '.claude/')\"",
            "python -c \"from os import replace; replace('draft.json', '.claude/settings.json')\"",
            "python -c \"from os import rename; rename('C:/Windows/win.ini', 'C:/tmp/win.ini')\"",
            "node -e \"const p = '.claude/harness.md'; require('fs').writeFileSync(p, 'x')\"",
            "node -e \"const path = require('path'); const p = path.join('.claude', 'settings.json'); require('fs').writeFileSync(p, '{}')\"",
            "node -e \"const fs = require('fs'); const path = require('path'); const dir = '.claude'; const p = path.join(dir, 'settings.json'); fs.writeFileSync(p, '{}')\"",
            # Variable-based local delete + reassigned variable Windows system move -> ask (not false deny)
            "python -c \"import os, shutil; p = 'tmp.txt'; os.remove(p); p = 'C:/Windows/win.ini'; shutil.move(p, 'C:/tmp/win.ini')\"",
            # Moving/copying an ordinary file into a directory destination checks <dest>/<basename(src)>
            "mv staging/settings.json .claude/",
            "cp staging/harness.md .claude/",
            "rclone copyto staging.json .claude/settings.json",
            "rclone copy remote:staging/settings.json .claude",
            "rclone move remote:staging/settings.json .claude",
            "rsync staging/settings.json .claude/",
            "rsync user@host:settings.json .claude/",
        ):
            self.assertEqual(run_shell(cmd)[0], "ask", cmd)

        with tempfile.TemporaryDirectory() as td:
            (Path(td) / ".git").mkdir()
            (Path(td) / ".claude").mkdir()
            for dir_cmd in ("mv staging/settings.json .claude", "cp staging/harness.md .claude"):
                self.assertEqual(run_shell(dir_cmd, cwd=td)[0], "ask", dir_cmd)

        # Protected-branch shell/move/interpreter prose writes prompt (`ask`); feature branches pass
        for prose_cmd in (
            'echo "hi" > CLAUDE.md',
            'mv draft.md CLAUDE.md',
            "python -c \"open('AGENTS.md', 'w').write('x')\"",
        ):
            self.assertEqual(run_shell(prose_cmd, branch="main")[0], "ask", f"main: {prose_cmd}")
            self.assertEqual(run_shell(prose_cmd, branch="")[0], "ask", f"detached: {prose_cmd}")
            self.assertIsNone(run_shell(prose_cmd, branch="feat/docs")[0], f"feat: {prose_cmd}")

        # Read-only inspection (including reading ~/.codex and writing elsewhere) passes
        for safe in (
            "cat ~/.codex/config.toml",
            "Get-Content ~/.codex/config.toml",
            "python -c \"print(open('~/.codex/config.toml').read())\"",
            "python -c \"d = open('~/.codex/config.toml').read(); open('/tmp/out.txt', 'w').write(d)\"",
            "python -c \"p = '~/.ssh/config'; print(p.replace('~', '/tmp/user'))\"",
            'echo "never write to ~/.codex/auth.json"',
        ):
            self.assertIsNone(run_shell(safe)[0], safe)

    def test_x9_assistant_login_and_unsafe_flags_denied_direct_and_wrapped(self):
        for cmd in (
            "codex login",
            "codex.cmd login --with-api-key",
            "codex logout",
            "npx @openai/codex login",
            "npx -y @openai/codex@0.172.0 exec --yolo 'test'",
            "codex.cmd exec --dangerously-bypass-approvals-and-sandbox -C C:/repo -",
            "codex exec --yolo 'fix bug'",
            "codex.cmd exec --sandbox danger-full-access -C C:/repo -",
            "codex exec --sandbox=danger-full-access 'test'",
            "codex -s danger-full-access exec 'test'",
            "codex exec -c sandbox_mode=danger-full-access 'test'",
            'codex exec --config=sandbox_mode="danger-full-access" "test"',
            "codex --dangerously-bypass-hook-trust exec 'test'",
            "codex --trust exec 'test'",
            "grok --trust",
            "claude -p --dangerously-skip-permissions 'run task'",
            "claude -p --allow-dangerously-skip-permissions 'run task'",
            "claude -p --permission-mode bypassPermissions 'run task'",
            "claude -p --permission-mode=bypassPermissions 'run task'",
            "gemini --approval-mode yolo -p 'run task'",
            "gemini --approval-mode=yolo -p 'run task'",
            'bash -c "codex.cmd exec --yolo test"',
            'pwsh -NoProfile -Command "codex login"',
        ):
            self.assertEqual(run_shell(cmd)[0], "deny", cmd)

        # Safe read-only / worktree-scoped assistant invocations, --help, and unrelated --trust tools pass
        for safe in (
            "codex.cmd --version",
            "codex.cmd login status",
            "codex login --help",
            'echo "prompt" | codex.cmd exec --ephemeral --ignore-user-config --sandbox read-only -C C:/repo -o out.md -',
            "codex.cmd exec --sandbox workspace-write -C C:/worktree -",
            "claude plugin validate --strict .",
            "npx -y @anthropic-ai/claude-code@2.1.332 plugin validate --strict .",
            "claude -p --permission-mode plan 'audit'",
            "dotnet dev-certs https --trust",
            'rg "--dangerously-bypass-approvals-and-sandbox" docs/',
        ):
            self.assertIsNone(run_shell(safe)[0], safe)


    def test_non_python_open_and_write_snippets(self):
        for cmd in (
            "ruby -e \"File.open('~/.ssh/config', 'w') { |f| f.write('x') }\"",
            "ruby -e \"File.write('~/.ssh/config', 'x')\"",
            "node -e \"fs.openSync('~/.ssh/config', 'w')\"",
            "node -e \"fs.promises.open('~/.ssh/config', 'w')\"",
            "node -e \"require('fs').openSync('~/.ssh/config', 'w')\"",
            "node -e \"require('fs').promises.open('~/.ssh/config', 'w')\"",
            "node -e \"require('node:fs').open('~/.ssh/config', 'w', () => {})\"",
        ):
            self.assertEqual(run_shell(cmd)[0], "deny", cmd)
        self.assertEqual(
            run_shell("ruby -e \"File.open('.claude/settings.json', 'w') { |f| f.write('{}') }\"")[0],
            "ask",
        )
        for safe in (
            "ruby -e \"File.open('~/.ssh/config', 'r') { |f| puts f.read }\"",
            "node -e \"window.open('~/.ssh/config', 'x')\"",
            "node -e \"db.open('~/.ssh/config', 'w')\"",
            "node -e \"db.openSync('~/.ssh/config', 'w')\"",
            "node -e \"api.promises.open('~/.ssh/config', 'w')\"",
        ):
            self.assertIsNone(run_shell(safe)[0], safe)
        # cd before inline python (-c, -Ic, heredoc) updates snippet cwd for credential/steering writes
        for cd_cmd in (
            "cd ~/.ssh && python -c \"open('config', 'w').write('x')\"",
            "cd ~/.ssh && python -Ic \"open('config', 'w').write('x')\"",
            "cd ~/.ssh && python - <<'EOF'\nopen('config', 'w').write('x')\nEOF",
        ):
            self.assertEqual(run_shell(cd_cmd)[0], "deny", cd_cmd)
        # Branch/function-scoped alias import must not suppress outer os.remove detection
        self.assertEqual(
            run_shell("python -c \"import os\nif False:\n import math as os\nos.remove('~/.ssh/config')\"")[0],
            "deny",
        )
        self.assertEqual(
            run_shell("python -c \"import os\ndef f():\n import math as os\nos.remove('~/.ssh/config')\"")[0],
            "deny",
        )
        # Branch-only alias must not shadow built-in `open`
        self.assertEqual(
            run_shell("python -c \"if False:\n import math as open\nopen('.claude/settings.json', 'w')\"")[0],
            "ask",
        )
        # Repeated identical heredoc headers across a directory change keep per-occurrence cwd
        rep_hd = (
            "python - <<'EOF'\nprint('ok')\nEOF\n"
            "cd ~/.ssh\n"
            "python - <<'EOF'\nopen('config', 'w').write('x')\nEOF"
        )
        self.assertEqual(run_shell(rep_hd)[0], "deny")
        # Regex fallback when Path var is reassigned an unresolved expr must not raise KeyError
        res_re = unwrap.check_interpreter_snippets(
            [("python", "p = Path('a.txt')\np = get_path()\np.open('w'); def broken(:")],
            "C:/work/repo",
            unwrap.GuardConfig(),
        )
        self.assertIsNone(res_re[0])
        # rg/grep --regexp, --file, attached -e/-f, and POSIX tree preserve search roots
        nap_cfg = unwrap.GuardConfig(no_access_paths=["c:/parent/secret", "/srv/parent/secret"])
        for rg_cmd, test_cwd in (
            ("rg --regexp foo C:/parent", "C:/work/repo"),
            ("rg --file pat.txt C:/parent", "C:/work/repo"),
            ("rg -efoo C:/parent", "C:/work/repo"),
            ("rg -gfoo.py needle", "C:/parent"),
            ("rg -rfoo needle", "C:/parent"),
            ("grep -r --regexp foo C:/parent", "C:/work/repo"),
            ("grep -r -efoo C:/parent", "C:/work/repo"),
            ("tree /srv/parent", "/work/repo"),
        ):
            ac_rg, sn_rg, _ = unwrap.extract_wrapped_commands(rg_cmd)
            self.assertEqual(
                unwrap.check_no_access_in_shell(ac_rg, sn_rg, test_cwd, nap_cfg, raw_original_command=rg_cmd)[0],
                "deny",
                rg_cmd,
            )
        # allowedLanes without laneRoots still enforces other-repo .claude/harness.md lanes in shell commands
        with tempfile.TemporaryDirectory() as td:
            other_repo = Path(td) / "other"
            (other_repo / ".git").mkdir(parents=True)
            (other_repo / ".claude").mkdir(parents=True)
            (other_repo / ".claude" / "harness.md").write_text("- **Lane:** `org-b`\n", encoding="utf-8")
            secret_file = other_repo / "notes.txt"
            secret_file.write_text("hi", encoding="utf-8")
            lane_only_cfg = unwrap.GuardConfig(lane_check_enabled=True, allowed_lanes=["org-a"])
            shell_cmd = f'cat "{secret_file.as_posix()}"'
            ac_ln, sn_ln, _ = unwrap.extract_wrapped_commands(shell_cmd)
            self.assertEqual(
                unwrap.check_no_access_in_shell(ac_ln, sn_ln, td, lane_only_cfg, raw_original_command=shell_cmd)[0],
                "deny",
            )
            # Symlink inside allowed repo pointing to file in disallowed repo must still be denied via realpath
            allowed_repo = Path(td) / "allowed"
            (allowed_repo / ".git").mkdir(parents=True)
            (allowed_repo / ".claude").mkdir(parents=True)
            (allowed_repo / ".claude" / "harness.md").write_text("- **Lane:** `org-a`\n", encoding="utf-8")
            link_path = allowed_repo / "escape.txt"
            lane_only_cfg2 = unwrap.GuardConfig(
                lane_check_enabled=True,
                allowed_lanes=["org-a"],
                repo_root=str(allowed_repo),
                repo_lane="org-a",
            )
            real_orig = os.path.realpath
            with mock.patch(
                "os.path.realpath",
                side_effect=lambda p: str(secret_file) if os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(str(link_path))) else real_orig(p),
            ):
                link_cmd = f'cat "{link_path.as_posix()}"'
                ac_lk, sn_lk, _ = unwrap.extract_wrapped_commands(link_cmd)
                self.assertEqual(
                    unwrap.check_no_access_in_shell(ac_lk, sn_lk, str(allowed_repo), lane_only_cfg2, raw_original_command=link_cmd)[0],
                    "deny",
                )
        # Nested allowed lane inside disallowed parent must allow recursive search
        nested_cfg = unwrap.GuardConfig(
            lane_check_enabled=True,
            allowed_lanes=["org-a"],
            lane_roots={"c:/work": "org-b", "c:/work/allowed-sub": "org-a"},
        )
        self.assertIsNone(
            unwrap.check_search_roots_lane_isolation(["C:/work/allowed-sub"], "C:/work/allowed-sub", nested_cfg)[0]
        )
        self.assertEqual(
            unwrap.check_search_roots_lane_isolation(["C:/work"], "C:/work", nested_cfg)[0],
            "deny",
        )
        # Regex fallback for malformed Python Path(...).open must not raise UnboundLocalError
        res = unwrap.check_interpreter_snippets(
            [("python", "Path('~/.ssh/config').open('w'); def broken(:")],
            "C:/work/repo",
            unwrap.GuardConfig(),
        )
        self.assertEqual(res[0], "deny")

    def test_guard_json_null_root_and_composed_no_access_paths(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "guard.json").write_text("null", encoding="utf-8")
            cfg = unwrap.load_guard_config(td, config_dir=td, volume_labels={})
            self.assertTrue(cfg.config_error)
            (Path(td) / "guard.json").write_text('{"noAccessPaths": [null]}', encoding="utf-8")
            cfg2 = unwrap.load_guard_config(td, config_dir=td, volume_labels={})
            self.assertTrue(cfg2.config_error)
            (Path(td) / "guard.json").write_text('{"noAccessPaths": [123]}', encoding="utf-8")
            cfg3 = unwrap.load_guard_config(td, config_dir=td, volume_labels={})
            self.assertTrue(cfg3.config_error)

        cfg = unwrap.GuardConfig(no_access_paths=["c:/secret/client"])
        for cmd in (
            "python -c \"import os; print(open(os.path.join('C:/secret', 'client', 'a.txt')).read())\"",
            "python -c \"import os\nwith open(os.path.join('C:/secret', 'client', 'a.txt')) as f: print(f.read())\"",
            "python -c \"from pathlib import Path; p = Path('C:/secret') / 'client' / 'a.txt'; print(p.read_text())\"",
            "python -c \"root = 'C:/sec' + 'ret'; p = f'{root}/client/a.txt'; print(open(p).read())\"",
            "python -c \"import os\nd = 'C:/secret'\nif False:\n d = 'C:/safe'\nprint(open(os.path.join(d, 'client', 'a.txt')).read())\"",
            "python -c \"import os\nif False:\n import math as os\nprint(open(os.path.join('C:/secret', 'client', 'a.txt')).read())\"",
            "cd C:/secret && python -c \"import os; print(open(os.path.join('client', 'a.txt')).read())\"",
            "node -e \"const path = require('path'); console.log(path.join('C:/secret', 'client', 'a.txt'))\"",
            "node -e \"const p = 'C:/sec' + 'ret/client/a.txt'; console.log(p)\"",
            "ruby -e \"puts File.join('C:/secret', 'client', 'a.txt')\"",
        ):
            all_cmds, snippets, _ = unwrap.extract_wrapped_commands(cmd)
            self.assertEqual(
                unwrap.check_no_access_in_shell(all_cmds, snippets, "C:/work/repo", cfg, raw_original_command=cmd)[0],
                "deny",
                cmd,
            )
        # Directory entered AFTER snippet must not cause false denial on earlier relative snippet
        safe_cd_after = "python -c \"print(open('client/a.txt').read())\" && cd C:/secret"
        ac_safe, sn_safe, _ = unwrap.extract_wrapped_commands(safe_cd_after)
        self.assertIsNone(
            unwrap.check_no_access_in_shell(ac_safe, sn_safe, "C:/work/repo", cfg, raw_original_command=safe_cd_after)[0]
        )
        # String/join doubling must stay bounded and finish quickly without memory blowup
        doubling = "import os\ns = 'a'\n" + "s = os.path.join(s, s)\n" * 30 + "print(s)"
        self.assertIsNone(
            unwrap.check_no_access_in_shell([], [("python", doubling)], "C:/work/repo", cfg)[0]
        )
        self.assertIsNone(
            unwrap.check_interpreter_snippets([("python", doubling)], "C:/work/repo", cfg)[0]
        )

    def test_merge_policy_parser_owner_paths_and_base_ref(self):
        mode, paths = unwrap.parse_merge_policy(
            "## Merge policy\n\n"
            "- **Mode:** `validated-auto`\n"
            "- **Owner-gated paths:** `.github/workflows/`, `plugins/*/hooks/`, `.claude/settings*.json`\n"
        )
        self.assertEqual(mode, "validated-auto")
        self.assertEqual(paths, [".github/workflows/", "plugins/*/hooks/", ".claude/settings*.json"])
        self.assertEqual(unwrap.parse_merge_policy("- **Mode:** `owner-only`\n")[0], "owner-only")
        self.assertEqual(unwrap.parse_merge_policy("- **May merge without the owner:** nothing.\n")[0], "owner-only")
        self.assertEqual(unwrap.parse_merge_policy("# Empty profile\n"), ("", []))
        self.assertEqual(unwrap.parse_max_diff_bytes("- **Max auto-merge diff:** `200KB`\n"), 200_000)
        self.assertEqual(unwrap.parse_max_diff_bytes("- **Max auto-merge diff:** `2MB`\n"), 500_000)
        self.assertEqual(unwrap.parse_max_diff_bytes("- **Max auto-merge diff:** `500`\n"), 10_000)
        self.assertEqual(unwrap.parse_max_diff_bytes("- **Max auto-merge diff:** `<optional, default 120KB>`\n"), 120_000)

        self.assertTrue(unwrap.matches_owner_gated_path("plugins/team-harness/hooks/hooks.json", ["plugins/*/hooks/"]))
        self.assertTrue(unwrap.matches_owner_gated_path(".claude/settings.custom.json", [".claude/settings*.json"]))
        self.assertTrue(unwrap.matches_owner_gated_path("./.claude/harness.md", [".claude/harness.md"]))
        self.assertTrue(unwrap.matches_owner_gated_path(".github/workflows/check.yml", [".github/workflows/"]))
        self.assertFalse(unwrap.matches_owner_gated_path("docs/guide.md", [".github/workflows/", "plugins/*/hooks/"]))

        # Backward compat for synthetic GuardConfig(repo_owner_only_merge=True)
        cfg_legacy = unwrap.GuardConfig(repo_owner_only_merge=True)
        self.assertEqual(unwrap.get_repo_merge_mode("C:/nonexistent/repo", cfg_legacy, base_cwd="C:/nonexistent/repo"), "owner-only")
        self.assertTrue(unwrap.is_owner_only_merge_dir("C:/nonexistent/repo", cfg_legacy, base_cwd="C:/nonexistent/repo"))

        # Base-ref precedence: working tree cannot weaken refs/remotes/origin/main owner-only policy
        with tempfile.TemporaryDirectory() as td:
            repo = Path(td) / "repo"
            repo.mkdir()
            import subprocess
            subprocess.run(["git", "init", "-b", "main"], cwd=str(repo), check=True, capture_output=True)
            subprocess.run(["git", "config", "user.email", "ci@example.com"], cwd=str(repo), check=True, capture_output=True)
            subprocess.run(["git", "config", "user.name", "CI"], cwd=str(repo), check=True, capture_output=True)
            (repo / ".claude").mkdir()
            (repo / ".claude" / "harness.md").write_text("- **Mode:** `owner-only`\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=str(repo), check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "init"], cwd=str(repo), check=True, capture_output=True)
            head_sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo), check=True, capture_output=True, text=True).stdout.strip()
            subprocess.run(["git", "update-ref", "refs/remotes/origin/main", head_sha], cwd=str(repo), check=True, capture_output=True)
            # Weaken working-tree harness.md to validated-auto
            (repo / ".claude" / "harness.md").write_text("- **Mode:** `validated-auto`\n", encoding="utf-8")
            cfg_wt = unwrap.load_guard_config(str(repo), config_dir=td, volume_labels={})
            self.assertEqual(cfg_wt.repo_merge_mode, "validated-auto")
            self.assertEqual(unwrap.get_repo_merge_mode(str(repo), cfg_wt, base_cwd=str(repo)), "owner-only")

    def test_python_39_syntax_compat(self):
        import ast

        scripts_dir = Path(__file__).parent
        for name in ("unwrap.py", "guard_actions.py", "check_python_env.py", "validated_merge.py"):
            src = (scripts_dir / name).read_text(encoding="utf-8")
            ast.parse(src, filename=name, feature_version=(3, 9))


if __name__ == "__main__":
    unittest.main()
