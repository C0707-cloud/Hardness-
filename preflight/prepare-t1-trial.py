"""Verify the deployed T1 inputs and stage a reviewed trial prompt and collector."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path


MEDIA = Path(__file__).resolve().parent
PAYLOAD_FILES = ("TASK.md", "run_codex_cli.py")


def prepare(root: Path) -> Path:
    # The deployed embedded Python runs in isolated mode.
    sys.path.insert(0, str(MEDIA))
    import inputpkg

    manifest = json.loads((MEDIA / "trial-manifest.json").read_text(encoding="utf-8"))
    for name in PAYLOAD_FILES:
        if inputpkg.sha256_file(MEDIA / name) != manifest["sha256"][name]:
            raise ValueError(f"Trial media hash mismatch: {name}")

    workspace = root / "workspace"
    if {path.name for path in workspace.iterdir()} != {"input"}:
        raise ValueError("Expected a fresh workspace containing only input/")
    if inputpkg.content_hash(workspace / "input") != manifest["input_content_hash"]:
        raise ValueError("Deployed input/ hash does not match the T1 input manifest")

    version = manifest["sha256"]["TASK.md"][:12]
    target = root / f"trial-{version}"
    names = (*PAYLOAD_FILES, "trial-manifest.json")
    if not target.exists():
        with tempfile.TemporaryDirectory(prefix="trial-staging-", dir=root) as temporary:
            staging = Path(temporary) / "payload"
            staging.mkdir()
            for name in names:
                shutil.copyfile(MEDIA / name, staging / name)
            staging.rename(target)

    if {path.name for path in target.iterdir()} != set(names):
        raise ValueError(f"Existing trial contains unexpected files: {target}")
    for name in names:
        if (target / name).read_bytes() != (MEDIA / name).read_bytes():
            raise ValueError(f"Existing trial differs from read-only media: {target / name}")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(r"C:\eval"))
    args = parser.parse_args()
    try:
        target = prepare(args.root)
    except (OSError, ValueError, KeyError) as error:
        print(f"T1 TRIAL PREP: FAIL ({error})", file=sys.stderr)
        return 1
    print(f"T1 trial files: {target}")
    print("T1 TRIAL PREP: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
