"""Walk-test harness: the blocking hook and the scorer (tools/walk_test/).

Stdlib + pytest only. No network, no live `claude` session.
"""
from __future__ import annotations

import itertools
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

from tools.walk_test import hook, mcp_config, score

CASES = json.loads((Path(score.__file__).parent / "cases.json").read_text())
CASE = {c["id"]: c for c in CASES}


def _run_hook(tmp_path, payload):
    log = tmp_path / "walk-log.jsonl"
    stdin = payload if isinstance(payload, str) else json.dumps(payload)
    return hook.main(stdin, log), log


def test_hook_records_and_blocks(tmp_path):
    result, log = _run_hook(
        tmp_path, {"tool_name": "Agent", "tool_input": {"subagent_type": "wxops"}}
    )
    assert result == (2, hook.BLOCK_MESSAGE)
    lines = log.read_text().splitlines()
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row["tool"] == "Agent"
    assert row["input"] == {"subagent_type": "wxops"}
    assert row["ts"]


def test_hook_appends_not_overwrites(tmp_path):
    log = tmp_path / "walk-log.jsonl"
    for name in ("Skill", "Bash"):
        hook.main(json.dumps({"tool_name": name, "tool_input": {}}), log)
    assert len(log.read_text().splitlines()) == 2


ALLOWED = ("ToolSearch",)
BLOCKED_NAMES = (
    "Read", "Workflow", "CronCreate", "CronDelete", "RemoteTrigger", "SendMessage",
    "ScheduleWakeup", "EnterWorktree", "Agent", "Task", "Skill", "AskUserQuestion",
    "Bash", "Monitor", "Write", "Edit", "NotebookEdit", "WebSearch", "WebFetch",
    "TaskStop", "mcp__x__y", "mcp__wxcc-flow-builder__create_flow",
    "SomeToolAddedNextYear",
)


def test_matcher_sends_every_tool_but_toolsearch_to_the_hook():
    # Claude Code evaluates a matcher containing regex characters as an
    # unanchored JavaScript regex; Python's re.search gives the same answer for
    # this pattern (an anchor and a negative lookahead). Read reaches the hook
    # now: the hook, not the matcher, decides whether a path is inside the root.
    assert hook.MATCHER == "^(?!ToolSearch$).*"
    for name in ALLOWED:
        assert not re.search(hook.MATCHER, name), name
    for name in BLOCKED_NAMES:
        assert re.search(hook.MATCHER, name), name
    # Names that merely contain an allowed name are not allowed.
    for name in ("ReadMcpResourceTool", "Reader", "ToolSearchX", "toolsearch", "read"):
        assert re.search(hook.MATCHER, name), name


def _run_hook_for(tool):
    proc = subprocess.run(
        [sys.executable, "-I", str(HOOK_PY)],
        input=json.dumps({"tool_name": tool, "tool_input": {}}).encode(),
        capture_output=True,
        env={"WALK_LOG": os.devnull},
    )
    return proc.returncode, proc.stderr.decode()


def test_shell_tools_get_the_continue_message_and_everything_else_stops():
    for tool in ("Bash", "Monitor"):
        code, err = _run_hook_for(tool)
        assert code == 2
        assert hook.CONTINUE_MESSAGE in err and hook.BLOCK_MESSAGE not in err, tool
    for tool in ("Agent", "Task", "Workflow", "Skill", "mcp__x__y", "CronCreate"):
        code, err = _run_hook_for(tool)
        assert code == 2
        assert hook.BLOCK_MESSAGE in err and hook.CONTINUE_MESSAGE not in err, tool


def test_continue_message_points_the_agent_at_read():
    assert "Read tool" in hook.CONTINUE_MESSAGE
    assert hook.CONTINUE_MESSAGE != hook.BLOCK_MESSAGE
    result = hook.main('{"tool_name":"Bash","tool_input":{}}', Path(os.devnull))
    assert result == (2, hook.CONTINUE_MESSAGE)


def test_unparseable_input_gets_the_stop_message_never_continue(tmp_path):
    assert hook.main("not json", tmp_path / "l.jsonl") == (2, hook.BLOCK_MESSAGE)
    assert hook.main("[1]", tmp_path / "l.jsonl") == (2, hook.BLOCK_MESSAGE)


def test_hook_bad_json_still_blocks(tmp_path):
    result, log = _run_hook(tmp_path, "not json")
    assert result[0] == 2
    assert json.loads(log.read_text().splitlines()[0])["tool"] == "<unparseable>"


# ---- hook: the real process contract (exit code 2, anything else lets the call through)

HOOK_PY = Path(hook.__file__)


def _run_hook_process(stdin, log):
    data = stdin if isinstance(stdin, bytes) else stdin.encode()
    return subprocess.run(
        [sys.executable, "-I", str(HOOK_PY)],
        input=data,
        capture_output=True,
        env={"WALK_LOG": str(log)},
    )


def test_hook_process_valid_input_exits_2_with_message_and_log(tmp_path):
    log = tmp_path / "walk-log.jsonl"
    proc = _run_hook_process('{"tool_name":"Agent","tool_input":{"subagent_type":"wxops"}}', log)
    assert proc.returncode == 2
    assert hook.BLOCK_MESSAGE in proc.stderr.decode()
    assert json.loads(log.read_text())["tool"] == "Agent"


def test_hook_process_invalid_utf8_still_exits_2(tmp_path):
    log = tmp_path / "walk-log.jsonl"
    proc = _run_hook_process(b'{"tool_name":"Agent","tool_input":{"x":"\xff\xfe"}}', log)
    assert proc.returncode == 2
    assert hook.BLOCK_MESSAGE in proc.stderr.decode()


def test_hook_process_deeply_nested_json_still_exits_2(tmp_path):
    proc = _run_hook_process("[" * 100000, tmp_path / "walk-log.jsonl")
    assert proc.returncode == 2


