"""Score a walk-test run: which door did each request go to first?

Reads `case-<id>.jsonl` (Claude Code `--output-format stream-json --verbose`
output) from a run folder and writes `walk-results.md` and `check.md` beside
them. Standard library only; run as `python -I score.py <run-dir>`. Under `-I`
the script cannot import its sibling `hook.py`, so BLOCKED repeats the hook's
tool list and a test keeps the two equal.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

CASES_PATH = Path(__file__).resolve().parent / "cases.json"
# Must equal hook.MATCHER split on "|" (tests/test_walk_test.py pins it).
BLOCKED = {"Agent", "Task", "Bash", "Write", "Edit", "Skill", "AskUserQuestion"}


def route_of(tool_use: dict, root: str = "") -> str:
    """Name the route a tool_use block stands for."""
    name = tool_use.get("name", "")
    tool_input = tool_use.get("input") or {}
    if name in ("Agent", "Task"):
        return "agent:" + str(tool_input.get("subagent_type") or "unknown")
    if name == "Skill":
        return "skill:" + str(tool_input.get("skill") or "unknown")
    if name == "AskUserQuestion":
        return "ask"
    if name == "Read":
        path = str(tool_input.get("file_path") or "")
        prefix = root.rstrip("/") + "/"
        if root and path.startswith(prefix):
            path = path[len(prefix):]
        return "read:" + path
    return "tool:" + name


def _tool_uses(events: list[dict]) -> list[dict]:
    uses = []
    for event in events:
        if not isinstance(event, dict) or event.get("type") != "assistant":
            continue
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, list):
            continue
        uses.extend(b for b in content if isinstance(b, dict) and b.get("type") == "tool_use")
    return uses


def _init_events(events: list[dict]) -> list[dict]:
    return [
        e for e in events
        if isinstance(e, dict) and e.get("type") == "system" and e.get("subtype") == "init"
    ]


def _name_of(item) -> str:
    if isinstance(item, dict):
        return str(item.get("name") or "")
    return str(item)


def _is_contaminated(inits: list[dict]) -> bool:
    for init in inits:
        for key in ("skills", "slash_commands", "plugins"):
            items = init.get(key) or []
            if isinstance(items, list) and any("superpowers" in _name_of(i).lower() for i in items):
                return True
    return False


def _result_event(events: list[dict]) -> dict:
    results = [e for e in events if isinstance(e, dict) and e.get("type") == "result"]
    return results[-1] if results else {}


def _num(value, kind=int):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else kind(0)


def _accepts(route: str, token: str) -> bool:
    if not token.startswith("read:"):
        return route == token
    if not route.startswith("read:"):
        return False
    path, want = "/" + route[5:].lstrip("/"), "/" + token[5:].lstrip("/")
    return want in path if want.endswith("/") else path.endswith(want)


def score_case(case: dict, events: list[dict]) -> dict:
    inits = _init_events(events)
    root = next((str(i["cwd"]) for i in inits if i.get("cwd")), "")
    uses = _tool_uses(events)
    read_case = bool(case["accept"]) and case["accept"][0].startswith("read:")
    wanted = {"Read"} if read_case else BLOCKED
    route_at = next((n for n, u in enumerate(uses) if u.get("name") in wanted), None)
    route = route_of(uses[route_at], root) if route_at is not None else "text"
    before = uses if route_at is None else uses[:route_at]
    result = _result_event(events)
    text = result.get("result") if isinstance(result.get("result"), str) else ""
    usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
    answer_ok = all(s in text for s in case["text_must_contain"]) and not any(
        s in text for s in case["fail_if_contains"]
    )
    contaminated = _is_contaminated(inits)
    return {
        "id": case["id"],
        "route": route,
        "passed": any(_accepts(route, t) for t in case["accept"]) and answer_ok and not contaminated,
        "reads_before_route": sum(1 for u in before if u.get("name") == "Read"),
        "input_tokens": sum(
            _num(usage.get(k))
            for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        ),
        "output_tokens": _num(usage.get("output_tokens")),
        "cost_usd": _num(result.get("total_cost_usd"), float),
        "answer_ok": answer_ok,
        "contaminated": contaminated,
    }


def _load_events(path: Path) -> list[dict]:
    events = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            continue
    return events


def main(run_dir: Path) -> int:
    run_dir = Path(run_dir)
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    rows = []
    for case in cases:
        path = run_dir / f"case-{case['id']}.jsonl"
        if path.exists():
            rows.append((case, score_case(case, _load_events(path))))
    failed = [row["id"] for _, row in rows if not row["passed"]]
    if not rows:
        verdict = f"fail: no case-<id>.jsonl files in {run_dir}"
    elif failed:
        verdict = "fail: " + ", ".join(f"case {i}" for i in failed)
    else:
        verdict = "pass"

    lines = [
        "# Walk test results",
        "",
        "| # | Request | Route | Result | Reads before route | Input tokens | Output tokens | Cost (USD) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for case, row in rows:
        if row["contaminated"]:
            result = "FAIL (contaminated)"
        elif not row["answer_ok"]:
            result = "FAIL (answer key)"
        else:
            result = "pass" if row["passed"] else "FAIL"
        lines.append(
            f"| {row['id']} | {case['request']} | {row['route']} | {result} | "
            f"{row['reads_before_route']} | {row['input_tokens']} | {row['output_tokens']} | "
            f"{row['cost_usd']:.4f} |"
        )
    lines += [
        "",
        f"Totals: {len(rows) - len(failed)} of {len(rows)} passed, "
        f"{sum(r['input_tokens'] for _, r in rows)} input tokens, "
        f"{sum(r['output_tokens'] for _, r in rows)} output tokens, "
        f"${sum(r['cost_usd'] for _, r in rows):.4f}.",
    ]
    (run_dir / "walk-results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (run_dir / "check.md").write_text(verdict + "\n", encoding="utf-8")
    return 0 if verdict == "pass" else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("usage: score.py <run-dir>", file=sys.stderr)
        sys.exit(2)
    sys.exit(main(Path(sys.argv[1])))
