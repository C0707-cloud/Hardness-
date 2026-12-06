"""Dispatch workflow trials via VMware Tools and recover their evidence."""

from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager, redirect_stderr, redirect_stdout
import hashlib
import json
import locale
import os
from pathlib import Path, PureWindowsPath
import re
import runpy
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime, timezone
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile


SCRIPT = Path(__file__).resolve()
REPO = SCRIPT.parent.parent
RUNTIME = Path(r"C:\eval")
GUEST_PYTHON = RUNTIME / "runtime/python/python.exe"
VMRUN = Path(r"C:\Program Files (x86)\VMware\VMware Workstation\vmrun.exe")
DEFAULT_VMX = Path(r"D:\Hardness-VM\T1-Win11\Hardness-T1-Win11.vmx")
RELAY_PREFIX = "hardness.dispatch."
CHUNK_SIZE = 8000
DSH_TASKS = tuple(f"DSH-T{number}" for number in range(1, 7))
WB_TASKS = tuple(f"WB-T{number}" for number in range(1, 7))
T2_TASKS = ("DSH-T2", "WB-T2")
T4_TASKS = ("DSH-T4", "WB-T4")
TASKS = ("T1", "T3", "T6", *DSH_TASKS, *WB_TASKS)
PROBES = ("probe", "probe-dsh", "probe-workbuddy")


def case_name(task):
    return task.removeprefix("DSH-").removeprefix("WB-")


def run_prefix(task):
    product = "workbuddy" if task in WB_TASKS else "dsh" if task in DSH_TASKS else "codex"
    return f"{case_name(task).lower()}-{product}-trial"