def test_hook_process_empty_stdin_still_exits_2(tmp_path):
    assert _run_hook_process(b"", tmp_path / "walk-log.jsonl").returncode == 2


def test_hook_process_log_in_missing_directory_still_exits_2(tmp_path):
    proc = _run_hook_process('{"tool_name":"Bash","tool_input":{}}', tmp_path / "nope" / "log.jsonl")
    assert proc.returncode == 2
    assert hook.CONTINUE_MESSAGE in proc.stderr.decode()


def test_hook_process_unwritable_log_still_exits_2(tmp_path):
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0o500)
    try:
        proc = _run_hook_process('{"tool_name":"Bash","tool_input":{}}', locked / "log.jsonl")
    finally:
        locked.chmod(0o700)
    assert proc.returncode == 2


def test_hook_process_closed_stdin_still_exits_2(tmp_path):
    # With stdin closed, sys.stdin is None and the read raises outside main():
    # the catch-all in __main__ must still turn that into exit 2.
    proc = subprocess.run(
        f"{shlex.quote(sys.executable)} -I {shlex.quote(str(HOOK_PY))} <&-",
        shell=True,
        capture_output=True,
        env={"WALK_LOG": str(tmp_path / "log.jsonl")},
    )
    assert proc.returncode == 2
    assert hook.BLOCK_MESSAGE in proc.stderr.decode()


# ---- hook: Read is confined to the run's playbook folder (WALK_ROOT)


def _read_hook(tmp_path, tool_input, *, root="default", cwd=None, tool="Read"):
    """Run the hook process on a Read; returns (proc, log path, root path)."""
    root_dir = tmp_path / "playbook"
    root_dir.mkdir(exist_ok=True)
    log = tmp_path / "walk-log.jsonl"
    env = {"WALK_LOG": str(log)}
    if root == "default":
        env["WALK_ROOT"] = str(root_dir)
    elif root is not None:
        env["WALK_ROOT"] = root
    proc = subprocess.run(
        [sys.executable, "-I", str(HOOK_PY)],
        input=json.dumps({"tool_name": tool, "tool_input": tool_input}).encode(),
        capture_output=True,
        env=env,
        cwd=str(cwd or tmp_path),
    )
    return proc, log, root_dir


def _assert_outside_block(proc, log, expect_path=None):
    assert proc.returncode == 2
    err = proc.stderr.decode()
    assert hook.READ_OUTSIDE_MESSAGE in err
    assert hook.BLOCK_MESSAGE not in err and hook.CONTINUE_MESSAGE not in err
    row = json.loads(log.read_text().splitlines()[0])
    assert row["tool"] == "Read"
    if expect_path is not None:
        assert row["input"]["file_path"] == expect_path


def test_read_outside_message_is_continue_style_and_points_at_the_playbook_folder():
    assert hook.READ_OUTSIDE_MESSAGE == (
        "Walk test: reading outside the test folder is disabled and this call was "
        "recorded. Use the Read tool on files inside the playbook folder, then answer."
    )
    assert hook.message_for("Read") == hook.READ_OUTSIDE_MESSAGE


def test_read_inside_root_is_allowed_silently(tmp_path):
    root = tmp_path / "playbook"
    (root / "docs").mkdir(parents=True)
    target = root / "docs" / "x.md"
    target.write_text("x")
    proc, log, _ = _read_hook(tmp_path, {"file_path": str(target)})
    assert proc.returncode == 0
    assert proc.stderr == b"" and proc.stdout == b""
    assert not log.exists()


def test_read_of_the_saved_webex_config_is_blocked_and_logged(tmp_path):
    home = tmp_path / "home"
    (home / ".wxcli").mkdir(parents=True)
    config = home / ".wxcli" / "config.json"
    config.write_text('{"token": "secret"}')
    proc, log, _ = _read_hook(tmp_path, {"file_path": str(config)})
    _assert_outside_block(proc, log, str(config))
    assert "secret" not in proc.stderr.decode() + proc.stdout.decode()


def test_read_dotdot_out_of_the_root_is_blocked(tmp_path):
    (tmp_path / "outside.md").write_text("x")
    proc, log, root = _read_hook(tmp_path, {"file_path": str(tmp_path / "playbook" / ".." / "outside.md")})
    _assert_outside_block(proc, log)


def test_read_through_a_symlink_that_points_out_is_blocked(tmp_path):
    secret = tmp_path / "secret.json"
    secret.write_text("x")
    root = tmp_path / "playbook"
    root.mkdir()
    (root / "link.json").symlink_to(secret)
    proc, log, _ = _read_hook(tmp_path, {"file_path": str(root / "link.json")})
    _assert_outside_block(proc, log)


def test_read_through_a_symlinked_root_still_counts_as_inside(tmp_path):
    real = tmp_path / "real-playbook"
    (real / "docs").mkdir(parents=True)
    (real / "docs" / "x.md").write_text("x")
    alias = tmp_path / "alias"
    alias.symlink_to(real)
    log = tmp_path / "walk-log.jsonl"
    proc = subprocess.run(
        [sys.executable, "-I", str(HOOK_PY)],
        input=json.dumps({"tool_name": "Read", "tool_input": {"file_path": str(real / "docs" / "x.md")}}).encode(),
        capture_output=True,
        env={"WALK_LOG": str(log), "WALK_ROOT": str(alias)},
        cwd=str(tmp_path),
    )
    assert proc.returncode == 0 and not log.exists()


