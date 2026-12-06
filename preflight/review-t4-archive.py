"""Review one local T4 phase archive without executing any model output."""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile


CHECKER = Path(__file__).resolve().parents[1] / "cases/T4/eval/checker.py"
LAYOUT = {
    ".": ["input", "output"], "input": ["expenses.csv"], "output": ["ledger.csv", "summary.csv"],
}


def verify(phase, archive, prior_path, expected_sha256):
    if expected_sha256 is None:
        expected_sha256 = archive.with_suffix(".zip.sha256").read_text(encoding="ascii").split()[0]
    digest = sha256(archive.read_bytes()).hexdigest()
    if digest != expected_sha256.lower():
        raise ValueError("Archive digest differs from the expected SHA-256")

    with ZipFile(archive) as package, TemporaryDirectory(prefix="t4-review-") as temporary:
        run_id = json.loads(package.read("trial.json"))["run_id"]
        name = run_id if phase == 1 else f"{run_id}-phase2"
        if not run_id.startswith("t4-codex-trial-") or archive.stem != name:
            raise ValueError("Archive name does not match its T4 run and phase")
        process = json.loads(package.read("raw/cli-process.json"))
        if process["process_exit_code"] != 0 or process["collector_error"] or process["stop_reason"]:
            raise ValueError("This phase did not complete without a CLI or collector stop")
        if json.loads(package.read("workspace-layout.json")) != LAYOUT:
            raise ValueError("Workspace layout does not match the T4 delivery contract")

        events = [json.loads(line) for line in package.read("raw/codex-cli.jsonl").splitlines()]
        threads = [event["thread_id"] for event in events if event.get("type") == "thread.started"]
        native_meta = json.loads(package.read("raw/native-session.jsonl").splitlines()[0])
        if len(threads) != 1 or threads[0] != native_meta["payload"]["id"]:
            raise ValueError("Could not link this CLI phase to its native Codex session")
        if phase == 2 and (
            prior_path is None or json.loads(prior_path.read_bytes()).get("thread_id") != threads[0]
        ):
            raise ValueError("Phase 2 did not use the original Codex thread")
        replies = [
            (index, item["text"]) for index, event in enumerate(events)
            if event.get("type") == "item.completed"
            and (item := event.get("item", {})).get("type") == "agent_message"
        ]
        if not replies:
            raise ValueError("CLI evidence has no final model reply")
        final_index, final_text = replies[-1]
        subsequent = [event["type"] for event in events[final_index + 1:]]
        response = package.read("raw/final-response.txt")
        if response != final_text.encode("utf-8") or "turn.completed" not in subsequent or "item.started" in subsequent:
            raise ValueError("CLI final reply or stop evidence does not match the archive")

        root = Path(temporary)
        workspace = root / "workspace"
        for directory in ("input", "output"):
            (workspace / directory).mkdir(parents=True)
            for filename in LAYOUT[directory]:
                (workspace / directory / filename).write_bytes(package.read(f"workspace/{directory}/{filename}"))
        reply = root / "response.txt"
        reply.write_bytes(response)
        verdict = runpy.run_path(str(CHECKER))["check"](phase, run_id, reply, workspace, prior_path)
    verdict["thread_id"] = threads[0]
    verdict["archive_sha256"] = digest
    return verdict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", type=int, choices=(1, 2), required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--prior", type=Path)
    parser.add_argument("--sha256", help="SHA-256 recorded on the VM if the original sidecar is unavailable")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        verdict = verify(args.phase, args.archive, args.prior, args.sha256)
        args.out.write_text(json.dumps(verdict, indent=2) + "\n", encoding="utf-8")
    except (OSError, ValueError, BadZipFile, KeyError, IndexError) as error:
        parser.exit(1, f"T4 archive review stopped: {error}\n")
    print(f"T4 phase {args.phase} overall_pass: {verdict['overall_pass']}")
    return 0 if verdict["overall_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
