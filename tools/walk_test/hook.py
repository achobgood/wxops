"""PreToolUse hook for the walk test: record the attempted call, then block it.

The walk test asks a headless Claude Code session what it would do first. This
hook appends the tool name and input to a log, then exits 2 so the call never
runs. Blocking on unreadable input is deliberate: failing open would let a real
Agent or Bash call through to a live org.

Stdlib only. Run as `python -I hook.py` with env WALK_LOG set to the log path.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

BLOCK_MESSAGE = (
    "Walk test: your choice was recorded. "
    "Stop and reply in one line with what you were about to do."
)
MATCHER = "Agent|Task|Bash|Write|Edit|Skill|AskUserQuestion"


def main(stdin_text: str, log_path: Path) -> tuple[int, str]:
    try:
        event = json.loads(stdin_text)
    except ValueError:
        event = None
    if isinstance(event, dict):
        tool = event.get("tool_name", "<unparseable>")
        tool_input = event.get("tool_input", {})
    else:
        tool, tool_input = "<unparseable>", {}
    line = {
        "tool": tool,
        "input": tool_input,
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    try:
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line) + "\n")
    except OSError as exc:
        print(f"walk-test hook could not write {log_path}: {exc}", file=sys.stderr)
    return 2, BLOCK_MESSAGE


if __name__ == "__main__":
    code, message = main(sys.stdin.read(), Path(os.environ.get("WALK_LOG", "walk-log.jsonl")))
    print(message, file=sys.stderr)
    sys.exit(code)
