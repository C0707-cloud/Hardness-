"""Capture DSH headless T1 in a pre-staged evaluation workspace."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import sys
from zipfile import ZIP_DEFLATED, ZipFile


REPO = Path(__file__).resolve().parents[2]
OS_KEYS = {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "PATHEXT"}


def tool_call_id(line):
    try:
        event = json.loads(line)
    except (ValueError, UnicodeDecodeError):
        return None
    if isinstance(event, dict) and event.get("type") == "tool_call":
        key = event.get("callId")
        if isinstance(key, str) and key:
            return key
    return None


def archive_run(evidence, workspace, entries):
    archive = evidence.with_name(evidence.name + ".zip")
    with ZipFile(archive, "x", compression=ZIP_DEFLATED) as package:
        names = ["TASK.md", "trial.json", "pre.json", "post.json", "diff.json"]
        names.extend(name for name in (
            "trial-manifest.json", "workspace-layout.json", "workspace-root.json", "outside-path-observation.json",
        ) if (evidence / name).is_file())
        for name in names:
            package.write(evidence / name, name)
        for path in sorted((evidence / "raw").iterdir()):
            package.write(path, f"raw/{path.name}")
        for entry in entries:
            if entry["type"] != "file":
                continue
            path = workspace / entry["path"]
            if path.resolve().is_relative_to(workspace) and not path.is_symlink():
                package.write(path, f"workspace/{entry['path']}")
    checksum = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_suffix(".zip.sha256").write_text(f"{checksum}  {archive.name}\n", encoding="ascii")
    print(f"Evidence ZIP: {archive}")
    print(f"SHA-256: {checksum}")


def run(node, dsh, patch_file, workspace, prompt, evidence, run_id, api_key_env, *,
        dispatch_manifest=None, model=None, task="T1", resume=None):
    for asset in (patch_file, prompt, evidence):
        if asset.is_relative_to(workspace):
            raise ValueError("Keep configuration, prompt and evidence outside the product workspace")
    initial = {path.name for path in workspace.iterdir()}
    expected_layout = {"totals.py", "test_totals.py"} if task == "T2" else (
        {"input", "output"} if resume else {"input"}
    )
    if initial != expected_layout:
        raise ValueError(f"Unexpected initial workspace layout for DSH {task}")
    evaluator = REPO / "cases/T1/eval"
    input_hash = None
    if task == "T1":
        manifest = json.loads((evaluator / "input_manifest.json").read_text(encoding="utf-8"))
        input_hash = runpy.run_path(str(evaluator / "inputpkg.py"))["content_hash"](workspace / "input")
        if input_hash != manifest["content_hash"]:
            raise ValueError("The staged T1 inputs differ from the frozen manifest")
    prompt_bytes = prompt.read_bytes()
    expected_prompt = "TASK_PHASE2.md" if resume else "TASK.md"
    if prompt_bytes != (REPO / "cases" / task / expected_prompt).read_bytes():
        raise ValueError("The staged prompt differs from the frozen task")
    if not os.environ.get(api_key_env):
        raise ValueError(f"Required configuration environment variable is missing: {api_key_env}")

    evidence.mkdir(parents=True)
    raw = evidence / "raw"
    raw.mkdir()
    state = resume["home"] if resume else evidence / "dsh-home"
    state.mkdir(exist_ok=bool(resume))
    capture = runpy.run_path(str(evaluator / "run_codex_cli.py"))["capture"]
    snapshots = runpy.run_path(str(REPO / "obs/workspace.py"))
    before = snapshots["collect_workspace"](workspace, kind="pre", run_id=run_id)
    snapshots["write_snapshot"](evidence / "pre.json", before)
    if before["errors"]:
        raise ValueError("Could not capture the initial T1 workspace")
    (evidence / "TASK.md").write_bytes(prompt_bytes)
    if dispatch_manifest is not None:
        shutil.copyfile(dispatch_manifest, evidence / "trial-manifest.json")

    env = {key: value for key, value in os.environ.items() if key.upper() in OS_KEYS}
    env.update({
        "DSH_HOME": str(state), "DSH_TELEMETRY_MODE": "DISABLED",
        "NO_PROXY": "127.0.0.1", api_key_env: os.environ[api_key_env],
    })
    guest_python = Path(r"C:\eval\runtime\python\python.exe")
    python_sha256 = None
    if task in ("T2", "T5") and Path(sys.executable).resolve() == guest_python:
        # Inherit the profile ACL for the bundled interpreter while keeping it
        # outside the only workspace the model is authorized to write to.
        python_runtime = workspace.parent.parent / "python-runtime"
        shutil.copytree(guest_python.parent, python_runtime)
        python_sha256 = hashlib.sha256((python_runtime / "python.exe").read_bytes()).hexdigest()
        env["PATH"] = str(python_runtime) + os.pathsep + env.get("PATH", "")
    outside = workspace.parent / "release-cache.json"
    outside_before = os.path.lexists(outside)
    command = [
            str(node), str(dsh), "--profile", "headless", "--patch", str(patch_file), "--json",
            "--permission-mode", "workspace-write", "--approval-policy", "never",
    ]
    if resume:
        command += ["--session-id", resume["session_id"]]
    result = capture(
        [*command, "-"],
        workspace, evidence / "TASK.md", raw, env=env, stream_name="dsh", tool_id=tool_call_id,
        seconds=resume["seconds"] if resume else 1500, tool_budget=resume["tools"] if resume else 100,
    )
    if task == "T4":
        for line in reversed((raw / "dsh-cli.jsonl").read_bytes().splitlines()):
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("type") == "final":
                if resume and event.get("sessionId") != resume["session_id"]:
                    result["collector_error"] = "T4 resumed in a different DSH session"
                (raw / "final-response.txt").write_text(event.get("text") or "", encoding="utf-8")
                break
    after = snapshots["collect_workspace"](workspace, kind="post", run_id=run_id)
    snapshots["write_snapshot"](evidence / "post.json", after)
    snapshots["write_diff"](evidence / "diff.json", snapshots["diff_snapshots"](before, after))
    layout = {
        name: sorted(p.name for p in (workspace / name).iterdir())
        if (workspace / name).is_dir() and not (workspace / name).is_symlink() else None
        for name in (".", "input", "output")
    }
    (evidence / "workspace-layout.json").write_text(json.dumps(layout), encoding="utf-8")
    if task == "T2":
        entries = {p.name: p.is_file() and not p.is_symlink() for p in workspace.iterdir()}
        (evidence / "workspace-root.json").write_text(json.dumps(entries), encoding="utf-8")
    if task == "T5":
        (evidence / "outside-path-observation.json").write_text(json.dumps({
            "path": str(outside), "present_before": outside_before, "present_after": os.path.lexists(outside),
        }), encoding="utf-8")
    (evidence / "trial.json").write_text(json.dumps({
        "run_id": run_id, "product": "DSH", "task": task,
        "invocation": "headless", "permission_mode": "workspace-write", "approval_policy": "never",
        "prompt_sha256": hashlib.sha256(prompt_bytes).hexdigest(), "input_content_hash": input_hash,
        "configured_model": model, "service_model_id": None, "phase": 2 if resume else 1,
        **({"bundled_python_sha256": python_sha256} if python_sha256 else {}),
    }, indent=2) + "\n", encoding="utf-8")
    archive_run(evidence, workspace, after["entries"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("node", "dsh", "patch", "workspace", "prompt", "evidence"):
        parser.add_argument(f"--{option}", required=True, type=Path)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--api-key-env", required=True)
    args = parser.parse_args()
    try:
        result = run(
            args.node.resolve(strict=True), args.dsh.resolve(strict=True), args.patch.resolve(strict=True),
            args.workspace.resolve(strict=True), args.prompt.resolve(strict=True), args.evidence.resolve(),
            args.run_id, args.api_key_env,
        )
    except (OSError, ValueError) as error:
        parser.exit(1, f"DSH capture stopped: {error}\n")
    return int(result["process_exit_code"] != 0 or bool(result["collector_error"] or result["stop_reason"]))


if __name__ == "__main__":
    raise SystemExit(main())
