"""Probe client connectivity with a fixed synthetic prompt at DeepSeek."""
import argparse
import http.client
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MODEL = "deepseek-flash"
PROMPT = "Reply with exactly this single word: ALPHA"
ROUTES = {"responses", "chat/completions"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("codex", "node", "dsh", "scratch", "out"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--workbuddy-only", action="store_true")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    secret = os.environ.pop("DEEPSEEK_API_KEY")
    evidence = {}

    class Relay(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            parts = self.path.strip("/").split("/", 2)
            if len(parts) != 3 or parts[0] not in evidence or parts[1] != "v1" or parts[2] not in ROUTES:
                self.send_error(404)
                return
            client, _, route = parts
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 1000000:
                self.send_error(413)
                return
            request = json.loads(self.rfile.read(size))
            stream = request.get("stream") is True
            record = {"route": route, "requested_model": request.get("model"), "stream": stream,
                      "response_models": [], "response_id": None, "request_id": None}
            evidence[client]["requests"].append(record)
            if record["requested_model"] != MODEL or len(evidence[client]["requests"]) > 4:
                self.send_error(400)
                return
            # Only the synthetic probe goes upstream. Client instructions and tools stay local.
            body = {"model": MODEL, "stream": stream}
            if route == "responses":
                body.update(input=PROMPT, max_output_tokens=256)
            else:
                body.update(messages=[{"role": "user", "content": PROMPT}],
                            thinking={"type": "disabled"}, max_tokens=256)
            upstream = http.client.HTTPSConnection("api.deepseek.com", timeout=40)
            try:
                upstream.request("POST", "/" + route, json.dumps(body), {
                    "Content-Type": "application/json", "Authorization": f"Bearer {secret}"})
                response = upstream.getresponse()
                record["status"] = response.status
                record["request_id"] = response.getheader("x-request-id")
                self.send_response(response.status)
                self.send_header("Content-Type", response.getheader("Content-Type", "application/json"))
                self.end_headers()
                if stream and response.status == 200:
                    for line in iter(response.readline, b""):
                        if line.startswith(b"data:") and line[5:].strip().startswith(b"{"):
                            self.capture(record, json.loads(line[5:]))
                        self.wfile.write(line)
                        self.wfile.flush()
                else:
                    payload = response.read()
                    if response.status == 200:
                        self.capture(record, json.loads(payload))
                    self.wfile.write(payload)
            except (OSError, http.client.HTTPException) as error:
                record["transport_error"] = type(error).__name__
            finally:
                upstream.close()

        @staticmethod
        def capture(record, event):
            obj = event.get("response", event)
            model = obj.get("model")
            if model and model not in record["response_models"]:
                record["response_models"].append(model)
            record["response_id"] = obj.get("id") or record["response_id"]

    args.out = args.out.resolve()
    env = {key: value for key, value in os.environ.items() if key.upper() in {
        "PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "PATHEXT", "USERPROFILE",
        "APPDATA", "LOCALAPPDATA"}}
    with tempfile.TemporaryDirectory(dir=args.scratch.resolve()) as temporary:
        root = Path(temporary)
        with ThreadingHTTPServer(("127.0.0.1", args.port), Relay) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            url = f"http://127.0.0.1:{server.server_port}"
            if args.workbuddy_only:
                evidence["workbuddy"] = {"requests": []}
                print(f"WorkBuddy URL: {url}/workbuddy/v1/chat/completions", flush=True)
                deadline = time.monotonic() + 300
                try:
                    while time.monotonic() < deadline:
                        args.out.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
                        time.sleep(1)
                finally:
                    server.shutdown()
                return
            patch = root / "dsh-model.yml"
            patch.write_text(f"""- id: agent-default-model
  config: {{provider: probe, model: {MODEL}}}
- id: llm-pi-ai
  config:
    providers:
      probe:
        api: openai-completions
        apiKeyEnv: DSH_PROBE_DUMMY
        baseURL: {url}/dsh/v1
        models:
          - id: {MODEL}
""", encoding="utf-8")
            commands = {
                "codex": (
                    [str(args.codex.resolve()), "exec", "--json", "--ephemeral",
                     "--skip-git-repo-check", "--sandbox", "read-only", "--disable", "apps",
                     "--disable", "memories", "-c", 'web_search="disabled"',
                     "-c", 'model_provider="probe"', "-c", 'model_providers.probe.name="probe"',
                     "-c", f'model_providers.probe.base_url="{url}/codex/v1"',
                     "-c", 'model_providers.probe.wire_api="responses"', "-m", MODEL, PROMPT],
                    env,
                ),
                "dsh": (
                    [str(args.node.resolve()), str(args.dsh.resolve()), "--profile", "headless",
                     "--patch", str(patch), "--json", "--permission-mode", "read-only",
                     "--approval-policy", "never", PROMPT],
                    {**env, "DSH_HOME": str(root / "dsh"), "DSH_TELEMETRY_MODE": "DISABLED",
                     "DSH_PROBE_DUMMY": "synthetic"},
                ),
            }
            try:
                for client, (command, client_env) in commands.items():
                    run_dir = root / client
                    # The DSH home is independent from the working directory.
                    run_dir = run_dir.with_name(run_dir.name + "-workspace")
                    run_dir.mkdir()
                    evidence[client] = {"requests": []}
                    try:
                        process = subprocess.run(command, cwd=run_dir, env=client_env,
                                                 capture_output=True, timeout=95)
                        evidence[client].update(exit=process.returncode,
                                                marker_in_stdout=b"ALPHA" in process.stdout)
                        if process.returncode:
                            evidence[client]["stderr_tail"] = process.stderr.decode("utf-8", "replace")[-500:]
                    except subprocess.TimeoutExpired:
                        evidence[client]["timeout"] = True
            finally:
                server.shutdown()
    args.out.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
