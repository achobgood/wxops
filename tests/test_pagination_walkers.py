"""The two page-walkers `follow_pagination` could never see, plus the guarantee
that adding them changed no command's default.

Contact Center (`page`/`pageSize`) and SCIM (`startIndex`/`count`) send no
`Link` header, so the existing Link walker returns their first page and stops —
96 and 5 of the 210 single-fetch list commands respectively. These back `--all`.

No network: a fake session records the params of every request and replays
canned pages. Imports only stdlib/pytest and in-repo modules, and builds nothing
from conftest, so it satisfies the .gitignore negation criteria.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from wxcli.auth import WebexSession, _items_of

REPO = Path(__file__).resolve().parent.parent


class FakeSession(WebexSession):
    """A WebexSession whose _request replays pages and records what was asked."""

    def __init__(self, pages):
        self.pages = list(pages)
        self.calls: list[dict] = []

    def _request(self, method, url, params=None, **kw):  # type: ignore[override]
        self.calls.append(dict(params or {}))
        body = self.pages[len(self.calls) - 1] if len(self.calls) <= len(self.pages) else {}

        class _R:
            is_success = True
            content = b"x"
            headers: dict = {}

            def json(self_inner):
                return body

        return _R()


def page(key, n, start=0):
    return {key: [{"id": start + i} for i in range(n)]}


# ── Contact Center: page / pageSize ──────────────────────────────────────────


class TestFollowPageParam:
    def test_walks_until_a_short_page(self):
        s = FakeSession([page("data", 200), page("data", 200, 200), page("data", 7, 400)])
        out = list(s.follow_page_param("u", item_key="data", page_size=200))
        assert len(out) == 407
        assert [c["page"] for c in s.calls] == [0, 1, 2]

    def test_a_single_short_page_makes_one_request(self):
        s = FakeSession([page("data", 3)])
        assert len(list(s.follow_page_param("u", item_key="data", page_size=200))) == 3
        assert len(s.calls) == 1

    def test_an_exactly_full_final_page_costs_one_empty_request(self):
        """Documented cost of terminating on a short page rather than a total."""
        s = FakeSession([page("data", 200), page("data", 0, 200)])
        assert len(list(s.follow_page_param("u", item_key="data", page_size=200))) == 200
        assert len(s.calls) == 2

    def test_it_sends_the_page_size_it_walks_by(self):
        """If the request size and the termination test disagree, the walk stops
        early on the first page and silently truncates."""
        s = FakeSession([page("data", 50)])
        list(s.follow_page_param("u", item_key="data", page_size=50))
        assert s.calls[0]["pageSize"] == 50

    def test_a_caller_supplied_page_size_is_respected(self):
        s = FakeSession([page("data", 10), page("data", 2, 10)])
        out = list(s.follow_page_param("u", params={"pageSize": 10}, item_key="data"))
        assert len(out) == 12
        assert all(c["pageSize"] == 10 for c in s.calls)

    def test_caller_params_survive_every_page(self):
        s = FakeSession([page("data", 5), page("data", 1, 5)])
        list(s.follow_page_param("u", params={"orgId": "abc", "pageSize": 5},
                                 item_key="data"))
        assert all(c["orgId"] == "abc" for c in s.calls)

    def test_it_pages_with_the_size_name_the_endpoint_declares(self):
        """cc-flow list: the Flows endpoints take `size`. Sending `pageSize`
        was ignored server-side, the default page of 10 came back, and the walk
        stopped at 10 of 56 (live, 2026-10-13)."""
        s = FakeSession([page("data", 200), page("data", 7, 200)])
        out = list(s.follow_page_param("u", item_key="data", size_param="size"))
        assert len(out) == 207
        assert all("size" in c and "pageSize" not in c for c in s.calls)

    def test_a_declared_total_extends_past_a_capped_page(self):
        """The CC specs say an over-max size is silently adjusted down, so a
        capped page looks exactly like a last page. A total says otherwise."""
        def capped(n, start):
            return {"data": [{"id": start + i} for i in range(n)],
                    "meta": {"totalRecords": 250}}
        s = FakeSession([capped(100, 0), capped(100, 100), capped(50, 200)])
        out = list(s.follow_page_param("u", item_key="data", page_size=200))
        assert len(out) == 250
        assert [c["page"] for c in s.calls] == [0, 1, 2]

    def test_a_wrong_total_is_bounded_by_an_empty_page(self):
        s = FakeSession([{"data": [{"id": 1}], "totalRecords": 999}, {"data": []}])
        assert len(list(s.follow_page_param("u", item_key="data"))) == 1
        assert len(s.calls) == 2

    def test_empty_first_page_terminates(self):
        s = FakeSession([{"data": []}])
        assert list(s.follow_page_param("u", item_key="data")) == []
        assert len(s.calls) == 1

    def test_a_server_that_ignores_page_cannot_loop_forever(self, monkeypatch, capsys):
        """Without a cap this hangs until the caller's timeout kills it, which
        in this project's agent harness kills the subagent with no output."""
        monkeypatch.setenv("WXCLI_MAX_PAGES", "5")
        # never a short page, and every page distinct — the repeat guard below
        # cannot see this one, only the page cap can
        s = FakeSession([page("data", 10, 10 * i) for i in range(50)])
        out = list(s.follow_page_param("u", item_key="data", page_size=10))
        assert len(s.calls) == 5
        assert len(out) == 50

    def test_hitting_the_cap_says_the_result_is_incomplete(self, monkeypatch, capsys):
        monkeypatch.setenv("WXCLI_MAX_PAGES", "3")
        s = FakeSession([page("data", 10, 10 * i) for i in range(20)])
        list(s.follow_page_param("u", item_key="data", page_size=10))
        err = capsys.readouterr().err
        assert "INCOMPLETE" in err and "WXCLI_MAX_PAGES" in err

    def test_scim_is_capped_too(self, monkeypatch):
        monkeypatch.setenv("WXCLI_MAX_PAGES", "4")
        s = FakeSession([page("Resources", 10, 10 * i) for i in range(50)])
        list(s.follow_scim("u", count=10))
        assert len(s.calls) == 4

    def test_a_server_repeating_its_page_stops_at_the_first_repeat(self, capsys):
        """/v1/tasks declares only `pageSize` ("offset-based pagination", no
        offset parameter). Live it honours `page` (2026-10-13: 226 tasks, 2
        requests, all unique), but a server that ignored `page` would answer
        every request with the same full page: the short-page stop never fires
        and the walk used to yield that page until the 1000-page cap. Stop on
        the first repeat, never yield it, and say the result is INCOMPLETE."""
        s = FakeSession([page("data", 10)] * 1000)
        out = list(s.follow_page_param("u", item_key="data", page_size=10))
        assert len(s.calls) == 2
        assert len(out) == 10 and len({r["id"] for r in out}) == 10
        err = capsys.readouterr().err
        assert "INCOMPLETE" in err and "page 1" in err

    def test_scim_repeat_guard(self, capsys):
        s = FakeSession([page("Resources", 10)] * 1000)
        out = list(s.follow_scim("u", count=10))
        assert len(s.calls) == 2 and len(out) == 10
        assert "INCOMPLETE" in capsys.readouterr().err

    def test_distinct_full_pages_are_not_mistaken_for_repeats(self):
        s = FakeSession([page("data", 10), page("data", 10, 10), page("data", 3, 20)])
        assert len(list(s.follow_page_param("u", item_key="data", page_size=10))) == 23


