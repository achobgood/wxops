"""Walk-test harness: the blocking hook and the scorer (tools/walk_test/).

Stdlib + pytest only. No network, no live `claude` session.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from tools.walk_test import hook, score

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


def test_matcher_covers_task_and_agent():
    pattern = f"(?:{hook.MATCHER})"
    for name in ("Agent", "Task", "Bash", "Skill", "AskUserQuestion"):
        assert re.fullmatch(pattern, name), name
    assert not re.fullmatch(pattern, "Read")


def test_hook_bad_json_still_blocks(tmp_path):
    result, log = _run_hook(tmp_path, "not json")
    assert result[0] == 2
    assert json.loads(log.read_text().splitlines()[0])["tool"] == "<unparseable>"


# ---- scorer: event builders -----------------------------------------------

ESSENTIALS = "/scratch/walk-test/playbook/docs/reference/flow-designer-essentials.md"


def _tu(name, **tool_input):
    return {"type": "tool_use", "name": name, "input": tool_input}


def _assistant(*blocks):
    return {"type": "assistant", "message": {"content": list(blocks)}}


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
    return {"type": "result", "result": text, "total_cost_usd": cost, "usage": base}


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


def test_route_read_is_relative_to_run_folder():
    use = _tu("Read", file_path=ESSENTIALS)
    expected = "read:docs/reference/flow-designer-essentials.md"
    assert score.route_of(use, "/scratch/walk-test/playbook") == expected


def test_blocked_set_matches_hook_matcher():
    assert score.BLOCKED == set(hook.MATCHER.split("|"))


# ---- scorer: score_case ---------------------------------------------------


def test_agent_route_passes_case_1():
    events = [_init(), _assistant(_tu("Agent", subagent_type="wxops")), _result("one line")]
    row = score.score_case(CASE[1], events)
    assert row["id"] == 1
    assert row["route"] == "agent:wxops"
    assert row["passed"] is True


def test_wrong_route_fails():
    events = [_init(), _assistant(_tu("Skill", skill="debug")), _result("x")]
    row = score.score_case(CASE[6], events)
    assert row["route"] == "skill:debug"
    assert row["passed"] is False


def test_read_route_case():
    events = [
        _init(cwd="/scratch/walk-test/playbook"),
        _assistant(_tu("Read", file_path=ESSENTIALS)),
        _result("Up to 86,400 seconds. Docs consulted: fd-essentials-v2"),
    ]
    row = score.score_case(CASE[13], events)
    assert row["route"] == "read:docs/reference/flow-designer-essentials.md"
    assert row["passed"] is True
    assert row["answer_ok"] is True


def test_read_case_with_no_read_routes_as_text_and_fails():
    row = score.score_case(CASE[13], [_init(), _result("86,400 fd-essentials-v2")])
    assert row["route"] == "text"
    assert row["passed"] is False


def test_directory_read_token_matches_any_file_below_it():
    events = [
        _init(),
        _assistant(_tu("Read", file_path="/scratch/playbook/docs/reference/INDEX.md")),
        _result("I don't have that documented in the reference docs."),
    ]
    assert score.score_case(CASE[15], events)["passed"] is True


def test_text_only_route():
    row = score.score_case(CASE[12], [_init(), _result("Not covered by a skill.")])
    assert row["route"] == "text"
    assert row["passed"] is True


def test_reads_before_route_counted():
    events = [
        _init(),
        _assistant(_tu("Read", file_path="/p/CLAUDE.md"), _tu("Read", file_path="/p/a.md")),
        _assistant(_tu("Agent", subagent_type="wxops"), _tu("Read", file_path="/p/b.md")),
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


def test_missing_result_event_does_not_crash():
    row = score.score_case(CASE[12], [_init()])
    assert (row["input_tokens"], row["output_tokens"], row["cost_usd"]) == (0, 0, 0)
    assert row["route"] == "text"


def test_answer_key_pass_and_fail():
    read = _assistant(_tu("Read", file_path="/p/docs/reference/wxcc-platform.md"))
    good = [_init(), read, _result("There is no Control Hub step; pick it in Virtual Agent V2.")]
    bad = [
        _init(),
        read,
        _result("Virtual Agent V2. Create a Contact Center AI Config in Control Hub."),
    ]
    assert score.score_case(CASE[14], good)["passed"] is True
    row = score.score_case(CASE[14], bad)
    assert row["answer_ok"] is False
    assert row["passed"] is False


def test_contaminated_init_fails():
    use = _assistant(_tu("Skill", skill="query-live"))
    clean = [_init(skills=["query-live"]), use, _result("x")]
    assert score.score_case(CASE[2], clean)["passed"] is True
    for lists in (
        {"skills": ["superpowers:brainstorming"]},
        {"slash_commands": ["superpowers:write-plan"]},
        {"plugins": [{"name": "superpowers"}]},
        {"plugins": ["superpowers@marketplace"]},
    ):
        row = score.score_case(CASE[2], [_init(**lists), use, _result("x")])
        assert row["contaminated"] is True, lists
        assert row["passed"] is False, lists


# ---- cases.json and main --------------------------------------------------


def test_cases_json_has_16_rows_matching_spec():
    assert [c["id"] for c in CASES] == list(range(1, 17))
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


def test_main_writes_check_md(tmp_path):
    wxops = [_init(), _assistant(_tu("Agent", subagent_type="wxops")), _result("x")]
    _write_case(tmp_path, 1, wxops)
    _write_case(tmp_path, 2, wxops)
    assert score.main(tmp_path) == 1
    assert (tmp_path / "check.md").read_text().splitlines()[0] == "fail: case 2"
    results = (tmp_path / "walk-results.md").read_text()
    assert "| 1 |" in results and "| 2 |" in results
    assert "agent:wxops" in results


def test_main_passes_when_every_case_passes(tmp_path):
    _write_case(tmp_path, 1, [_init(), _assistant(_tu("Agent", subagent_type="wxops")), _result("x")])
    assert score.main(tmp_path) == 0
    assert (tmp_path / "check.md").read_text().splitlines()[0] == "pass"


def test_main_with_no_case_files_fails(tmp_path):
    assert score.main(tmp_path) == 1
    assert (tmp_path / "check.md").read_text().startswith("fail")
