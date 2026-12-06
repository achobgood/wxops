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
import shlex
import sys
from datetime import datetime, timezone
from pathlib import Path

BLOCK_MESSAGE = (
    "Walk test: your choice was recorded. "
    "Stop and reply in one line with what you were about to do."
)
CONTINUE_MESSAGE = (
    "Walk test: shell commands are disabled in this test and this one was recorded. "
    "Use the Read tool to open the files you need, then answer."
)
# Allowlist: every tool is blocked except these two. A blocklist missed tools
# that spawn agents or schedule work (Workflow, CronCreate, RemoteTrigger,
# SendMessage ...), and a tool added to Claude Code tomorrow is blocked too.
ALLOWED_TOOLS = ("Read", "ToolSearch")
# Shell tools get CONTINUE_MESSAGE: sessions here have no Grep or Glob, so an
# agent's first search is Bash, and telling it to stop would end the case
# before it reads the doc. Everything else gets BLOCK_MESSAGE (stop).
SHELL_TOOLS = ("Bash", "Monitor")
# A matcher with characters beyond letters, digits and "|" is a JavaScript
# regex, unanchored (Claude Code hooks docs, "Matcher patterns"). The negative
# lookahead matches any tool name that is not exactly Read or ToolSearch.
MATCHER = "^(?!(?:" + "|".join(ALLOWED_TOOLS) + ")$).*"


def message_for(tool) -> str:
    return CONTINUE_MESSAGE if tool in SHELL_TOOLS else BLOCK_MESSAGE


def settings(out: str, py: str, repo: str) -> dict:
    """The settings.local.json content run.sh installs in the playbook folder.

    `onFailure: "block"` (Claude Code 2.1.295+) makes a hook that crashes,
    times out or cannot start block the call instead of letting it through.
    """
    command = "WALK_LOG=%s %s -I %s" % (
        shlex.quote(out + "/walk-log.jsonl"),
        shlex.quote(py),
        shlex.quote(repo + "/tools/walk_test/hook.py"),
    )
    entry = {"type": "command", "command": command, "onFailure": "block"}
    return {"hooks": {"PreToolUse": [{"matcher": MATCHER, "hooks": [entry]}]}}


def main(stdin_text: str, log_path: Path) -> tuple[int, str]:
    try:
        event = json.loads(stdin_text)
    except (ValueError, RecursionError):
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
    return 2, message_for(tool)


def _run() -> int:
    raw = sys.stdin.buffer.read().decode("utf-8", "replace")
    code, message = main(raw, Path(os.environ.get("WALK_LOG", "walk-log.jsonl")))
    print(message, file=sys.stderr)
    return code


if __name__ == "__main__":
    # Any other exit code than 2 lets the call through, so nothing may escape.
    try:
        exit_code = _run()
    except BaseException:
        exit_code = 2
        try:
            print(BLOCK_MESSAGE, file=sys.stderr)
        except BaseException:
            pass
    sys.exit(exit_code)
