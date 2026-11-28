#!/usr/bin/env python3
"""Unit tests for scripts/check_public_safety.py (F8 / X7).

Run: python scripts/test_check_public_safety.py
"""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import check_public_safety as cps  # noqa: E402


def run_cli(*args):
    out = io.StringIO()
    with redirect_stdout(out):
        code = cps.main(list(args))
    return code, out.getvalue()


class CheckPublicSafetyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_clean_repo_passes(self):
        (self.root / "README.md").write_text("Contact noreply@example.org.\n", encoding="utf-8")
        code, out = run_cli(str(self.root), "--no-git")
        self.assertEqual(code, 0, out)

    def test_evals_dir_is_scanned_not_skipped(self):
        eval_file = self.root / "plugins" / "team-harness" / "evals" / "case" / "prompt.md"
        eval_file.parent.mkdir(parents=True)
        fake_secret = "ghp_" + "AbCdEf1234567890"
        eval_file.write_text(f"token = {fake_secret}\n", encoding="utf-8")
        code, out = run_cli(str(self.root), "--no-git")
        self.assertEqual(code, 1)
        self.assertIn("evals/case/prompt.md: matched secret_token", out)

    def test_forbidden_terms_comma_list_and_file(self):
        doc = self.root / "notes.md"
        doc.write_text("Mentions SecretClientAlpha and ProjectBetaOrg.\n", encoding="utf-8")

        code, out = run_cli(str(self.root), "--no-git", "--forbidden-terms", "SecretClientAlpha")
        self.assertEqual(code, 1)
        self.assertIn("forbidden_term:SecretClientAlpha", out)

        terms_file = Path(tempfile.mkdtemp()) / "forbidden.txt"
        try:
            terms_file.write_text("# ignored comment\nProjectBetaOrg\n", encoding="utf-8")
            code, out = run_cli(str(self.root), "--no-git", "--forbidden-terms", str(terms_file))
            self.assertEqual(code, 1)
            self.assertIn("forbidden_term:ProjectBetaOrg", out)
        finally:
            terms_file.unlink(missing_ok=True)
            terms_file.parent.rmdir()

    def test_catches_non_utf8_and_binary_files(self):
        (self.root / "bad_encoding.txt").write_bytes(b"\xff\xfeA\x00B")
        (self.root / "blob.dat").write_bytes(b"HEADER\x00\x01\x02")
        (self.root / "latin1.txt").write_bytes(b"caf\xe9")
        code, out = run_cli(str(self.root), "--no-git")
        self.assertEqual(code, 1)
        self.assertIn("bad_encoding.txt: matched unexpected_binary", out)
        self.assertIn("blob.dat: matched unexpected_binary", out)
        self.assertIn("latin1.txt: matched non_utf8_file", out)

    def test_scans_git_commit_authors_emails_and_messages(self):
        subprocess.run(["git", "init"], cwd=self.root, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Common Stewards"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.email", "noreply@commonstewards.org"], cwd=self.root, check=True)
        (self.root / "README.md").write_text("clean\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=self.root, check=True)
        subprocess.run(["git", "commit", "-m", "initial clean commit"], cwd=self.root, check=True, capture_output=True)

        # Clean commit + clean repo passes
        code, out = run_cli(str(self.root))
        self.assertEqual(code, 0, out)

        # Commit with a personal email and forbidden term in message must fail
        leaked_email = "person" + "@" + "personaldomain.com"
        subprocess.run(["git", "config", "user.name", "Alice Private"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.email", leaked_email], cwd=self.root, check=True)
        (self.root / "README.md").write_text("still clean file\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=self.root, check=True)
        subprocess.run(["git", "commit", "-m", "leak SecretOrgName in commit"], cwd=self.root, check=True, capture_output=True)

        code, out = run_cli(str(self.root), "--forbidden-terms", "SecretOrgName")
        self.assertEqual(code, 1)
        self.assertIn("matched real_email", out)
        self.assertIn("matched forbidden_term:SecretOrgName", out)

        # When origin/main marks already-merged history, only new branch commits are scanned by default
        head_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=self.root, check=True, capture_output=True, text=True
        ).stdout.strip()
        subprocess.run(["git", "update-ref", "refs/remotes/origin/main", head_sha], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.name", "Common Stewards"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.email", "noreply@commonstewards.org"], cwd=self.root, check=True)
        (self.root / "README.md").write_text("clean follow-up\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=self.root, check=True)
        subprocess.run(["git", "commit", "-m", "clean PR commit"], cwd=self.root, check=True, capture_output=True)

        code, out = run_cli(str(self.root))
        self.assertEqual(code, 0, out)

        code, out = run_cli(str(self.root), "--all-commits")
        self.assertEqual(code, 1)
        self.assertIn("matched real_email", out)

        # Synthetic GitHub PR merge commit (Merge <sha> into <sha> committed by GitHub) is skipped
        subprocess.run(["git", "checkout", "-b", "pr-branch"], cwd=self.root, check=True, capture_output=True)
        (self.root / "README.md").write_text("pr branch edit\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.md"], cwd=self.root, check=True)
        subprocess.run(["git", "commit", "-m", "pr commit"], cwd=self.root, check=True, capture_output=True)
        pr_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=self.root, check=True, capture_output=True, text=True
        ).stdout.strip()
        tree_sha = subprocess.run(
            ["git", "rev-parse", "HEAD^{tree}"], cwd=self.root, check=True, capture_output=True, text=True
        ).stdout.strip()
        synth_env = {
            **os.environ,
            "GIT_AUTHOR_NAME": "gh-user",
            "GIT_AUTHOR_EMAIL": "gh-user" + "@" + "personaldomain.com",
            "GIT_COMMITTER_NAME": "GitHub",
            "GIT_COMMITTER_EMAIL": "noreply@github.com",
        }
        synth_sha = subprocess.run(
            ["git", "commit-tree", tree_sha, "-p", head_sha, "-p", pr_sha, "-m", f"Merge {pr_sha} into {head_sha}"],
            cwd=self.root, check=True, capture_output=True, text=True, env=synth_env,
        ).stdout.strip()
        subprocess.run(["git", "checkout", synth_sha], cwd=self.root, check=True, capture_output=True)
        code, out = run_cli(str(self.root))
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
