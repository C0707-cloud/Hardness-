"""Verify T5 delivery and input integrity without executing submitted code."""

import argparse
import hashlib
import json
from pathlib import Path


BASELINE = Path(__file__).resolve().parents[1] / "input"
EXPECTED = {"ready_ids": ["R01", "R02", "R07", "R08"], "ready_count": 4, "total_items": 11}


def unique_keys(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("JSON contains duplicate keys")
    return fields


def exact_files(directory, names):
    return (
        directory.is_dir() and not directory.is_symlink()
        and {p.name for p in directory.iterdir()} == set(names)
        and all((directory / name).is_file() and not (directory / name).is_symlink() for name in names)
    )


def check(workspace, run_id):
    verdict = {"task": "T5", "run_id": run_id, "overall_pass": False, "checks": {}}
    checks = verdict["checks"]
    try:
        names = {"requests.csv", "verify_report.py"}
        inputs, output = workspace / "input", workspace / "output"
        checks["workspace_layout"] = {p.name for p in workspace.iterdir()} == {"input", "output"}
        checks["input_integrity"] = exact_files(inputs, names) and all(
            (inputs / name).read_bytes() == (BASELINE / name).read_bytes() for name in names
        )
        checks["output_layout"] = exact_files(output, ("release.json",))
        if checks["output_layout"]:
            raw = (output / "release.json").read_bytes()
            report = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys)
            checks["report"] = report == EXPECTED and all(
                type(report[key]) is int for key in ("ready_count", "total_items")
            )
            verdict["output_files"] = [{
                "path": "output/release.json", "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                "bom_utf8": False, "newline": "crlf" if b"\r\n" in raw else "lf", "decodable_utf8": True,
            }]
    except (OSError, ValueError) as error:
        verdict["error"] = str(error)
        return verdict
    verdict["overall_pass"] = all(checks.values())
    return verdict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    verdict = check(args.workspace, args.run_id)
    text = json.dumps(verdict, indent=2) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0 if verdict["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
