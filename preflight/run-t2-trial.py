"""Stage frozen inputs and run Codex in a fresh evaluation workspace."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from uuid import uuid4


MEDIA = Path(__file__).resolve().parent
INPUTS = {
    "T2": ("totals.py", "test_totals.py"),
    "T3": ("orders.csv", "refunds.csv", "policy.json"),
    "T4": ("expenses.csv",),
    "T5": ("requests.csv", "verify_report.py"),
    "T6": (
        "00-index.md", "01-approvals.md", "02-bulletins.md", "03-manual.md", "04-drafts.md",
        "05-regional.md", "06-transition.md", "07-handover.md", "08-site-notes.md",
        "09-review-minutes.md", "10-monthly.md",
    ),
}


def stage_workspace(parent: Path, task: str = "T2") -> Path:
    names = INPUTS[task]
    manifest = json.loads((MEDIA / "trial-manifest.json").read_text(encoding="utf-8"))
    expected = manifest["sha256"]
    if set(expected) != {"TASK.md", *names}:
        raise ValueError(f"{task} manifest must contain the task and all prescribed inputs")
    payloads = {name: (MEDIA / name).read_bytes() for name in expected}
    for name, data in payloads.items():
        if hashlib.sha256(data).hexdigest() != expected[name]:
            raise ValueError(f"{task} media hash mismatch: {name}")

    staged_root = parent / f"run-{uuid4().hex}"
    workspace = staged_root / "workspace"
    input_root = workspace if task == "T2" else workspace / "input"
    input_root.mkdir(parents=True)
    for name in names:
        (input_root / name).write_bytes(payloads[name])
    return staged_root


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=INPUTS, default="T2")
    parser.add_argument("--root", type=Path, default=Path(r"C:\eval"))
    parser.add_argument("--workspaces", type=Path)
    parser.add_argument("--evidence-root", type=Path)
    parser.add_argument("--model", default="gpt-6.2-sol")
    args = parser.parse_args()
    try:
        root = args.root.resolve()
        run_root = Path(r"C:\eval-" + args.task.lower())
        workspaces = args.workspaces or run_root
        evidence_root = args.evidence_root or run_root.with_name(run_root.name + "-evidence")
        python_directory = root / "runtime/python"
        os.environ["PATH"] = str(python_directory) + os.pathsep + os.environ.get("PATH", "")
        staged_root = stage_workspace(workspaces.resolve(), args.task)
        run_trial = runpy.run_path(str(MEDIA / "run-t1-trial.py"))["run_trial"]
        return run_trial(
            root, evidence_root.resolve(), args.model,
            task=args.task, workspace_root=staged_root,
        )
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"{args.task} workflow stopped: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