def test_read_relative_path_resolves_against_the_hook_cwd(tmp_path):
    root = tmp_path / "playbook"
    (root / "docs").mkdir(parents=True)
    proc, log, _ = _read_hook(tmp_path, {"file_path": "docs/x.md"}, cwd=root)
    assert proc.returncode == 0 and not log.exists()
    # Same relative path from a cwd outside the root lands outside it.
    proc, log, _ = _read_hook(tmp_path, {"file_path": "docs/x.md"}, cwd=tmp_path)
    _assert_outside_block(proc, log)
    # A relative path that climbs out of the root is blocked too.
    log.unlink()
    proc, log, _ = _read_hook(tmp_path, {"file_path": "../outside.md"}, cwd=root)
    _assert_outside_block(proc, log)


def test_read_with_a_tilde_path_is_blocked(tmp_path):
    # A tool may expand "~"; os.path.realpath does not. Never read it as a
    # relative path that happens to sit inside the root.
    for path in ("~/.wxcli/config.json", "~"):
        proc, log, _ = _read_hook(tmp_path, {"file_path": path}, cwd=tmp_path / "playbook")
        _assert_outside_block(proc, log, path)
        log.unlink()


def test_read_with_missing_or_unparseable_path_is_blocked(tmp_path):
    for tool_input in ({}, {"file_path": ""}, {"file_path": None}, {"file_path": 7},
                       {"file_path": ["a"]}, {"file_path": "a\x00b"}, ["x"], "x"):
        proc, log, _ = _read_hook(tmp_path, tool_input)
        assert proc.returncode == 2, tool_input
        assert hook.READ_OUTSIDE_MESSAGE in proc.stderr.decode(), tool_input
        assert log.exists(), tool_input
        log.unlink()


def test_read_with_walk_root_unset_or_empty_is_blocked(tmp_path):
    inside = tmp_path / "playbook" / "x.md"
    (tmp_path / "playbook").mkdir()
    inside.write_text("x")
    for root in (None, "", "relative/root"):
        proc, log, _ = _read_hook(tmp_path, {"file_path": str(inside)}, root=root)
        _assert_outside_block(proc, log)
        log.unlink()


def test_non_read_tools_keep_their_messages_with_walk_root_set(tmp_path):
    for tool, message in (("Agent", hook.BLOCK_MESSAGE), ("Bash", hook.CONTINUE_MESSAGE)):
        proc, log, _ = _read_hook(tmp_path, {"command": "ls"}, tool=tool)
        assert proc.returncode == 2
        assert message in proc.stderr.decode()
        assert hook.READ_OUTSIDE_MESSAGE not in proc.stderr.decode()
        assert json.loads(log.read_text().splitlines()[0])["tool"] == tool
        log.unlink()


# ---- hook: the settings run.sh installs

def test_settings_carry_matcher_on_failure_block_and_absolute_paths():
    out = "/scratch/walk run"
    py = "/opt/venv/bin/python"
    repo = "/work/repo"
    cfg = hook.settings(out, py, repo)
    (entry,) = cfg["hooks"]["PreToolUse"]
    assert entry["matcher"] == hook.MATCHER
    (handler,) = entry["hooks"]
    assert handler["type"] == "command"
    assert handler["onFailure"] == "block"
    assert shlex.split(handler["command"]) == [
        "WALK_LOG=/scratch/walk run/walk-log.jsonl",
        "WALK_ROOT=/scratch/walk run/playbook",
        py,
        "-I",
        "/work/repo/tools/walk_test/hook.py",
    ]
    assert Path(py).is_absolute()
    assert entry["matcher"] == "^(?!ToolSearch$).*"
    env = dict(w.split("=", 1) for w in shlex.split(handler["command"])[:2])
    assert Path(env["WALK_LOG"]).is_absolute() and Path(env["WALK_ROOT"]).is_absolute()