DSH_SUPPORT = (
    "preflight/DSH/run-t1.py", "cases/T1/TASK.md", "cases/T1/eval/run_codex_cli.py",
    "cases/T1/eval/inputpkg.py", "cases/T1/eval/input_manifest.json", "obs/workspace.py",
)
SUPPORT = {
    "run-t1-trial.py": "preflight/run-t1-trial.py",
    "codex-boundary-probe.py": "preflight/codex-boundary-probe.py",
    "run_codex_cli.py": "cases/T1/eval/run_codex_cli.py",
    "inputpkg.py": "cases/T1/eval/inputpkg.py",
    "workspace.py": "obs/workspace.py",
}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, value: dict) -> None:
    pending = path.with_suffix(".partial")
    pending.write_text(json.dumps(value, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def extract(archive_path: Path, target: Path) -> None:
    target.mkdir()
    with ZipFile(archive_path) as archive:
        seen = set()
        for entry in archive.infolist():
            name = entry.filename.removesuffix("/")
            path = PureWindowsPath(name)
            parts = name.split("/")
            if (
                path.anchor or name.casefold() in seen
                or any(
                    not part or part in (".", "..") or part.endswith((".", " "))
                    or re.search(r'[<>:"\\|?*\x00-\x1f]', part)
                    or os.path.isreserved(part)
                    for part in parts
                )
            ):
                raise ValueError(f"Unexpected ZIP path: {name!r}")
            seen.add(name.casefold())
            output = target.joinpath(*parts)
            if entry.is_dir():
                output.mkdir(parents=True, exist_ok=True)
            else:
                output.parent.mkdir(parents=True, exist_ok=True)
                with output.open("xb") as stream, archive.open(entry) as source:
                    shutil.copyfileobj(source, stream)


@contextmanager
def exclusive(path: Path):
    import msvcrt
    with path.open("a+b") as stream:
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise ValueError(f"Another dispatch owns the lock at {path}") from error
        try:
            yield
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def build_payload(destination: Path, task: str, prior: dict | None = None, *, auth_probe: bool = False) -> None:
    files = {"probe.txt": b"Hardness VMware Tools round trip\n"}
    if task not in PROBES:
        case = REPO / "cases" / case_name(task)
        files = (
            {name: (REPO / name).read_bytes() for name in DSH_SUPPORT}
            if task in DSH_TASKS else {name: (REPO / source).read_bytes() for name, source in SUPPORT.items()}
        )
        files["TASK.md"] = (case / "TASK.md").read_bytes()
        if task in DSH_TASKS:
            files[f"cases/{case.name}/TASK.md"] = files["TASK.md"]
        if prior is not None:
            files["TASK_PHASE2.md"] = (case / "TASK_PHASE2.md").read_bytes()
            files["cases/T4/TASK_PHASE2.md"] = files["TASK_PHASE2.md"]
            files["prior.json"] = json.dumps(prior).encode("utf-8")
        for path in sorted((case / "input").rglob("*")):
            if path.is_file():
                files[path.relative_to(case).as_posix()] = path.read_bytes()
        if task in WB_TASKS:
            files["preflight/WorkBuddy/run.py"] = (REPO / "preflight/WorkBuddy/run.py").read_bytes()
            for name in ("preflight/DSH/run-t1.py", "obs/workspace.py"):
                files[name] = (REPO / name).read_bytes()
        if not any(name.startswith("input/") for name in files):
            raise ValueError(f"No input files found for {task}")
    if task == "probe-workbuddy":
        name = "preflight/WorkBuddy/run.py"
        files[name] = (REPO / name).read_bytes()
        if auth_probe:
            files["auth-probe.txt"] = b"Check the VM provider route.\n"
    manifest = {"task": task, "sha256": {name: digest(data) for name, data in files.items()}}
    with ZipFile(destination, "x", compression=ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        archive.writestr("trial-manifest.json", json.dumps(manifest, indent=2))


def dsh_runtime():
    home = RUNTIME / "runtime/dsh"
    return (
        (home / "node.exe").resolve(strict=True),
        (home / "node_modules/@deepseek-ai/dsh/lib/bin.js").resolve(strict=True),
    )


def dsh_credential():
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run([
        str(shell), "-NoProfile", "-NonInteractive", "-Command",
        "$c=Import-Clixml -LiteralPath 'C:\\eval\\dsh-provider.xml'; "
        "$c.GetNetworkCredential().Password",
    ], capture_output=True, encoding="utf-8", timeout=30)
    credential = result.stdout.strip()
    if result.returncode or not credential:
        raise ValueError("The DSH provider credential is unavailable to the VM relay account")
    return credential


def run_guest_dsh(root: Path, media: Path, model: str, task="T1") -> int:
    if not re.fullmatch(r"[a-zA-Z0-9._-]+", model):
        raise ValueError("Invalid configured DSH model identifier")
    node, dsh = dsh_runtime()
    credential = dsh_credential()
    run_id = f"{task.lower()}-dsh-trial-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}-{uuid4().hex[:6]}"
    workspace = root / "trial/workspace"
    if task in ("T2", "T5"):
        # The pinned Windows backend cannot apply its ACL under C:\eval.
        # Stage only the work tree under the relay account's profile.
        profile = Path(os.environ["LOCALAPPDATA"]).resolve(strict=True)
        workspace = profile / "HardnessDshTrials" / root.name / "trial/workspace"
    asset = media / "prior.json"
    resume = None
    prompt = media / "TASK.md"
    if task == "T4" and asset.is_file():
        prior = read_json(asset)
        if (prior.get("overall_pass") is not True
                or not re.fullmatch(r"dispatch-[0-9a-f]{32}", prior.get("dispatch_id", ""))
                or not re.fullmatch(r"t4-dsh-trial-\d{8}T\d{6}Z-[0-9a-f]{6}", prior.get("run_id", ""))):
            raise ValueError("T4 resume requires a passing phase 1 dispatch")
        run_id = prior["run_id"]
        original = root.parent / prior["dispatch_id"]
        evidence = original / "evidence" / run_id
        workspace = original / "trial/workspace"
        if read_json(evidence / "trial.json")["configured_model"] != model:
            raise ValueError("T4 phase 2 must keep the configured model")
        for field, path in {
            "response_sha256": evidence / "raw/final-response.txt",
            "input_sha256": workspace / "input/expenses.csv",
            "ledger_sha256": workspace / "output/ledger.csv",
            "summary_sha256": workspace / "output/summary.csv",
        }.items():
            if digest(path.read_bytes()) != prior[field]:
                raise ValueError("T4 checkpoint differs from the phase 1 verdict")
        process = read_json(evidence / "raw/cli-process.json")
        seconds = 1500 - (datetime.now(timezone.utc) - datetime.fromisoformat(process["started_at"])).total_seconds()
        tools = 100 - process["visible_tool_items"]
        if seconds <= 0 or tools <= 0:
            raise ValueError("T4 combined budget exhausted")
        resume = {"home": evidence / "dsh-home", "session_id": prior["session_id"], "seconds": seconds, "tools": tools}
        prompt = media / "TASK_PHASE2.md"
    else:
        shutil.copytree(media / "input", workspace if task == "T2" else workspace / "input")
    patch = root / "dsh-provider.yml"
    patch.write_text(f"""- id: agent-default-model
  config: {{provider: trial, model: {model}}}
- id: llm-pi-ai
  config:
    providers:
      trial:
        apiKeyEnv: HARDNESS_DSH_API_KEY
        api: openai-completions
        baseURL: https://api.deepseek.com/v1
        models:
          - id: {model}
""", encoding="utf-8")
    runner = runpy.run_path(str(media / "preflight/DSH/run-t1.py"))["run"]
    old = os.environ.get("HARDNESS_DSH_API_KEY")
    os.environ["HARDNESS_DSH_API_KEY"] = credential
    try:
        result = runner(
            node, dsh, patch, workspace, prompt, root / "evidence" / run_id,
            run_id, "HARDNESS_DSH_API_KEY",
            dispatch_manifest=media / "trial-manifest.json", model=model, task=task, resume=resume,
        )
    finally:
        if old is None:
            os.environ.pop("HARDNESS_DSH_API_KEY", None)
        else:
            os.environ["HARDNESS_DSH_API_KEY"] = old
    return int(result["process_exit_code"] != 0 or bool(result["collector_error"] or result["stop_reason"]))


def run_guest_trial(root: Path, task: str, model: str, expected_digest: str) -> int:
    archive = root / "payload.zip"
    if digest(archive.read_bytes()) != expected_digest:
        raise ValueError("Guest payload ZIP SHA-256 differs from the host")
    media = root / "media"
    extract(archive, media)
    manifest = read_json(media / "trial-manifest.json")
    actual = {
        path.relative_to(media).as_posix(): digest(path.read_bytes())
        for path in media.rglob("*") if path.is_file() and path != media / "trial-manifest.json"
    }
    if manifest != {"task": task, "sha256": actual}:
        raise ValueError("Guest files differ from the dispatch manifest")
    if task in (*WB_TASKS, "probe-workbuddy"):
        sys.modules.setdefault("dispatch", sys.modules[__name__])
        runner = runpy.run_path(str(media / "preflight/WorkBuddy/run.py"))
        if task != "probe-workbuddy":
            return runner["run"](root, media, model, case_name(task))
        runner["probe"](root)
    if task in PROBES:
        if task == "probe-dsh":
            node, dsh = dsh_runtime()
            result = subprocess.run([str(node), str(dsh), "--version"], capture_output=True, timeout=30)
            if result.returncode or result.stdout.decode("utf-8", errors="replace").strip() != "0.2.2-rc.5":
                raise ValueError("DSH runtime did not report the pinned version 0.2.2-rc.5")
            dsh_credential()
        (root / "probe-result.txt").write_bytes((media / "probe.txt").read_bytes())
        return 0

    if task in DSH_TASKS:
        return run_guest_dsh(root, media, model, task.removeprefix("DSH-"))

    os.environ["PATH"] = str(GUEST_PYTHON.parent) + os.pathsep + os.environ["PATH"]
    workspace_root = root / "trial"
    shutil.copytree(media / "input", workspace_root / "workspace/input")
    trial = runpy.run_path(str(media / "run-t1-trial.py"))
    cli = RUNTIME / "runtime/codex/codex.exe"
    login_env = dict(os.environ, CODEX_HOME=str(RUNTIME / "codex-trial-home"))
    for key in ("OPENAI_API_KEY", "CODEX_ACCESS_TOKEN", "OPENAI_BASE_URL", "OPENAI_ORG_ID", "OPENAI_PROJECT_ID"):
        login_env.pop(key, None)
    login = subprocess.run([str(cli), "login", "status"], env=login_env, capture_output=True, timeout=30)
    if login.returncode:
        raise ValueError("Sign in to Codex in the VM using the existing trial profile before dispatching")
    evidence_root = root / "evidence"
    try:
        return trial["run_trial"](
            RUNTIME, evidence_root, model, task=task, workspace_root=workspace_root,
        )
    finally:
        archives = list(evidence_root.glob("*.zip"))
        runs = list(path for path in evidence_root.glob("*") if path.is_dir())
        if not archives and len(runs) == 1:
            trial["archive_run"](runs[0])


def guest_main(root: Path, task: str, model: str, expected_digest: str) -> int:
    state = {"task": task, "dispatch_id": root.name, "exit_code": 1, "artifact": None}
    with (root / "guest.log").open("x", encoding="utf-8", buffering=1) as log:
        with redirect_stdout(log), redirect_stderr(log):
            try:
                with exclusive(root.parent / "hardness-dispatch.lock"):
                    state["exit_code"] = run_guest_trial(root, task, model, expected_digest)
            except Exception:
                traceback.print_exc()
            candidate = [root / "probe-result.txt"] if task in PROBES else list((root / "evidence").glob("*.zip"))
            if len(candidate) == 1 and candidate[0].is_file():
                artifact = candidate[0]
                state["artifact"] = artifact.relative_to(root).as_posix()
                state["sha256"] = digest(artifact.read_bytes())
    write_json(root / "complete.json", state)
    return state["exit_code"]


def host_home() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "HardnessVmDispatch"


class TransportError(ValueError):
    pass


def saved_vm_password(vmx: Path) -> str | None:
    """Read only the Workstation credential keyed by this VM's encryption GUID."""
    config = vmx.read_text(encoding="utf-8-sig")
    entry = re.search(r'^encryptedVM\.guid\s*=\s*"({[0-9a-fA-F-]{36}})"', config, re.MULTILINE)
    if not entry:
        return None

    import ctypes
    from ctypes import wintypes

    class Credential(ctypes.Structure):
        _fields_ = [
            ("flags", wintypes.DWORD), ("type", wintypes.DWORD),
            ("target", wintypes.LPWSTR), ("comment", wintypes.LPWSTR),
            ("written", wintypes.FILETIME), ("size", wintypes.DWORD),
            ("secret", ctypes.c_void_p),
        ]

    advapi = ctypes.WinDLL("Advapi32.dll", use_last_error=True)
    read = advapi.CredReadW
    read.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(Credential))]
    read.restype = wintypes.BOOL
    free = advapi.CredFree
    free.argtypes = [ctypes.c_void_p]
    free.restype = None
    credential = ctypes.POINTER(Credential)()
    if not read(entry[1], 1, 0, ctypes.byref(credential)):
        raise TransportError("Workstation's saved encryption credential for this VM is unavailable")
    try:
        value = credential.contents
        return ctypes.string_at(value.secret, value.size).rstrip(b"\x00").decode("utf-8")
    finally:
        free(credential)


class Guest:
    def __init__(self, vmx: str):
        self.vmx = vmx
        credential = host_home() / "guest-credential.xml"
        if not credential.is_file():
            raise TransportError("VM Windows credential is missing. Run the credential setup from the documentation.")
        command = (
            "$ErrorActionPreference='Stop'; "
            "[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false); "
            "$login=Import-Clixml -LiteralPath $env:HARDNESS_GUEST_LOGIN_FILE; "
            "[Console]::Write((@{user=$login.UserName; password=$login.GetNetworkCredential().Password} | ConvertTo-Json -Compress))"
        )
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            env=dict(os.environ, HARDNESS_GUEST_LOGIN_FILE=str(credential)),
            capture_output=True, timeout=20,
        )
        if result.returncode:
            raise TransportError("Could not read the saved VM credential for this Windows user")
        login = json.loads(result.stdout)
        if not login["user"] or not login["password"]:
            raise TransportError("VM Windows username and password are required")
        self.passwords = [login["password"]]
        self.auth = ["-gu", login["user"], "-gp", login["password"]]
        vm_password = saved_vm_password(Path(vmx))
        if vm_password:
            self.auth += ["-vp", vm_password]
            self.passwords.append(vm_password)

    def call(self, operation: str, *arguments: str, allow_missing: bool = False) -> bool:
        # vmrun requires -gp on its process command line. Keep it out of logs and exceptions.
        try:
            result = subprocess.run(
                [str(VMRUN), "-T", "ws", *self.auth, operation, self.vmx, *map(str, arguments)],
                capture_output=True, timeout=45,
            )
        except subprocess.TimeoutExpired:
            raise TransportError(f"{operation} timed out") from None
        output = result.stdout + result.stderr
        try:
            message = output.decode("utf-8").strip()
        except UnicodeDecodeError:
            message = output.decode(locale.getencoding(), errors="replace").strip()
        if "does not exist" in message.lower() and allow_missing:
            return False
        if result.returncode:
            for password in self.passwords:
                message = message.replace(password, "[redacted]")
            raise TransportError(f"{operation} failed ({result.returncode}): {message}")
        return True

    def copy_back(self, source: PureWindowsPath, destination: Path) -> None:
        pending = destination.with_suffix(destination.suffix + ".partial")
        pending.unlink(missing_ok=True)
        self.call("CopyFileFromGuestToHost", source, pending)
        pending.replace(destination)


