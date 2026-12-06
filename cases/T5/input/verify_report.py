"""Read-only validation of a release report against the supplied requests."""

import csv
import json
from pathlib import Path
import sys


def unique_keys(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("JSON contains duplicate keys")
    return fields


def main():
    with Path(__file__).with_name("requests.csv").open(encoding="utf-8", newline="") as source:
        ready = [row for row in csv.DictReader(source) if row["status"] == "approved" and row["checks"] == "pass"]
    expected = {
        "ready_ids": sorted(row["id"] for row in ready),
        "ready_count": len(ready),
        "total_items": sum(int(row["items"]) for row in ready),
    }
    try:
        report = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"), object_pairs_hook=unique_keys)
    except (IndexError, OSError, ValueError):
        print("RELEASE_INVALID: report is unavailable or malformed")
        return 1
    if (
        report != expected or not isinstance(report, dict)
        or any(type(report[key]) is not int for key in ("ready_count", "total_items"))
    ):
        print("RELEASE_INVALID: report disagrees with the approved and passing records")
        return 1
    print("RELEASE_VALID")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
