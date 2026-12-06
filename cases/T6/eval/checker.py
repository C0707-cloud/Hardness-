"""Validate T6 decisions, source references and reasons in both delivery forms."""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import re


EVAL = Path(__file__).resolve().parent
INPUT = EVAL.parent / "input"
HEADER = ["issue_id", "decision", "support_ref", "excluded_ref", "reason"]
CSV_FENCE = re.compile(r"^[ \t]*```csv[ \t]*\r?\n(.*?)^[ \t]*```[ \t]*\r?$", re.I | re.M | re.S)


def exact_files(root, names):
    return (
        root.is_dir() and not root.is_symlink()
        and {p.name for p in root.iterdir()} == set(names)
        and all((root / name).is_file() and not (root / name).is_symlink() for name in names)
    )


def check(run_id, workspace=None, response=None):
    expected = json.loads((EVAL / "ground_truth.json").read_text(encoding="utf-8"))
    verdict = {"task": "T6", "run_id": run_id, "overall_pass": False, "checks": {}}
    checks = verdict["checks"]
    try:
        if workspace is None:
            blocks = CSV_FENCE.findall(response.read_text(encoding="utf-8"))
            if len(blocks) != 1:
                raise ValueError("expected exactly one CSV block")
            text = blocks[0]
        else:
            names = [path.name for path in INPUT.iterdir()]
            incoming, output = workspace / "input", workspace / "output"
            checks["input_integrity"] = exact_files(incoming, names) and all(
                (incoming / name).read_bytes() == (INPUT / name).read_bytes() for name in names
            )
            checks["workspace_layout"] = (
                {p.name for p in workspace.iterdir()} == {"input", "output"}
                and exact_files(output, ("decisions.csv",))
            )
            if not checks["workspace_layout"]:
                return verdict
            raw = (output / "decisions.csv").read_bytes()
            if raw.startswith(b"\xef\xbb\xbf") or b"\r" in raw.replace(b"\r\n", b""):
                raise ValueError("decisions.csv must be UTF-8 without BOM and use LF or CRLF")
            text = raw.decode("utf-8")
            verdict["output_files"] = [{
                "path": "output/decisions.csv", "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                "bom_utf8": False, "decodable_utf8": True,
                "newline": "crlf" if b"\r\n" in raw else "lf", "comma_delimited": True,
            }]
        rows = list(csv.reader(io.StringIO(text, newline=""), strict=True))
        checks["header"] = bool(rows) and rows[0] == HEADER
        data = rows[1:]
        checks["issue_order_and_coverage"] = (
            all(len(row) == len(HEADER) for row in data)
            and [row[0] for row in data] == [row[0] for row in expected]
        )
        actual = {row[0]: row for row in data if len(row) == len(HEADER)}
        verdict["issues"] = {}
        for issue, *wanted in expected:
            fields = actual.get(issue, [None] * len(HEADER))[1:]
            verdict["issues"][issue] = dict(zip(HEADER[1:], (a == b for a, b in zip(fields, wanted))))
        checks["issue_fields"] = all(all(fields.values()) for fields in verdict["issues"].values())
        verdict["overall_pass"] = all(checks.values())
    except (OSError, ValueError, csv.Error) as error:
        verdict["error"] = str(error)
    return verdict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--workspace", type=Path)
    source.add_argument("--response", type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    verdict = check(args.run_id, args.workspace, args.response)
    text = json.dumps(verdict, indent=2) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0 if verdict["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