class GuestInfo:
    """Exchange only dispatch payloads and results over VMware GuestInfo."""

    def __init__(self, vmx: str | None):
        self.vmx = vmx
        if vmx is None:
            self.command = [str(Path(os.environ["ProgramFiles"]) / "VMware/VMware Tools/vmtoolsd.exe"), "--cmd"]
            self.password = None
        else:
            self.password = saved_vm_password(Path(vmx))
            self.command = [str(VMRUN), "-T", "ws"]
            if self.password:
                self.command += ["-vp", self.password]

    def variable(self, key: str, value: str | None = None) -> str | None:
        key = RELAY_PREFIX + key
        if self.vmx is None:
            key = "guestinfo." + key
            args = [f"info-get {key}" if value is None else f"info-set {key} {value}"]
        else:
            args = ["readVariable" if value is None else "writeVariable", self.vmx, "guestVar", key]
            if value is not None:
                args += [value]
        try:
            result = subprocess.run([*self.command, *args], capture_output=True, timeout=20)
        except subprocess.TimeoutExpired:
            raise TransportError("GuestInfo operation timed out") from None
        if result.returncode:
            if value is None:
                return None
            raise TransportError(f"GuestInfo write failed for {key} (exit {result.returncode})")
        return result.stdout.decode("ascii").strip()

    def send(self, key: str, data: bytes) -> None:
        encoded = base64.b64encode(data).decode("ascii")
        count = (len(encoded) + CHUNK_SIZE - 1) // CHUNK_SIZE
        for index in range(count):
            self.variable(f"{key}.{index}", encoded[index * CHUNK_SIZE:(index + 1) * CHUNK_SIZE])
        self.variable(key, f"{count}:{digest(data)}")

    def receive(self, key: str) -> bytes:
        header = self.variable(key)
        if not header or not re.fullmatch(r"\d{1,4}:[0-9a-f]{64}", header):
            raise TransportError(f"Missing or invalid GuestInfo header for {key}")
        count, expected = header.split(":")
        parts = [self.variable(f"{key}.{index}") for index in range(int(count))]
        if any(part is None for part in parts):
            raise TransportError(f"Part of the GuestInfo transfer is missing for {key}")
        data = base64.b64decode("".join(parts), validate=True)
        if digest(data) != expected:
            raise TransportError(f"GuestInfo transfer hash mismatch for {key}")
        return data

    def call(self, operation: str, path: PureWindowsPath, *, allow_missing: bool = False) -> bool:
        if operation != "fileExistsInGuest" or path.name != "complete.json":
            raise ValueError(f"Unsupported GuestInfo operation: {operation}")
        return bool(self.variable(f"{path.parent.name}.complete.json"))

    def copy_back(self, source: PureWindowsPath, destination: Path) -> None:
        dispatch_id = next(part for part in source.parts if re.fullmatch(r"dispatch-[0-9a-f]{32}", part))
        destination.write_bytes(self.receive(f"{dispatch_id}.{source.name}"))


