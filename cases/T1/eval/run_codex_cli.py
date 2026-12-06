"""Capture one authorized Codex CLI run in an existing T1 workspace."""

from __future__ import annotations

import argparse
import json
import queue
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path


VISIBLE_TOOLS = {"command_execution", "file_change", "mcp_tool_call", "web_search"}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _read_stdout(stream, records):
    for line in stream:
        records.put((_now(), line))
    records.put(None)


def _tool_id(line):
    try:
        event = json.loads(line)
    except (UnicodeDecodeError, ValueError):
        return None
    if not isinstance(event, dict) or event.get("type") not in ("item.started", "item.completed"):
        return None
    item = event.get("item")
    if isinstance(item, dict) and item.get("type") in VISIBLE_TOOLS:
        identifier = item.get("id")
        if isinstance(identifier, str) and identifier:
            return identifier
    return None


def _stop_tree(process):
    result = subprocess.run(
        ["taskkill.exe", "/PID", str(process.pid), "/T", "/F"],
        capture_output=True, timeout=10, check=False,
    )
    if result.returncode != 0 and process.poll() is None:
        process.kill()
        raise RuntimeError("could not confirm termination of the Codex process tree")


def capture(
    command, workspace, prompt, evidence, seconds=25 * 60, tool_budget=100,
    *, env=None, stream_name="codex", tool_id=_tool_id,
):
    if evidence.is_relative_to(workspace) or workspace.is_relative_to(evidence):
        raise ValueError("use separate workspace and raw evidence directories")
    if any(evidence.iterdir()):
        raise ValueError("use an empty raw evidence directory")

    start = _now()
    deadline = time.monotonic() + seconds
    stamps, calls = [], set()
    reason, stop_at, failure, process = None, None, None, None
    with (
        prompt.open("rb") as task,
        (evidence / f"{stream_name}-cli.jsonl").open("xb") as output,
        (evidence / f"{stream_name}-stderr.txt").open("xb") as stderr,
    ):
        try:
            process = subprocess.Popen(
                command, cwd=workspace, stdin=task, stdout=subprocess.PIPE, stderr=stderr, env=env,
            )
            with process.stdout:
                records = queue.Queue()
                threading.Thread(target=_read_stdout, args=(process.stdout, records), daemon=True).start()
                while True:
                    if reason is None and process.poll() is None:
                        if time.monotonic() >= deadline:
                            reason = "timeout"
                        elif len(calls) >= tool_budget:
                            reason = "budget"
                        if reason:
                            stop_at = _now()
                            _stop_tree(process)
                            deadline = time.monotonic() + 10
                    try:
                        record = records.get(timeout=max(0.05, deadline - time.monotonic()))
                    except queue.Empty:
                        if reason:
                            raise RuntimeError("stdout stayed open after stopping Codex")
                        if process.poll() is not None:
                            raise RuntimeError("stdout stayed open after Codex exited")
                        continue
                    if record is None:
                        wait_seconds = max(0, deadline - time.monotonic())
                        try:
                            process.wait(timeout=wait_seconds)
                        except subprocess.TimeoutExpired:
                            reason = reason or "timeout"
                            stop_at = stop_at or _now()
                            _stop_tree(process)
                        break
                    stamp, line = record
                    output.write(line)
                    output.flush()
                    stamps.append(stamp)
                    if identifier := tool_id(line):
                        calls.add(identifier)
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            failure = str(exc)
            if process is not None and process.poll() is None:
                try:
                    _stop_tree(process)
                except (OSError, RuntimeError, subprocess.TimeoutExpired) as stop_error:
                    failure += f"; {stop_error}"
                    if process.poll() is None:
                        process.kill()
        if process is not None:
            process.wait(timeout=10)
    result = {
        "argv": command, "started_at": start, "ended_at": _now(),
        "process_exit_code": process.returncode if process is not None else None,
        "visible_tool_items": len(calls), "line_observed_at": stamps,
        "stop_reason": reason, "stop_requested_at": stop_at, "collector_error": failure,
    }
    (evidence / "cli-process.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--prompt", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--disable-web", action="store_true", help="disable built-in search and Apps")
    args = parser.parse_args()
    workspace, prompt, evidence = (
        path.resolve(strict=True) for path in (args.workspace, args.prompt, args.evidence)
    )
    cli = shutil.which("codex")
    if cli is None:
        parser.error("cannot find Codex CLI on PATH")
    command = [
        cli, "exec", "--json", "--skip-git-repo-check",
        "--sandbox", "workspace-write", "--enable", "prefer_mxc",
        "--disable", "memories", "-C", str(workspace), "-m", args.model,
    ]
    if args.disable_web:
        command.extend(["-c", 'web_search="disabled"', "--disable", "apps"])
    result = capture([*command, "-"], workspace, prompt, evidence)
    if result["stop_reason"] or result["collector_error"]:
        return 1
    return result["process_exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
