"""Install the pinned DSH runtime from its offline VM setup disc."""

from hashlib import file_digest
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


MEDIA = Path(__file__).resolve().parent
ROOT = Path(r"C:\eval")


def main():
    manifest = json.loads((MEDIA / "setup-manifest.json").read_text(encoding="utf-8"))
    for name in ("dsh-runtime.zip", "hardness-relay-dsh.py"):
        with (MEDIA / name).open("rb") as stream:
            if file_digest(stream, "sha256").hexdigest() != manifest[name]:
                raise ValueError(f"DSH setup file digest mismatch: {name}")

    runtime = ROOT / "runtime/dsh"
    (ROOT / "runtime").mkdir(parents=True, exist_ok=True)
    if not runtime.exists():
        with TemporaryDirectory(prefix="dsh-stage-", dir=ROOT / "runtime") as temporary:
            stage = Path(temporary) / "dsh"
            with ZipFile(MEDIA / "dsh-runtime.zip") as archive:
                archive.extractall(stage)
            stage.rename(runtime)
    node = runtime / "node.exe"
    cli = runtime / "node_modules/@deepseek-ai/dsh/lib/bin.js"
    version = subprocess.check_output([str(node), str(cli), "--version"], text=True, timeout=40).strip()
    if version != "0.2.2-rc.5":
        raise ValueError(f"Unexpected DSH version in {runtime}: {version}")

    relay = ROOT / "hardness-relay-dsh.py"
    shutil.copyfile(MEDIA / relay.name, relay)
    if not (ROOT / "dsh-provider.xml").exists():
        shell = Path(r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe")
        subprocess.run([
            str(shell), "-NoProfile", "-Command",
            "$p=Read-Host 'Enter the DeepSeek API key for this VM' -AsSecureString; "
            "if ($p.Length -eq 0) { exit 1 }; "
            "$c=New-Object System.Management.Automation.PSCredential('deepseek',$p); "
            "$c | Export-Clixml -LiteralPath 'C:\\eval\\dsh-provider.xml'",
        ], check=True)
    print(f"DSH {version} installed. Starting the updated relay.", flush=True)
    return subprocess.run([sys.executable, "-I", "-B", str(relay), "guest-relay"], check=False).returncode


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"DSH setup stopped: {error}", file=sys.stderr)
        raise SystemExit(1)