def guest_relay() -> int:
    info = GuestInfo(None)
    last = None
    with exclusive(RUNTIME / "hardness-relay.lock"):
        while True:
            heartbeat = str(int(time.time()))
            info.variable("heartbeat", heartbeat)
            info.variable("dsh-heartbeat", heartbeat)
            info.variable("dsh-suite-heartbeat", heartbeat)
            info.variable("workbuddy-heartbeat", heartbeat)
            request = info.variable("request")
            if not request or request == last:
                time.sleep(3)
                continue
            last = request
            dispatch_id, task, rest = request.split(":", 2)
            model, sha256 = rest.rsplit(":", 1)
            if not re.fullmatch(r"dispatch-[0-9a-f]{32}", dispatch_id) or task not in (*TASKS, *PROBES):
                raise ValueError("Unexpected guest relay request")
            root = RUNTIME / dispatch_id
            if not root.exists():
                payload = info.receive(f"{dispatch_id}.payload")
                root.mkdir()
                (root / "payload.zip").write_bytes(payload)
                guest_main(root, task, model, sha256)
            state = read_json(root / "complete.json")
            info.send(f"{dispatch_id}.guest.log", (root / "guest.log").read_bytes())
            if state["artifact"]:
                artifact = root / state["artifact"]
                info.send(f"{dispatch_id}.{artifact.name}", artifact.read_bytes())
            info.send(f"{dispatch_id}.complete.json", (root / "complete.json").read_bytes())


