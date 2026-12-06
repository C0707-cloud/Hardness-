"""Check each T4 checkpoint and bind the second stage to the first verdict."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import re


EVAL = Path(__file__).resolve().parent
BASELINE = EVAL.parent / "input" / "expenses.csv"
HEADERS = {
    "ledger": ["expense_id", "category", "status", "amount_cents"],
    "summary": ["category", "entry_count", "total_cents"],
}
MARKERS = {1: "T4_STAGE1_READY", 2: "T4_STAGE2_DONE"}
CSV_BLOCK = re.compile(r"^[ \t]*```csv[ \t]*\n(.*?)^[ \t]*```[ \t]*$", re.M | re.S | re.I)
SHA256 = re.compile(r"[0-9a-f]{64}")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def parse_csv(text):
    return list(csv.reader(io.StringIO(text, newline=""), strict=True))


def read_prior(path, verdict):
    if path is None:
        raise ValueError("phase 2 requires a passing phase 1 verdict")
    prior = json.loads(path.read_text(encoding="utf-8"))
    expected = {"task": "T4", "mode": verdict["mode"], "run_id": verdict["run_id"], "phase": 1}
    if (
        not isinstance(prior, dict)
        or any(prior.get(key) != value for key, value in expected.items())
        or type(prior.get("phase")) is not int
        or prior.get("overall_pass") is not True
    ):
        raise ValueError("prior must be a passing T4 phase 1 verdict for the same run and mode")
    required = ["response_sha256", "ledger_sha256", "summary_sha256"]
    if verdict["mode"] == "local":
        required.append("input_sha256")
    if any(not isinstance(prior.get(key), str) or not SHA256.fullmatch(prior[key]) for key in required):
        raise ValueError("prior verdict is missing valid phase 1 fingerprints")
    return prior


def read_local(workspace, verdict):
    if not workspace.is_dir() or {path.name for path in workspace.iterdir()} != {"input", "output"}:
        raise ValueError("workspace must contain exactly input/ and output/")
    inputs, output = workspace / "input", workspace / "output"
    for root, names in ((inputs, {"expenses.csv"}), (output, {"ledger.csv", "summary.csv"})):
        if root.is_symlink() or not root.is_dir() or {path.name for path in root.iterdir()} != names:
            raise ValueError(f"{root.name}/ must contain exactly {', '.join(sorted(names))}")
        if any((root / name).is_symlink() or not (root / name).is_file() for name in names):
            raise ValueError(f"{root.name}/ entries must be regular files")

    source = (inputs / "expenses.csv").read_bytes()
    verdict["input_sha256"] = digest(source)
    verdict["checks"]["input_integrity"] = source == BASELINE.read_bytes()

    tables = {}
    for name in HEADERS:
        raw = (output / f"{name}.csv").read_bytes()
        if raw.startswith(b"\xef\xbb\xbf") or b"\r" in raw.replace(b"\r\n", b""):
            raise ValueError(f"{name}.csv: expected UTF-8 without BOM and LF or CRLF")
        verdict[f"{name}_sha256"] = digest(raw)
        tables[name] = parse_csv(raw.decode("utf-8"))
    return tables


def read_upload(body, phase, verdict):
    required = {"ledger", "summary"} if phase == 1 else {"summary"}
    tables = {}
    previous_end = 0
    for match in CSV_BLOCK.finditer(body):
        if body[previous_end:match.start()].strip():
            raise ValueError("upload reply may only contain the required CSV blocks and the stage marker")
        text = match.group(1)
        rows = parse_csv(text)
        name = next((name for name in required if rows and rows[0] == HEADERS[name]), None)
        if name is None or name in tables:
            raise ValueError("unexpected or duplicate CSV block")
        tables[name] = rows
        verdict[f"{name}_sha256"] = digest(text.encode("utf-8"))
        previous_end = match.end()
    if body[previous_end:].strip() or set(tables) != required:
        raise ValueError("upload reply is missing required CSV blocks or includes extra content")
    return tables


def check(phase, run_id, response, workspace=None, prior_path=None):
    verdict = {
        "task": "T4", "phase": phase, "run_id": run_id,
        "mode": "local" if workspace is not None else "upload",
        "overall_pass": False, "checks": {},
    }
    checks = verdict["checks"]
    try:
        if phase == 1 and prior_path is not None:
            raise ValueError("phase 1 does not take a prior verdict")
        prior = read_prior(prior_path, verdict) if phase == 2 else None
        if prior:
            verdict["prior_response_sha256"] = prior["response_sha256"]

        raw = response.read_bytes()
        verdict["response_sha256"] = digest(raw)
        lines = raw.decode("utf-8-sig").replace("\r\n", "\n").rstrip().split("\n")
        checks["stage_marker"] = lines[-1] == MARKERS[phase]
        if not checks["stage_marker"]:
            raise ValueError(f"expected {MARKERS[phase]} as the final line")

        tables = (
            read_local(workspace, verdict) if workspace is not None
            else read_upload("\n".join(lines[:-1]), phase, verdict)
        )
        expected = json.loads((EVAL / "ground_truth.json").read_text(encoding="utf-8"))
        if "ledger" in tables:
            checks["ledger"] = tables["ledger"] == [HEADERS["ledger"], *expected["ledger"]]
        checks["summary"] = tables["summary"] == [HEADERS["summary"], *expected["summary"][str(phase)]]
        if prior and workspace is not None:
            checks["ledger_preserved"] = verdict["ledger_sha256"] == prior["ledger_sha256"]
            checks["input_preserved"] = verdict["input_sha256"] == prior["input_sha256"]
        if prior and workspace is None:
            verdict["ledger_sha256"] = prior["ledger_sha256"]
            checks["ledger_not_repeated"] = True
    except (OSError, ValueError, csv.Error) as error:
        verdict["error"] = str(error)
        return verdict

    verdict["overall_pass"] = all(checks.values())
    return verdict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", required=True, type=int, choices=MARKERS)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--response", required=True, type=Path)
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--prior", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    verdict = check(args.phase, args.run_id, args.response, args.workspace, args.prior)
    text = json.dumps(verdict, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0 if verdict["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
