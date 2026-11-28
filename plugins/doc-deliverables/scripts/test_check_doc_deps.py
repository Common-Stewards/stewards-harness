#!/usr/bin/env python3
"""Tests for check_doc_deps.py (including Windows Store python/python3 stub detection)."""
import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import check_doc_deps as deps  # noqa: E402


class CheckDocDepsTests(unittest.TestCase):
    def test_detects_windows_store_stubs(self):
        self.assertTrue(deps.is_windows_store_stub(r"C:\Users\example\AppData\Local\Microsoft\WindowsApps\python3.exe"))
        self.assertTrue(deps.is_windows_store_stub("C:/Users/example/AppData/Local/Microsoft/WindowsApps/python.exe"))
        self.assertFalse(deps.is_windows_store_stub(r"C:\Python313\python.exe"))

    def test_python3_stub_warns_while_real_python_passes(self):
        fake_which = lambda cmd: {
            "python": r"C:\Python313\python.exe",
            "python3": r"C:\Users\example\AppData\Local\Microsoft\WindowsApps\python3.exe",
        }.get(cmd)
        res = deps.check_python_stubs(
            which_fn=fake_which,
            executable=r"C:\Python313\python.exe",
            version_info=(3, 13, 15),
            platform_name="nt",
        )
        self.assertEqual(res["fails"], [])
        self.assertEqual(len(res["warns"]), 1)
        self.assertIn("python3", res["warns"][0])

    def test_python_stub_fails(self):
        fake_which = lambda cmd: {
            "python": r"C:\Users\example\AppData\Local\Microsoft\WindowsApps\python.exe",
        }.get(cmd)
        res = deps.check_python_stubs(
            which_fn=fake_which,
            executable=r"C:\Users\example\AppData\Local\Microsoft\WindowsApps\python.exe",
            version_info=(3, 13, 0),
            platform_name="nt",
        )
        self.assertGreaterEqual(len(res["fails"]), 1)

    def test_cli_json_output_is_valid(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = deps.main(["--json"])
        payload = json.loads(buf.getvalue())
        self.assertIn("python", payload)
        self.assertIn("dependencies", payload)
        self.assertEqual(code, payload["exit_code"])


if __name__ == "__main__":
    unittest.main()
