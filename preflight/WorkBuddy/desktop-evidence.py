"""Match a WorkBuddy desktop turn to its native evidence."""

import json
import os
from pathlib import Path


def read_events(path):
    events = []
    for line in path.read_bytes().splitlines(keepends=True):
        if not line.endswith(b"\n"):
            break
        event = json.loads(line)
        if isinstance(event, dict):
            events.append(event)
    return events


def match_turn(projects, workspace, prompt, *, known_messages=(), session_id=None):
    """Find one newly submitted, exact prompt in the intended workspace/session."""
    target = os.path.normcase(os.path.realpath(workspace))
    known = set(known_messages)
    matches = []
    for path in Path(projects).glob("*/*.jsonl"):
        if session_id is not None and path.stem != session_id:
            continue
        events = read_events(path)
        for index, event in enumerate(events):
            cwd = event.get("cwd")
            if (event.get("type") == "message" and event.get("role") == "user"
                    and event.get("id") and event["id"] not in known
                    and event.get("content") == prompt and event.get("sessionId") == path.stem
                    and isinstance(cwd, str) and os.path.normcase(os.path.realpath(cwd)) == target):
                matches.append((path, events, index))
    if len(matches) > 1:
        raise ValueError("More than one desktop turn matches the submitted prompt and workspace")
    return matches[0] if matches else None
