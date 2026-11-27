#!/usr/bin/env python3
"""Tests for check_skills.py. Run: python scripts/test_check_skills.py"""
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import check_skills  # noqa: E402

GOOD = """---
name: {name}
description: Sorts incoming widgets by size. Use when asked to sort, order or rank widgets.
model: inherit
effort: medium
---

# Sort widgets

1. Read the list.
"""


def run(root, *flags):
    out = io.StringIO()
    with redirect_stdout(out):
        code = check_skills.main([str(root), *flags])
    return code, out.getvalue()


class CheckSkills(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def skill(self, name, text=None, folder=None):
        d = self.root / ".claude" / "skills" / (folder or name)
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text(text if text is not None else GOOD.format(name=name), encoding="utf-8")
        return d

    def test_good_skill_passes(self):
        self.skill("sort-widgets")
        code, out = run(self.root)
        self.assertEqual(code, 0, out)
        self.assertIn("0 problem(s), 0 warning(s)", out)

    def test_name_rules(self):
        self.skill("Sort_Widgets")
        self.skill("claude-helper")
        self.skill("other-name", folder="folder-name")
        code, out = run(self.root)
        self.assertEqual(code, 1)
        self.assertIn("must be lowercase", out)
        self.assertIn("reserved word", out)
        self.assertIn("does not match its folder", out)

    def test_description_rules(self):
        self.skill("too-long", GOOD.format(name="too-long").replace("Sorts incoming widgets by size.", "x" * 1100))
        self.skill("first-person", GOOD.format(name="first-person").replace("Sorts incoming", "I can sort incoming"))
        self.skill("no-trigger", GOOD.format(name="no-trigger").replace(" Use when asked to sort, order or rank widgets.", ""))
        code, out = run(self.root)
        self.assertEqual(code, 1)
        self.assertIn("too-long/SKILL.md: description is", out)
        self.assertIn("first-person/SKILL.md: description is not in the third person", out)
        self.assertIn("no-trigger/SKILL.md: description does not say when to use it", out)

    def test_model_and_effort_required_unless_flag(self):
        text = GOOD.format(name="bare").replace("model: inherit\neffort: medium\n", "")
        self.skill("bare", text)
        code, out = run(self.root)
        self.assertEqual(code, 1)
        self.assertIn("`model` is not set", out)
        self.assertIn("`effort` is not set", out)
        code, out = run(self.root, "--no-model-effort")
        self.assertEqual(code, 0, out)

    def test_bad_effort_value(self):
        self.skill("odd", GOOD.format(name="odd").replace("effort: medium", "effort: extreme"))
        code, out = run(self.root)
        self.assertEqual(code, 1)
        self.assertIn("`effort: extreme`", out)

    def test_body_limit_and_links(self):
        long_body = GOOD.format(name="long") + "\n".join(f"line {i}" for i in range(510))
        self.skill("long", long_body)
        d = self.skill("linked", GOOD.format(name="linked") + "\nSee [ref](ref.md) and [gone](gone.md).\n")
        (d / "ref.md").write_text("# Ref\n\nSee [deeper](deeper.md).\n" + "\n".join("x" for _ in range(120)), encoding="utf-8")
        (d / "deeper.md").write_text("# Deeper\n", encoding="utf-8")
        code, out = run(self.root)
        self.assertEqual(code, 1)
        self.assertIn("long/SKILL.md: body is", out)
        self.assertIn("links to `gone.md`, which does not exist", out)
        self.assertIn("ref.md: over 100 lines with no contents list", out)
        self.assertIn("ref.md: links on to deeper.md", out)

    def test_agent(self):
        d = self.root / ".claude" / "agents"
        d.mkdir(parents=True)
        (d / "checker.md").write_text(
            "---\nname: checker\ndescription: Checks widgets. Use after sorting.\nmodel: opus\neffort: medium\n---\n\nBody.\n",
            encoding="utf-8")
        (d / "loose.md").write_text("---\nname: loose\ndescription: Checks widgets. Use after sorting.\n---\n\nBody.\n",
                                    encoding="utf-8")
        code, out = run(self.root)
        self.assertEqual(code, 1)
        self.assertNotIn("checker.md", out)
        self.assertIn("agents/loose.md: `model` is not set", out)

    def test_worktrees_are_skipped(self):
        d = self.root / ".claude" / "worktrees" / "x" / ".claude" / "skills" / "Bad_Name"
        d.mkdir(parents=True)
        (d / "SKILL.md").write_text("no front matter", encoding="utf-8")
        code, out = run(self.root)
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