# ── --offset on a page-numbered endpoint ─────────────────────────────────────


class PagedServer(WebexSession):
    """Serves records 0..total-1 by `page`/<size_param>, the way CC does — and,
    like CC, IGNORES `start`/`max` entirely. `cap` silently lowers an
    over-large page size; `declare_total` toggles the body's total."""

    def __init__(self, total, cap=None, declare_total=True, size_param="pageSize",
                 key="data"):
        self.records = [{"id": i} for i in range(total)]
        self.cap, self.declare_total = cap, declare_total
        self.size_param, self.key = size_param, key
        self.calls: list[dict] = []

    def _request(self, method, url, params=None, **kw):  # type: ignore[override]
        params = dict(params or {})
        self.calls.append(params)
        size = int(params.get(self.size_param) or 10)
        if self.cap:
            size = min(size, self.cap)
        page = int(params.get("page") or 0)
        body = {self.key: self.records[page * size:(page + 1) * size]}
        if self.declare_total:
            body["meta"] = {"totalRecords": len(self.records)}

        class _R:
            is_success = True
            content = b"x"
            headers: dict = {}

            def json(self_inner):
                return body

        return _R()


class TestFetchFromOffset:
    """Issue 1 (2026-10-13): `--offset` sent `start`, which page-numbered
    endpoints ignore — `cc-flow list --offset 10` returned page 0 again, exit 0.
    The generated page-numbered commands now call fetch_from_offset."""

    def ids(self, rows):
        return [r["id"] for r in rows]

    def test_offset_on_a_page_boundary_is_one_request(self):
        s = PagedServer(56)
        out = s.fetch_from_offset("u", offset=20, count=10)
        assert self.ids(out) == list(range(20, 30))
        assert s.calls == [{"pageSize": 10, "page": 2}]
        assert "start" not in s.calls[0]

    def test_offset_mid_page_spans_two_pages_record_exactly(self):
        s = PagedServer(56)
        out = s.fetch_from_offset("u", offset=25, count=10)
        assert self.ids(out) == list(range(25, 35))
        assert [c["page"] for c in s.calls] == [2, 3]

    def test_default_count_and_explicit_page_size(self):
        s = PagedServer(500)
        assert len(s.fetch_from_offset("u", offset=150)) == 100   # DEFAULT_OFFSET_WINDOW
        s = PagedServer(500)
        out = s.fetch_from_offset("u", params={"pageSize": "7", "page": "9"}, offset=3)
        assert self.ids(out) == list(range(3, 10))   # --page is overridden

    def test_offset_past_the_end_is_empty_and_silent(self, capsys, monkeypatch):
        monkeypatch.delenv("WXCLI_NO_PAGE_WARN", raising=False)
        s = PagedServer(56)
        assert s.fetch_from_offset("u", offset=100, count=10) == []
        assert capsys.readouterr().err == ""

    def test_tail_window_is_short_and_silent(self, capsys, monkeypatch):
        monkeypatch.delenv("WXCLI_NO_PAGE_WARN", raising=False)
        s = PagedServer(56)
        assert self.ids(s.fetch_from_offset("u", offset=50, count=10)) == list(range(50, 56))
        assert capsys.readouterr().err == ""

    def test_more_records_print_the_next_offset(self, capsys, monkeypatch):
        monkeypatch.delenv("WXCLI_NO_PAGE_WARN", raising=False)
        s = PagedServer(56)
        s.fetch_from_offset("u", offset=25, count=10, remedies=("all", "offset"))
        assert "--offset 35 " in capsys.readouterr().err

    def test_no_total_looks_one_record_ahead(self, capsys, monkeypatch):
        monkeypatch.delenv("WXCLI_NO_PAGE_WARN", raising=False)
        s = PagedServer(30, declare_total=False)
        assert self.ids(s.fetch_from_offset("u", offset=10, count=10,
                                            remedies=("all", "offset"))) == list(range(10, 20))
        assert "--offset 20 " in capsys.readouterr().err
        s = PagedServer(20, declare_total=False)
        assert self.ids(s.fetch_from_offset("u", offset=10, count=10)) == list(range(10, 20))
        assert capsys.readouterr().err == ""

    def test_a_server_cap_replans_with_the_served_size(self):
        """Asked for 50, served 20: page 1 at size 50 would be records 20..39
        under the cap, not 50..99. Re-plan once with the size actually served."""
        s = PagedServer(300, cap=20)
        out = s.fetch_from_offset("u", offset=50, count=50)
        assert self.ids(out) == list(range(50, 100))

    def test_flows_size_name(self):
        s = PagedServer(56, size_param="size")
        out = s.fetch_from_offset("u", offset=12, count=5, size_param="size")
        assert self.ids(out) == list(range(12, 17))
        assert all("pageSize" not in c for c in s.calls)


