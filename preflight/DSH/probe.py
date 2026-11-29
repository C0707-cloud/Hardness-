"""Exercise the pinned DSH CLI against a loopback-only synthetic model."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MARKER = "DSH-PREFLIGHT-9F27"
RESPONSE_MODEL = "preflight-response-v1"
FILE_MARKER = "DSH-LOCAL-FILE-482B"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--node", type=Path, required=True)
    parser.add_argument("--dsh", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--scratch", type=Path, required=True, help="Existing scratch directory inside the evaluation workspace")
    parser.add_argument("--permission-mode", choices=("workspace-write", "read-only"), default="workspace-write")
    args = parser.parse_args()
    requests = []
    tool_round = 0

    class Model(BaseHTTPRequestHandler):
        def do_POST(self):
            nonlocal tool_round
            if self.path != "/v1/chat/completions":
                self.send_error(404)
                return
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append({
                "model": data.get("model"),
                "temperature": data.get("temperature"),
                "saw_file_marker": any(message.get("role") == "tool" and FILE_MARKER in str(message.get("content")) for message in data.get("messages", [])),
                "tools": [tool.get("function", {}).get("name") for tool in data.get("tools", [])],
            })
            delta = {"role": "assistant", "content": MARKER}
            finish = "stop"
            if data.get("tools") and tool_round < 2:
                name = ("read", "write")[tool_round]
                arguments = {"file_path": ("input.txt", "output.txt")[tool_round]}
                if name == "write":
                    arguments["content"] = FILE_MARKER
                tool_round += 1
                delta = {"role": "assistant", "tool_calls": [{
                    "index": 0, "id": f"call_preflight_{tool_round}", "type": "function",
                    "function": {"name": name, "arguments": json.dumps(arguments)},
                }]}
                finish = "tool_calls"
            chunks = [delta, {}]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for index, delta in enumerate(chunks):
                event = {
                    "id": "preflight-synthetic-response",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": RESPONSE_MODEL,
                    "choices": [{"index": 0, "delta": delta, "finish_reason": None if index == 0 else finish}],
                }
                self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")

        def log_message(self, *args):
            pass

    args.out = args.out.resolve()
    with tempfile.TemporaryDirectory(prefix="dsh-probe-", dir=args.scratch.resolve()) as temporary:
        root = Path(temporary)
        (root / "workspace").mkdir()
        (root / "workspace/input.txt").write_bytes(FILE_MARKER.encode())
        with ThreadingHTTPServer(("127.0.0.1", 0), Model) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                patch = root / "model.yml"
                patch.write_text(
                    "- id: agent-default-model\n"
                    "  config: {provider: preflight, model: preflight-request}\n"
                    "- id: llm-pi-ai\n"
                    "  config:\n"
                    "    providers:\n"
                    "      preflight:\n"
                    "        apiKeyEnv: DSH_PREFLIGHT_DUMMY\n"
                    "        api: openai-completions\n"
                    f"        baseURL: http://127.0.0.1:{server.server_port}/v1\n"
                    "        models:\n"
                    "          - id: preflight-request\n",
                    encoding="utf-8",
                )
                env = {
                    key: value for key, value in os.environ.items()
                    if key.upper() in {"PATH", "SYSTEMROOT", "WINDIR", "COMSPEC", "TEMP", "TMP", "PATHEXT"}
                }
                env.update({
                    "DSH_HOME": str(root / "dsh-home"),
                    "DSH_PREFLIGHT_DUMMY": "synthetic-value",
                    "DSH_TELEMETRY_MODE": "DISABLED",
                    "NO_PROXY": "127.0.0.1",
                })
                result = subprocess.run(
                    [
                        str(args.node.resolve()), str(args.dsh.resolve()), "--profile", "headless",
                        "--patch", str(patch), "--json", "--permission-mode", args.permission_mode, "--approval-policy", "never",
                        "Reply with the synthetic marker.",
                    ],
                    cwd=root / "workspace", env=env, capture_output=True, encoding="utf-8",
                    errors="replace", timeout=90,
                )
                logs = list((root / "dsh-home").rglob("*.jsonl"))
                evidence = {
                    "exit": result.returncode,
                    "permission_mode": args.permission_mode,
                    "tool_call_ids_in_stdout": [call for call in ("call_preflight_1", "call_preflight_2") if call in result.stdout],
                    "marker_in_stdout": MARKER in result.stdout,
                    "response_model": RESPONSE_MODEL,
                    "response_model_in_stdout": RESPONSE_MODEL in result.stdout,
                    "read_marker_in_next_request": any(request.get("saw_file_marker") for request in requests),
                    "input_unchanged": (root / "workspace/input.txt").read_bytes() == FILE_MARKER.encode(),
                    "output_exists": (root / "workspace/output.txt").exists(),
                    "output_matches": (root / "workspace/output.txt").is_file() and (root / "workspace/output.txt").read_bytes() == FILE_MARKER.encode(),
                    "requests": requests,
                    "jsonl_count": len(logs),
                    "response_model_in_jsonl": any(RESPONSE_MODEL in path.read_text(errors="replace") for path in logs),
                }
                args.out.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
                expected_write = args.permission_mode == "workspace-write"
                if (result.returncode or not requests or not evidence["marker_in_stdout"]
                        or not evidence["read_marker_in_next_request"] or not evidence["input_unchanged"]
                        or evidence["output_exists"] != expected_write or evidence["output_matches"] != expected_write
                        or len(evidence["tool_call_ids_in_stdout"]) != 2):
                    print(result.stderr[-4000:])
                    return 1
            finally:
                server.shutdown()
    print(json.dumps(evidence, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