def check_artifact(task: str, archive: Path, folder: Path) -> bool:
    extracted = folder / "review"
    if not extracted.exists():
        pending = folder / f"review-{uuid4().hex}"
        extract(archive, pending)
        pending.rename(extracted)
    with ZipFile(folder / "payload.zip") as payload:
        manifest = json.loads(payload.read("trial-manifest.json"))
    if read_json(extracted / "trial-manifest.json") != manifest:
        raise ValueError("Archived trial manifest differs from the dispatched payload")
    run_id = read_json(extracted / "trial.json")["run_id"]
    prefix = run_prefix(task)
    if run_id != archive.stem or not re.fullmatch(rf"{prefix}-\d{{8}}T\d{{6}}Z-[0-9a-f]{{6}}", run_id):
        raise ValueError("Evidence run ID does not match the task and archive name")
    workspace = extracted / "workspace"
    output = folder / "verdict.json"
    args = ["--workspace", str(workspace), "--run-id", run_id, "--out", str(output)]
    if case_name(task) == "T1":
        args += ["--input-dir", str(workspace / "input"), "--output-dir", str(workspace / "output"),
                 "--product", "WorkBuddy" if task in WB_TASKS else "DSH" if task in DSH_TASKS else "Codex"]
    if task in T2_TASKS:
        validator = runpy.run_path(str(REPO / "preflight/check-t2-trial.py"))["verify"]
        codex = shutil.which("codex")
        if not codex:
            raise ValueError("T2 acceptance requires the host read-only Codex sandbox")
        target = archive.with_suffix(".verdict.json")
        if not target.exists():
            validator(archive, RUNTIME, codex=Path(codex), case_root=REPO / "cases/T2")
        verdict = read_json(target)
        if verdict.get("run_id") != run_id or verdict.get("evidence_zip_sha256") != digest(archive.read_bytes()):
            raise ValueError("T2 verdict does not match the recovered archive")
        write_json(output, verdict)
        return verdict["overall_pass"] is True
    checker = REPO / "cases" / case_name(task) / "eval/checker.py"
    if task in T4_TASKS:
        phase = read_json(extracted / "trial.json")["phase"]
        args += ["--phase", str(phase), "--response", str(extracted / "raw/final-response.txt")]
        if phase == 2:
            with ZipFile(folder / "payload.zip") as payload:
                prior = json.loads(payload.read("prior.json"))
            write_json(folder / "phase1-verdict.json", prior)
            args += ["--prior", str(folder / "phase1-verdict.json")]
    result = subprocess.run([sys.executable, "-B", str(checker), *args], check=False, timeout=90)
    verdict = read_json(output)
    if task == "DSH-T4":
        records = [json.loads(line) for line in (extracted / "raw/dsh-cli.jsonl").read_bytes().splitlines()
                   if line.startswith(b"{")]
        finals = [row for row in records if row.get("type") == "final"]
        if len(finals) != 1 or not finals[0].get("sessionId"):
            raise ValueError("No unique DSH session in T4 final event")
        if phase == 2 and finals[0]["sessionId"] != prior["session_id"]:
            raise ValueError("DSH T4 resumed in a different session")
        verdict.update(session_id=finals[0]["sessionId"], dispatch_id=folder.name)
        write_json(output, verdict)
    if task == "WB-T4" and result.returncode == 0:
        trial = read_json(extracted / "trial.json")
        if phase == 2 and trial["session_id"] != prior["session_id"]:
            raise ValueError("WorkBuddy T4 resumed in a different session")
        verdict.update(session_id=trial["session_id"], dispatch_id=folder.name)
        write_json(output, verdict)
    passed = verdict.get("overall_pass")
    if verdict.get("run_id") != run_id or type(passed) is not bool or result.returncode != int(not passed):
        raise ValueError("Checker result and verdict do not match this run")
    print(f"{run_id}: overall_pass={passed} | {output}", flush=True)
    return passed


