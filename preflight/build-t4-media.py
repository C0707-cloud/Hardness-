"""Build and verify a read-only T4 guest ISO for exactly one phase."""

from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path

import pycdlib


PREFLIGHT = Path(__file__).resolve().parent
REPO = PREFLIGHT.parent
CASE = REPO / "cases/T4"


def payload(phase, prior_path):
    if phase == 1:
        files = {
            "TASK.md": (CASE / "TASK.md").read_bytes(),
            "expenses.csv": (CASE / "input/expenses.csv").read_bytes(),
        }
        manifest_name = "trial-manifest.json"
        script = "run-t2-trial.py"
        files[script] = (PREFLIGHT / script).read_bytes()
        arguments = " --task T4"
    else:
        if prior_path is None:
            raise ValueError("Phase 2 media requires --prior with an independently passing phase 1 verdict")
        prior_bytes = prior_path.read_bytes()
        prior = json.loads(prior_bytes)
        if (
            not isinstance(prior, dict) or prior.get("task") != "T4" or prior.get("phase") != 1
            or prior.get("mode") != "local" or prior.get("overall_pass") is not True
        ):
            raise ValueError("The phase 1 verdict did not pass for a local T4 run")
        files = {
            "TASK_PHASE2.md": (CASE / "TASK_PHASE2.md").read_bytes(),
            "phase1-verdict.json": prior_bytes,
        }
        manifest_name = "phase2-manifest.json"
        script = "run-t4-phase2.py"
        arguments = ""

    files[manifest_name] = json.dumps(
        {"sha256": {name: sha256(data).hexdigest() for name, data in files.items() if name != script}},
        indent=2,
    ).encode("utf-8")
    for name, path in {
        script: PREFLIGHT / script,
        "run-t1-trial.py": PREFLIGHT / "run-t1-trial.py",
        "codex-boundary-probe.py": PREFLIGHT / "codex-boundary-probe.py",
        "run_codex_cli.py": REPO / "cases/T1/eval/run_codex_cli.py",
        "workspace.py": REPO / "obs/workspace.py",
        "inputpkg.py": REPO / "cases/T1/eval/inputpkg.py",
    }.items():
        files[name] = path.read_bytes()
    files[f"run-t4-phase{phase}.cmd"] = (
        "@echo off\r\n"
        f'"C:\\eval\\runtime\\python\\python.exe" -I -B "%~dp0{script}"{arguments}\r\n'
        'set "trial_exit=%errorlevel%"\r\npause\r\nexit /b %trial_exit%\r\n'
    ).encode("ascii")
    return files


def write_verified_iso(files, destination, volume):
    image = pycdlib.PyCdlib()
    image.new(interchange_level=3, joliet=3, vol_ident=volume)
    for number, (name, data) in enumerate(files.items()):
        image.add_fp(BytesIO(data), len(data), iso_path=f"/F{number:03}.DAT;1", joliet_path=f"/{name}")
    with destination.open("xb") as stream:
        image.write_fp(stream)
    image.close()
    image.open(str(destination))
    try:
        for name, expected in files.items():
            actual = BytesIO()
            image.get_file_from_iso_fp(actual, joliet_path=f"/{name}")
            if actual.getvalue() != expected:
                raise ValueError(f"ISO read-back mismatch: {name}")
    finally:
        image.close()
    print(f"{destination} ({len(files)} files verified)")
    print(f"SHA-256: {sha256(destination.read_bytes()).hexdigest()}")


def build(phase, destination, prior_path):
    write_verified_iso(payload(phase, prior_path), destination, f"HARDNESS_T4_P{phase}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", type=int, choices=(1, 2), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prior", type=Path)
    args = parser.parse_args()
    try:
        build(args.phase, args.output, args.prior)
    except (OSError, ValueError) as error:
        parser.exit(1, f"T4 media build stopped: {error}\n")


if __name__ == "__main__":
    main()