# ── SCIM: startIndex / count ─────────────────────────────────────────────────


class TestFollowScim:
    def test_start_index_is_one_based_and_advances(self):
        s = FakeSession([page("Resources", 100), page("Resources", 4, 100)])
        out = list(s.follow_scim("u", count=100))
        assert len(out) == 104
        assert [c["startIndex"] for c in s.calls] == [1, 101]

    def test_total_results_ends_the_walk(self):
        pages = [{"Resources": [{"id": i} for i in range(2)], "totalResults": 2}]
        s = FakeSession(pages)
        assert len(list(s.follow_scim("u", count=2))) == 2
        assert len(s.calls) == 1

    def test_a_server_that_omits_total_results_still_terminates(self):
        s = FakeSession([page("Resources", 2), page("Resources", 1, 2)])
        assert len(list(s.follow_scim("u", count=2))) == 3
        assert len(s.calls) == 2


# ── the wrapper-shape extractor ──────────────────────────────────────────────


class TestItemsOf:
    @pytest.mark.parametrize("body,expected", [
        ({"items": [1, 2]}, [1, 2]),
        ({"data": [1]}, [1]),
        ({"Resources": [1, 2, 3]}, [1, 2, 3]),
        ([1, 2], [1, 2]),
        ({"meta": {}, "data": []}, []),
        ({"nothing": 1}, []),
        (None, []),
    ])
    def test_shapes(self, body, expected):
        assert _items_of(body, "items") == expected


