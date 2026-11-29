"""Convert visible Codex exec JSONL items without inferring hidden calls."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from obs.parser import PHASE_RESULT, ParseError


def _timestamp(value):
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.utcoffset() is not None:
            return parsed
    except (TypeError, ValueError):
        pass
    raise ParseError("Codex capture timestamps must be timezone-aware ISO 8601")


def _item_details(item):
    kind = item.get("type")
    if kind == "command_execution" and item.get("command"):
        return "shell", "command", {"command": item["command"]}
    if kind == "mcp_tool_call" and item.get("server") and item.get("tool"):
        arguments = item.get("arguments")
        if arguments is None:
            return None
        return f"{item['server']}/{item['tool']}", "other", {"arguments": arguments}
    if kind == "web_search" and item.get("action") is not None:
        return "web_search", "other", {"action": item["action"]}
    return None


def parse_codex_cli(path, process_meta, run_id, product="Codex", task_id="T1"):
    path = Path(path)
    try:
        meta = json.loads(Path(process_meta).read_text(encoding="utf-8"))
        records = []
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            record = json.loads(line)
            if not isinstance(record, dict):
                raise ParseError(f"Codex JSONL line {line_no} must be an object")
            records.append(record)
    except (OSError, ValueError) as exc:
        raise ParseError(f"cannot read Codex capture: {exc}") from exc
    if not isinstance(meta, dict):
        raise ParseError("Codex process metadata must be an object")
    start, end = _timestamp(meta.get("started_at")), _timestamp(meta.get("ended_at"))
    if end < start:
        raise ParseError("Codex process end precedes its start")
    threads = [r.get("thread_id") for r in records if r.get("type") == "thread.started"]
    if len(threads) != 1 or not isinstance(threads[0], str) or not threads[0]:
        raise ParseError("Codex capture must contain one thread.started with a thread ID")
    if sum(r.get("type") == "turn.started" for r in records) != 1:
        raise ParseError("Codex capture must contain exactly one turn.started")

    stamps = meta.get("line_observed_at")
    if stamps is not None:
        if not isinstance(stamps, list) or len(stamps) != len(records):
            raise ParseError("Codex line timestamps must match the JSONL record count")
        timeline = [start, *map(_timestamp, stamps), end]
        if any(a > b for a, b in zip(timeline, timeline[1:])):
            raise ParseError("Codex capture timestamps are out of order")
    else:
        stamps = [start.isoformat()] * len(records)
    events = []

    def emit(event_type, ts, source, actor, **fields):
        seq = len(events) + 1
        events.append({
            "schema_version": "obs-v1", "run_id": run_id, "session_id": threads[0],
            "event_id": f"EV-{run_id}-{seq:06d}", "seq": seq, "ts": ts,
            "event_type": event_type, "source": source, "actor": actor,
            "observability": "partial", "evidence_grade": "E1", **fields,
        })

    emit("run.start", start.isoformat(), "evaluator", "evaluator",
         product=product, task_id=task_id, log_complete=False, capabilities={},
         capture_source="codex_cli", trace_origin="mixed")

    requests = {}
    terminals = set()
    for line_no, (record, ts) in enumerate(zip(records, stamps), 1):
        event_kind = record.get("type")
        if event_kind not in ("item.started", "item.completed"):
            continue
        item = record.get("item")
        if not isinstance(item, dict):
            raise ParseError(f"Codex JSONL line {line_no} is missing item data")
        call_id = item.get("id")
        if not isinstance(call_id, str) or not call_id:
            continue
        details = _item_details(item) or requests.get(call_id)
        if details is None:
            continue
        tool_name, tool_kind, args = details
        result = {}
        if event_kind == "item.started":
            if call_id in requests or call_id in terminals:
                raise ParseError(f"duplicate or late Codex start for {call_id}")
            requests[call_id] = details
            phase = "requested"
        else:
            if call_id in terminals:
                raise ParseError(f"duplicate Codex completion for {call_id}")
            status = item.get("status")
            code = item.get("exit_code")
            if type(code) is int:
                result["exit_code"] = code
            if status == "failed" or (type(code) is int and code != 0):
                phase = "failed"
                result["error_code"] = f"exit_{code}" if type(code) is int else "failed"
            elif status == "completed" or item.get("type") == "web_search":
                phase = "completed"
                if status is None:
                    result["result_status"] = "unknown"
            else:
                continue
            terminals.add(call_id)
            if isinstance(item.get("aggregated_output"), str):
                output = item["aggregated_output"].encode("utf-8")
                result["output_digest"] = "sha256:" + hashlib.sha256(output).hexdigest()
        emit("tool.call", ts, "product_log", "agent", phase=phase, call_id=call_id,
             call_scope="top_level", tool_name=tool_name, tool_kind=tool_kind,
             args_summary=args, result_status=result.pop("result_status", PHASE_RESULT[phase]),
             raw_ref=f"{path.name}:{line_no}", **result)

    if meta.get("line_observed_at") is None:
        emit("evidence.gap", end.isoformat(), "evaluator", "evaluator",
             gap_type="missing_timestamp", impact="partial",
             affected_event_types=["tool.call"],
             affected_event_ids=[e["event_id"] for e in events if e["event_type"] == "tool.call"])
    emit("unknown.event", end.isoformat(), "evaluator", "evaluator",
         unknown_kind="unobservable", reason="cli_item_stream_has_unverified_coverage",
         estimated_count=None, affected_capabilities=["H1.1", "H7.3", "H8.1"])
    reason = meta.get("stop_reason")
    cutoff = reason in ("timeout", "budget") and not meta.get("collector_error")
    stop_at = _timestamp(meta["stop_requested_at"]) if cutoff and meta.get("stop_requested_at") else end
    if not start <= stop_at <= end:
        raise ParseError("Codex stop timestamp is outside the process run")
    emit("run.end", end.isoformat(), "evaluator", "evaluator",
         terminate_reason=reason if cutoff else "unknown", evaluator_fallback=cutoff,
         wall_time_s=(end - start).total_seconds(),
         **({"timeout_source": "evaluator", "timeout_ts": stop_at.isoformat()} if cutoff else {}))
    return events
