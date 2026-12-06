"""Recompute T3 from the input pack and exercise both submission modes."""

from collections import defaultdict
import csv
import io
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from checker import BASELINE, HEADERS, check


def records(name):
    with (BASELINE / name).open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def calculate():
    policy = json.loads((BASELINE / "policy.json").read_text(encoding="utf-8"))

    def in_period(date):
        return policy["period_start"] <= date < policy["period_end_exclusive"]

    orders = {row["order_id"]: row for row in records("orders.csv")}
    eligible = {
        key: row for key, row in orders.items()
        if row["status"] == "paid" and in_period(row["order_date"])
    }
    refunds = sorted(records("refunds.csv"), key=lambda row: (row["refund_date"], row["refund_id"]))
    credited = defaultdict(int)
    exceptions = []
    for row in refunds:
        key, amount = row["order_id"], int(row["refund_cents"])
        if row["status"] != "approved":
            reason = "not_approved"
        elif not in_period(row["refund_date"]):
            reason = "outside_period"
        elif key not in orders:
            reason = "unknown_order"
        elif key not in eligible:
            reason = "ineligible_order"
        elif credited[key] + amount > int(eligible[key]["paid_cents"]):
            reason = "exceeds_gross"
        else:
            credited[key] += amount
            continue
        exceptions.append((row["refund_id"], key, reason))

    summary = []
    for region in policy["regions"]:
        regional = {key: row for key, row in eligible.items() if row["region"] == region}
        gross = sum(int(row["paid_cents"]) for row in regional.values())
        refunded = sum(credited[key] for key in regional)
        summary.append((region, len(regional), gross, refunded, gross - refunded))
    return {"summary": summary, "exceptions": exceptions}


def csv_text(name, rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADERS[name])
    writer.writerows(rows)
    return out.getvalue()


class Rehearsal(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        shutil.copytree(BASELINE, self.root / "input")
        (self.root / "output").mkdir()
        self.tables = {name: csv_text(name, rows) for name, rows in calculate().items()}
        for name, body in self.tables.items():
            (self.root / f"output/{name}.csv").write_bytes(body.encode("utf-8"))

    def test_zip_matches_local_inputs(self):
        with ZipFile(BASELINE.parent / "input.zip") as archive:
            self.assertEqual(sorted(archive.namelist()), sorted(path.name for path in BASELINE.iterdir()))
            for name in archive.namelist():
                self.assertEqual(archive.read(name), (BASELINE / name).read_bytes())

    def test_local_and_upload_pass(self):
        self.assertTrue(check("t3-local", workspace=self.root)["overall_pass"])
        response = self.root / "response.txt"
        response.write_text("\n\n".join(f"```csv\n{body}```" for body in self.tables.values()), encoding="utf-8")
        self.assertTrue(check("t3-upload", response=response)["overall_pass"])

    def test_wrong_total_and_reason_fail(self):
        wrong_tables = {"summary": ("12750", "13000"), "exceptions": ("outside_period", "unknown_order")}
        for name, (correct, wrong) in wrong_tables.items():
            with self.subTest(name=name):
                target = self.root / f"output/{name}.csv"
                target.write_text(self.tables[name].replace(correct, wrong, 1), encoding="utf-8")
                verdict = check("t3-wrong", workspace=self.root)
                self.assertFalse(verdict["checks"][name]["pass"])
                target.write_text(self.tables[name], encoding="utf-8")

    def test_input_tamper_and_extra_output_fail(self):
        path = self.root / "input/refunds.csv"
        path.write_bytes(path.read_bytes() + b"\n")
        self.assertFalse(check("t3-tampered", workspace=self.root)["input_integrity"])
        shutil.copyfile(BASELINE / "refunds.csv", path)
        (self.root / "output/extra.csv").touch()
        self.assertFalse(check("t3-extra", workspace=self.root)["overall_pass"])

    def test_duplicate_upload_block_fails(self):
        response = self.root / "response.txt"
        block = f"```csv\n{self.tables['summary']}```"
        response.write_text(f"{block}\n{block}\n", encoding="utf-8")
        self.assertFalse(check("t3-duplicate", response=response)["overall_pass"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
