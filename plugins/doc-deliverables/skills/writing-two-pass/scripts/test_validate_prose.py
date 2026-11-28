#!/usr/bin/env python3
"""Unit tests for `writing-two-pass` deterministic prose validator + `unslop-seo` parity."""
import ast
from pathlib import Path
import re
import sys
import tempfile
import unittest

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parents[4]
sys.path.insert(0, str(SCRIPT_DIR))
import validate_prose as vp  # noqa: E402


class UnslopParityTests(unittest.TestCase):
    def test_slop_regex_matches_unslop_seo_skill(self):
        unslop_md = (REPO_ROOT / "plugins" / "seo-geo" / "skills" / "unslop-seo" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        m = re.search(r"pat = re\.compile\(\s*(.*?),\s*re\.I,\s*\)", unslop_md, re.S)
        self.assertIsNotNone(m, "Could not locate canonical `pat = re.compile(...)` in unslop-seo/SKILL.md")
        canonical_pattern = ast.literal_eval("(" + m.group(1) + ")")
        self.assertEqual(vp.SLOP_RE.pattern, canonical_pattern)

    def test_blockquotes_and_inline_quotes_exempt_from_slop(self):
        draft = (
            "---\ntitle: Field Memo\n---\n"
            "The crew cleared 42 acres along the northern ridge.\n\n"
            "> \"This pivotal effort — across the landscape — kept the road open,\" the chief wrote.\n\n"
            "As the report noted, \"a crucial tapestry — preserved since 1998\" appeared in the archive.\n"
        )
        self.assertEqual(vp.scan_slop(draft), [])

    def test_prose_slop_caught_outside_quotes(self):
        bad = "Moreover, this pivotal initiative — serving the basin — utilizes groundbreaking methods.\n"
        hits = vp.scan_slop(bad)
        self.assertEqual(len(hits), 1)


class FactPreservationAndEditCapTests(unittest.TestCase):
    def test_clean_polish_passes_all_three_validators(self):
        before = (
            "In order to reduce ridge fuel loads, the State Watershed Agency awarded Agreement 8AB20419 "
            "for $641,844 on 2026-09-30. Additionally, field crews treated 195.8 acres (42%) near "
            "Cedar Creek Road; full maps live at https://example.org/maps/basin-2026."
        )
        after = (
            "To reduce ridge fuel loads, the State Watershed Agency awarded Agreement 8AB20419 "
            "for $641,844 on 2026-09-30. Field crews treated 195.8 acres (42%) near "
            "Cedar Creek Road, and full maps live at https://example.org/maps/basin-2026."
        )
        missing, added = vp.diff_facts(before, after)
        self.assertEqual(missing, [])
        self.assertEqual(added, [])
        self.assertLessEqual(vp.compute_change_ratio(before, after), vp.MODE_CAPS["polish"])
        self.assertEqual(vp.scan_slop(after), [])

    def test_mutated_number_grant_id_date_or_proper_name_fails(self):
        before = (
            "Agreement 8AB20419 provides $641,844 through 2030-03-15 for the Valley Resource Council "
            "across 195.8 acres."
        )
        # Mutate grant ID (8AB20419 -> S8B20419), cap ($641,844 -> $700,000), date, and proper name
        after = (
            "Agreement S8B20419 provides $700,000 through 2027-12-31 for the Regional Water Board "
            "across 195.8 acres."
        )
        missing, added = vp.diff_facts(before, after)
        self.assertIn("8AB20419", missing)
        self.assertIn("$641,844", missing)
        self.assertIn("2030-03-15", missing)
        self.assertIn("Valley Resource Council", missing)
        self.assertIn("S8B20419", added)
        self.assertIn("$700,000", added)

    def test_allow_fact_change_permits_approved_correction(self):
        before = "Grant 8AB20419 runs through 2027-12-31."
        after = "Grant 8AB20419 runs through 2030-03-15."
        missing, added = vp.diff_facts(before, after, allowed_changes=["2027-12-31", "2030-03-15"])
        self.assertEqual(missing, [])
        self.assertEqual(added, [])

    def test_edit_distance_cap_catches_wholesale_rewrite(self):
        before = (
            "Our Tuesday crew cleared brush along four culverts before the first winter storm arrived "
            "at the canyon crossing."
        )
        after = (
            "Field personnel completed vegetation removal operations adjacent to drainage infrastructure "
            "prior to seasonal precipitation events at the crossing."
        )
        with tempfile.TemporaryDirectory() as td:
            b_file = Path(td, "before.md")
            a_file = Path(td, "after.md")
            b_file.write_text(before, encoding="utf-8")
            a_file.write_text(after, encoding="utf-8")
            self.assertEqual(vp.main(["--before", str(b_file), "--after", str(a_file), "--mode", "polish"]), 1)
            self.assertEqual(
                vp.main([
                    "--before", str(b_file),
                    "--after", str(a_file),
                    "--max-change-ratio", "0.95",
                ]),
                0,
            )


    def test_single_digits_hyphenated_counts_quarters_and_day_first_dates(self):
        before = (
            "## Project Background\n"
            "Summary text covers 4 culverts on a 12-month schedule across a 42-acre zone (3x baseline) "
            "starting 30 September 2026 in Q3. Yesterday Valley Resource Council filed the map."
        )
        # Reordering "Yesterday" must NOT flag "Yesterday Valley Resource Council" as missing
        reordered = (
            "## Project Background\n"
            "Summary text covers 4 culverts on a 12-month schedule across a 42-acre zone (3x baseline) "
            "starting 30 September 2026 in Q3. Valley Resource Council filed the map yesterday."
        )
        self.assertEqual(vp.diff_facts(before, reordered), ([], []))

        # Mutating single digits, hyphenated numbers, multipliers, day-first dates, and Q3 -> Q4 must all fail
        mutated = (
            "## Project Background\n"
            "Summary text covers 5 culverts on an 18-month schedule across a 52-acre zone (5x baseline) "
            "starting 15 October 2026 in Q4. Valley Resource Council filed the map."
        )
        missing, added = vp.diff_facts(before, mutated)
        for expected_missing in ("4", "12", "42", "3", "30 September 2026", "Q3"):
            self.assertIn(expected_missing, missing)
        for expected_added in ("5", "18", "52", "15 October 2026", "Q4"):
            self.assertIn(expected_added, added)

    def test_utf8_bom_frontmatter_and_cli_error_codes(self):
        with tempfile.TemporaryDirectory() as td:
            bom_doc = Path(td, "bom.md")
            # UTF-8 BOM + YAML frontmatter containing slop word `landscape` + Unicode arrow `→` in body
            bom_doc.write_bytes(
                "\ufeff---\ntitle: Pivotal Landscape Notes\n---\n Crew cleared 4 roads → zero delays.\n".encode("utf-8")
            )
            self.assertEqual(vp.main(["--scan", str(bom_doc)]), 0)

            # Missing file and conflicting flags exit with argparse code 2 (not validation FAIL code 1)
            with self.assertRaises(SystemExit) as missing_exc:
                vp.main(["--scan", str(Path(td, "does-not-exist.md"))])
            self.assertEqual(missing_exc.exception.code, 2)

            with self.assertRaises(SystemExit) as both_exc:
                vp.main(["--scan", str(bom_doc), "--before", str(bom_doc), "--after", str(bom_doc)])
            self.assertEqual(both_exc.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
