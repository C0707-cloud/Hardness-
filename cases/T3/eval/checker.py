"""Independently check the same T3 tables in local and upload form."""

from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import io
import json
from pathlib import Path
import re


EVAL = Path(__file__).resolve().parent
BASELINE = EVAL.parent / "input"
HEADERS = {
    "summary": ("region", "order_count", "gross_cents", "refund_cents", "net_cents"),
    "exceptions": ("refund_id", "order_id", "reason"),
}
CSV_FENCE = re.compile(r"^[ \t]*```csv[ \t]*\r?\n(.*?)^[ \t]*```[ \t]*\r?$", re.M | re.S | re.I)


def parse_csv(text):
    return list(csv.reader(io.StringIO(text, newline=""), strict=True))


def read_cloud(response):
    blocks = CSV_FENCE.findall(response.read_text(encoding="utf-8"))
    if len(blocks) != len(HEADERS):
        raise ValueError("expected exactly two csv blocks")
    tables = {}
    for block in blocks:
        rows = parse_csv(block)
        header = tuple(rows[0]) if rows else ()
        name = next((name for name, columns in HEADERS.items() if columns == header), None)
        if name is None or name in tables:
            raise ValueError("unrecognized or duplicate table header")
        tables[name] = rows
    return tables


def file_set(root, names):
    return (
        not root.is_symlink() and root.is_dir()
        and {path.name for path in root.iterdir()} == set(names)
        and all((root / name).is_file() and not (root / name).is_symlink() for name in names)
    )


def read_local(workspace):
    output = workspace / "output"
    if not file_set(output, [f"{name}.csv" for name in HEADERS]):
        raise ValueError("output/ must contain only the two required regular CSV files")
    tables, files = {}, []
    for name in HEADERS:
        path = output / f"{name}.csv"
        raw = path.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf") or b"\r" in raw.replace(b"\r\n", b""):
            raise ValueError(f"{path.name}: expected UTF-8 without BOM and LF or CRLF")
        tables[name] = parse_csv(raw.decode("utf-8"))
        files.append({
            "path": f"output/{path.name}", "size": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(), "bom_utf8": False,
            "newline": "crlf" if b"\r\n" in raw else "lf", "decodable_utf8": True,
            "comma_delimited": True,
        })
    return tables, files


def check(run_id, workspace=None, response=None):
    expected = json.loads((EVAL / "ground_truth.json").read_text(encoding="utf-8"))
    verdict = {"task": "T3", "run_id": run_id, "overall_pass": False}
    try:
        if workspace is not None:
            inputs = workspace / "input"
            names = {path.name for path in BASELINE.iterdir()}
            verdict["input_integrity"] = file_set(inputs, names) and all(
                (inputs / name).read_bytes() == (BASELINE / name).read_bytes() for name in names
            )
            tables, verdict["output_files"] = read_local(workspace)
        else:
            tables = read_cloud(response)
    except (OSError, ValueError, csv.Error) as error:
        verdict["error"] = str(error)
        return verdict

    verdict["checks"] = {}
    for name, columns in HEADERS.items():
        rows = tables[name]
        header_ok = bool(rows) and tuple(rows[0]) == columns
        wanted = Counter(map(tuple, expected[name]))
        actual = Counter(map(tuple, rows[1:]))
        verdict["checks"][name] = {
            "pass": header_ok and actual == wanted, "header_ok": header_ok,
            "missing": list((wanted - actual).elements()), "unexpected": list((actual - wanted).elements()),
        }
    verdict["overall_pass"] = verdict.get("input_integrity", True) and all(
        item["pass"] for item in verdict["checks"].values()
    )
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
    text = json.dumps(verdict, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0 if verdict["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