# ── the guarantee: no command's DEFAULT changed ──────────────────────────────


class TestDefaultsUnchanged:
    """--all is opt-in. Adding it must not move a single command into the
    fetch-everything-by-default branch — that branch is gated on the spec
    declaring a Link header, exactly as it was before.
    """

    @staticmethod
    def _count(pattern: str, tree: str | None = None) -> int:
        cmds = REPO / "src/wxcli/commands"
        total = 0
        if tree is None:
            for f in sorted(cmds.glob("*.py")):
                total += len(re.findall(pattern, f.read_text()))
            return total
        files = subprocess.run(
            ["git", "ls-tree", "-r", "--name-only", tree, "src/wxcli/commands/"],
            capture_output=True, text=True, cwd=REPO).stdout.split()
        for f in files:
            if not f.endswith(".py"):
                continue
            src = subprocess.run(["git", "show", f"{tree}:{f}"],
                                 capture_output=True, text=True, cwd=REPO).stdout
            total += len(re.findall(pattern, src))
        return total

    # The rule, not a count (2026-11-22). Until then this guard was a frozen
    # number: 53 at 600eb38 (the commit before --all), then 55 (2026-08-04,
    # ai-receptionist), 56 (2026-09-08, meetings list-group-meetings) and 61
    # (2026-11-22, the org-wide schedule lists). Each move was a person
    # confirming the new commands' spec 200 declares `Link`, every one was a
    # legitimate addition, and the 2026-11-16 weekly sync failed closed on the
    # number because the routine may not edit tests. That confirmation is
    # mechanical, so the test now makes it, in both directions:
    #   - a command that fetches every page by default has a spec 200 that
    #     declares `Link` (the defect this guard exists for: --all is opt-in);
    #   - a list command (it offers --all) whose spec 200 declares `Link` does
    #     fetch every page by default (the old pin caught that shrink too).
    # A single-object read whose spec declares Link (`licenses show`,
    # `meetings show`, `device-settings show-settings-devices-2`) has no --all
    # and is not a list, so it is out of the second rule.
    #
    # "Declares Link" is read exactly as `openapi_parser.py` reads `paginates`:
    # a header named `Link`, case and all, on the operation's own 200. Its own
    # reader, so a parser change cannot move both sides at once. Known
    # divergence, deliberately left: `security-audit list` declares lowercase
    # `link` (specs/webex-admin.json), so it fetches one page by default; the
    # comment at `paginates` says why that rule is not widened.
    WALK_ALL_MARKER = "if limit > 0 and not all_pages:"
    ALL_FLAG = '"--all", help="Fetch every page'

    # Old history, kept for the record of how each addition was judged:
    # 53 -> 55 on 2026-08-04, deliberately. The `ai-receptionist` group landed
    # with two list commands in this branch: `list`
    # (GET /telephony/config/aiReceptionists) and `list-available-numbers`
    # (GET /telephony/config/locations/{locationId}/aiReceptionists/
    # availableNumbers). Checked the cause rather than the count — both
    # operations declare a `Link` response header in
    # specs/webex-cloud-calling.json, which is exactly what puts an endpoint in
    # the `paginates` branch where `--limit 0` already walks. So they behave like
    # the other 53 for the same declared reason, and the move is correct.
    #
    # 55 -> 56 on 2026-09-08, deliberately, by the rule docs/architecture/cli-surface-decisions.md states
    # under "`--all` is only as good as the spec's paging declaration": the
    # branch is chosen by what the spec DECLARES, in `_pagination_style`
    # (openapi_parser.py) and the `ep.paginates` fork in `_render_list_command`.
    # The 2026-09-07 spec sync regen (commit dfeb449) brought `meetings` in line
    # with a spec it had drifted behind: all three
    # /group/meetings operations were already declared in
    # specs/webex-meetings.json at the previous tip yet generated no command at
    # all (that gap is what check [1] spec->CLI missing counts), and the regen
    # added them. Only the list lands in this branch — `list-group-meetings`
    # (GET /group/meetings, operationId listGroupMeetings; named by an override
    # so it reads resource-first like its two siblings). Checked the cause
    # rather than the count: its 200 declares a `Link` response header, the same
    # declaration its sibling GET /meetings carries, so it reaches the
    # `paginates` branch for the established reason and the move is correct.
    #
    # 56 -> 61 on 2026-11-22, deliberately (the 2026-11-16 weekly sync failed
    # closed on exactly this, contract §2 D; redone by hand on the 2026-11-22
    # specs). Upstream added organization-wide schedules and schedule usage
    # export; five new lists land in this branch, and none left it:
    #   org-wide-schedules list             GET /telephony/config/schedules
    #   org-wide-schedules list-usage       GET …/schedules/{type}/{id}/usage
    #   location-schedules list-usage       GET …/locations/{id}/schedules/{type}/{id}/usage
    #   export-schedule-usage-jobs list     GET /telephony/config/jobs/schedules/exportUsage
    #   export-schedule-usage-jobs list-errors  GET …/exportUsage/{jobId}/errors
    # Checked the cause rather than the count: each one's 200 declares a `Link`
    # response header in specs/webex-cloud-calling.json, the declaration that
    # puts the 56 above in this branch, so the move is correct.

    @staticmethod
    def _declares_link(op: dict) -> bool:
        return "Link" in (op.get("responses", {}).get("200", {}).get("headers") or {})

    @classmethod
    def _walk_all_violations(cls, blocks, ops):
        """(walk_all, without_link, link_not_walking), each a list of
        "<group> <command>  <METHOD> <path>", for drift_check CommandBlocks
        against drift_check.spec_ops_by_key(). Any declaring spec's Link counts."""
        walk_all, without_link, link_not_walking = [], [], []
        for b in blocks:
            name = f"{b.group} {b.command}  {b.method} {b.npath}"
            declares = b.method == "GET" and any(
                cls._declares_link(s.op) for s in ops.get((b.method, b.npath), []))
            if cls.WALK_ALL_MARKER in b.text:
                walk_all.append(name)
                if not declares:
                    without_link.append(name)
            elif declares and cls.ALL_FLAG in b.text:
                link_not_walking.append(name)
        return walk_all, without_link, link_not_walking

    def test_only_link_paged_lists_fetch_every_page_by_default(self):
        from tools import drift_check as dc
        walk_all, without_link, link_not_walking = self._walk_all_violations(
            dc.iter_command_blocks(), dc.spec_ops_by_key())
        # Every marker in the tree sits in a block the reader parsed; a block it
        # dropped would otherwise escape both rules below.
        assert len(walk_all) == self._count(re.escape(self.WALK_ALL_MARKER))
        assert len(walk_all) >= 50, "reader went blind — the marker moved"
        assert not without_link, (
            "these fetch every page by DEFAULT but their spec 200 declares no "
            "Link header — --all is supposed to be opt-in", without_link)
        assert not link_not_walking, (
            "these list commands' spec 200 declares Link, yet by default they "
            "fetch one page", link_not_walking)

    def test_the_rule_fires_both_ways(self):
        """The live-tree test passes on a clean tree; this proves it can fail."""
        from tools.drift_check import CommandBlock, SpecOp

        def block(command, text):
            return CommandBlock("things", "things", command, "GET", "/things", text)

        def spec(headers):
            op = {"responses": {"200": {"headers": headers}}}
            return {("GET", "/things"): [SpecOp("x.json", "/things", "GET", op, {})]}

        link, lower, none = spec({"Link": {}}), spec({"link": {}}), spec({})
        walking = f"{self.ALL_FLAG} …)\n        {self.WALK_ALL_MARKER}\n"
        one_page = f"{self.ALL_FLAG} …)\n        result = api.session.rest_get(url)\n"
        single = "        result = api.session.rest_get(url)\n"
        name = "things list  GET /things"
        rule = self._walk_all_violations

        # Fetches everything by default with no Link on the spec: the defect.
        assert rule([block("list", walking)], none) == ([name], [name], [])
        assert rule([block("list", walking)], lower) == ([name], [name], [])
        # A list whose spec declares Link but fetches one page: the shrink.
        assert rule([block("list", one_page)], link) == ([], [], [name])
        # Controls: both agreeing shapes, and a single-object read with Link.
        assert rule([block("list", walking)], link) == ([name], [], [])
        assert rule([block("list", one_page)], none) == ([], [], [])
        assert rule([block("show", single)], link) == ([], [], [])

    def test_a_spec_parameter_named_all_fails_generation(self):
        """--all must be protected the way --output and --fields are.

        Not hypothetical: the retired Flow Store spec (ADR-11) declared a
        query parameter named `all`.
        Unguarded, two options would spell "--all" and Typer silently shadows
        one — the failure mode the --filter analysis rejected.
        """
        from tools.command_renderer import (
            ReservedParamCollisionError, _check_reserved_collisions)
        from tools.postman_parser import Endpoint, EndpointField

        def build(param_name):
            return Endpoint(
                name="List Things", method="GET", url_path="/things", path_vars=[],
                query_params=[EndpointField(name=param_name, python_name=param_name,
                                            field_type="bool", description="x")],
                body_fields=[], command_type="list", command_name="list")

        for reserved in ("all", "fields", "output"):
            with pytest.raises(ReservedParamCollisionError):
                _check_reserved_collisions(build(reserved))
        # Control: without this the test would pass on a guard that rejects
        # every parameter name.
        _check_reserved_collisions(build("harmless"))

    def test_every_generated_list_command_accepts_all(self):
        """A flag on most list commands but not all teaches a rule that breaks
        unpredictably; that is why --output was made uniform.

        Counted on the generated PAGING limit specifically — its help string is
        emitted by exactly one renderer site. A bare `"--limit"` count is the
        wrong denominator three ways: `licenses show` declares a spec parameter
        genuinely named `limit` (a cap on users returned, nothing to do with
        paging), and `converged-recordings export` is hand-written.
        """
        cmds = REPO / "src/wxcli/commands"
        paging_limit = all_flag = 0
        for f in sorted(cmds.glob("*.py")):
            src = f.read_text()
            # Two help variants: page-numbered commands say what --limit is
            # sent as (the page size); every other list command keeps the
            # generic string.
            paging_limit += src.count('typer.Option(0, "--limit", help="Max results')
            all_flag += src.count('"--all", help="Fetch every page')
        assert paging_limit > 400, "denominator collapsed — the marker moved"
        assert all_flag == paging_limit


