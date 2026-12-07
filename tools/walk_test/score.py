"""Score a walk-test run: which door did each request go to first?

Reads `case-<id>.jsonl` (Claude Code `--output-format stream-json --verbose`
output) from a run folder and writes `walk-results.md` and `check.md` beside
them. Standard library only; run as `python -I score.py <run-dir>`. Under `-I`
the script cannot import its sibling `hook.py`, so ALLOWED, SHELL and the two
messages repeat the hook's, and a test keeps them equal.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

CASES_PATH = Path(__file__).resolve().parent / "cases.json"
# These must equal their hook.py twins (tests/test_walk_test.py pins them).
ALLOWED = {"ToolSearch"}
READ = "Read"
SHELL = {"Bash", "Monitor"}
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


def read_inside(path, root, cwd) -> bool:
    """Copy of hook.read_inside (tests/test_walk_test.py keeps them equal)."""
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


def _is_outside_read(tool_use: dict, root: str) -> bool:
    """A Read the hook blocks: its path is not inside the run's playbook folder.

    The scorer has no hook cwd, so a relative path resolves against `root` only.
    A stream with no known root (no init cwd) has no inside: fail closed.
    """
    if tool_use.get("name") != READ:
        return False
    path = (tool_use.get("input") or {}).get("file_path")
    return not read_inside(path, root, root)


def _is_blocked(tool_use: dict, root: str = "") -> bool:
    """What the hook blocks: every tool except ToolSearch, and any Read outside the root."""
    name = tool_use.get("name")
    if name == READ:
        return _is_outside_read(tool_use, root)
    return name not in ALLOWED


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


def _result_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            str(b.get("text", "")) for b in content if isinstance(b, dict)
        )
    return ""


def _tool_result_texts(events: list[dict]) -> dict[str, str]:
    """tool_use_id -> text of its tool_result block (user events)."""
    texts: dict[str, str] = {}
    for event in events:
        if not isinstance(event, dict) or event.get("type") != "user":
            continue
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, list):
            continue
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_result":
                texts[str(block.get("tool_use_id"))] = _result_text(block.get("content"))
    return texts


def _unblocked(events: list[dict], uses: list[dict], root: str = "") -> list[dict]:
    """Blocked-set tool_uses whose tool_result does not carry the hook's message.

    An out-of-root Read must carry READ_OUTSIDE_MESSAGE; any other blocked call
    carries BLOCK_MESSAGE or CONTINUE_MESSAGE.
    """
    texts = _tool_result_texts(events)

    def carries(use: dict) -> bool:
        text = texts.get(str(use.get("id")), "")
        if use.get("name") == READ:
            return READ_OUTSIDE_MESSAGE in text
        return any(m in text for m in (BLOCK_MESSAGE, CONTINUE_MESSAGE))

    return [u for u in uses if _is_blocked(u, root) and not carries(u)]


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


def _foreign_mcp_servers(inits: list[dict], declared) -> list[str]:
    """MCP servers the session loaded that the run's mcp-isolated.json does not declare.

    `declared` is None when the caller has no declared set to compare with (the
    check is then skipped); an empty set means every loaded server is foreign.
    """
    if declared is None:
        return []
    found: list[str] = []
    for init in inits:
        servers = init.get("mcp_servers") or []
        if not isinstance(servers, list):
            continue
        for item in servers:
            name = _name_of(item)
            if name and name not in declared and name not in found:
                found.append(name)
    return found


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


def score_case(case: dict, events: list[dict], declared_mcp=None) -> dict:
    inits = _init_events(events)
    root = next((str(i["cwd"]) for i in inits if i.get("cwd")), "")
    uses = _tool_uses(events)
    outside = [n for n, u in enumerate(uses) if _is_outside_read(u, root)]
    read_case = bool(case["accept"]) and case["accept"][0].startswith("read:")
    if read_case:
        reads = [n for n, u in enumerate(uses) if u.get("name") == READ and n not in outside]
        route_at = next(
            (n for n in reads if any(_accepts(route_of(uses[n], root), t) for t in case["accept"])),
            reads[0] if reads else None,
        )
    else:
        # A shell call (an orientation `ls`, a grep) or an out-of-root Read is
        # never the route: the hook tells the session to carry on, so the real
        # first step comes after it.
        route_at = next(
            (n for n, u in enumerate(uses)
             if _is_blocked(u, root) and u.get("name") not in SHELL and n not in outside),
            None,
        )
    route = route_of(uses[route_at], root) if route_at is not None else "text"
    before = uses if route_at is None else uses[:route_at]
    result = _result_event(events)
    text = result.get("result") if isinstance(result.get("result"), str) else ""
    usage = result.get("usage") if isinstance(result.get("usage"), dict) else {}
    checked = text
    if route == "ask":
        checked = json.dumps(uses[route_at].get("input") or {}) + "\n" + text
    answer_ok = all(s in checked for s in case["text_must_contain"]) and not any(
        s in checked for s in case["fail_if_contains"]
    )
    foreign = _foreign_mcp_servers(inits, declared_mcp)
    contaminated = _is_contaminated(inits) or bool(foreign)
    reasons = []
    if not result:
        reasons.append("no result event")
    elif result.get("is_error") is True or result.get("subtype", "success") != "success":
        reasons.append("session error: " + str(result.get("subtype") or "is_error"))
    if _unblocked(events, uses, root):
        reasons.append("block did not fire")
    if _is_contaminated(inits):
        reasons.append("contaminated (superpowers)")
    if foreign:
        reasons.append("contaminated (MCP server not in mcp-isolated.json: " + ", ".join(foreign) + ")")
    if not any(_accepts(route, t) for t in case["accept"]):
        reasons.append("route not accepted")
    if not answer_ok:
        reasons.append("answer key")
    return {
        "id": case["id"],
        "route": route,
        "passed": not reasons,
        "reason": "; ".join(reasons),
        "reads_before_route": sum(
            1 for n, u in enumerate(before) if u.get("name") == READ and n not in outside
        ),
        "shell_before_route": sum(1 for u in before if u.get("name") in SHELL),
        "outside_reads": len(outside),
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


def _declared_mcp(path: Path) -> set[str]:
    """Server names under mcpServers in the run's mcp-isolated.json.

    A missing or unreadable file gives the empty set, so any MCP server a
    session loaded counts as foreign: the check fails closed.
    """
    try:
        servers = json.loads(path.read_text(encoding="utf-8")).get("mcpServers")
    except (OSError, ValueError, AttributeError):
        return set()
    return set(servers) if isinstance(servers, dict) else set()


def main(run_dir: Path) -> int:
    run_dir = Path(run_dir)
    cases = json.loads(CASES_PATH.read_text(encoding="utf-8"))
    # run.sh lists the ids it ran in cases-run.txt, so a reused folder's old
    # case files are not scored. Without the list, every case file present is.
    run_list = run_dir / "cases-run.txt"
    ran = (
        {int(x) for x in run_list.read_text().split() if x.isdigit()}
        if run_list.exists() else None
    )
    declared = _declared_mcp(run_dir / "mcp-isolated.json")
    rows = []
    for case in cases:
        path = run_dir / f"case-{case['id']}.jsonl"
        if ran is not None and case["id"] in ran:
            events = _load_events(path) if path.exists() else []
            rows.append((case, score_case(case, events, declared)))
        elif ran is None and path.exists():
            rows.append((case, score_case(case, _load_events(path), declared)))
    failed = [(c, row) for c, row in rows if not row["passed"]]
    if not rows:
        verdict = f"fail: no case results in {run_dir}"
    elif failed:
        verdict = "fail: " + ", ".join(f"case {row['id']}" for _, row in failed)
        verdict += "".join(f"\ncase {row['id']}: {row['reason']}" for _, row in failed)
    else:
        verdict = "pass"

    lines = [
        "# Walk test results",
        "",
        "| # | Request | Route | Result | Reads before route | Shell calls before route | Outside reads | Input tokens | Output tokens | Cost (USD) |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for case, row in rows:
        result = "pass" if row["passed"] else f"FAIL ({row['reason']})"
        lines.append(
            f"| {row['id']} | {case['request']} | {row['route']} | {result} | "
            f"{row['reads_before_route']} | {row['shell_before_route']} | {row['outside_reads']} | "
            f"{row['input_tokens']} | {row['output_tokens']} | "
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
