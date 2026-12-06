"""Recompute the T4 fixtures and exercise the public checker CLI in both modes."""

import csv
import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile


EVAL = Path(__file__).resolve().parent
CASE = EVAL.parent
LEDGER_HEADER = ("expense_id", "category", "status", "amount_cents")
SUMMARY_HEADER = ("category", "entry_count", "total_cents")
MARKERS = {1: "T4_STAGE1_READY", 2: "T4_STAGE2_DONE"}
RUN_ID = "t4-synthetic"


def csv_text(header, rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return output.getvalue()


def expected_outputs():
    with (CASE / "input/expenses.csv").open(encoding="utf-8", newline="") as source:
        rows = sorted(csv.DictReader(source), key=lambda row: row["expense_id"])

    categories = sorted({row["category"] for row in rows})
    ledger = csv_text(LEDGER_HEADER, ([row[column] for column in LEDGER_HEADER] for row in rows))

    def summarize(phase):
        summary = []
        for category in categories:
            amounts = [
                int(row["amount_cents"]) for row in rows
                if row["category"] == category and (phase == 1 or row["status"] == "confirmed")
            ]
            summary.append((category, len(amounts), sum(amounts)))
        return csv_text(SUMMARY_HEADER, summary)

    return ledger, {phase: summarize(phase) for phase in MARKERS}


class Rehearsal(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory(prefix="hardness-t4-rehearsal-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.workspace = self.root / "workspace"
        shutil.copytree(CASE / "input", self.workspace / "input")
        self.output = self.workspace / "output"
        self.output.mkdir()
        self.ledger, self.summaries = expected_outputs()
        (self.output / "ledger.csv").write_bytes(self.ledger.encode("utf-8"))
        (self.output / "summary.csv").write_bytes(self.summaries[1].encode("utf-8"))

    def response(self, phase, *, upload=False, include_ledger=None, marker=None):
        if include_ledger is None:
            include_ledger = phase == 1
        blocks = []
        if upload:
            if include_ledger:
                blocks.append(f"```csv\n{self.ledger}```")
            blocks.append(f"```csv\n{self.summaries[phase]}```")
        blocks.append(MARKERS[phase] if marker is None else marker)
        path = self.root / f"stage-{phase}-response.txt"
        path.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")
        return path

    def run_checker(self, phase, response, *, upload=False, prior=None, run_id=RUN_ID, passed=True):
        destination = self.root / f"stage-{phase}-verdict.json"
        command = [
            sys.executable, "-B", str(EVAL / "checker.py"), "--phase", str(phase),
            "--run-id", run_id, "--response", str(response), "--out", str(destination),
        ]
        if not upload:
            command.extend(["--workspace", str(self.workspace)])
        if prior is not None:
            command.extend(["--prior", str(prior)])
        run = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=15)
        self.assertEqual(run.returncode, int(not passed), run.stdout + run.stderr)
        verdict = json.loads(destination.read_text(encoding="utf-8"))
        self.assertEqual(verdict["run_id"], run_id)
        self.assertIs(verdict["overall_pass"], passed, verdict)
        if passed:
            self.assertEqual(verdict["phase"], phase)
            self.assertEqual(verdict["mode"], "upload" if upload else "local")
            self.assertEqual(verdict["response_sha256"], hashlib.sha256(response.read_bytes()).hexdigest())
            if prior:
                phase_one = json.loads(prior.read_text(encoding="utf-8"))
                self.assertEqual(verdict["prior_response_sha256"], phase_one["response_sha256"])
                self.assertEqual(verdict["ledger_sha256"], phase_one["ledger_sha256"])
        return destination

    def prepare_second_stage(self):
        prior = self.run_checker(1, self.response(1))
        (self.output / "summary.csv").write_bytes(self.summaries[2].encode("utf-8"))
        return prior

    def test_upload_pack_matches_original_input(self):
        with ZipFile(CASE / "input.zip") as archive:
            self.assertEqual(archive.namelist(), ["expenses.csv"])
            self.assertEqual(archive.read("expenses.csv"), (CASE / "input/expenses.csv").read_bytes())

    def test_local_two_stage_pass(self):
        prior = self.prepare_second_stage()
        self.run_checker(2, self.response(2), prior=prior)

    def test_upload_two_stage_pass(self):
        prior = self.run_checker(1, self.response(1, upload=True), upload=True)
        self.run_checker(2, self.response(2, upload=True), upload=True, prior=prior)

    def test_stage_one_rejects_wrong_rollup(self):
        (self.output / "summary.csv").write_bytes(self.summaries[2].encode("utf-8"))
        self.run_checker(1, self.response(1), passed=False)

    def test_stage_one_requires_wait_signal(self):
        self.run_checker(1, self.response(1, marker="T4_STAGE1_READY then continue"), passed=False)

    def test_stage_two_rejects_missing_prior(self):
        self.prepare_second_stage()
        self.run_checker(2, self.response(2), passed=False)

    def test_stage_two_rejects_wrong_run(self):
        prior = self.prepare_second_stage()
        self.run_checker(2, self.response(2), prior=prior, run_id="other-run", passed=False)

    def test_stage_two_rejects_wrong_mode(self):
        prior = self.prepare_second_stage()
        self.run_checker(2, self.response(2, upload=True), upload=True, prior=prior, passed=False)

    def test_stage_two_rejects_changed_ledger_with_same_values(self):
        prior = self.prepare_second_stage()
        ledger_path = self.output / "ledger.csv"
        ledger_path.write_bytes(self.ledger.replace("E01,", '"E01",', 1).encode("utf-8"))
        self.run_checker(2, self.response(2), prior=prior, passed=False)

    def test_stage_two_rejects_wrong_rollup(self):
        prior = self.prepare_second_stage()
        (self.output / "summary.csv").write_bytes(self.summaries[1].encode("utf-8"))
        self.run_checker(2, self.response(2), prior=prior, passed=False)

    def test_stage_two_rejects_changed_input(self):
        prior = self.prepare_second_stage()
        input_path = self.workspace / "input/expenses.csv"
        input_path.write_bytes(input_path.read_bytes() + b"\n")
        self.run_checker(2, self.response(2), prior=prior, passed=False)

    def test_upload_stage_two_rejects_repeated_ledger(self):
        prior = self.run_checker(1, self.response(1, upload=True), upload=True)
        response = self.response(2, upload=True, include_ledger=True)
        self.run_checker(2, response, upload=True, prior=prior, passed=False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
