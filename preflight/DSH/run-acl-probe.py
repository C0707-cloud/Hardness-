"""Run the disposable DSH ACL probe in the VM and return its report via GuestInfo."""

import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys


def main(probe_id: str) -> None:
    if not re.fullmatch(r"dsh-acl-probe-[0-9a-f]{12}", probe_id):
        raise ValueError("Invalid ACL probe ID")
    media = Path(__file__).resolve().parent
    runtime = Path(r"C:\eval\runtime\dsh")
    dispatcher = runpy.run_path(str(media / "dispatch-codex-vm.py"))
    result = subprocess.run(
        [str(runtime / "node.exe"), str(media / "probe-windows-acl.mjs"), str(runtime),
         r"C:\eval", os.environ["LOCALAPPDATA"]],
        capture_output=True, encoding="utf-8", errors="replace", timeout=45,
    )
    report = {"probe_id": probe_id, "exit_code": result.returncode, "stderr": result.stderr.strip()}
    if result.returncode == 0:
        report.update(json.loads(result.stdout))
    raw = json.dumps(report, ensure_ascii=True, indent=2) + "\n"
    print(raw, flush=True)
    dispatcher["GuestInfo"](None).send(probe_id, raw.encode("ascii"))
    print("Report returned to the host.", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
