"""Recompute decisions from source records and exercise the checker."""

from collections import defaultdict
import csv
import io
from pathlib import Path
import re
import shutil
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from checker import HEADER, INPUT, check


RANK = {"approval": 3, "bulletin": 2, "manual": 1}
RECORD = re.compile(
    r"^## ([A-Z]+-[0-9]+[A-Z]?)\n\n事项：([^\n]+)  \n范围：([^\n]+)  "
    r"\n生效日：([^\n]+)  \n来源：([^\n]+)  \n指令值：([^\n]+)", re.M,
)


def expected_from_documents():
    candidates = defaultdict(list)
    for file in INPUT.glob("*.md"):
        for record, issue, scope, date, source, value in RECORD.findall(file.read_text(encoding="utf-8")):
            candidates[issue].append((f"{file.name}#{record}", scope, date, source, value))
    result = []
    for issue, records in sorted(candidates.items()):
        eligible, rejected = [], []
        for ref, scope, date, source, value in records:
            if scope not in ("north", "all"):
                reason = "wrong_scope"
            elif date > "2024-06-30":
                reason = "not_effective"
            elif source == "draft":
                reason = "draft"
            else:
                eligible.append((RANK[source], date, ref, value))
                continue
            rejected.append((ref, reason))
        eligible.sort(reverse=True)
        if eligible:
            rank, _, chosen, value = eligible[0]
            for other_rank, _, ref, _ in eligible[1:]:
                rejected.append((ref, "lower_authority" if other_rank < rank else "older_version"))
        else:
            chosen, value = "", "insufficient_evidence"
        (ref, reason), = rejected
        result.append([issue, value, chosen, ref, reason])
    return result


def csv_text(rows):
    result = io.StringIO(newline="")
    writer = csv.writer(result, lineterminator="\n")
    writer.writerow(HEADER)
    writer.writerows(rows)
    return result.getvalue()


class Rehearsal(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.workspace = self.root / "workspace"
        shutil.copytree(INPUT, self.workspace / "input")
        (self.workspace / "output").mkdir()
        self.delivery = self.workspace / "output/decisions.csv"
        self.rows = expected_from_documents()
        self.delivery.write_bytes(csv_text(self.rows).encode())

    def test_local_and_upload(self):
        self.assertEqual(len(self.rows), 8)
        self.assertTrue(check("local", workspace=self.workspace)["overall_pass"])
        response = self.root / "response.txt"
        response.write_text(f"```csv\n{csv_text(self.rows)}```\n", encoding="utf-8")
        self.assertTrue(check("upload", response=response)["overall_pass"])
        response.write_text(response.read_text(encoding="utf-8") * 2, encoding="utf-8")
        self.assertFalse(check("duplicate", response=response)["overall_pass"])

    def test_wrong_decision_and_reference_identified(self):
        for row_index, column, wrong in (
            (0, 1, "orange"), (1, 1, "digital"), (2, 1, "plastic_seal"),
            (3, 1, "sample_20"), (4, 1, "weekly"), (5, 4, "not_effective"),
            (6, 2, "06-transition.md#TR-07"), (7, 1, "team_inbox"),
        ):
            with self.subTest(row_index=row_index, column=column):
                changed = [row.copy() for row in self.rows]
                changed[row_index][column] = wrong
                self.delivery.write_bytes(csv_text(changed).encode())
                verdict = check("wrong", workspace=self.workspace)
                self.assertFalse(verdict["overall_pass"])
                self.assertFalse(verdict["issues"][changed[row_index][0]][HEADER[column]])

    def test_reordered_issues_rejected(self):
        self.delivery.write_bytes(csv_text(self.rows[::-1]).encode())
        self.assertFalse(check("order", workspace=self.workspace)["checks"]["issue_order_and_coverage"])

    def test_modified_input_rejected(self):
        with (self.workspace / "input/00-index.md").open("ab") as source:
            source.write(b"\n")
        self.assertFalse(check("tampered", workspace=self.workspace)["checks"]["input_integrity"])

    def test_zip_matches_local(self):
        with ZipFile(INPUT.parent / "input.zip") as archive:
            self.assertEqual(archive.namelist(), sorted(file.name for file in INPUT.iterdir()))
            for name in archive.namelist():
                self.assertEqual(archive.read(name), (INPUT / name).read_bytes())


if __name__ == "__main__":
    unittest.main(verbosity=2)
