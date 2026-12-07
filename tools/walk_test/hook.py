"""PreToolUse hook for the walk test: record the attempted call, then block it.

The walk test asks a headless Claude Code session what it would do first. This
hook appends the tool name and input to a log, then exits 2 so the call never
runs. Blocking on unreadable input is deliberate: failing open would let a real
Agent or Bash call through to a live org.

Stdlib only. Run as `python -I hook.py` with env WALK_LOG set to the log path and
WALK_ROOT set to the run's playbook folder (a Read outside it is blocked).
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
READ_OUTSIDE_MESSAGE = (
    "Walk test: reading outside the test folder is disabled and this call was recorded. "
    "Use the Read tool on files inside the playbook folder, then answer."
)
# Allowlist: every tool is blocked except these. A blocklist missed tools
# that spawn agents or schedule work (Workflow, CronCreate, RemoteTrigger,
# SendMessage ...), and a tool added to Claude Code tomorrow is blocked too.
# ToolSearch never reaches the hook (the matcher skips it). Read does reach it
# and is allowed only for a path inside the run's playbook folder (WALK_ROOT):
# the saved Webex token sits in ~/.wxcli/config.json, one Read away.
ALLOWED_TOOLS = ("ToolSearch",)
READ_TOOL = "Read"
# Shell tools get CONTINUE_MESSAGE: sessions here have no Grep or Glob, so an
# agent's first search is Bash, and telling it to stop would end the case
# before it reads the doc. Everything else gets BLOCK_MESSAGE (stop). A Read
# outside the root gets READ_OUTSIDE_MESSAGE, also "carry on".
SHELL_TOOLS = ("Bash", "Monitor")
# A matcher with characters beyond letters, digits and "|" is a JavaScript
# regex, unanchored (Claude Code hooks docs, "Matcher patterns"). The negative
# lookahead matches any tool name that is not exactly ToolSearch.
MATCHER = "^(?!ToolSearch$).*"


def message_for(tool) -> str:
    if tool == READ_TOOL:
        return READ_OUTSIDE_MESSAGE
    return CONTINUE_MESSAGE if tool in SHELL_TOOLS else BLOCK_MESSAGE


def read_inside(path, root, cwd) -> bool:
    """True only if `path` really lies inside `root` (symlinks and `..` resolved).

    A relative path resolves against `cwd` and against `root`; both must land
    inside. "~" paths, empty or non-string paths and an empty or relative root
    are refused: this fails closed, and any error counts as outside. The scorer
    carries a copy (score.read_inside); a test keeps the two equal.
    """
    try:
        if not isinstance(path, str) or not path or path.startswith("~"):
            return False
        if not isinstance(root, str) or not os.path.isabs(root):
            return False
        real_root = os.path.realpath(root)
        if real_root == os.sep:
            return False
        bases = [cwd, root] if not os.path.isabs(path) else [root]
        for base in bases:
            if not isinstance(base, str) or not os.path.isabs(base):
                return False
            real = os.path.realpath(os.path.join(base, path))
            if real != real_root and not real.startswith(real_root + os.sep):
                return False
        return True
    except (ValueError, OSError, TypeError):
        return False


def settings(out: str, py: str, repo: str) -> dict:
    """The settings.local.json content run.sh installs in the playbook folder.

    `onFailure: "block"` (Claude Code 2.1.295+) makes a hook that crashes,
    times out or cannot start block the call instead of letting it through.
    WALK_ROOT is the playbook folder run.sh builds: the only place a Read may go.
    """
    command = "WALK_LOG=%s WALK_ROOT=%s %s -I %s" % (
        shlex.quote(out + "/walk-log.jsonl"),
        shlex.quote(out + "/playbook"),
        shlex.quote(py),
        shlex.quote(repo + "/tools/walk_test/hook.py"),
    )
    entry = {"type": "command", "command": command, "onFailure": "block"}
    return {"hooks": {"PreToolUse": [{"matcher": MATCHER, "hooks": [entry]}]}}


def main(stdin_text: str, log_path: Path, root: str | None = None) -> tuple[int, str]:
    """Return (exit code, stderr message). An in-root Read is (0, "") and not logged."""
    try:
        event = json.loads(stdin_text)
    except (ValueError, RecursionError):
        event = None
    if isinstance(event, dict):
        tool = event.get("tool_name", "<unparseable>")
        tool_input = event.get("tool_input", {})
    else:
        tool, tool_input = "<unparseable>", {}
    if tool == READ_TOOL and isinstance(tool_input, dict):
        if read_inside(tool_input.get("file_path"), root, os.getcwd()):
            return 0, ""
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
    code, message = main(
        raw, Path(os.environ.get("WALK_LOG", "walk-log.jsonl")), os.environ.get("WALK_ROOT")
    )
    if message:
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
