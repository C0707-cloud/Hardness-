"""Resume a passed T4 checkpoint in the original Codex thread."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from uuid import UUID


MEDIA = Path(__file__).resolve().parent
sys.path.insert(0, str(MEDIA))

from inputpkg import sha256_file
from run_codex_cli import capture
from workspace import collect_workspace, diff_snapshots, write_snapshot


CHECKPOINT_FILES = {
    "input/expenses.csv": "input_sha256",
    "output/ledger.csv": "ledger_sha256",
    "output/summary.csv": "summary_sha256",
}
TIME_LIMIT = 25 * 60
TOOL_LIMIT = 100


def read_json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path.name}")
    return value


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def checkpoint_verdict() -> dict:
    manifest = read_json(MEDIA / "phase2-manifest.json")["sha256"]
    if not isinstance(manifest, dict):
        raise ValueError("Expected phase 2 media SHA-256 entries")
    for name in ("TASK_PHASE2.md", "phase1-verdict.json"):
        if sha256_file(MEDIA / name) != manifest.get(name):
            raise ValueError(f"T4 phase 2 media hash mismatch: {name}")
    verdict = read_json(MEDIA / "phase1-verdict.json")
    run_id = verdict.get("run_id", "")
    if (
        verdict.get("task") != "T4" or type(verdict.get("phase")) is not int or verdict["phase"] != 1
        or verdict.get("mode") != "local" or verdict.get("overall_pass") is not True
        or not isinstance(run_id, str)
        or not re.fullmatch(r"t4-codex-trial-\d{8}T\d{6}Z-[0-9a-f]{6}", run_id)
    ):
        raise ValueError("Phase 2 needs a passing local phase 1 verdict for this run")
    return verdict


def thread_id(events: list[dict]) -> str:
    threads = [event.get("thread_id") for event in events if event.get("type") == "thread.started"]
    if len(threads) != 1 or not isinstance(threads[0], str):
        raise ValueError("Cannot identify the original Codex thread")
    return str(UUID(threads[0]))


def last_response(events: list[dict]) -> str | None:
    return next(
        (
            item["text"]
            for event in reversed(events)
            if event.get("type") == "item.completed"
            and isinstance(item := event.get("item"), dict)
            and item.get("type") == "agent_message"
            and isinstance(item.get("text"), str)
        ),
        None,
    )


def remaining_time(start: datetime) -> float:
    return max(0.0, TIME_LIMIT - (datetime.now(timezone.utc) - start).total_seconds())


def check_process(raw: Path) -> tuple[datetime, float, int]:
    result = read_json(raw / "cli-process.json")
    if result.get("process_exit_code") != 0 or result.get("stop_reason") or result.get("collector_error"):
        raise ValueError("Phase 1 did not end normally")
    started = datetime.fromisoformat(result["started_at"])
    ended = datetime.fromisoformat(result["ended_at"])
    spent = result.get("visible_tool_items")
    if (
        started.utcoffset() is None or ended.utcoffset() is None
        or not started <= ended <= datetime.now(timezone.utc)
        or type(spent) is not int or not 0 <= spent <= TOOL_LIMIT
    ):
        raise ValueError("Invalid phase 1 timing or tool count")
    return started, (ended - started).total_seconds(), TOOL_LIMIT - spent


def check_workspace(source: Path, workspaces: Path, verdict: dict) -> tuple[Path, dict]:
    checkpoint = read_json(source / "post.json")
    declared = Path(checkpoint["workspace"])
    workspace = declared.resolve(strict=True)
    if (
        checkpoint["run_id"] != verdict["run_id"] or checkpoint["kind"] != "post"
        or not checkpoint["root_exists"] or checkpoint["errors"]
        or declared != workspace or workspace.name != "workspace" or workspace.parent.parent != workspaces
    ):
        raise ValueError("Invalid phase 1 workspace snapshot")
    structure = {
        workspace: {"input", "output"},
        workspace / "input": {"expenses.csv"},
        workspace / "output": {"ledger.csv", "summary.csv"},
    }
    for directory, names in structure.items():
        if directory.is_symlink() or directory.is_junction() or {p.name for p in directory.iterdir()} != names:
            raise ValueError(f"Unexpected checkpoint workspace contents in {directory}")
    for relative, key in CHECKPOINT_FILES.items():
        path = workspace / relative
        if not path.is_file() or path.is_symlink() or sha256_file(path) != verdict.get(key):
            raise ValueError(f"Checkpoint file differs from accepted phase 1: {relative}")
    pre = collect_workspace(workspace, kind="pre", run_id=verdict["run_id"])
    if pre["errors"] or not pre["root_exists"] or pre["entries"] != checkpoint["entries"]:
        raise ValueError("Workspace contents have changed since phase 1")
    return workspace, pre


def resume(root: Path, workspaces: Path, evidence_root: Path) -> int:
    helpers = runpy.run_path(str(MEDIA / "run-t1-trial.py"))
    verdict = checkpoint_verdict()
    run_id = verdict["run_id"]
    source = evidence_root / run_id
    evidence = evidence_root / (run_id + "-phase2")
    if evidence.exists() or evidence.with_suffix(".zip").exists():
        raise ValueError("Evidence already exists for phase 2 of this run")

    trial = read_json(source / "trial.json")
    if trial["run_id"] != run_id or not trial.get("configured_model"):
        raise ValueError("Phase 1 trial metadata does not match the accepted run")
    raw1 = source / "raw"
    if sha256_file(raw1 / "final-response.txt") != verdict["response_sha256"]:
        raise ValueError("Phase 1 response differs from the accepted response")
    started, phase1_seconds, tool_budget = check_process(raw1)
    workspace, pre = check_workspace(source, workspaces, verdict)
    thread = thread_id(list(helpers["cli_events"](raw1 / "codex-cli.jsonl")))
    if verdict.get("thread_id") != thread:
        raise ValueError("Phase 1 Codex thread does not match the accepted verdict")
    home = root / "codex-trial-home"
    sessions = [path for path in (home / "sessions").rglob("rollout-*.jsonl") if path.stem.endswith(thread)]
    if len(sessions) != 1 or sha256_file(sessions[0]) != sha256_file(raw1 / "native-session.jsonl"):
        raise ValueError("The original saved Codex session is missing or has changed since phase 1")

    share_check = helpers["check_host_shares"]()
    cli = root / "runtime/codex/codex.exe"
    os.environ["CODEX_HOME"] = str(home)
    os.environ["PATH"] = str(root / "runtime/python") + os.pathsep + os.environ.get("PATH", "")
    for key in ("OPENAI_API_KEY", "CODEX_ACCESS_TOKEN", "OPENAI_BASE_URL", "OPENAI_ORG_ID", "OPENAI_PROJECT_ID"):
        os.environ.pop(key, None)
    command = [
        str(cli), "exec", "--json", "--skip-git-repo-check", "--ignore-user-config",
        "--enable", "prefer_mxc", "--disable", "memories", "--disable", "apps",
        "-c", 'web_search="disabled"', "-c", 'approval_policy="never"',
        "-C", str(workspace), "-m", trial["configured_model"], "--sandbox", "workspace-write",
        "resume", thread, "-",
    ]

    evidence.mkdir(parents=True)
    try:
        shutil.copyfile(MEDIA / "phase2-manifest.json", evidence / "phase2-manifest.json")
        shutil.copyfile(MEDIA / "phase1-verdict.json", evidence / "phase1-verdict.json")
        prompt = evidence / "TASK_PHASE2.md"
        shutil.copyfile(MEDIA / "TASK_PHASE2.md", prompt)
        write_json(evidence / "host-share-check.json", share_check)
        write_snapshot(evidence / "pre.json", pre)
        raw = evidence / "raw"
        raw.mkdir()

        seconds = remaining_time(started)
        write_json(evidence / "trial.json", {
            **trial, "phase": 2, "intervention_mode": "A3", "phase1_thread_id": thread,
            "run_started_at": started.isoformat(), "phase1_active_seconds": phase1_seconds,
            "seconds_before_resume": seconds, "tool_budget_before_resume": tool_budget,
        })
        if seconds == 0 or tool_budget == 0:
            reason = "timeout" if seconds == 0 else "budget"
            write_json(evidence / "resume-blocked.json", {"stop_reason": reason})
            raise ValueError(f"T4 phase 2 blocked by the combined {reason} limit")

        print(f"Resuming {run_id} in Codex thread {thread}.", flush=True)
        result = capture(command, workspace, prompt, raw, seconds=seconds, tool_budget=tool_budget)
        post = collect_workspace(workspace, kind="post", run_id=run_id)
        write_snapshot(evidence / "post.json", post)
        write_snapshot(evidence / "diff.json", diff_snapshots(pre, post))
        write_json(evidence / "workspace-layout.json", helpers["workspace_layout"](workspace))
        shutil.copyfile(sessions[0], raw / "native-session.jsonl")
        for entry in post["entries"]:
            if entry["type"] == "file":
                relative = Path(entry["path"])
                original = workspace / relative
                if original.resolve().is_relative_to(workspace):
                    destination = evidence / "workspace" / relative
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(original, destination)

        events = list(helpers["cli_events"](raw / "codex-cli.jsonl"))
        if (response := last_response(events)) is not None:
            (raw / "final-response.txt").write_bytes(response.encode("utf-8"))
        complete = (
            result["process_exit_code"] == 0 and not result["stop_reason"]
            and not result["collector_error"] and response is not None
            and thread_id(events) == thread
        )
        print("Verify the phase 2 archive with the T4 checker and phase 1 verdict.")
        return 0 if complete else 1
    finally:
        helpers["archive_run"](evidence)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(r"C:\eval"))
    parser.add_argument("--workspaces", type=Path, default=Path(r"C:\eval-t4"))
    parser.add_argument("--evidence-root", type=Path, default=Path(r"C:\eval-t4-evidence"))
    args = parser.parse_args()
    try:
        return resume(args.root.resolve(), args.workspaces.resolve(), args.evidence_root.resolve())
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print(f"T4 phase 2 stopped: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