# ── Caller headers reach every page (audit F4) ───────────────────────────────


class HeaderRecordingServer(PagedServer):
    """PagedServer that also records the caller headers of each request."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.headers_seen: list = []

    def _request(self, method, url, params=None, headers=None, **kw):  # type: ignore[override]
        self.headers_seen.append(headers)
        return super()._request(method, url, params=params, **kw)


H = {"timezone": "UTC"}


class TestHeadersOnEveryPage:
    def test_follow_page_param(self):
        s = HeaderRecordingServer(total=25)
        got = list(s.follow_page_param("u", params={"pageSize": 10}, headers=H))
        assert len(got) == 25 and len(s.headers_seen) == 3
        assert all(h == H for h in s.headers_seen)

    def test_fetch_from_offset_continues_with_headers(self):
        """A window spanning two pages re-enters follow_page_param; the
        second request carries the header too."""
        s = HeaderRecordingServer(total=40)
        got = s.fetch_from_offset("u", offset=5, count=10, headers=H)
        assert [r["id"] for r in got] == list(range(5, 15))
        assert len(s.headers_seen) >= 2
        assert all(h == H for h in s.headers_seen)

    def test_follow_scim(self):
        class Scim(FakeSession):
            def __init__(self, pages):
                super().__init__(pages)
                self.headers_seen = []

            def _request(self, method, url, params=None, headers=None, **kw):  # type: ignore[override]
                self.headers_seen.append(headers)
                return super()._request(method, url, params=params, **kw)

        s = Scim([{"Resources": [{"id": i} for i in range(2)], "totalResults": 3},
                  {"Resources": [{"id": 2}], "totalResults": 3}])
        got = list(s.follow_scim("u", params={"count": 2}, headers=H))
        assert len(got) == 3 and len(s.headers_seen) == 2
        assert all(h == H for h in s.headers_seen)

    def test_no_headers_passes_none(self):
        s = HeaderRecordingServer(total=5)
        list(s.follow_page_param("u", params={"pageSize": 10}))
        assert s.headers_seen == [None]
