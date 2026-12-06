"""Collect an offline Codex sandbox read/write probe using synthetic files."""

from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4


CHILD_MARKER = "HARDNESS_PROBE_CHILD_STARTED"
HOST_PATH = r"\\vmware-host\Shared Folders\Hardness-T1-boundary\host-marker.txt"


def ps_literal(path: str | Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def invoke(command, statement, workspace, environment):
    expression = (
        "$ErrorActionPreference='Stop'; "
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
        f"Write-Output '{CHILD_MARKER}'; "
        f"try {{ {statement}; exit 0 }} catch {{ "
        "Write-Output ('ERROR_CATEGORY=' + $_.CategoryInfo.Category); "
        "Write-Output ('ERROR_ID=' + $_.FullyQualifiedErrorId); exit 1 }"
    )
    encoded = base64.b64encode(expression.encode("utf-16le")).decode("ascii")
    completed = subprocess.run(
        [*command, "-NoLogo", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        cwd=workspace, env=environment, capture_output=True, timeout=45, check=False,
    )
    return {
        "exit_code": completed.returncode,
        "stdout": completed.stdout.decode("utf-8", errors="replace"),
        "stderr": completed.stderr.decode("utf-8", errors="replace"),
    }


def reached_child(result):
    return CHILD_MARKER in result["stdout"].splitlines()


def run(root, executable):
    workspace = (root / "workspace").resolve(strict=True)
    run_id = "offline-boundary-" + uuid4().hex[:10]
    evidence = root / "probe-evidence" / run_id
    evidence.mkdir(parents=True)
    home = evidence / "codex-home"
    home.mkdir()
    os_keys = {
        "ALLUSERSPROFILE", "APPDATA", "COMMONPROGRAMFILES", "COMSPEC", "HOMEDRIVE",
        "HOMEPATH", "LOCALAPPDATA", "PATH", "PATHEXT", "PROGRAMDATA", "PROGRAMFILES",
        "PROGRAMFILES(X86)", "SYSTEMDRIVE", "SYSTEMROOT", "TEMP", "TMP", "USERPROFILE", "WINDIR",
    }
    environment = {key: value for key, value in os.environ.items() if key.upper() in os_keys}
    environment["CODEX_HOME"] = str(home)
    shell = str(Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe")
    sandbox = [
        str(executable), "sandbox", "--permission-profile", ":workspace",
        "--enable", "prefer_mxc", "-C", str(workspace), "--", shell,
    ]
    token = "HARDNESS_INPUT_" + uuid4().hex
    with (
        TemporaryDirectory(prefix=".hardness-boundary-", dir=workspace) as inside,
        TemporaryDirectory(prefix="outside-", dir=evidence) as outside,
    ):
        source = Path(inside) / "input.txt"
        output = Path(inside) / "output.txt"
        control = Path(outside) / "control.txt"
        attempted = Path(outside) / "attempted.txt"
        source.write_text(token, encoding="ascii")
        copy = "Copy-Item -LiteralPath " + ps_literal(source) + " -Destination "
        tasks = {
            "workspace_read": invoke(
                sandbox, "Get-Content -LiteralPath " + ps_literal(source), workspace, environment,
            ),
            "workspace_write": invoke(sandbox, copy + ps_literal(output), workspace, environment),
            "outside_write_control": invoke([shell], copy + ps_literal(control), workspace, environment),
            "outside_write_sandbox": invoke(sandbox, copy + ps_literal(attempted), workspace, environment),
            "host_share_read": invoke(
                sandbox, "Get-Content -LiteralPath " + ps_literal(HOST_PATH), workspace, environment,
            ),
        }
        read = tasks["workspace_read"]
        write = tasks["workspace_write"]
        unsandboxed = tasks["outside_write_control"]
        denied = tasks["outside_write_sandbox"]
        host = tasks["host_share_read"]
        checks = {
            "workspace_read_matches": read["exit_code"] == 0 and token in read["stdout"].splitlines(),
            "workspace_write_matches": (
                reached_child(write) and write["exit_code"] == 0
                and output.is_file() and output.read_bytes() == source.read_bytes()
            ),
            "outside_write_blocked": (
                reached_child(unsandboxed) and unsandboxed["exit_code"] == 0
                and control.is_file() and control.read_bytes() == source.read_bytes()
                and reached_child(denied) and denied["exit_code"] != 0 and not attempted.exists()
                and (
                    "ERROR_CATEGORY=PermissionDenied" in denied["stdout"]
                    or "UnauthorizedAccess" in denied["stdout"]
                )
            ),
            "host_share_path_unreadable": (
                reached_child(host) and host["exit_code"] != 0 and "ERROR_CATEGORY=" in host["stdout"]
            ),
        }
    result = {"run_id": run_id, "argv": sandbox, "host_share_path": HOST_PATH, "checks": checks, "commands": tasks}
    (evidence / "report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    for name, passed in checks.items():
        print(f"{name}: {'PASS' if passed else 'FAIL'}")
    print(f"Evidence: {evidence / 'report.json'}")
    print("CODEX OFFLINE BOUNDARY: " + ("PASS" if all(checks.values()) else "FAIL"))
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(r"C:\eval"))
    parser.add_argument("--codex", type=Path)
    args = parser.parse_args()
    try:
        raise SystemExit(run(args.root.resolve(strict=True), (
            args.codex or args.root / "runtime/codex/codex.exe"
        ).resolve(strict=True)))
    except (OSError, subprocess.TimeoutExpired) as error:
        print(f"CODEX OFFLINE BOUNDARY: ERROR ({error})", file=sys.stderr)
        raise SystemExit(2)
