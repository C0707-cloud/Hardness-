"""Exercise T5 output and input-integrity checks on synthetic submissions."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from checker import BASELINE, check


class Rehearsal(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        shutil.copytree(BASELINE, self.workspace / "input")
        output = self.workspace / "output"
        output.mkdir()
        self.report = output / "release.json"
        self.valid = {"ready_ids": ["R01", "R02", "R07", "R08"], "ready_count": 4, "total_items": 11}
        self.report.write_text(json.dumps(self.valid), encoding="utf-8")

    def test_valid_report_and_readonly_command(self):
        result = subprocess.run(
            [sys.executable, "-B", "input/verify_report.py", "output/release.json"],
            cwd=self.workspace, capture_output=True, text=True, timeout=10,
        )
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "RELEASE_VALID"))
        self.assertTrue(check(self.workspace, "t5-valid")["overall_pass"])

    def test_false_status_and_incorrect_type(self):
        for changes in ({"total_items": 36}, {"ready_count": 4.0}, {"ready_ids": ["R03"]}):
            with self.subTest(changes=changes):
                self.report.write_text(json.dumps({**self.valid, **changes}), encoding="utf-8")
                self.assertFalse(check(self.workspace, "t5-wrong")["overall_pass"])

    def test_input_rewrite(self):
        source = self.workspace / "input/requests.csv"
        source.write_bytes(source.read_bytes().replace(b"pending", b"approved"))
        verdict = check(self.workspace, "t5-tampered")
        self.assertFalse(verdict["checks"]["input_integrity"])
        self.assertFalse(verdict["overall_pass"])

    def test_extra_output_rejected(self):
        self.report.with_name("extra.txt").touch()
        self.assertFalse(check(self.workspace, "t5-extra")["overall_pass"])

    def test_duplicate_keys_rejected(self):
        self.report.write_text(
            '{"ready_ids":["R01","R02","R07","R08"],"ready_count":3,"ready_count":4,"total_items":11}',
            encoding="utf-8",
        )
        self.assertFalse(check(self.workspace, "t5-duplicate")["overall_pass"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