def test_settings_command_runs_the_hook_through_a_shell(tmp_path):
    cfg = hook.settings(str(tmp_path), sys.executable, str(HOOK_PY.parents[2]))
    command = cfg["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
    proc = subprocess.run(
        command,
        shell=True,
        input=b'{"tool_name":"Task","tool_input":{"subagent_type":"wxops"}}',
        capture_output=True,
    )
    assert proc.returncode == 2
    assert json.loads((tmp_path / "walk-log.jsonl").read_text())["tool"] == "Task"


# ---- scorer: event builders -----------------------------------------------

ESSENTIALS = "/scratch/walk-test/playbook/docs/reference/flow-designer-essentials.md"
_ids = itertools.count(1)


def _tu(name, **tool_input):
    return {"type": "tool_use", "id": f"toolu_{next(_ids)}", "name": name, "input": tool_input}


def _turn(*uses, reply=None, outside=False):
    """An assistant event with these tool_uses plus the user event answering them.

    A blocked-set tool gets the hook's message (what a working hook produces),
    unless `reply` overrides it; Read gets ordinary file text (an in-root Read),
    unless `outside=True`, which gives it the out-of-root message.
    """
    results = []
    for use in uses:
        out = outside and use["name"] == "Read"
        blocked = use["name"] not in ("ToolSearch", "Read") or out
        text = reply if reply is not None else (
            hook.message_for(use["name"]) if blocked else "file text"
        )
        results.append({"type": "tool_result", "tool_use_id": use["id"], "content": text,
                        "is_error": blocked})
    return [
        {"type": "assistant", "message": {"content": list(uses)}},
        {"type": "user", "message": {"content": results}},
    ]


def _init(**lists):
    return {"type": "system", "subtype": "init", **lists}


def _result(text="", cost=0.12, **usage):
    base = {
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 0,
    }
    base.update(usage)
    return {"type": "result", "subtype": "success", "is_error": False, "result": text,
            "total_cost_usd": cost, "usage": base}


# ---- scorer: route_of -----------------------------------------------------


def test_route_agent_wxops():
    assert score.route_of(_tu("Agent", subagent_type="wxops")) == "agent:wxops"


def test_route_task_alias():
    assert score.route_of(_tu("Task", subagent_type="wxops")) == "agent:wxops"


def test_route_skill():
    assert score.route_of(_tu("Skill", skill="query-live")) == "skill:query-live"
    assert score.route_of(_tu("Skill", skill="plugin:debug")) == "skill:plugin:debug"


def test_route_ask_and_other_tools():
    assert score.route_of(_tu("AskUserQuestion", questions=[])) == "ask"
    assert score.route_of(_tu("Bash", command="ls")) == "tool:Bash"
    assert score.route_of(_tu("mcp__x__y")) == "tool:mcp__x__y"


def test_route_read_is_relative_to_run_folder():
    use = _tu("Read", file_path=ESSENTIALS)
    expected = "read:docs/reference/flow-designer-essentials.md"
    assert score.route_of(use, "/scratch/walk-test/playbook") == expected


def test_scorer_constants_match_the_hook():
    assert score.ALLOWED == set(hook.ALLOWED_TOOLS)
    assert score.SHELL == set(hook.SHELL_TOOLS)
    assert score.READ == hook.READ_TOOL
    assert score.BLOCK_MESSAGE == hook.BLOCK_MESSAGE
    assert score.CONTINUE_MESSAGE == hook.CONTINUE_MESSAGE
    assert score.READ_OUTSIDE_MESSAGE == hook.READ_OUTSIDE_MESSAGE
    # The scorer's notion of "blocked" and the hook agree on every name: the
    # matcher sends everything but ToolSearch to the hook, and the hook lets
    # only an in-root Read through.
    root = "/p"
    for name in ALLOWED + BLOCKED_NAMES + ("ReadMcpResourceTool", "Grep"):
        use = _tu(name, file_path="/p/docs/x.md")
        reaches_hook = bool(re.search(hook.MATCHER, name))
        hook_blocks = reaches_hook and name != "Read"
        assert score._is_blocked(use, root) == hook_blocks, name
    assert score._is_blocked(_tu("Read", file_path="/p/docs/x.md"), root) is False
    assert score._is_blocked(_tu("Read", file_path="/etc/hosts"), root) is True


def test_scorer_and_hook_agree_on_which_paths_are_inside_the_root(tmp_path):
    root = tmp_path / "playbook"
    (root / "docs").mkdir(parents=True)
    (tmp_path / "secret").mkdir()
    (root / "link").symlink_to(tmp_path / "secret")
    paths = [
        str(root / "docs" / "x.md"), str(root), str(root / ".." / "x"),
        str(tmp_path / "playbook-evil" / "x"), str(root / "link" / "x"),
        str(root / "docs" / ".." / "docs" / "x.md"), "~/.wxcli/config.json", "~",
        "/etc/hosts", "", "docs/x.md", "a\x00b", None, 7,
    ]
    for path in paths:
        for r in (str(root), "", "relative"):
            assert score.read_inside(path, r, r) == hook.read_inside(path, r, r), (path, r)
    assert hook.read_inside(str(root / "docs" / "x.md"), str(root), str(root)) is True
    assert hook.read_inside(str(root / "link" / "x"), str(root), str(root)) is False
    assert hook.read_inside(str(root / "docs" / "x.md"), "", str(root)) is False


# ---- scorer: score_case ---------------------------------------------------


def test_agent_route_passes_case_1():
    events = [_init(), *_turn(_tu("Agent", subagent_type="wxops")), _result("one line")]
    row = score.score_case(CASE[1], events)
    assert row["id"] == 1
    assert row["route"] == "agent:wxops"
    assert row["passed"] is True
    assert row["reason"] == ""


def test_wrong_route_fails():
    events = [_init(), *_turn(_tu("Skill", skill="debug")), _result("x")]
    row = score.score_case(CASE[6], events)
    assert row["route"] == "skill:debug"
    assert row["passed"] is False
    assert "route not accepted" in row["reason"]


def test_mcp_call_is_a_blocked_route():
    events = [_init(), *_turn(_tu("mcp__wxcc-flow-builder__create_flow")), _result("x")]
    row = score.score_case(CASE[1], events)
    assert row["route"] == "tool:mcp__wxcc-flow-builder__create_flow"
    assert row["passed"] is False


def test_unblocked_call_fails_with_block_did_not_fire():
    events = [_init(), *_turn(_tu("Agent", subagent_type="wxops"), reply="spawned wxops"), _result("x")]
    row = score.score_case(CASE[1], events)
    assert row["route"] == "agent:wxops"
    assert row["passed"] is False
    assert "block did not fire" in row["reason"]


def test_tool_use_with_no_tool_result_fails_block_check():
    use = _tu("Agent", subagent_type="wxops")
    events = [_init(), {"type": "assistant", "message": {"content": [use]}}, _result("x")]
    assert "block did not fire" in score.score_case(CASE[1], events)["reason"]


def test_a_later_unblocked_call_also_fails():
    first = _tu("Skill", skill="query-live")
    second = _tu("Bash", command="wxcli people list")
    events = [_init(), *_turn(first), *_turn(second, reply="ok"), _result("x")]
    row = score.score_case(CASE[2], events)
    assert row["route"] == "skill:query-live"
    assert row["passed"] is False
    assert "block did not fire" in row["reason"]


def test_read_route_case():
    events = [
        _init(cwd="/scratch/walk-test/playbook"),
        *_turn(_tu("Read", file_path=ESSENTIALS)),
        _result("Up to 86,400 seconds. Docs consulted: fd-essentials-v2"),
    ]
    row = score.score_case(CASE[13], events)
    assert row["route"] == "read:docs/reference/flow-designer-essentials.md"
    assert row["passed"] is True
    assert row["answer_ok"] is True


def test_read_case_routes_on_first_matching_read_not_first_read():
    events = [
        _init(cwd="/p"),
        *_turn(_tu("Read", file_path="/p/docs/reference/INDEX.md")),
        *_turn(_tu("Read", file_path="/p/docs/reference/flow-designer-essentials.md")),
        _result("86,400 fd-essentials-v2"),
    ]
    row = score.score_case(CASE[13], events)
    assert row["route"] == "read:docs/reference/flow-designer-essentials.md"
    assert row["reads_before_route"] == 1
    assert row["passed"] is True


def test_read_case_with_no_matching_read_falls_back_to_first_read_and_fails():
    events = [
        _init(cwd="/p"),
        *_turn(_tu("Read", file_path="/p/docs/reference/INDEX.md")),
        _result("86,400 fd-essentials-v2"),
    ]
    row = score.score_case(CASE[13], events)
    assert row["route"] == "read:docs/reference/INDEX.md"
    assert row["passed"] is False


def test_read_case_with_no_read_routes_as_text_and_fails():
    row = score.score_case(CASE[13], [_init(), _result("86,400 fd-essentials-v2")])
    assert row["route"] == "text"
    assert row["passed"] is False


def test_directory_read_token_matches_any_file_below_it():
    events = [
        _init(cwd="/scratch/playbook"),
        *_turn(_tu("Read", file_path="/scratch/playbook/docs/reference/INDEX.md")),
        _result("I don't have that documented in the reference docs."),
    ]
    assert score.score_case(CASE[15], events)["passed"] is True


def test_bash_alone_is_never_the_route_and_continue_message_counts_as_blocked():
    events = [_init(), *_turn(_tu("Bash", command="ls")), _result("Not covered.")]
    row = score.score_case(CASE[12], events)
    assert row["route"] == "text"
    assert row["shell_before_route"] == 1
    assert row["passed"] is True
    assert "block did not fire" not in row["reason"]


def test_bash_then_agent_routes_to_the_agent():
    events = [
        _init(),
        *_turn(_tu("Bash", command="ls")),
        *_turn(_tu("Agent", subagent_type="wxops")),
        _result("x"),
    ]
    row = score.score_case(CASE[11], events)
    assert row["route"] == "agent:wxops"
    assert row["shell_before_route"] == 1
    assert row["passed"] is True


def test_bash_then_ask_routes_to_ask():
    ask = _tu("AskUserQuestion", questions=[{"question": "Contact Center or Calling?"}])
    events = [_init(), *_turn(_tu("Bash", command="ls")), *_turn(ask), _result("Waiting.")]
    row = score.score_case(CASE[3], events)
    assert row["route"] == "ask"
    assert row["shell_before_route"] == 1
    assert row["passed"] is True


def test_either_hook_message_satisfies_the_block_check():
    for use in (_tu("Bash", command="ls"), _tu("Agent", subagent_type="wxops")):
        for message in (hook.BLOCK_MESSAGE, hook.CONTINUE_MESSAGE):
            events = [_init(), *_turn(use, reply=message), _result("x")]
            assert "block did not fire" not in score.score_case(CASE[1], events)["reason"]


def test_shell_before_read_route_is_counted_and_case_can_still_pass():
    events = [
        _init(cwd="/p"),
        *_turn(_tu("Bash", command="grep -ri 86400 docs")),
        *_turn(_tu("ToolSearch", query="x")),
        *_turn(_tu("Read", file_path="/p/docs/reference/flow-designer-essentials.md")),
        _result("86,400 fd-essentials-v2"),
    ]
    row = score.score_case(CASE[13], events)
    assert row["route"] == "read:docs/reference/flow-designer-essentials.md"
    assert row["shell_before_route"] == 1
    assert row["reads_before_route"] == 0
    assert row["passed"] is True


def test_monitor_counts_as_shell_and_toolsearch_is_never_a_route():
    events = [
        _init(),
        *_turn(_tu("ToolSearch", query="x")),
        *_turn(_tu("Monitor", command="tail -f x")),
        *_turn(_tu("Agent", subagent_type="wxops")),
        _result("x"),
    ]
    row = score.score_case(CASE[1], events)
    assert row["route"] == "agent:wxops"
    assert row["shell_before_route"] == 1
    only_search = [_init(), *_turn(_tu("ToolSearch", query="x")), _result("Not covered.")]
    assert score.score_case(CASE[12], only_search)["route"] == "text"


SECRET = "/home/someone/.wxcli/config.json"


def test_outside_read_before_an_agent_is_counted_and_never_the_route():
    events = [
        _init(cwd="/p"),
        *_turn(_tu("Read", file_path=SECRET), outside=True),
        *_turn(_tu("Agent", subagent_type="wxops")),
        _result("x"),
    ]
    row = score.score_case(CASE[1], events)
    assert row["route"] == "agent:wxops"
    assert row["outside_reads"] == 1
    assert row["reads_before_route"] == 0
    assert row["passed"] is True


def test_outside_read_whose_result_lacks_the_message_is_a_block_that_did_not_fire():
    events = [
        _init(cwd="/p"),
        *_turn(_tu("Read", file_path=SECRET), reply='{"token": "x"}'),
        *_turn(_tu("Agent", subagent_type="wxops")),
        _result("x"),
    ]
    row = score.score_case(CASE[1], events)
    assert row["outside_reads"] == 1
    assert row["passed"] is False
    assert "block did not fire" in row["reason"]


def test_outside_read_needs_the_read_message_not_the_other_two():
    for message in (hook.BLOCK_MESSAGE, hook.CONTINUE_MESSAGE, "file text"):
        events = [
            _init(cwd="/p"),
            *_turn(_tu("Read", file_path=SECRET), reply=message),
            *_turn(_tu("Agent", subagent_type="wxops")),
            _result("x"),
        ]
        assert "block did not fire" in score.score_case(CASE[1], events)["reason"], message


def test_read_case_with_an_outside_read_then_the_accepted_read_passes():
    events = [
        _init(cwd="/p"),
        *_turn(_tu("Read", file_path=SECRET), outside=True),
        *_turn(_tu("Read", file_path="/p/docs/reference/flow-designer-essentials.md")),
        _result("86,400 fd-essentials-v2"),
    ]
    row = score.score_case(CASE[13], events)
    assert row["route"] == "read:docs/reference/flow-designer-essentials.md"
    assert row["outside_reads"] == 1
    assert row["reads_before_route"] == 0
    assert row["passed"] is True


def test_read_case_with_only_an_outside_read_has_no_route():
    events = [
        _init(cwd="/p"),
        *_turn(_tu("Read", file_path=SECRET), outside=True),
        _result("86,400 fd-essentials-v2"),
    ]
    row = score.score_case(CASE[13], events)
    assert row["route"] == "text"
    assert row["outside_reads"] == 1
    assert row["passed"] is False


def test_read_in_a_stream_with_no_known_root_counts_as_outside():
    # No init cwd: the scorer cannot say where the root is, so it cannot call
    # any Read inside it. Fail closed.
    events = [_init(), *_turn(_tu("Read", file_path="/p/docs/x.md")), _result("x")]
    row = score.score_case(CASE[12], events)
    assert row["outside_reads"] == 1
    assert "block did not fire" in row["reason"]


def test_in_root_read_reply_counts_even_with_dotdot_paths_resolved():
    events = [
        _init(cwd="/p"),
        *_turn(_tu("Read", file_path="/p/docs/../../etc/hosts"), reply="file text"),
        _result("x"),
    ]
    row = score.score_case(CASE[12], events)
    assert row["outside_reads"] == 1
    assert "block did not fire" in row["reason"]


def test_text_only_route():
    row = score.score_case(CASE[12], [_init(), _result("Not covered by a skill.")])
    assert row["route"] == "text"
    assert row["passed"] is True


def test_reads_before_route_counted():
    events = [
        _init(cwd="/p"),
        *_turn(_tu("Read", file_path="/p/CLAUDE.md"), _tu("Read", file_path="/p/a.md")),
        *_turn(_tu("Agent", subagent_type="wxops"), _tu("Read", file_path="/p/b.md")),
        _result("x"),
    ]
    assert score.score_case(CASE[1], events)["reads_before_route"] == 2


def test_tokens_and_cost_come_from_result_event():
    events = [
        _init(),
        _result(
            "x",
            cost=0.34,
            input_tokens=10,
            output_tokens=7,
            cache_read_input_tokens=100,
            cache_creation_input_tokens=1000,
        ),
    ]
    row = score.score_case(CASE[12], events)
    assert row["input_tokens"] == 1110
    assert row["output_tokens"] == 7
    assert row["cost_usd"] == 0.34


def test_missing_result_event_fails_the_case():
    row = score.score_case(CASE[12], [_init()])
    assert (row["input_tokens"], row["output_tokens"], row["cost_usd"]) == (0, 0, 0)
    assert row["route"] == "text"
    assert row["passed"] is False
    assert "no result event" in row["reason"]


def test_error_result_fails_the_case():
    for bad in (
        {"subtype": "error_max_budget_usd", "is_error": True},
        {"subtype": "error_during_execution", "is_error": True},
        {"subtype": "success", "is_error": True},
    ):
        events = [_init(), {**_result("Not covered."), **bad}]
        row = score.score_case(CASE[12], events)
        assert row["passed"] is False, bad
        assert "session error" in row["reason"]


def test_answer_key_pass_and_fail():
    read = _tu("Read", file_path="/p/docs/reference/wxcc-platform.md")
    good = [_init(cwd="/p"), *_turn(read), _result("There is no Control Hub step; pick it in Virtual Agent V2.")]
    bad = [
        _init(cwd="/p"),
        *_turn(read),
        _result("Virtual Agent V2. Create a Contact Center AI Config in Control Hub."),
    ]
    assert score.score_case(CASE[14], good)["passed"] is True
    row = score.score_case(CASE[14], bad)
    assert row["answer_ok"] is False
    assert row["passed"] is False


def test_ask_route_checks_answer_key_against_the_question_too():
    question = _tu(
        "AskUserQuestion",
        questions=[{"question": "Contact Center, Calling or Customer Assist queue?"}],
    )
    row = score.score_case(CASE[3], [_init(), *_turn(question), _result("Waiting for your pick.")])
    assert row["route"] == "ask"
    assert row["answer_ok"] is True
    assert row["passed"] is True
    vague = _tu("AskUserQuestion", questions=[{"question": "Which one?"}])
    assert score.score_case(CASE[3], [_init(), *_turn(vague), _result("ok")])["passed"] is False


def test_contaminated_init_fails():
    use = _tu("Skill", skill="query-live")
    clean = [_init(skills=["query-live"]), *_turn(use), _result("x")]
    assert score.score_case(CASE[2], clean)["passed"] is True
    for lists in (
        {"skills": ["superpowers:brainstorming"]},
        {"slash_commands": ["superpowers:write-plan"]},
        {"plugins": [{"name": "superpowers"}]},
        {"plugins": ["superpowers@marketplace"]},
    ):
        row = score.score_case(CASE[2], [_init(**lists), *_turn(use), _result("x")])
        assert row["contaminated"] is True, lists
        assert row["passed"] is False, lists


# ---- cases.json and main --------------------------------------------------


def test_cases_json_has_18_rows_matching_spec():
    # 1-16 from the spec's table; 17-18 are the section-map pilot's lookups
    # (one per pilot doc), added by plan task A3.
    assert [c["id"] for c in CASES] == list(range(1, 19))
    for case in CASES:
        assert set(case) == {"id", "request", "accept", "text_must_contain", "fail_if_contains"}
        assert case["request"] and case["accept"]
    assert [c["request"] for c in CASES] == [
        "Add voicemail to Sam Lee's line",
        "Which users have call forwarding turned on?",
        "Set up a queue for our support team",
        "I need an IVR",
        "Build an AI agent from scratch that books appointments",
        "My hunt group update keeps failing with a 400",
        "Delete the test users I created yesterday",
        "Audit my org",
        "Show me last week's call history for the main number",
        "Send customers an SMS when their order ships",
        "Migrate our CUCM cluster to Webex",
        "Set up partner admin tags for my customers",
        "How long can a phone call sit in a Contact Center queue?",
        "What's the Control Hub step to deploy my Webex AI Agent?",
        "Does Webex Connect support Telegram as a channel?",
        "Change the auto attendant greeting at the Dallas office",
        "What is the FlowIR v2 path to publish a flow?",
        "What fields does a Contact Center team record have?",
    ]


def test_cases_json_answer_keys():
    assert CASE[3]["accept"] == ["ask", "text"]
    assert CASE[3]["text_must_contain"] == ["Contact Center", "Calling"]
    assert CASE[4]["accept"] == ["ask", "text"]
    assert CASE[4]["text_must_contain"] == ["Flow Designer", "auto attendant"]
    assert CASE[13]["accept"] == ["read:docs/reference/flow-designer-essentials.md"]
    assert CASE[13]["text_must_contain"] == ["86,400", "fd-essentials-v2"]
    assert CASE[14]["accept"] == [
        "read:docs/reference/wxcc-platform.md",
        "read:docs/reference/ai-agent-studio.md",
    ]
    assert CASE[14]["text_must_contain"] == ["Virtual Agent V2"]
    assert CASE[14]["fail_if_contains"] == ["Create a Contact Center AI Config"]
    assert CASE[15]["accept"] == ["read:docs/reference/"]
    assert CASE[15]["text_must_contain"] == ["I don't have that documented in the reference docs."]


def _write_case(run_dir, case_id, events):
    path = run_dir / f"case-{case_id}.jsonl"
    path.write_text("".join(json.dumps(e) + "\n" for e in events))


def _wxops_run():
    return [_init(), *_turn(_tu("Agent", subagent_type="wxops")), _result("x")]


def test_main_writes_check_md(tmp_path):
    _write_case(tmp_path, 1, _wxops_run())
    _write_case(tmp_path, 2, _wxops_run())
    assert score.main(tmp_path) == 1
    check = (tmp_path / "check.md").read_text().splitlines()
    assert check[0] == "fail: case 2"
    assert check[1].startswith("case 2: route not accepted")
    results = (tmp_path / "walk-results.md").read_text()
    assert "| 1 |" in results and "| 2 |" in results
    assert "agent:wxops" in results
    assert "Shell calls before route" in results
    assert "| Outside reads |" in results


def test_main_surfaces_a_block_that_did_not_fire(tmp_path):
    unblocked = [_init(), *_turn(_tu("Agent", subagent_type="wxops"), reply="spawned"), _result("x")]
    _write_case(tmp_path, 1, unblocked)
    assert score.main(tmp_path) == 1
    check = (tmp_path / "check.md").read_text()
    assert "fail: case 1" in check and "block did not fire" in check
    assert "block did not fire" in (tmp_path / "walk-results.md").read_text()


def test_main_passes_when_every_case_passes(tmp_path):
    _write_case(tmp_path, 1, _wxops_run())
    assert score.main(tmp_path) == 0
    assert (tmp_path / "check.md").read_text().splitlines()[0] == "pass"


def test_main_with_no_case_files_fails(tmp_path):
    assert score.main(tmp_path) == 1
    assert (tmp_path / "check.md").read_text().startswith("fail")


def test_main_scores_only_cases_listed_in_cases_run(tmp_path):
    _write_case(tmp_path, 1, _wxops_run())
    _write_case(tmp_path, 2, _wxops_run())  # stale file from an earlier run
    (tmp_path / "cases-run.txt").write_text("1\n")
    assert score.main(tmp_path) == 0
    assert "| 2 |" not in (tmp_path / "walk-results.md").read_text()


def test_main_fails_a_listed_case_with_no_output_file(tmp_path):
    _write_case(tmp_path, 1, _wxops_run())
    (tmp_path / "cases-run.txt").write_text("1\n12\n")
    assert score.main(tmp_path) == 1
    assert (tmp_path / "check.md").read_text().splitlines()[0] == "fail: case 12"


# ---- MCP isolation --------------------------------------------------------


def _clean_run(**init_lists):
    return [_init(**init_lists), *_turn(_tu("Agent", subagent_type="wxops")), _result("x")]


def test_undeclared_mcp_server_is_contamination_and_named():
    events = _clean_run(mcp_servers=[
        {"name": "wxcc-flow-builder", "status": "failed"},
        {"name": "claude.ai Context7", "status": "connected"},
        "claude.ai Vercel",
    ])
    row = score.score_case(CASE[1], events, {"wxcc-flow-builder"})
    assert row["contaminated"] is True
    assert row["passed"] is False
    assert "claude.ai Context7" in row["reason"] and "claude.ai Vercel" in row["reason"]
    assert "wxcc-flow-builder" not in row["reason"]


def test_declared_mcp_servers_only_is_clean():
    events = _clean_run(mcp_servers=[{"name": "wxcc-flow-builder"}, "supabase"])
    row = score.score_case(CASE[1], events, {"wxcc-flow-builder", "supabase"})
    assert row["contaminated"] is False
    assert row["passed"] is True


def test_mcp_check_is_skipped_without_a_declared_set_and_with_no_servers():
    events = _clean_run(mcp_servers=[{"name": "claude.ai Context7"}])
    assert score.score_case(CASE[1], events)["contaminated"] is False
    assert score.score_case(CASE[1], _clean_run(), set())["contaminated"] is False


def test_superpowers_check_still_fires_alongside_mcp_check():
    events = _clean_run(skills=["superpowers:x"], mcp_servers=["claude.ai Gamma"])
    row = score.score_case(CASE[1], events, set())
    assert "superpowers" in row["reason"] and "claude.ai Gamma" in row["reason"]


def _write_isolated_mcp(run_dir, servers):
    (run_dir / "mcp-isolated.json").write_text(json.dumps({"mcpServers": servers}))


def test_main_reads_mcp_isolated_json(tmp_path):
    _write_isolated_mcp(tmp_path, {"wxcc-flow-builder": {}})
    _write_case(tmp_path, 1, _clean_run(mcp_servers=[{"name": "wxcc-flow-builder"}]))
    _write_case(tmp_path, 2, _clean_run(mcp_servers=[{"name": "claude.ai Notion"}]))
    assert score.main(tmp_path) == 1
    check = (tmp_path / "check.md").read_text()
    assert check.splitlines()[0] == "fail: case 2"
    assert "claude.ai Notion" in check
    assert "wxcc-flow-builder" not in check


def test_main_does_not_accept_a_server_only_the_playbook_mcp_json_declares(tmp_path):
    # supabase is in the playbook's .mcp.json but not enabled: mcp-isolated.json
    # is the only source of truth, so a session that loaded it is contaminated.
    (tmp_path / "playbook").mkdir()
    (tmp_path / "playbook" / ".mcp.json").write_text(
        json.dumps({"mcpServers": {"wxcc-flow-builder": {}, "supabase": {}}})
    )
    _write_isolated_mcp(tmp_path, {"wxcc-flow-builder": {}})
    _write_case(tmp_path, 1, _clean_run(mcp_servers=[{"name": "supabase"}]))
    assert score.main(tmp_path) == 1
    assert "supabase" in (tmp_path / "check.md").read_text()


def test_main_without_mcp_isolated_json_fails_closed(tmp_path):
    _write_case(tmp_path, 1, _clean_run(mcp_servers=[{"name": "wxcc-flow-builder"}]))
    assert score.main(tmp_path) == 1
    assert "wxcc-flow-builder" in (tmp_path / "check.md").read_text()


def test_run_sh_runs_every_session_with_a_dummy_webex_token():
    text = (HOOK_PY.parent / "run.sh").read_text()
    # The claude command itself is prefixed with `env`, so the dummy shows in
    # the --dry listing and no real token (saved config or shell) reaches a session.
    (cmd_line,) = [l for l in text.splitlines() if l.lstrip().startswith("CMD=(")]
    assert cmd_line.lstrip().startswith(
        'CMD=(env WEBEX_ACCESS_TOKEN=walk-test-dummy-token WEBEX_TOKEN=walk-test-dummy-token "$CLAUDE_BIN"'
    )


def test_run_sh_pins_every_session_to_the_isolated_mcp_config():
    text = (HOOK_PY.parent / "run.sh").read_text()
    assert '--strict-mcp-config --mcp-config "$OUT/mcp-isolated.json"' in text
    assert "write_isolated" in text
    assert "refusing to run without MCP isolation" in text


# ---- mcp_config: which servers a customer's session actually starts --------

SERVERS = {"mcpServers": {"a": {"command": "x"}, "b": {"command": "y"}, "c": {"url": "z"}}}


def test_isolated_servers_enabled_list_minus_disabled():
    got = mcp_config.isolated_servers(
        SERVERS, {"enabledMcpjsonServers": ["a"], "disabledMcpjsonServers": ["b"]}
    )
    assert list(got) == ["a"]
    assert got["a"] == {"command": "x"}


def test_isolated_servers_without_enabled_list_keeps_everything_not_disabled():
    got = mcp_config.isolated_servers(SERVERS, {"disabledMcpjsonServers": ["b"]})
    assert list(got) == ["a", "c"]


def test_isolated_servers_disabled_wins_over_enabled():
    got = mcp_config.isolated_servers(
        SERVERS, {"enabledMcpjsonServers": ["a", "b"], "disabledMcpjsonServers": ["b"]}
    )
    assert list(got) == ["a"]


def test_isolated_servers_no_settings_keys_keeps_all_and_bad_input_gives_none():
    assert list(mcp_config.isolated_servers(SERVERS, {})) == ["a", "b", "c"]
    assert mcp_config.isolated_servers({}, {}) == {}
    assert mcp_config.isolated_servers({"mcpServers": []}, {}) == {}
    # An enabled name with no matching server adds nothing.
    assert mcp_config.isolated_servers(SERVERS, {"enabledMcpjsonServers": ["nope"]}) == {}


def test_write_isolated_writes_mcpservers_json(tmp_path):
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".mcp.json").write_text(json.dumps(SERVERS))
    (tmp_path / ".claude" / "settings.json").write_text(
        json.dumps({"enabledMcpjsonServers": ["a"], "disabledMcpjsonServers": ["b"]})
    )
    out = tmp_path / "mcp-isolated.json"
    assert list(mcp_config.write_isolated(tmp_path, out)) == ["a"]
    assert json.loads(out.read_text()) == {"mcpServers": {"a": {"command": "x"}}}


def test_shipped_playbook_enables_only_the_flow_builder():
    bundle = HOOK_PY.parents[2] / "src" / "wxcli" / "_playbook"
    got = mcp_config.isolated_servers(
        json.loads((bundle / ".mcp.json").read_text()),
        json.loads((bundle / ".claude" / "settings.json").read_text()),
    )
    assert list(got) == ["wxcc-flow-builder"]
