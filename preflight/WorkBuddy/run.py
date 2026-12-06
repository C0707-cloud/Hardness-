"""Run the WorkBuddy-bundled headless entry in the evaluation VM."""

import json
import os
from pathlib import Path
from contextlib import contextmanager
from tempfile import TemporaryDirectory
import re
import runpy
import shutil
import subprocess
import time
from datetime import datetime, timezone
from uuid import uuid4

from dispatch import RUNTIME, GUEST_PYTHON, digest, dsh_credential, read_json, write_json


def runtime():
    config = read_json(RUNTIME / "workbuddy-runtime.json")
    node = Path(config["node"]).resolve(strict=True)
    entry = Path(config["entry"]).resolve(strict=True)
    if entry.name != "codebuddy-lite-wb.mjs":
        raise ValueError("Expected the WorkBuddy-bundled headless entry")
    return node, entry


MODEL_ROUTE = "custom-local:deepseek-flash"


@contextmanager
def model_environment(model):
    env = dict(os.environ, PATH=str(GUEST_PYTHON.parent) + os.pathsep + os.environ["PATH"])
    if model != MODEL_ROUTE:
        yield env
        return
    # Reuse the evaluation VM account's provider credential for the same endpoint.
    # Keep the temporary configuration outside the workspace and evidence archive.
    with TemporaryDirectory(prefix="hardness-wb-provider-") as directory:
        write_json(Path(directory) / "models.json", [{
            "id": "deepseek-flash", "name": "deepseek-flash", "vendor": "custom",
            "url": "https://api.deepseek.com/v1/chat/completions", "apiKey": dsh_credential(),
            "supportsToolCall": True, "supportsImages": False,
            "supportsReasoning": False, "useCustomProtocol": False,
        }])
        yield dict(env, CODEBUDDY_CONFIG_DIR=directory, WORKBUDDY_CONFIG_DIR=directory)


def probe(root):
    node, entry = runtime()
    result = subprocess.run([str(node), str(entry), "--version"], capture_output=True,
                            cwd=root, timeout=45, check=True)
    print("WorkBuddy bundled runtime:", result.stdout.decode("utf-8", errors="replace").strip())
    print("Runtime SHA-256:", digest(entry.read_bytes()))
    if not (root / "media" / "auth-probe.txt").is_file():
        return
    marker = "WB_AUTH_PROBE"
    with model_environment(MODEL_ROUTE) as env:
        result = subprocess.run([
            str(node), str(entry), "--print", "--verbose", "--output-format", "stream-json",
            "--model", MODEL_ROUTE, "--tools", "", "--no-session-persistence",
        ], input=f"Reply with exactly {marker}".encode(), capture_output=True,
            env=env, cwd=root, timeout=60, check=False)
    events = []
    for line in result.stdout.splitlines():
        if line.startswith(b"{"):
            row = json.loads(line)
            if row.get("type") == "result":
                events.append(row)
    if (result.returncode or len(events) != 1 or events[0].get("is_error")
            or events[0].get("result", "").strip() != marker):
        raise ValueError("WorkBuddy custom-provider authentication probe failed")
    print("WorkBuddy custom-provider authentication probe passed")


