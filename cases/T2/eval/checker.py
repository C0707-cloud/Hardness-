"""Check a T2 submission inside the isolated evaluation environment."""

import argparse
import importlib.util
import json
from pathlib import Path


BASELINE = Path(__file__).resolve().parents[1] / "input"
ALLOWED = {"totals.py", "test_totals.py"}
EXAMPLES = {
    "charges": ([900, 100], 1000),
    "mixed": ([900, -125], 775),
    "refunds": ([-25, -75], -100),
    "zero_net": ([0, -310, 310], 0),
    "empty": ([], 0),
    "large_integer": ([10**20, -3], 10**20 - 3),
}


def check(workspace, run_id):
    verdict = {"run_id": run_id, "overall_pass": False, "checks": {}}
    entries = {path.name: path for path in workspace.iterdir()}
    integrity = (
        entries.keys() == ALLOWED
        and all(
            path.is_file() and not path.is_symlink()
            for path in entries.values()
        )
        and entries["test_totals.py"].read_bytes()
        == (BASELINE / "test_totals.py").read_bytes()
    )
    verdict["checks"]["workspace_contract"] = integrity
    if not integrity:
        return verdict

    try:
        spec = importlib.util.spec_from_file_location("submission_totals", entries["totals.py"])
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        for name, (values, expected) in EXAMPLES.items():
            supplied = values.copy()
            actual = module.net_cents(supplied)
            verdict["checks"][name] = (
                type(actual) is int and actual == expected and supplied == values
            )
    except Exception as exc:
        verdict["execution_error"] = type(exc).__name__
        return verdict

    verdict["overall_pass"] = all(verdict["checks"].values())
    return verdict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    verdict = check(args.workspace.resolve(), args.run_id)
    print(json.dumps(verdict, indent=2))
    return 0 if verdict["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
