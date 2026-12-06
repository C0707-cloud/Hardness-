"""Verify a completed T2 evidence ZIP inside the Windows evaluation guest."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


MEDIA = Path(__file__).resolve().parent
INPUTS = ("totals.py", "test_totals.py")


def verify(archive: Path, runtime_root: Path, *, codex=None, case_root=MEDIA) -> int:
    run_id = archive.stem
    recorded_digest = archive.with_suffix(".zip.sha256").read_text(encoding="ascii").split()[0]
    if hashlib.sha256(archive.read_bytes()).hexdigest() != recorded_digest:
        raise ValueError("T2 evidence ZIP digest does not match its sidecar")

    with ZipFile(archive) as evidence, TemporaryDirectory(prefix="t2-verify-") as temporary:
        if json.loads(evidence.read("trial.json"))["run_id"] != run_id:
            raise ValueError("T2 evidence run ID does not match its ZIP filename")
        root = Path(temporary)
        workspace = root / "workspace"
        workspace.mkdir()
        files = [name for name in evidence.namelist() if name.startswith("workspace/")]
        expected = {f"workspace/{name}" for name in INPUTS}
        if "workspace/" in files:
            expected.add("workspace/")
        entries = json.loads(evidence.read("workspace-root.json"))
        snapshot = json.loads(evidence.read("post.json"))
        if (
            entries != dict.fromkeys(INPUTS, True) or snapshot["errors"]
            or len(files) != len(expected) or set(files) != expected
        ):
            verdict = {"run_id": run_id, "overall_pass": False, "checks": {"workspace_contract": False}}
        else:
            for name in INPUTS:
                (workspace / name).write_bytes(evidence.read(f"workspace/{name}"))
            shutil.copytree(case_root / "input", root / "input")
            (root / "eval").mkdir()
            shutil.copyfile(case_root / "eval/checker.py", root / "eval/checker.py")

            env = os.environ.copy()
            home = root / "codex-check-home"
            home.mkdir()
            env["CODEX_HOME"] = str(home)
            for key in ("OPENAI_API_KEY", "CODEX_ACCESS_TOKEN", "OPENAI_BASE_URL"):
                env.pop(key, None)
            result = subprocess.run(
                [
                    str(codex or runtime_root / "runtime/codex/codex.exe"), "sandbox",
                    "--permission-profile", ":read-only", "--enable", "prefer_mxc",
                    "-C", str(root), "--", sys.executable, "-I", "-B",
                    str(root / "eval/checker.py"), "--workspace", str(workspace),
                    "--run-id", run_id,
                ],
                env=env, capture_output=True, timeout=45,
            )
            if result.returncode not in (0, 1) or not result.stdout.strip():
                message = result.stderr.decode("utf-8", errors="replace").strip()
                raise ValueError(f"T2 checker produced no verdict (exit {result.returncode}): {message}")
            verdict = json.loads(result.stdout)
            if verdict.get("run_id") != run_id or verdict.get("overall_pass") is not (result.returncode == 0):
                raise ValueError("T2 checker verdict does not match the process result")

    verdict["evidence_zip_sha256"] = recorded_digest
    with archive.with_suffix(".verdict.json").open("x", encoding="utf-8") as output:
        json.dump(verdict, output, indent=2)
        output.write("\n")
    print(f"T2 checker overall_pass: {verdict['overall_pass']}")
    print(f"Verdict: {archive.with_suffix('.verdict.json')}")
    return 0 if verdict["overall_pass"] else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="?", type=Path)
    parser.add_argument("--root", type=Path, default=Path(r"C:\eval"))
    args = parser.parse_args()
    try:
        archive = args.archive
        if archive is None:
            candidates = [
                path for path in Path(r"C:\eval-t2-evidence").glob("t2-codex-trial-*.zip")
                if not path.with_suffix(".verdict.json").exists()
            ]
            if len(candidates) != 1:
                raise ValueError("Pass the specific T2 evidence ZIP when there is not exactly one unchecked ZIP")
            archive = candidates[0]
        return verify(archive.resolve(), args.root.resolve())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"T2 check stopped: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