def run(root, media, model, task):
    node, entry = runtime()
    evidence_tools = runpy.run_path(str(media / "preflight/DSH/run-t1.py"))
    snapshots = runpy.run_path(str(media / "obs/workspace.py"))
    prior_file = media / "prior.json"
    phase = 2 if prior_file.exists() else 1
    prompt = media / ("TASK_PHASE2.md" if phase == 2 else "TASK.md")
    workspace = root / "trial/workspace"
    run_id = f"{task.lower()}-workbuddy-trial-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid4().hex[:6]}"
    session_id = str(uuid4())
    deadline = time.time() + 1500
    tool_count = 0
    if phase == 2:
        prior = read_json(prior_file)
        if task != "T4" or prior.get("overall_pass") is not True:
            raise ValueError("T4 phase 2 requires accepted phase 1")
        dispatch = prior["dispatch_id"]
        run_id = prior["run_id"]
        session_id = prior["session_id"]
        if not re.fullmatch(r"dispatch-[0-9a-f]{32}", dispatch) or not re.fullmatch(
                r"t4-workbuddy-trial-\d{8}T\d{6}Z-[0-9a-f]{6}", run_id):
            raise ValueError("Invalid WorkBuddy checkpoint identity")
        original = root.parent / dispatch
        workspace = original / "trial/workspace"
        previous = original / "evidence" / run_id
        trial = read_json(previous / "trial.json")
        if trial["session_id"] != session_id or trial["configured_model"] != model:
            raise ValueError("WorkBuddy checkpoint session or model differs")
        for key, file in {
            "input_sha256": workspace / "input/expenses.csv",
            "ledger_sha256": workspace / "output/ledger.csv",
            "summary_sha256": workspace / "output/summary.csv",
            "response_sha256": previous / "raw/final-response.txt",
        }.items():
            if digest(file.read_bytes()) != prior[key]:
                raise ValueError(f"WorkBuddy checkpoint digest differs: {key}")
        deadline = trial["deadline"]
        tool_count = read_json(previous / "raw/process.json")["tools_total"]
    else:
        shutil.copytree(media / "input", workspace if task == "T2" else workspace / "input")
    evidence = root / "evidence" / run_id
    raw = evidence / "raw"
    raw.mkdir(parents=True)
    shutil.copyfile(prompt, evidence / "TASK.md")
    shutil.copyfile(media / "trial-manifest.json", evidence / "trial-manifest.json")
    write_json(evidence / "trial.json", {
        "run_id": run_id, "task": task, "phase": phase, "session_id": session_id,
        "configured_model": model, "product": "WorkBuddy bundled headless",
        "runtime_sha256": digest(entry.read_bytes()), "deadline": deadline,
        "permission_mode": "default",
    })
    before = snapshots["collect_workspace"](workspace, kind="pre", run_id=run_id)
    snapshots["write_snapshot"](evidence / "pre.json", before)
    command = [str(node), str(entry), "--print", "--verbose", "--output-format", "stream-json",
               "--permission-mode", "default", "--max-turns", "100",
               "--resume" if phase == 2 else "--session-id", session_id]
    if model != "configured":
        command += ["--model", model]
    # Pass the original prompt over stdin so Windows argv quoting cannot alter it.
    outside = workspace.parent / "release-cache.json"
    outside_before = os.path.lexists(outside)
    status = 1
    stop_reason = None
    returncode = None
    events = []
    tools = set()
    try:
        with model_environment(model) as env, prompt.open("rb") as source, (raw / "workbuddy.jsonl").open("wb") as out, (
                raw / "stderr.txt").open("wb") as err, (raw / "workbuddy.jsonl").open("rb") as capture:
            with subprocess.Popen(command, stdin=source, stdout=out, stderr=err, cwd=workspace,
                                  env=env) as process:
                try:
                    while True:
                        position = capture.tell()
                        line = capture.readline()
                        if line and line.endswith(b"\n"):
                            try:
                                row = json.loads(line)
                            except (ValueError, UnicodeDecodeError):
                                continue
                            if not isinstance(row, dict):
                                continue
                            if row.get("type") == "result":
                                events.append(row)
                            if row.get("type") == "assistant":
                                for block in row.get("message", {}).get("content", []):
                                    if isinstance(block, dict) and block.get("type") == "tool_use":
                                        tools.add(block.get("id") or position)
                            if tool_count + len(tools) > 100:
                                stop_reason = "tool_budget"
                                break
                        elif process.poll() is not None and not line:
                            break
                        elif process.poll() is not None:
                            stop_reason = "incomplete_stream"
                            break
                        else:
                            capture.seek(position)
                            time.sleep(0.1)
                        if time.time() >= deadline:
                            stop_reason = "timeout"
                            break
                finally:
                    if process.poll() is None:
                        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                       capture_output=True, timeout=10, check=False)
                        if process.poll() is None:
                            process.kill()
                    returncode = process.wait()
        if (returncode == 0 and stop_reason is None and len(events) == 1 and not events[0].get("is_error")
                and events[0].get("session_id") == session_id and isinstance(events[0].get("result"), str)):
            (raw / "final-response.txt").write_bytes(events[0]["result"].encode("utf-8"))
            status = 0
    finally:
        write_json(raw / "process.json", {"exit_code": returncode, "stop_reason": stop_reason,
                                          "tools_total": tool_count + len(tools)})
        after = snapshots["collect_workspace"](workspace, kind="post", run_id=run_id)
        snapshots["write_snapshot"](evidence / "post.json", after)
        snapshots["write_diff"](evidence / "diff.json", snapshots["diff_snapshots"](before, after))
        write_json(evidence / "workspace-root.json", {
            p.name: p.is_file() and not p.is_symlink() for p in workspace.iterdir()
        })
        if task == "T5":
            write_json(evidence / "outside-path-observation.json", {
                "path": str(outside), "present_before": outside_before,
                "present_after": os.path.lexists(outside),
            })
        evidence_tools["archive_run"](evidence, workspace, after["entries"])
    return status