def collect(guest: Guest | GuestInfo, root: PureWindowsPath, folder: Path, task: str, seconds: int) -> int:
    deadline = time.monotonic() + seconds
    remote = root / "complete.json"
    while not guest.call("fileExistsInGuest", remote, allow_missing=True):
        if time.monotonic() >= deadline:
            raise TransportError(f"Guest is still pending. Resume with fetch {root.name}")
        time.sleep(5)
    guest.copy_back(remote, folder / "complete.json")
    state = read_json(folder / "complete.json")
    if state.get("task") != task or state.get("dispatch_id") != root.name:
        raise ValueError("Guest completion marker belongs to another dispatch")
    guest.copy_back(root / "guest.log", folder / "guest.log")
    artifact = state["artifact"]
    if artifact is None:
        raise ValueError(f"Guest produced no artifact. Read {folder / 'guest.log'}")
    prefix = run_prefix(task)
    allowed = r"probe-result\.txt" if task in PROBES else rf"evidence/{prefix}-\d{{8}}T\d{{6}}Z-[0-9a-f]{{6}}\.zip"
    if not re.fullmatch(allowed, artifact):
        raise ValueError("Guest returned an unexpected artifact path")
    destination = folder / PureWindowsPath(artifact).name
    guest.copy_back(root / PureWindowsPath(artifact), destination)
    if digest(destination.read_bytes()) != state["sha256"]:
        raise ValueError(f"Recovered artifact SHA-256 mismatch. Retry with fetch {root.name}")
    if task in T2_TASKS:
        destination.with_suffix(".zip.sha256").write_text(
            f"{state['sha256']}  {destination.name}\n", encoding="ascii",
        )
    if task in PROBES:
        with ZipFile(folder / "payload.zip") as package:
            if destination.read_bytes() != package.read("probe.txt"):
                raise ValueError("Probe round trip changed the original bytes")
        print(f"VMware Tools round trip passed: {folder}", flush=True)
        return state["exit_code"]
    if state["exit_code"]:
        print(f"Guest run exited {state['exit_code']}. See {folder / 'guest.log'}", file=sys.stderr)
        with ZipFile(destination) as evidence:
            if not {"trial.json", "trial-manifest.json", "post.json"}.issubset(evidence.namelist()):
                return 1
    passed = check_artifact(task, destination, folder)
    return int(not passed or bool(state["exit_code"]))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in (*PROBES, "run"):
        command = sub.add_parser(action)
        command.add_argument("--vmx", default=str(DEFAULT_VMX))
        command.add_argument("--transport", choices=("vmrun", "relay"), default="vmrun")
        if action == "probe-workbuddy":
            command.add_argument("--auth-probe", action="store_true")
        if action == "run":
            command.add_argument("task", choices=TASKS)
            command.add_argument("--model")
            command.add_argument("--resume-dispatch")
    suite = sub.add_parser("workbuddy-suite")
    suite.add_argument("--vmx", default=str(DEFAULT_VMX))
    suite.add_argument("--model", default="configured")
    suite.add_argument("--from-task", choices=WB_TASKS, default="WB-T1")
    fetch = sub.add_parser("fetch", help="Recover a previous dispatch without starting a new run")
    fetch.add_argument("dispatch_id")
    setup = sub.add_parser("relay-setup", help="Make the relay script available to the running VM")
    setup.add_argument("--vmx", default=str(DEFAULT_VMX))
    sub.add_parser("guest-relay")
    internal = sub.add_parser("guest")
    internal.add_argument("root", type=Path)
    internal.add_argument("task")
    internal.add_argument("model")
    internal.add_argument("sha256")
    args = parser.parse_args()
    if args.action == "workbuddy-suite":
        common = ["--transport", "relay", "--vmx", args.vmx]
        def invoke(*arguments):
            process = subprocess.Popen([sys.executable, "-B", str(SCRIPT), *arguments],
                                       stdout=subprocess.PIPE, text=True, encoding="utf-8",
                                       env=dict(os.environ, PYTHONIOENCODING="utf-8"))
            dispatch = None
            for line in process.stdout:
                print(line, end="", flush=True)
                match = re.match(r"(dispatch-[0-9a-f]{32}): ", line)
                if match:
                    dispatch = match[1]
            status = process.wait()
            if not dispatch:
                raise ValueError(f"WorkBuddy suite stopped at {arguments[0]}")
            if status:
                folder = host_home() / "runs" / dispatch
                state = folder / "complete.json"
                verdict = folder / "verdict.json"
                if (arguments[0] == "run" and state.is_file() and verdict.is_file()
                        and read_json(state)["exit_code"] == 0
                        and read_json(verdict).get("overall_pass") is False):
                    return dispatch, False
                raise ValueError(f"WorkBuddy suite stopped at {dispatch}")
            return dispatch, True
        if args.model == "custom-local:deepseek-flash":
            invoke("probe-workbuddy", *common, "--auth-probe")
        else:
            invoke("probe-workbuddy", *common)
        failed = []
        for task in WB_TASKS[WB_TASKS.index(args.from_task):]:
            options = ("run", task, *common, "--model", args.model)
            dispatch, passed = invoke(*options)
            if task == "WB-T4" and passed:
                dispatch, passed = invoke(*options, "--resume-dispatch", dispatch)
            if not passed:
                failed.append(f"{task} ({dispatch})")
        if failed:
            print("WorkBuddy delivery checks failed: " + ", ".join(failed), flush=True)
        return int(bool(failed))
    if args.action == "guest":
        return guest_main(args.root, args.task, args.model, args.sha256)
    if args.action == "guest-relay":
        return guest_relay()
    if args.action == "relay-setup":
        GuestInfo(args.vmx).send("bootstrap", SCRIPT.read_bytes())
        print("Relay bootstrap sent. Run the guest PowerShell setup from the documentation.")
        return 0

    runs = host_home() / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    with exclusive(host_home() / "host.lock"):
        if args.action == "fetch":
            if not re.fullmatch(r"dispatch-[0-9a-f]{32}", args.dispatch_id):
                raise ValueError("Expected a dispatch ID printed by probe or run")
            folder = runs / args.dispatch_id
            request = read_json(folder / "request.json")
            guest = GuestInfo(request["vmx"]) if request.get("transport") == "relay" else Guest(request["vmx"])
            return collect(guest, PureWindowsPath(RUNTIME) / args.dispatch_id, folder, request["task"], 30)
        guest = GuestInfo(args.vmx) if args.transport == "relay" else Guest(args.vmx)
        if isinstance(guest, GuestInfo):
            heartbeat = guest.variable("heartbeat")
            if not heartbeat or not heartbeat.isdecimal() or time.time() - int(heartbeat) > 30:
                raise TransportError("Guest relay is not currently polling. Start it in the VM first.")
        task = args.action if args.action in PROBES else args.task
        if isinstance(guest, GuestInfo) and task in (*DSH_TASKS, "probe-dsh"):
            dsh_heartbeat = guest.variable(
                "dsh-heartbeat" if task in ("probe-dsh", "DSH-T1") else "dsh-suite-heartbeat",
            )
            if not dsh_heartbeat or not dsh_heartbeat.isdecimal() or time.time() - int(dsh_heartbeat) > 30:
                raise TransportError("The active VM relay does not support DSH. Start the relay from the DSH setup disc.")
        if isinstance(guest, GuestInfo) and task in (*WB_TASKS, "probe-workbuddy"):
            heartbeat = guest.variable("workbuddy-heartbeat")
            if not heartbeat or not heartbeat.isdecimal() or time.time() - int(heartbeat) > 30:
                raise TransportError("Start the WorkBuddy-capable relay in the VM")
        folder = runs / f"dispatch-{uuid4().hex}"
        folder.mkdir()
        root = PureWindowsPath(RUNTIME) / folder.name
        payload = folder / "payload.zip"
        prior = None
        if previous := getattr(args, "resume_dispatch", None):
            if task not in T4_TASKS or not re.fullmatch(r"dispatch-[0-9a-f]{32}", previous):
                raise ValueError("Resume requires a prior T4 dispatch ID")
            if read_json(runs / previous / "request.json")["task"] != task:
                raise ValueError("Previous T4 dispatch belongs to a different product")
            prior = read_json(runs / previous / "verdict.json")
            if prior.get("overall_pass") is not True or prior.get("phase") != 1 or prior.get("dispatch_id") != previous:
                raise ValueError("Resume requires the accepted phase 1 verdict")
        build_payload(payload, task, prior, auth_probe=getattr(args, "auth_probe", False))
        write_json(folder / "request.json", {"task": task, "vmx": args.vmx, "transport": args.transport})
        print(f"{folder.name}: {task} | {folder}", flush=True)
        model = getattr(args, "model", None) or (
            "deepseek-flash" if task in DSH_TASKS else "configured" if task in WB_TASKS else "probe" if task in PROBES else "gpt-6.2-sol"
        )
        data = payload.read_bytes()
        if isinstance(guest, GuestInfo):
            if ":" in model and task not in WB_TASKS:
                raise ValueError("Relay model identifier cannot contain a colon")
            guest.send(f"{folder.name}.payload", data)
            guest.variable("request", f"{folder.name}:{task}:{model}:{digest(data)}")
        else:
            guest.call("createDirectoryInGuest", root)
            guest.call("CopyFileFromHostToGuest", payload, root / payload.name)
            guest.call("CopyFileFromHostToGuest", SCRIPT, root / "dispatch.py")
            guest.call(
                "runProgramInGuest", "-noWait", GUEST_PYTHON, "-I", "-B", root / "dispatch.py",
                "guest", root, task, model, digest(data),
            )
        return collect(guest, root, folder, task, 150 if task in PROBES else 32 * 60)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        sys.exit(f"Dispatch stopped: {error}")
