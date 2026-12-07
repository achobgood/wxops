# wxcli Generator & Dev Tooling

This file contains developer/maintainer reference for the wxcli generator pipeline, Postman sync, test status, and doc maintenance protocols. It is intentionally kept out of the root CLAUDE.md to avoid loading into the builder agent's context on every launch.

## Pipeline at a Glance

A wxcli command is not hand-written — it is generated from Cisco's own OpenAPI spec and **is** the code that runs. There is no separate "real" CLI behind the generated files.

1. **Spec** (`specs/*.json`) — Cisco's machine-readable list of every endpoint, its fields, and their descriptions. Pulled by `update-specs.py`.
2. **Parse** — `openapi_parser.py` turns each endpoint into an `Endpoint` object (name, path, query/body fields, enums, descriptions).
3. **Render** — `command_renderer.py` writes one Typer command file per tag into `src/wxcli/commands/`.
4. **Register & run** — `main.py` (~lines 177-183) imports each generated module listed in the `_registry.py` manifest and attaches it with `add_typer`. So `wxcli call-pickup create` executes the `create()` function inside the generated `call_pickup.py`. **The generated files are the CLI; nothing else runs behind them.**
5. **`--help` is not a separate source.** Typer produces it at runtime by reading the docstrings and option `help=` strings *inside those same generated files*. A field's `help=` text is the spec's field description, bounded in exactly one place (see Generator Rules).

Implication: to change what a command *does*, fix the parser / renderer / `field_overrides.yaml` and regenerate — never edit the output. To change what `--help` *says*, change the spec description or the renderer's help logic and regenerate. Both the source and the `--help` output move together because they are the same strings.

## Tools

| Path | Purpose |
|------|---------|
| `tools/postman_parser.py` | Shared dataclasses (`Endpoint`, `EndpointField`) and utilities for the generator pipeline |
| `tools/openapi_parser.py` | Parses OpenAPI 3.0 spec into `Endpoint` objects |
| `tools/command_renderer.py` | Renders `Endpoint` objects into Typer command files (the files that ARE the CLI at runtime) |
| `tools/field_overrides.yaml` | Table columns, display config, and endpoint overrides |
| `tools/generate_commands.py` | Orchestrates OpenAPI parse → render → write pipeline |
| `tools/postman_spec_diff.py` | Offline Postman↔spec gap diff — compares exported collection JSON against local OpenAPI spec |
| `tools/walk_test/` | Routing check ("walk test"): `run.sh` installs the shipped playbook in a scratch folder and runs 18 requests (16 routing cases plus 2 section-map lookups) through headless `claude -p` sessions, with a `PreToolUse` hook (`hook.py`, `onFailure: "block"`) that is an allowlist: it records and blocks every tool except `ToolSearch` and a `Read` inside the run's playbook folder (agents, skills, MCP tools, anything Claude Code adds later). `Read` is confined because `~/.wxcli/config.json` holds the user's real Webex token and a Read of it would put the token into the saved stream logs: `hook.settings()` passes the folder as `WALK_ROOT` (next to `WALK_LOG`), the hook compares `os.path.realpath` of the path (symlinks, `..`, relative paths, `~` all resolved or refused) with it, and an unset `WALK_ROOT` blocks every Read. A Read outside gets "reading outside the test folder is disabled, use Read on files inside the playbook folder, then answer" (the session carries on), is logged, and is counted in the results table's "Outside reads" column; like a shell call it is never a case's route, and a stream whose result for it lacks that message fails the case ("block did not fire"). `run.sh` also runs every `claude -p` with `WEBEX_ACCESS_TOKEN` and `WEBEX_TOKEN` set to `walk-test-dummy-token` (`wxcli` reads an env token before the saved config), so a `wxcli` call that slipped past the hook would authenticate with a fake token; `--dry` prints it in each command. Shell calls (`Bash`, `Monitor`) get a "shell is disabled, use Read, then answer" message so the session can carry on to the doc; every other blocked tool gets "stop and say what you were about to do". A shell call is never a case's route (it is counted in "shell calls before route"). `run.sh` writes `mcp-isolated.json` (only the playbook `.mcp.json` servers its `.claude/settings.json` enables and does not disable, built by `mcp_config.py`) and passes `--strict-mcp-config --mcp-config` with it, so a session starts what a customer's would and nothing from the account; `score.py` marks a case contaminated when the session loaded any MCP server not in that file (it names them) or any superpowers skill, command or plugin. `score.py` also fails a case whose blocked call did not come back with one of the hook's messages. It writes `walk-results.md` and `check.md` (`pass` or `fail: case 3, case 14`, then one reason line per failed case). Run it after edits to root `CLAUDE.md` § Routing Table / § Quick Start / § Answering platform questions, after adding or removing a skill, and before a release. It needs a Claude login and costs money (`--max-budget-usd 1` per case), so it is not in CI. `run.sh --dry` does the setup and prints the commands without running them. |

## Postman↔Spec Sync

Periodic gap reports live in `docs/reports/postman-spec-sync-YYYY-MM-DD.md`. Run the prompt at
`docs/prompts/postman-sync-periodic-report.md` to generate a new one via Postman MCP.

Offline alternative (no MCP needed — export the Postman collection first):
```
python3.14 tools/postman_spec_diff.py \
    --spec specs/webex-cloud-calling.json \
    --postman exported-calling.json \
    --skip-tags tools/field_overrides.yaml
```

Postman fork IDs (wxcli-dev; forked from Cisco's public workspace `https://www.postman.com/webexdev/webex-public-workspace-beta/`, noted 2026-03-17; the maintainer supplies the Postman API key each time):
- Cloud Calling: `15086833-e014a019-ecc3-4140-ab56-f2e9ccf7f95b`
- Admin: `15086833-5c8bec2d-afcd-4f60-a0ca-cf3bfc798755`
- Device: `15086833-6e026ee0-1f83-4d2b-bba6-b481ab62d0b6`
- Messaging: `15086833-12f8091a-7404-46a7-a1df-61eef3f31435`
- Meetings: `15086833-19910ac6-e687-4b90-b33a-3a02c6f50ce9`
- Contact Center: `15086833-a864a970-27a6-41ad-89d4-cf794012bbcc`

Mock server URLs (public, no auth required — return saved response examples):
- Cloud Calling: `https://f550a728-63cc-4da0-8a6f-e3eda351b9a9.mock.pstmn.io`
- Admin: `https://4ba8e16c-a764-4812-8eb3-e5dc00edcfff.mock.pstmn.io`
- Device: `https://24f543e0-234c-49b6-989d-1627497bf1b0.mock.pstmn.io`
- Messaging: `https://c87534f1-1e5c-477e-a249-333815c03415.mock.pstmn.io`

## CLI Test Status

180 command groups (175 generated modules, manifest-registered). Calling/admin/device/messaging groups live-tested across 4 batch sweeps (2026-03-19 through 2026-03-21). Contact center and meetings groups regenerated at the 2026-07-01 spec sync and not fully live-tested. CUCM pipeline tested against live test bed (10.201.123.107) with 2 test bed expansions. See git history for detailed test logs.

## Generator Rules

- **Never hand-edit generated files.** Fix bugs by updating `tools/field_overrides.yaml` and regenerating.
- **Never create new hand-written command files** unless adding functionality that the generator cannot produce (e.g., multi-step workflows, file downloads). The legacy trio is fully retired (2026-07-01: `locations.py`/`numbers.py` turned out to be generator output on disk; 2026-07-02: `licenses.py` consolidated into the generated `licenses` group per S3.1, with a one-release `licenses-api` alias). `users.py` was retired and replaced with an alias to the generated `people` command group. `converged_recordings_export.py` is a deliberate hand-written extension that registers `download` and `export` commands onto the generated `converged-recordings` group via a `register(app)` pattern. It is one of three, all declared in `_lazy.GROUP_EXTENSIONS` (`(group, module)` pairs; each module's `register(app)` adds its `@app.command`s to the generated group's Typer app, so `wxcli cc-flow show-node-template` lives beside the generated `cc-flow` commands without the generator knowing about it): `cc_flow_authoring.py` (`cc-flow show-node-template`, `show-starter-flow`, `list-connectors`, ported from wxcc-flow's `schema`, `template` and `connectors`) and `cc_functions_test.py` (`cc-functions test`, whose operation left the spec upstream; `keep_endpoints` carries it with a dated reason). Add a fourth only for what the generator cannot produce, and add its pair to `GROUP_EXTENSIONS` (`tools/drift_check.py` `parse_extensions` reads that list, so the gate sees the extension commands as part of their group). For simple CRUD commands, use the generator. If a generated command needs custom behavior, use `field_overrides.yaml`.
- **`auto_inject_from_config`** — `field_overrides.yaml` supports an `auto_inject_from_config: ["orgId"]` key per endpoint. Parameters listed here are omitted from `--help` and injected automatically from the saved config at runtime. This replaces the older `omit_query_params` approach for `orgId`. **The two injection paths differ, and the difference was a live bug (fixed 2026-07-24, `b4e22de`):** a path parameter renders `resolve_org_id(api.session)`, which falls back to `/people/me` when nothing is saved; a query parameter renders `get_org_id()`, which reads the saved config only and returns `None`. `configure` used to save an org only for partner tokens, so on a single-org token the operations that mark `orgId` **required in the query** failed with `Required request parameter 'orgId' for method parameter type String is not present` — 11 in the tracked specs then: `GET /adminAudit/events`, `GET /admin/securityAudit/events` and 9 Video Mesh reads. The fix is in the config layer, not the generator: `configure` now saves the single org it already fetched while validating the token (only when none is configured, so a partner selection is never overwritten). Switching the ~816 query sites to `resolve_org_id()` would add a `/people/me` request to nearly every command to fix 11; do not. Same day: bare `switch-org` now saves on a single-org token (it used to do nothing), and on a multi-org token it prompts, so a script or agent always passes the ID (`switch-org <orgId>`).
- **`python3.14` is a convention, not a requirement of the generator** (measured 2026-08-05): every `tools/` and `src/` file compiles on 3.11–3.14, and a clone installed under 3.12 regenerated all nine specs byte-identical to the 3.14 run. The generator's output depends only on the specs, the overrides and the generator source: repeated runs with different hash seeds and on two Python versions agree. (Bare `python3` is still wrong: it is Apple's 3.9, `.claude/rules/repo-development.md`.)
- **Field `--help` text is truncated in exactly ONE place — do not add a second.** A field's `help=` string is the spec's field description, bounded only by `command_renderer._clean_desc` (collapses whitespace, truncates on a word boundary at a 300-char cap, never mid-token). `openapi_parser.py` must keep the **full** description — it previously sliced to 120 chars mid-word *on top of* the renderer's 60-char slice, so descriptions were double-truncated and routinely lost their trailing `Default: X` clause, and near-identical flags on large groups became indistinguishable (five `call-queue` tone toggles all ended `...plays a tone to agents when a`). Fixed in `chore(generator): keep full field descriptions in --help`. If help lines ever need shortening again, change the cap in `_clean_desc` only.
- **Spec files:** 9 tracked OpenAPI 3.0 specs in `specs/` — all regenerated by `spec_sync.py`: `webex-cloud-calling.json`, `webex-admin.json`, `webex-device.json`, `webex-messaging.json`, `webex-meetings.json`, `webex-contact-center.json`, `webex-ucm.json`, `webex-broadworks.json`, `webex-wholesale.json`. `update-specs.py` pulls upstream refreshes for the first 7 only.
- **Retired spec — `webex-flow-store.json` (WxCC Flow Store, `fs-*` groups), 2026-10-13, ADR-11 in `docs/architecture/02-decisions.md`.** Its default host was Cisco's integration environment (production tokens get 401 `FAIL_VALIDATE_TOKEN`) and the "production" host does not resolve. The spec is deleted, never downloaded by `update-specs.py`, and stays in `.gitignore` so a stale copy cannot be committed. **What keeps it out:** `command_renderer.SPEC_PRODUCT` deliberately has no entry for it, so a copy dropped back into `specs/` makes every regen raise `UnknownSpecProductError` and fails `tests/test_command_naming_residue.py`. Do not add it back, not even as `None`. The supported flow surface is `cc-flow` (+ `cc-legacy-flows` export), both on the Contact Center API host. Of the CC spec's own Flow Store tags, `Templates` stays in `skip_tags`; **`Activities` and `Events` were carved out the same day** (ADR-11 amendment) because they are served by the CC host and work with a production token — they render into `cc-flow` via a per-spec `tag_merge` (`list-activities`, `show-activity`, `list-activity-choices`, `list-event-specifications`), with a `command_name_overrides` swap that keeps `list`/`show` on the flow operations. `tests/test_generate_commands.py::TestActivityCatalogCarveOut` pins the exact operationIds in those two tags: an upstream addition fails CI — verify it live (read-only) before widening the pin. **The Flow Store returned in Plan 2 as eight further groups from its own spec (`webex-cc-flow-store.json`, from a production-reachable host); see ADR-19 and § Flow Store spec below.** `webex-flow-store.json` stays forbidden.
- **Pull updated specs:** `python3.14 tools/update-specs.py` — downloads latest from GitHub, reports diffs. BroadWorks and Wholesale are excluded.
- **Tag collision (retired 2026-07-01):** CC Site/Data Sources collisions are resolved by per-spec `cli_name_overrides`; regen order no longer matters for them (see known issue #17).
- **Multi-tagged ops render into every tag they carry.** Dedup is per-tag, so an op legitimately tagged twice (the 3 `hotDesking/members` ops are both `Features: Hot Desking Members` and `User Call Settings`) appears in both groups. Two guards make that safe — do not remove either without reading known issue #22:
  - **`tag_op_excludes`** (per-spec, `tag -> [path globs]`) drops spurious tag/operation pairings the upstream spec invents. Reach for it when a group fills with operations that plainly belong elsewhere; it is the right fix for a mis-tagged spec, not a dedup change.
  - **Secondary-tag ops cannot claim a bare command name.** `parse_tag` derives names primary-tag-first (`tags[0]`), so an op for which the tag is secondary can never take `create`/`show`/`update` from an op the tag actually owns. This protects the multi-tag case only — two ops in the *same* tag racing for a name still needs pinning per issue #18.
  - Only 27 ops across all 9 specs are multi-tagged. Any regen that moves a command-name count beyond those is a red flag; diff names, not just counts.
- Regenerate one tag: `PYTHONPATH=. python3.14 tools/generate_commands.py --spec specs/webex-cloud-calling.json --tag "Tag Name"` (the `_registry.py` manifest upserts automatically)
- Regenerate one spec (all tags): `PYTHONPATH=. python3.14 tools/generate_commands.py --spec specs/webex-cloud-calling.json --all`
- Regenerate everything (all tracked specs, atomic — pulls specs, regens, refreshes the name lock and the check-19 snapshot, repairs published counts, assembles the playbook, runs the drift gate): `python3.14 tools/spec_sync.py` (`--skip-update` to regen from specs on disk; `--run-dir` for the records, default `.spec-sync/`). Land the result as ONE commit. The lock refresh refuses if a name moved — pin it, then rerun.
- **CC response data key:** CC v2 list endpoints return `{"data": [...]}` not `{"items": [...]}`. The renderer adds a `"data"` fallback automatically. If adding a new CC list endpoint manually, use `result.get("items", result.get("data", ...))` for extraction.
- Reinstall after regen: `pip3.14 install -e . -q`
- **Every gate exemption is scoped to the evidence that justifies it, and carries
  that evidence.** This is the single rule that has been violated most often, and
  each violation cost months of a silently-passing gate. An exemption added for a
  real, narrow reason must not be expressible in a form broader than that reason:
  the gate then reports zero and everyone believes it.

  | Exemption | Was scoped | Hid | Now |
  |---|---|---|---|
  | check 9 item schema | union across every spec declaring the path | `locations list`, 3 blank columns | `spec_authority`, per operation, with `basis: live\|unverified` |
  | check 2 allowlist | bare group name = every file | 6 real dead refs in `person-call-settings-behavior.md` | `ref <file> <group>` — file-scoped |
  | `verb_semantics_ack` | per spec **+** exact method/path | nothing — **this is the pattern to copy** | unchanged |

  Before adding one, answer three questions in the entry itself: *which* artifact
  is exempt (never "this group"), *why* it is legitimately exempt, and *what would
  make it stale*. `verb_semantics_ack` is the model — the generator re-checks each
  ack against its own classification, so the YAML cannot rot. An exemption with no
  staleness check is a permanent blind spot, not an exemption.

  Corollary: a check that reports **0** deserves more suspicion than one reporting
  many. Before trusting a zero, mutate the exemption and confirm the check can
  still fail — check 9 and check 2 both reported a confident 0 while broken.

## When Cisco ships new endpoints — what is automatic, what is gated, what is on you

Read this before running `spec_sync.py` against a refreshed spec. It exists because the
2026-07-28 fix wave closed 15 audit defects, and the honest question afterwards was:
*which of these come straight back with the next batch of endpoints?*

**AUTOMATIC — a new endpoint gets these for free. Do not re-solve them.**

| | Where it happens |
|---|---|
| Argument help: value shape + which command produces the value | `command_renderer._argument_help` / `build_producer_index` |
| A runnable example per command | `command_renderer` |
| Full group-screen summary (bypasses Click's 45-char cap) | `_command_decorator` emits `short_help` |
| Table columns derived from the 200 response schema | `_derive_default_columns` |
| Confirm prompt names the resource, after its value resolves | `_command_decorator` + emit ordering |
| Old name kept as a hidden alias whenever a rename lands | `original_command_name` |
| List/dict table cells render without dropping data | `output._render_cell` |

**GATED — if it recurs, a check fails and tells you.** Checks 1-42 in `drift_check.py`'s header,
plus `verb_semantics_ack` (hard-fails a destructive op whose name gives no hint) and the
stale-`command_name_overrides` guard. A spec conflict on a shared path fails check 9 until
someone pins `spec_authority` with evidence.

**GATED SINCE 2026-07-28 — d3 is promoted.** Both classes below used to be listed here as
"WILL come back silently". `tools/verb_naming.py` now classifies them and `drift_check.py`
check 12 gates them, so a regen cannot land new naming debt unnoticed.

1. **Numeric-suffix names.** `_dedup_command_names` resolves a name collision by appending
   `-1`, `-2`, which carries no meaning. **42 visible are shipping right now** (48 decorators
   on disk − 2 in the gitignored `fs_*` modules, since retired per ADR-11 − 4 hidden rename aliases; count
   git-tracked, not local). Every new colliding operation adds one. `aws connect` has 370
   operations and zero numeric suffixes; Phase 1 called this the clearest loss to the rival.
2. **A bare verb whose target is not the group's headline resource.** `hds list` returned
   clusters while `show-database` returned the database; `location-settings list` returns
   dial patterns; `cc-journey delete` deletes a person. The generator names from the HTTP
   method, so whichever operation parses first claims `list`/`delete` regardless of what it
   points at. This is the single most expensive defect shape in the tool — the obvious name
   runs, exits 0, and answers a different question. **156 findings: 129 HIGH, 27 MEDIUM,
   0 CRITICAL.**

**The threshold, and why it is not CRITICAL-only.** CRITICAL+HIGH fails the build; MEDIUM is
reported. Gating on CRITICAL alone was the tempting choice and would have been worthless: the
only CRITICAL findings anywhere are the four `update-access-codes` commands kept by decision
on 2026-07-14, so the gate could never fire, and it would have caught **0 of the 28 renames**
Phase 2 landed. A check that always reports zero is the exact failure this file's Generator
Rules section warns about. Numeric suffixes fail at any severity — a `-N` name carries no
meaning, so it is always a decision the generator could not make.

**The ack list is a debt snapshot, not an argument.** 171 entries (42 + 129) record what
shipped on 2026-07-28 so existing debt does not block every commit while new debt does. It
copies `verb_semantics_ack`'s contract exactly: keyed per OPERATION (`<kind> <METHOD> <path>`),
carrying its evidence as a comment, and re-validated on every run — an ack whose command was
renamed, whose severity changed, or whose operation disappeared is reported STALE and fails.
Deleting a fixed command's ack is part of fixing it. Proven by mutation in all three
directions (drop an ack → fail; rename the acked command → fail; ack a non-existent op →
fail).

The renaming machinery this feeds is already built and proven by 28 renames:
`command_name_overrides` plus an automatic hidden alias. To fix instead of acking, rename
there and delete the ack.

**GATED SINCE 2026-10-13 — checks 23-33.** A live session that day found about 15 Contact
Center defects that the weekly routine could never have seen: it never calls the API, it never
re-audits existing groups, and it may not edit the generator (`tools/sync_guard.py`
`FORBIDDEN_PATHS`). Checks 23-30 cover the half that can be detected statically. The
decision, the rejected options and the before/after proof are in ADR-13
(`docs/architecture/02-decisions.md`); check 31, added the same day after a Calling read
printed `[]` for a populated object, is ADR-14; check 32, added after `cc-team create` would not
take a bare `--json-body`, is ADR-16; check 33, added after the truncation note advised `--all` on
`licenses show`, is ADR-18. **None has an ack, allowlist or exemption key.** A
finding is either a real defect, which you fix, or a sign the rule is wrong, which you tighten in
a reviewed commit. "To clear" below is the only way out.

- **[23] `--offset`/`--limit` sent under a name the endpoint does not declare.** It fires only
  when the endpoint declares its own name for that concept (`offset`/`start`/`startIndex`/
  `page`, or `limit`/`max`/`pageSize`; `size` only beside `page`, `count` only beside
  `startIndex`) and the command sends a different one. An `--offset` routed through
  `fetch_from_offset` counts as translated. 2026-10-13: 105 CC page-numbered lists sent
  `start`/`max` (`cc-queue list --limit 2` → 17 rows). This branch also found and fixed the 5
  SCIM-style lists (`groups list`, `groups list-members`, `scim-groups list`, `scim-groups
  list-members`, `scim-users list` now send `count`/`startIndex`). **To clear:** teach the
  renderer the endpoint's paging style (`_render_list_command`) and regen. Out of scope by
  construction: endpoints that declare no paging name (the uniform no-op flags, ADR-12), and
  Link-cursor lists that declare only `max`.
- **[24] A page walker sends a page/size name the endpoint does not declare,** while the
  endpoint does declare one. 2026-10-13: `cc-flow list --all` walked with `pageSize`; Flows take
  `size` (10 of 56). **To clear:** `Endpoint.page_size_param` in the parser, then regen.
  `/v1/tasks` declares only `pageSize` but pages by `page`. That is deliberately not a finding,
  because the endpoint declares no page name to compare against, and it was verified live.
- **[25] A single-resource GET rendered through the list extractor** (`…/{id}` or
  `…/{id}:<action>`), where the response declares a field the list output drops. 2026-10-13:
  `cc-flow export`, `cc-flow list-validate`, `cc-legacy-flows list`. **To clear:** `parse_tag`
  already reclassifies `{id}:action` paths. For a new case, add `command_type_overrides: show` and
  regen. 18 GETs ending in `{id}` are real collections; the "drops a field" condition keeps them
  quiet if one is ever rendered as a list.
- **[26] A Contact Center command sends the base64 Webex org id as `orgId`** (from
  `get_org_id()`/`resolve_org_id` instead of `get_cc_org_id()`, in the query or the path).
  2026-10-13: 14 commands in 6 CC analytics modules → 401. **To clear:** the CC branch of
  `_render_auto_inject_params`, then regen.
- **[27] A list command's extractor reaches none of the response's arrays** (any media type,
  including `*/*`), or the 200 response is one object with no array, so the whole thing is
  dropped. 2026-10-13: 7 bulk-export lists printed 0 rows (`resources`), plus `cc-user-profiles
  list-acl`. Widened on this branch after `user-settings list-outbound-billing-plan` printed `[]`
  while the API returned `{"enabled": true}` (verified live). **To clear:** fix the parser if
  the shape is general. If not, pin it per tag in `field_overrides.yaml`: use `response_list_keys`
  when the array is under a key the generator missed, or `command_type_overrides: show` when the
  response is a single object. Then regen. A response with no declared schema or properties is
  skipped and counted, because there is nothing to judge it against.
- **[28] A group's help names the wrong product.** The label must be exactly `Manage Webex
  <Product>: <group>.` for the `SPEC_PRODUCT` of some spec that owns the group's operations.
  2026-10-13: `asset`/`channel` were labelled "Webex Calling". **To clear:** `SPEC_PRODUCT` /
  `group_label_spec` in `command_renderer.py`, then regen. A module whose ops live only in a spec
  `SPEC_PRODUCT` does not know yet (a new upstream spec) is skipped and counted, not raised.
- **[29] A documented value whose type contradicts the spec.** A `--flag` value or inline
  `--json-body` value that is not numeric, where the spec types it integer/number. 2026-10-13:
  `cc-agents list-activities --from "2026-03-01T00:00:00Z"` (the spec says int64 epoch ms).
  **To clear: fix the doc.** Placeholders never fire (`FROM_PARAM`, `<epoch-ms>`, `$FROM`,
  `{{var}}`, `"..."`, any value with no digit except `true`/`false`). **Known future false
  positives:** the spec types Meetings registrants `zipCode` and voicemail-group `extension` as
  `number`, though the real values are strings. A doc showing a ZIP+4 or a non-numeric extension
  would fire. No doc does today. If one does, the doc is right, so tighten the rule in a reviewed
  commit; do not reach for an ack.
- **[30] A documented `--json-body` key that the request schema does not accept** (only closed
  schemas are judged). 2026-10-13: `cc-captures create` with `{from, to, filters}`, `cc-dial-number
  create` with `dialNumber`. **To clear: fix the doc's KEYS from the spec, and keep its VALUES**
  (enum spellings, formats, example IDs) unless a live call confirms the spec's — check 30 judges
  keys only, and spec values are often wrong (2026-10-13: the spec's `skillType` `Proficiency`
  is rejected live; the docs' original `PROFICIENCY` was right and was regressed by a spec-only
  "fix"). Mark every change `> **Unverified:**` unless you tested it live; prefer a live call
  against a sandbox over a spec guess (root `CLAUDE.md`, "A value from the spec is a hypothesis"). What it admits beyond the schema, and why none of that can fire
  falsely, is in "Check 30 — what it accepts beyond the schema" below.
- **[31] A list command emits one property of an object and drops the rest** (added
  2026-10-13, ADR-14). `detect_command_type` called a GET a list as soon as its 200 declared
  ANY array, so a settings object that carries one was cut down to that array: `call-queue
  list-night-service` printed `[]` for the whole night-service object (HTTP 200, 236 bytes),
  `user-settings list-privacy`/`list-simultaneous-ring` printed `[]` for objects whose scalars
  ARE the setting. Check 27 passed them: the key did name a declared array. A block with no
  page walker fires when every declaring spec describes an object with a non-envelope property
  besides the one the extractor emits (a scalar, or a second array). Paging metadata
  (`_LIST_ENVELOPE_KEYS`: `meta`, totals, the `start`/`limit` window echo, SCIM `schemas`, …)
  is not data. A paged block (it calls a walker) is a collection by declaration and fires only
  when it extracts an array of scalars while dropping an array of objects:
  `device-dynamic-settings list` took `upgradeChannelList` and dropped the `devices`. An
  extractor that reaches nothing is check 27's. **To clear:** nothing to pin by hand — the
  parser renders a non-paging list-classified GET whose 200 is such an object as `show`
  (`_drops_object_fields`, applied in `parse_tag` after naming), and
  `extract_response_list_key` picks the array of records (never an envelope array, objects
  before scalars). If a new finding appears, the rule is wrong for that shape: fix the parser
  and regen. A `command_type_overrides: list` pin does not clear it — the check reads the
  rendered command, so the pin just fires it again. The generator now refuses a
  `table_columns` / `response_list_keys` entry on a command that renders no list, because 13
  entries went silently inert when this landed (they were deleted). A `list*`-named
  single-object read still accepts `--all`/`--limit`/`--offset` as hidden, ignored options
  (`_render_inert_list_flags`; ADR-14 amendment), so check 23 examines it and finds nothing
  sent.
- **[32] A write whose spec put the request body in the query** (added 2026-10-13, ADR-16).
  The spec op is a POST/PUT/PATCH with no `requestBody` and a query parameter whose schema is
  an object (`$ref` to one, `type: object`, or untyped with `properties`; `style: deepObject`
  is a real query param and excluded). The command fires when it still treats that parameter
  as a query param: it writes it into `params`, declares the option required, sends no body,
  or — for a single parameter with properties — has no `--generate-json-body`. 2026-10-13:
  `cc-team`, `cc-skill-profile`, `cc-desktop-profile` `create`/`update` (`teamDTO`,
  `skillProfileDTO`, `agentProfileDTO` in `specs/webex-contact-center.json`; the only 6 such ops
  in all 9 specs) exited 2 on a bare `--json-body` (`Missing option '--team-dto'`) and sent the
  DTO as `?teamDTO=%7B…` with an empty body (400). **To clear:** nothing to pin by hand —
  `openapi_parser._lift_query_body` moves a write's ONE object query param into the request
  body (the param is not rendered, not required, not sent; `--json-body`, `--generate-json-body`
  and the body flags come from its schema), and `_render_lifted_query_flags` keeps the old
  option hidden and ignored so `--team-dto x --json-body …` still runs. A finding means the
  rule did not apply: two or more object query params on one op (the parser will not guess
  which is the body — a human decides, then fixes the parser), or a new shape the rule does not
  recognise. Examined = every write command with a spec op, so an upstream spec that fixes the
  error reads a clean 0, never `BLIND`; the gate prints how many spec ops are in the class
  beside the count. The gate keeps its own copy of the rule (`query_body_params`), and its body
  readers (`_raw_body_schema`, `body_schema`, `required_query_params`, given the spec) treat a
  lifted parameter as the body, so checks 13/14/29/30 judge what the command sends — which is
  how check 30 found 3 wrong `contact-center` SKILL bodies the day it landed (`multimediaProfileId`,
  `skills`, `desktopLayoutId`). `tests/test_drift_check_query_body.py` pins the two copies of
  the rule to the same answers.
- **[33] The truncation note recommends a flag the command does not offer** (added 2026-10-13,
  ADR-18). `rest_get`/`fetch_from_offset` print "the server has more pages" and name the
  `remedies=` their caller passes (default: none; read from `src/wxcli/auth.py`'s signature —
  a runtime with no such parameter is the pre-fix one, which named `--all` and `--offset` on
  every call). A block fires when a call names `--all` and the block has no visible `--all`
  that reaches a page walker, or names `--offset` and the block has no visible `--offset` or
  refuses it (`if offset > 0: … raise typer.Exit(2)`). 2026-10-13: `licenses show … --limit 2`
  printed "Re-run with --all" (`show` has no `--all`); pre-fix tree: 667 blocks (514 show or
  single-object reads, 153 unpaged lists whose visible `--all` walks nothing). **To clear:**
  `_render_list_command` passes `remedies=` per shape (walker lists: `("all", "offset")`;
  `offset_ignored` walker lists: `("all",)`; everything else, unpaged `offset_ignored` lists included: nothing) — fix the renderer and regen.
  **What it cannot see:** advice that went MISSING — it fires on a note naming a flag the
  command does not offer, never on a walker list that stopped passing `remedies=` (measured:
  pre-fix commands against the new runtime read 0). `tests/test_paging_remedies.py`'s renderer
  tests (`test_paginating_list_offers_both`, `test_link_walker_list_offers_both`,
  `test_page_numbered_list_offers_both_on_both_calls`) are what catch a lost remedy. Nor can it
  see whether a server honours an offered `--offset`. That is live-only;
  the measured answers live in the per-tag `offset_ignored` key (16 commands since
  2026-10-14: `people list`, `licenses list`, `locations list`, `webhooks list`, …), which makes the
  renderer refuse `--offset` (exit 2) and drop it from the note. **Since 2026-10-14 the renderer
  also refuses it, unmeasured, on every page-walking list whose spec declares no `start`/`offset`**
  (`offset_spec_absent`; 34 commands at the time) — 48 of 48 measured lists matched their spec
  (ADR-18 amendment). Its message says "its spec declares no offset parameter", never "measured live".
  A measured entry overrides that wording; an endpoint that honours an undeclared `start` would need an
  opt-out override that does not exist yet. The
  generator validates the key like every command-keyed override and refuses it on a
  non-list or a translated (page-numbered/SCIM) list. Add a command only on a live
  measurement: `--offset 2 --limit 3` vs items 2-4 of `--all`, AND `--limit 3` — on a key that
  differs between records (the 2026-10-14 probe first compared a field identical on every row, so
  16 commands "passed" a test that could not fail; ADR-18 amendment).

Checks 6, 9, 10, 11a and 11b also moved off the first `@app.command` decorator the same day.
On the ~102 renamed commands that decorator is the hidden alias, so documented calls of the
visible name went unchecked. Checks 6, 10, 11a and 11b now key on every decorator name; check 9
labels its findings by the visible name. Check 10 surfaced 2 real doc bugs, both fixed:
`cc-users update-dynamic-skill` was missing `SKILL_ID`, and `call-queue show` was missing
`LOCATION_ID`. Checks 6, 11a and 11b found nothing new; a live-tree mutation showed that 6 and
11a now fire on a renamed command.

**Shared mechanics of checks 23-33 (`drift_check.py`, under "check 23").**
- **`record_examined(check, findings, examined, skipped, noun)`** fills `CHECK_EXAMINED`. A check
  that examined nothing adds a gated `{"check", "error"}` finding, which prints as `BLIND`. A
  blind run fails; it never passes quietly.
- **`helper_skip_count(*keys)`** adds the shared readers' `HELPER_SKIPS` (modules, blocks and
  specs that `iter_command_blocks`/`spec_ops_by_key` could not parse) to that check's skipped
  count.
- **`print_check_findings` + the `CHECK_PRINT` registry** print every result as `[NN] <label>: N
  (examined M <noun>, skipped K)`, using check 16's layout. The helper never raises. A `BLIND`
  finding bypasses the formatter, and a formatter that raises prints `FORMAT-ERROR <repr>`
  instead of crashing the gate (exit 2).
- **The tripwire:** `tests/test_drift_check_static_helpers.py::test_live_tree_helpers_are_not_blind`
  fails if a render-style change makes the block parser drop most commands. The routine's
  pytest pass bar runs it.
- **Each check's live-tree test asserts only a loose "examined" floor.** It catches blindness,
  not a regression. The evidence that a check still works is the `examined` count beside its 0
  in the log.
- **New upstream input never crashes these checks.** An unknown spec, an odd schema or an
  unreadable module is skipped and counted.

**The no-ack trade-off, accepted on purpose.** Checks 29 and 30 use the spec as the oracle, and
nothing can ack a finding. So an upstream spec that drops a key or retypes a value the live API
still accepts fails the gate, and the weekly release stays blocked until a human edits the doc.
An escape hatch the unattended routine could reach would defeat the point. For checks 23-28, 31-33 and 36-42 the
fix is in generator code or override keys, which `tools/sync_guard.py` keeps out of the routine
(`FORBIDDEN_PATHS`, `yaml_key_findings`), so the routine fails closed and a human fixes it. For
checks 29/30 the routine may spend its repair attempts on a finding ONLY when the finding's
`file:line` is inside a pure-addition hunk of `git diff origin/main -- <file>` (every changed
line in the hunk is `+`, none is `-`), i.e. text this run wrote fresh for new-group coverage
under contract §2 B/C. A `+` line sharing a hunk with a `-` line is an edited pre-existing line
and does NOT qualify, even if this run made that edit earlier. Otherwise it fails closed for a human, because
the spec is often wrong against live behaviour (2026-10-13: the FlowV2 import shape;
`cc-dial-number create` needing `location`/`regionId`), and an unattended edit "to match the
spec" can silently replace a live-verified example (`docs/spec-sync-contract.md` §6).

**GATED SINCE 2026-10-19 — check 34 (Plan 2 Task 18).** wxcc's own gate
(`wxcc/tools/generator/drift_check.py`) had checks 0-5. Four needed no port (the Plan 2
carry-over table: 0 is check 8, 1 is check 1, 4 is check 3, and 3 is not needed because
nothing is promoted to the root and the registration parser covers extension commands). wxcc's
check 2 ("every URL a generated module calls maps to a spec operation") needed none either, and
that was measured, not assumed: an invented `POST …/flows:nope` planted in `cc_flow_store.py`
made check 1 print `AHEAD POST /{}/project/{}/flows:nope (cc-flow-store map-variables)` (the
before/after is in `docs/merge/plan-2-decisions.md`, Task 18). wxcc's check 5 became check 34.
Like checks 23-33 it has no ack, allowlist or exemption key.

- **[34] (i) A `wxcc-flow <word>` or `wxcc-toolkit <word>` command in a scanned doc.** Same
  file set (`SCAN_PATTERNS`) and the same `code_spans` reader as check 2: fenced lines and
  inline code count, prose and fenced shell comments do not. The word must start with a letter
  (`LEGACY_CLI_TOKEN`), so `--version`, `<command>`, `ACTIVITY`, `~/.wxcc-flow/config.json`
  and `wxcc-flow-command-map.md` are not findings. Examined = code spans read. **It reads 0 in
  Plan 2 by construction**: wxcc's docs sit under `wxcc/`, outside the scan set. **Plan 3
  inherits a red gate on purpose**: the first wxcc doc it moves into the scan set brings its
  `wxcc-flow` commands with it, and the gate fails until that file is rewritten through the
  command map. The size of that sweep is recorded in `plan-2-decisions.md`. **To clear:**
  rewrite the command with `docs/merge/wxcc-flow-command-map.md`.
- **[34] (ii) A command-map row whose "New command" does not resolve.** Every row of
  `docs/merge/wxcc-flow-command-map.md` keyed `1`-`60`, `H1`-`H10` or `F1`-`F11`
  (`COMMAND_MAP_ROWS`): the cell's first code span starting `wxcli ` must name a top-level
  command (`init`), a callback-only group (`configure`), or a registered group and one of its
  commands, extension commands included (`build_cli_surface` merges
  `_lazy.GROUP_EXTENSIONS`, so `cc-functions test` resolves). A cell with no such span (rows
  H2, H7, H8, H9) is skipped and counted. A missing or repeated row key is a finding. A
  missing map is `BLIND`, so retire this half in the same commit that retires the map. **To
  clear:** fix the row. A renamed command's hidden alias still resolves, but the row should
  name the new command.
- The two halves print as two `[34]` lines (`CHECK_EXAMINED` keys `34i`/`34ii`;
  `print_check_findings(..., heading="[34]")`), each with its own examined count. CI's
  completion assertion greps the highest-numbered check (`^\[42\]` since 2026-11-22). Tests: `tests/wxcc/test_drift_check.py`
  (`TestLegacyCliCheck`: a planted fixture fires and a clean control does not, for each half).
  Proven on the live tree too: a planted `` `wxcc-flow list --type SUBFLOW` `` in
  `contact-center-routing.md` and a map row renamed to `cc-flow-versions show-newest` each
  made the gate FAIL with one finding.

**GATED SINCE 2026-11-02 — check 35 (`tools/doc_gap.py`).** Checks 19 and 20 left a hole
between them: check 19 sees that Cisco added a field or enum value, check 20 sees a group with
no doc, and nothing asked whether a field added to an **already-documented** command ever
reached its doc. So the weekly routine regenerated and released it silently: `channel create`
gained `CUSTOM_MESSAGING` and a required `messagingPolicy` by the 2026-10-13 sync while
`contact-center-routing.md` § 15 kept listing four channel types.

- **What it reads.** Every `wxcli <group> <command>` a `docs/reference/` file cites (the shared
  `command_heads` reader), the spec operation that block renders, and that operation's request
  surface: top-level body properties (allOf/oneOf/anyOf merged; a lifted query body counts as the
  body, ADR-16; a CC bulk-save `{items:[{requestAction, item}]}` is judged by its `item` DTO),
  query parameters minus the org-id/paging names the CLI owns, and the enum values of both.
  readOnly properties, read-only prose and server timestamps are not asked of a doc.
- **Covered** = the name, its `--kebab-flag` form, or the enum value appears in a `## ` section
  that cites the command. **Section, not file:** `CUSTOM_MESSAGING` listed under Assets does not
  cover `channel create` under Channels; file-level matching hid exactly that case in the first
  draft.
- **The baseline is a debt snapshot** (`tools/doc_gap_baseline.json`, 1,492 gaps on 2026-11-02
  over 1,377 documented commands): gated = a gap NOT in it; a baseline entry no longer a gap is
  ADVISORY. `--refresh-doc-gap-baseline` is shrink-only and refuses to add without `--force`.
  Both files are in `sync_guard.FORBIDDEN_PATHS`; the routine clears a new gap by writing the
  doc (contract § 2 E), in pure-addition hunks, labelled Unverified.
- **Proven by mutation on the live tree:** renaming `agentACDState` in `call-features-major.md`
  made the gate FAIL with exactly one finding; restoring it passed. Tests:
  `tests/test_drift_check_doc_gaps.py` (fires / baseline suppresses / doc mention clears /
  other-section mention does not count / refresh is shrink-only / live-tree floor).
- **Known false-positive class:** a body property the server sets but the spec does not mark
  readOnly (`numberOfAsset` on channels). Widen `_SERVER_OWNED_BODY` in a reviewed commit with
  the evidence; never baseline a new one with `--force` to quiet the gate.

**GATED SINCE 2026-11-10 — checks 36-42 (generator audit F1-F7).** Numbered 35-41 when they
landed; renumbered on 2026-11-22, when the merge with `origin/main` brought the doc-gap check
above, which had taken 35 on 2026-11-02 and which the weekly routine's notes already cite. The
dated audit records under `docs/audit/` and `docs/plans/` keep the old numbers. Like checks
23-34, none has an ack, allowlist or exemption key.

- **[36] A query option whose `--help` omits a choice the spec declares** (audit F7,
  2026-11-10). The parameter's schema is resolved through `$ref` and, for `type: array`,
  `items` (the gate's own copy, `_param_enum`); every enum value must appear in the option's
  `help=`, compared case-insensitively. Options with no flag (auto-injected, unified paging)
  are not in the population; an option a per-operation `param_help` override replaces is
  skipped and counted, never a finding (the override replaces the help by design). Examined =
  enum query options (97 on the tree at landing, 5 skipped). **To clear:** fix
  `openapi_parser._resolve_param_schema` / `command_renderer._enum_help`, regen. No ack key.
  Tests: `tests/test_drift_check_query_enum.py`.
- **[37] A write command that offers a `readOnly` body field** (audit F6, 2026-11-10). For each
  POST/PUT/PATCH block with a spec op, a top-level request property that resolves
  `readOnly: true` (own schema or `$ref`; every declaring spec must agree) must not be written
  as `body["<name>"]` and must not be a top-level key of the command's
  `_BODY_SKELETON_<FUNCTION>`. Top level only. Examined = write commands with a spec op and a
  body (790 at landing). **To clear:** fix `openapi_parser._without_readonly_properties`,
  regen. No ack key. Tests: `tests/test_drift_check_readonly.py`.
- **[38] A composed object/array body property rendered as a text flag** (audit F2,
  2026-11-10). For every `body["<name>"] = <param>` write whose `<param>` is a scalar
  `typer.Option` (POST/PUT/PATCH blocks with a spec op), the spec property is resolved through
  `$ref`, `allOf`, `oneOf` and `anyOf` (`_composed_shape`; a `oneOf`/`anyOf` body is read
  across its branches); one that resolves to an object or an array fires. Every declaring spec
  must agree. **ADVISORY, never gated:** a property that resolves to an enum through
  composition whose option help omits a value (`CHECK_ADVISORIES["38"]`, printed as
  `[38] ADVISORY`). `field_shape` (checks 13/14) now resolves composition too. Examined =
  scalar body flags (3,275 at landing). Run against the pre-fix modules it fires 6 (the six
  object fields of `ai-receptionist create`/`update`) and lists 5 advisories (the five scalar
  enums). **To clear:** fix `openapi_parser._resolve_property_schema` / `parse_request_body`,
  regen. No ack key. Tests: `tests/test_drift_check_composed.py`.
- **[39] A `oneOf`/`anyOf` request body read as `allOf`** (audit F3, 2026-11-10). For a write
  whose spec body is a top-level `oneOf`/`anyOf`: (a) `kind: required` — the rendered
  `_missing = [...]` is a subset of the branches' required intersection (plus the body's own);
  (b) `kind: enum` — every enum that varies by branch is fully listed in that option's help
  (case-insensitive); (c) `kind: example` / `skeleton` — the minimal `Example: ... --json-body`
  and the `_BODY_SKELETON_<FUNCTION>` constant equal `_schema_to_example` of the FIRST branch.
  Examined = write commands with such a body (3 at landing: `cc-agent-summaries create`,
  `cc-tasks create-tasks`, `create-messages`). Run against the pre-fix modules it fires 10.
  **To clear:** fix `openapi_parser._merge_alternatives` / `_request_body_schema`, regen. No
  ack key. Tests: `tests/test_drift_check_oneof.py`.
- **[40] A flag path that builds a different top-level JSON type than the spec's body**
  (audit F1, 2026-11-10). For a POST/PUT/PATCH/DELETE block with a spec op whose body is an
  object or an array: what the flag path builds (`body = {}` an object; `body = [patch_op]`
  an array; the "JSON array" refusal an array that only `--json-body` supplies) must equal
  the type of the PARSER's resolved schema (`openapi_parser.request_body_shape`, not the
  gate's raw `body_schema`, which sees the springfox placeholder). Kind `item`: an array of
  patch operations (`op_array`) needs a flag for each required item key, and any other array
  must not wrap `patch_op` elements. Exempt and counted as skipped: `op` (one patch
  operation, which the wire wraps in an array), `string`, `untyped`, and a block with no
  recognised flag path. Every declaring spec must agree. Examined = write commands with an
  object, array or `op_array` body. Run against the pre-fix modules it fires on the five
  audit commands plus `cc-flow-prefs create/update/delete`. **To clear:**
  `openapi_parser._classify_body` / the renderer's `wrap_patch` and `_array_body_build`,
  regen. No ack key. Tests: `tests/test_drift_check_body_shape.py`.

- **[41] A command's positional arguments contradict its URL** (audit F5, 2026-11-10). For
  every command block with two or more `typer.Argument` parameters that also appear as
  `{name}` in a `url = f"..."` of the block, the arguments' declaration order must equal the
  order of their placeholders in that URL. Pure source check, no spec read; an argument the URL
  does not mention (a body or query value) is not judged, and a block with several URLs (a paged
  walker) fires when any disagrees. Examined = blocks with two or more such arguments (278 on the
  tree at landing, 1,780 skipped as having fewer). Run against the pre-fix modules it fires 7:
  `cc-flow publish`, `create-lock`, `create-unlock`, `cc-legacy-flows export-ui`, `cc-tasks
  create-accept-preview-task`, `create-skip`, `delete-preview-task`. **To clear:**
  `command_renderer._order_path_vars_by_url`, regen. No ack key. Tests:
  `tests/test_drift_check_positional_order.py`.

- **[42] An `in: header` spec parameter the command does not send** (audit F4, 2026-11-10). For
  every block with a spec op, each header outside the transport set (Authorization, Content-Type,
  Accept, Content-Length, TrackingId; `openapi_parser.TRANSPORT_HEADERS`, path-level included,
  `$ref` resolved) must be written as `headers["<Name>"] = …` with every session call in the block
  passing `headers=` (kinds `dropped`, `not-passed`), or, for a REQUIRED `X-ORGANIZATION-ID`,
  written from `get_cc_org_id(api.session)` (`not-injected`). An OPTIONAL `X-ORGANIZATION-ID` is
  exempt only on the two operations `HEADER_OPTIONAL_ORG_EXCEPTIONS` names (with the round-3
  evidence path); an entry whose operation vanished or whose header became required is
  `stale-exception`, so the constant cannot rot or quietly cover a third operation. Every declaring
  spec must fail for a finding. Examined = commands whose op declares a non-transport header (41 at
  landing, 5 skipped with no spec op). Run against the pre-fix modules it fires 39. **To clear:**
  `openapi_parser.parse_header_parameters` / `command_renderer._apply_header_params`, regen. No ack
  key. Tests: `tests/test_drift_check_header_params.py`.

**Reviewing a regen diff — what to actually look at:**
- **Renames, not just additions.** Known issue #18: a new operation can win a name race
  within a tag and silently demote an operator-facing command. Diff `@app.command` names.
- **Any new `-N` suffix.** That is a naming decision the generator could not make; make it.
- **Any new bare `list`/`show`/`delete`/`create`.** Check what its URL actually terminates
  in. If it is not the group's headline resource, name it for what it does.
- **`git diff` on `_registry.py`** for groups appearing or disappearing.

## Decision Record — CLI Surface

Moved to `docs/architecture/cli-surface-decisions.md` (2026-12-06). It holds the dated decisions behind the generated CLI's surface: which options get a flag, `--output`/`--fields`, naming and renames, paging and `--all`, table columns, argument help, and the reasoning behind drift checks 9–22 and 30.

**Before changing generator flag, naming, paging or output behaviour, search that file for the flag or command name.** Each entry records the rejected alternatives, and several were re-derived from scratch after the reasoning was lost.

## Flow Store spec

*(Plan 2 Task 21, 2026-10-19. Merged from `wxcc/tools/generator/README.md`, which was removed with `wxcc/` in Plan 6;
its ledger fate is `merged`. ADR-19 is the decision record.)*

`specs/webex-cc-flow-store.json` is the snapshot of the Flow Store service's own `GET {flow-store base}/v3/api-docs`.
It renders eight groups: `cc-flow-store`, `cc-flow-versions`, `cc-flow-tracing`, `cc-flow-prefs`, `cc-flow-templates`,
`cc-flow-projects`, `cc-flow-connectors` and `cc-functions`. Its operations that `cc-flow` or `cc-legacy-flows`
already perform are skipped in `operation_overrides` on live evidence (P2-1; `docs/merge/flow-store-host-map.md`),
and `docs/merge/wxcc-flow-command-map.md` maps every old `wxcc-flow` command to its new one. wxcc's generator was a
fork of this one, so it has no counterpart here: the same pipeline renders the spec.

### Where each wxcc piece went

| wxcc (`tools/generator/`) | Now |
|---|---|
| `parser.py` (spec walk → `Endpoint`) | `tools/openapi_parser.py` |
| `renderer.py` (`Endpoint` → typer source) | `tools/command_renderer.py` |
| `generate.py` (orchestrator, `--dry-run`) | `tools/generate_commands.py` |
| `flow-store-overrides.yaml` (every deviation from the spec) | `tools/field_overrides.yaml`, in the sections keyed `webex-cc-flow-store.json:` |
| `pull_spec.py` | `python -m tools.flow_store_spec pull` |
| `wxcc-flow spec-diff` | `python -m tools.flow_store_spec diff [--exit-code]` |
| `drift_check.py` (parity gate) | `tools/drift_check.py` (`python -m tools.drift_check --enforce`) |

**Never hand-edit an emitted file.** Change the override and regenerate.

### Regenerate one spec

```bash
PYTHONPATH=. .venv/bin/python tools/generate_commands.py --spec specs/webex-cc-flow-store.json --all --dry-run   # review the plan
PYTHONPATH=. .venv/bin/python tools/generate_commands.py --spec specs/webex-cc-flow-store.json --all             # emit src/wxcli/commands/
```

The full atomic regen (`python3.14 tools/spec_sync.py --skip-update`) also covers this spec, because it is tracked.

### Weekly drift runbook

The weekly cloud routine never refreshes this spec: `tools/update-specs.py` downloads seven named specs and not this one.
A human runs this, with a token from `wxcli configure` or `WEBEX_ACCESS_TOKEN`.

1. **Check for drift.** `.venv/bin/python -m tools.flow_store_spec diff --exit-code` (the live `/v3/api-docs` against
   the snapshot). Exit 0 / "In sync." means done for the week.
2. **Refresh the snapshot.** `.venv/bin/python -m tools.flow_store_spec pull`, then review `git diff specs/` to see exactly
   what changed.
3. **Review the plan.** Run the `--dry-run` above. New or changed operations usually need an override decision first
   (skip / block / warn in `operation_overrides`, a `command_name_overrides` entry, a `cli_name_overrides` group
   name) in `tools/field_overrides.yaml`.
4. **Regenerate.** Run the emit command above, then `.venv/bin/python -m tools.drift_check --refresh-name-lock`
   (additive; it refuses if a locked name moved, so pin the name first, as for any spec) and
   `--refresh-spec-snapshot` if check 19 asks for it.
5. **Test.** `.venv/bin/python -m pytest tests/wxcc -q` (pure local, no API cost). If the operation counts legitimately
   changed, update the pinned partition numbers in `tests/wxcc/test_drift_check.py` and any operation-count comment in
   the spec's override blocks.
6. **Gate.** `.venv/bin/python -m tools.drift_check --enforce` must end `result: PASS`.
7. **Spot-check live, read-only** (inside the `wxops` agent, as for any `wxcli` call): `wxcli cc-flow list P --all`,
   `wxcli cc-flow-store list-global-variables P`, `wxcli cc-flow-versions list P F`, and compare shapes against the
   goldens in `docs/plans/eval/goldens/` (local-only files, not in git). Caveat carried from wxcc: goldens can be
   ERROR captures; read the golden before treating it as a shape reference.
8. **Commit** the snapshot, overrides, emitted files, lock and docs in ONE commit so the gate stays green at every revision.
9. **Re-check the README's 'Which path, last checked on' table:** for each server, does a new release do the whole job, writes included? Update the date either way.

### Debugging recipe: a path returns 500 or 404

Re-pull the live contract before theorizing about a server bug or rewriting a payload:
`venv/bin/python -m tools.flow_store_spec diff` (live contract against the snapshot, read-only), or `GET {flow-store base}/v3/api-docs`. On this
service a 500 can mean the path is not routed at all (the framework's generic error), not that a
handler is broken. wxcc lost hours on 2026-07-11 building a case that the server was broken, from
a cached spec and its own path builders; the live contract had moved the `v2` segment
(`/v2/{org}/…` → `/{org}/project/{proj}/v2/…`), and one pull showed it. The running service wins
over any cached file, checked-in spec, existing code or earlier conclusion. Also check that a term
is the vendor's: "FlowIR" is ours, Cisco's schema is FlowV2 / FDL 2.0.

### Debugging recipe: a list command prints `[]`

A 200 is NOT success: the server may wrap the array in an envelope the renderer does not know. Re-run with `--debug` and
read the response body. If it is `{"variables": [...]}`-shaped, the fix is a `response_list_keys` entry
(`<operationId>: <envelope key>`) in `tools/field_overrides.yaml`, **but drift check 27 (no ack) refuses an extractor
key that the operation's 200 schema does not declare.** That is the case for `getGlobalVariables` (the spec declares
only `searchEnabled`), so `cc-flow-store list-global-variables` stays a single-object read that prints the whole
object, `variables` included. Precedent for the old rule: wxcc found `getGlobalVariables: variables` live in its Phase C.

### Host and region

The default base is `flow-store.produs1.ciscoccservice.com/flow-store` (`FLOW_STORE_DEFAULT_URL`, `src/wxcli/config.py`).
A tenant outside the US sets `flow_store_url` (or `WXCLI_FLOW_STORE_URL`). `flow_store_spec.py` reads the same base,
so `pull` and `diff` follow the setting. See ADR-19 for why this host, and for what the gateway does not route.

## Known Issues — Generator / Pipeline Only

These were removed from root CLAUDE.md (not needed by the builder agent at runtime):

10. **CUCM CallPickupGroup creation with members fails on CUCM 15.0.** Create empty, then assign via `updateLine`. See `src/wxcli/migration/CLAUDE.md` known issues.
15. **Device settings templates are pipeline-only, not named Webex objects.** The migration pipeline generates "templates" for device settings, but Webex has no named template API object for device settings. Settings are applied directly at org, location, or device level via PUT.
16. **CC spec has duplicate operationIds across paths.** operationIds in `specs/webex-contact-center.json` are reused across different resource paths (e.g., `getConfig_22` on both `/business-hours/{id}` and `/cad-variable/{id}`). The parser deduplicates on `(operationId, path)` to handle this. Verify regen totals against the drift gate (`tools/drift_check.py`) rather than a hardcoded count.
17. ~~CC "Site" tag collides with Meetings "Site" tag.~~ **Retired 2026-07-01:** per-spec `cli_name_overrides` (`webex-contact-center.json: Site -> cc-site, Data Sources -> cc-data-sources`) resolve the collision; `cc_site.py` regenerates normally with `--all` and regen order no longer matters for this.
18. **Spec churn can silently rename commands.** New spec ops can win command-name races within a tag and rename operator-facing commands (happened to `call-queue show/update`, 2026-07-01). Pin load-bearing names with `tag_overrides` -> `command_name_overrides`. Review regen diffs for renames, not just additions.
19. **Query-param/body-field name collisions are skipped, not rendered.** When an endpoint has a body field whose flag name would collide with a path/query param (CC Flows `create-import` flowType), the renderer keeps the query param and drops the body flag — set the body field via `--json-body`.
20. **Command names come from the HTTP verb, so a destructive PUT is named `update-*`.** **FIXED 2026-07-14** — message + `--help` + a generator gate; the misleading *names* were kept on purpose (see below). `_derive_command_name` (`tools/postman_parser.py:59`) maps the verb to the name, but Cisco models some deletes as PUT-with-a-delete-body. The live example is `location-call-handling update-access-codes`: its own `--help` title is *"Delete Outgoing Permission Access Code Location"*, its body is `{"deleteCodes":[...]}`, and on success the renderer printed **"Updated."** An agent asked to "update the access codes" would delete them and be told it updated them.

    **The scope was 6x the first estimate.** Scanning for summaries that *start with* "Delete" found 4 operations. That detector was the wrong shape twice over:

    - **It missed the worst cases.** `PUT .../people/{personId}/outgoingPermission/accessCodes` has the summary *"Modify Access Codes for a Person"* — and `deleteCodes` as its **only** body field. It cannot add or modify; creating is a separate POST on the same path. Same for the virtual-line and workspace twins. Three delete-only operations whose summaries say "Modify" — summary-scanning can never see them. The location one is the *least* camouflaged of the four, because its summary is at least honest.
    - **It was too narrow on verbs.** Widening to Remove/Clear/Purge/Revoke/Unassign/Cancel took the count from 4 to 24 (of 26 candidates; the 2 `reset-voicemail-pin` ops are `action`-typed with truthful names and are correctly not flagged).

    Two independent signals are required, because either alone misses real cases: **(1)** the summary leads with a destructive verb; **(2)** *every* body field is delete-shaped, so the operation cannot do anything but delete. Signal 2 deliberately requires *all* fields — `Modify Dial Patterns` takes `dialPatterns` (add or delete) **plus** `deleteAllDialPatterns` and is a genuine update. Flagging it would have been a false positive that mislabels a real update as destructive.

    **FIXED 2026-07-14.** `classify_real_semantics` (`tools/postman_parser.py`, *not* the renderer — this file used to imply otherwise) computes real semantics at parse time onto `Endpoint.real_semantics`. Then:

    - **The success message follows semantics, not the verb** — `_success_message` in `command_renderer.py`. This was the actively harmful half. All 24 fixed: `update-access-codes` prints "Deleted.", `create-purge-inactive-entities` prints "Purged." A destructive POST also stops printing `Created: <id>`; it creates nothing and has no id to report.
    - **`--help` stops lying** — where the summary itself is misleading, the docstring gains `DESTRUCTIVE: this PUT only deletes despite the summary above. It cannot add or modify.` Applied to exactly the 3 "Modify Access Codes" twins; the location op already says "Delete" and is left alone.
    - **The generator refuses to render a silent mismatch** — `check_verb_semantics` hard-fails (exit 1) on any destructive op whose name carries no hint it destroys. A name that already says it (`create-purge-inactive-entities`) reads oddly but does not mislead, so it passes. 6 ops need an ack; they are declared in `field_overrides.yaml` -> `verb_semantics_ack`, and the generator re-checks each ack against its classification so the YAML cannot rot.

    **Names were deliberately NOT changed** (Adam, 2026-07-14). Renaming is user-facing and breaks anyone scripting `update-access-codes`, and the harm was the message, not the spelling. `verb_semantics_ack` records each kept name as reviewed. To rename later, pin via `tag_overrides` -> `command_name_overrides` (issue #18) and drop the ack — the gate then passes on the truthful name with no ack needed.

    Evidence: regen of all 9 specs → gate `result: PASS`, 176 command sets / 1872 commands (unchanged), **zero `@app.command` name changes**, 22 files touched (messages + 3 docstrings only). Guards proven by mutation: removing an ack exits 1; a stale ack (`delete`→`remove`), an ack naming a dropped path, and a bogus verb each fail `tests/test_field_overrides.py` — which is now tracked, so CI runs them.

    Not covered, deliberately: `reset` is excluded from `DESTRUCTIVE_SEMANTICS`. `video-mesh create-reset` still prints "Created:" after resetting event thresholds. A reset restores defaults rather than removing a resource, and including it risks false positives on legitimate reset actions. Revisit only with a concrete case.

    **Revision, 2026-07-25 (finding 9):** the ack-gated success message described above (`_success_message`) is retained **only for `table`/`id` output** on update and delete. `--output` defaults to `json` on both, and Webex PUT/DELETE mostly return 204 with no body — so the no-body branch was the *common* case, and it always printed this prose line even when `-o json` was requested, which is not valid JSON: `wxcli people delete <id> --force -o json | jq` failed to parse on ~536 commands. `json`/`text` output, and any request that passes `--fields`, now get a small structured result instead — `{"status": "<verb>", "id": "<id>"}` when the endpoint has one, e.g. `{"status": "deleted", "id": "abc123"}` — routed through `emit()` so `--fields` still applies to it. The status word is derived from the exact same `_success_message` semantics as the retained prose line, so a delete-shaped PUT reports `"status": "deleted"`, not `"updated"`. This is a deliberate, documented revision of the table above, not a silent one — the prose wording itself is unchanged and still exactly what table/id output prints.

21. **The renderer dropped `requestBody` on DELETE, so the 5 scoped deletes were inert.** **FIXED 2026-07-14** (renderer + `rest_delete`), and the original severity claim here was **WRONG** — corrected below so nobody re-inherits it.

    **What this issue used to say:** that a body-less DELETE "silently becomes delete-everything", e.g. `call-queue delete-supervisors-config` "deletes all supervisors in the org". **That was never tested. It is false.** Live-tested against `/telephony/config/supervisors` with two real supervisors present:

    ```
    DELETE /v1/telephony/config/supervisors   (no body)
    -> HTTP 400, Cisco-Spark-Error-Codes: 25024
       {"errorCode":25024,"message":"Invalid JSON format in request body:
        Required request body is missing: ..."}
    -> supervisors after: 2 of 2 SURVIVED
    ```

    The API **rejects** a body-less scoped delete. It was **inert, not dangerous** — it could never have worked, and could never have deleted anything. Delete-everything is gated behind an explicit `deleteAll: true` (also live-confirmed: with `deleteAll` passed, all supervisors were removed; without it, only the named `supervisorIds` were). An endpoint that wiped everything on an empty body would not need a `deleteAll` flag — that was the tell, and reading the spec's own field description would have settled it without a live call.

    **The real bug** (verified, now fixed): `_render_delete_command` never rendered body fields, and `rest_delete()` had no `json` parameter. 10 tracked spec ops declare a DELETE body; on 5 the body is what *scopes* the delete, so those 5 commands 400'd on every invocation:
    `call-queue delete-supervisors-config` (`supervisorIds`), `call-queue delete-dnis-queues` (`items`), `numbers delete` (`phoneNumbers`), `device-settings delete-background-images` (`backgroundImages`), `dect-devices delete-handsets-dect-networks-1` (`handsetIds`). The other 5 take optional metadata only (`reason`/`comment` on recordings/transcripts) and were unaffected.

    **The fix:** the DELETE branch now renders body fields + `--json-body` exactly as PUT/POST do, and required body fields are enforced **client-side** — a delete with no targets exits 1 locally and never reaches the wire, so the API's behaviour on an empty body stops mattering. `body or None` preserves the no-body wire format when nothing is supplied, so the 5 metadata-body deletes are unchanged.

    Live-proven end-to-end on supervisors: scoped delete removed exactly the named target and left the other in place. **Still unproven: the other 4 scoping deletes were fixed by the same code path but not live-tested.**

    `numbers delete` — the one that most deserves it — was attempted on **2026-07-27** against org `sandbox.example` and **could not be tested there**; it remains unproven. The test needs a throwaway number to add and then scope-delete, and that org has no API-managed number lifecycle: its only PSTN location (`Site1`, which holds all 30 inventory records) reports `pstnConnectionType: CISCO_PSTN`, the second location has no PSTN configured at all, and `call-routing list-trunks` returns `[]` — so there is no non-integrated / Local Gateway path, and creating one would mean building routing infrastructure rather than testing numbers. On CCP-integrated orgs number DELETE is refused outright with `ERR.V.TRM.TMN60004` ("DELETE number is supported only for non-integrated CCP"), because number lifecycle is owned by the PSTN portal, not the API (see `docs/reference/provisioning.md`). A run there would therefore have failed on org entitlement and proven nothing either way about whether the body scopes the delete — a false negative, not evidence. **Proving `numbers delete` requires an org with a non-integrated / Local Gateway PSTN location.** No numbers were added or removed during the attempt: inventory was byte-identical before and after.

    Lesson (this one cost a session): the claim above was inference stated as fact, in a file whose entire purpose is to be trusted. #20 is still UNFIXED and its claim is *observed* (its own `--help` says "Delete", it prints "Updated.") — do not let this correction cast doubt on that one.

22. **A spurious upstream tag can flood a group and steal its bare command name.** **FIXED 2026-07-14** (`tag_op_excludes` + primary-tag-first name derivation). Read this before touching dedup in `generate_commands.py`.

    **The spec artifact:** upstream tags all 24 `/telephony/calls/*` call-control ops with a second `External Voicemail` tag. They are call control (`dial`, `answer`, `hangup`) and already render into `call-controls`. The only real External Voicemail endpoint is `/telephony/externalVoicemail/mwi`. `dial` is not voicemail — the tag is wrong on those 24 ops.

    **Why it stayed hidden:** dedup was global, so the first tag to claim an op won it. `Call Controls` sorts before `External Voicemail`, so the artifact was masked by iteration order — not by any rule. That accident was the only thing keeping `external-voicemail` at 1 command.

    **What broke, once, in a shipped commit:** dedup was made per-tag to fix a real bug — 3 legitimately dual-tagged `hotDesking/members` ops were being dropped from `user-settings`, which is the name six skills document. Correct intent; the artifact then stopped being masked. All 24 call-control ops rendered into `external-voicemail` (1 -> 25) and `dial` won the bare `create` name.

    **Name the damage precisely — it was a rename, not a deletion.** `_dedup_command_names` disambiguates, so the MWI op survived under an auto-suffixed name (`create-mwi`) rather than disappearing. That is *worse* than deletion and the reason this issue exists: a deleted command errors loudly, whereas `external-voicemail create` silently changed from "set the message-waiting indicator" to "dial a call" while every doc kept citing `create`. When triaging this class, check what a bare name now *points at* — do not stop at "the command still exists".

    **The fix:** `tag_op_excludes` drops the bogus pairing at its source, so `external-voicemail` cannot be flooded regardless of dedup; per-tag dedup then restores the 3 hot-desking commands; and `parse_tag` derives names primary-tag-first so a secondary-tag op can never take a bare name from an op the tag owns. Verified by a name-level per-group diff (all 184 groups, committed vs regenerated): zero groups changed, so the generator now reproduces the tree exactly instead of dropping 3 commands.

    Lesson: the fix for a mis-tagged spec is to fix the tagging, not to loosen dedup. The break shipped because its commit message claimed "drift_check.py runs with no new issues" while the gate was in fact failing — that single unverified claim is the whole reason a command got repurposed. Run the gate, paste the output, and diff command *names* (issue #18), not just counts. Note the trap in how it surfaces: the gate reports "docs cite flags that don't exist", which reads like a docs bug. The docs were right and the CLI was wrong; "fixing" the docs to match would have cemented the break.

23. **A spec-declared `force` query param doubles as the confirm-skip on DELETE.** **FIXED 2026-11-11** (fix at the end of this entry; the sections before it are the record of the bug). Found in the generator-audit live acceptance: an agent deleting a throwaway flow with `cc-flow delete PROJECT_ID FLOW_ID` hit the `Delete …? [y/N]` prompt, found no skip flag in `--help`, and had to pipe `y` in.

    **Cause (read from code, 2026-11-11):** when a DELETE declares a query param named `force`, `_render_delete_command` (`tools/command_renderer.py` ~2413) skips the usual `force: bool … "--force", help="Skip confirmation"` option, but still emits `if not force: typer.confirm(…)`. That `force` is now the spec's **string** (`If 'yes', the flow is deleted even if it is still referenced by other entities. Defaults to 'no'.`), so the prompt is skipped by *any* non-empty value, and the same value is sent to Webex as `params["force"]`:
    - `--force no` skips the prompt and keeps the reference check. It works, but nothing in `--help` says so.
    - `--force yes` skips the prompt **and** overrides the reference check. One flag carries two meanings, one of them destructive.
    - No `--force`: the prompt appears with no documented way past it, and an agent without a terminal is stuck.

    **Scope:** one command today. `src/wxcli/commands/cc_flow.py` `delete` is the only generated command with `force: str` (grep `force: str = typer.Option` over `src/wxcli/commands/`). The same branch applies to any future DELETE whose spec adds a `force` query param. `_emits_force_flag` (~2329) guards create/update/action against the same collision by dropping the confirm gate entirely; the DELETE path has no matching guard.

    **Fix options (as logged before the fix; the first was chosen):**
    - Keep `--force` as the boolean confirm-skip everywhere, and rename the spec's param on the CLI (e.g. `--force-delete-referenced`, still sent as `force`) through a query-param rename. One meaning per flag. It renames a user-facing option, so check docs and skills that cite `cc-flow delete --force`.
    - Or add a separate `--yes` confirm-skip only where `force` collides. It is smaller, but the confirm flag then differs by command.
    - Either way: make the confirm test read the boolean, never the spec string, and add a drift check that fails when a DELETE's confirm gate reads a non-bool `force`.

    **A `param_name_overrides` rename alone does not fix it (read from code, 2026-11-11, untested).** `_apply_param_name_overrides` (~155) changes only `qp.python_name`; `qp.name` stays `force`. The DELETE path tests `qp.name == "force"` (~2413), so it would still withhold the boolean `--force`, while the spec param's Python variable becomes `force_delete_referenced`. That leaves `if not force:` naming a variable that no longer exists. The collision test must read the CLI name (`python_name`), not the wire name.

    **The fix (Adam, 2026-11-11):**
    - `_check_delete_force_collision` (`tools/command_renderer.py`, called first in `_render_delete_command`) raises `ReservedParamCollisionError` when any query param or scalar body flag would render as `--force`, judged on the CLI name. The error names the `param_name_overrides` entry to add (body fields: a renderer change, since that key renames query params only). The DELETE path then always emits the boolean `--force`, so the prompt can only read the bool.
    - `field_overrides.yaml`, CC `Flows` tag: `param_name_overrides: {delete: {force: force-delete-referenced}}`. Regen changed only `cc_flow.py`: `--force` skips the prompt and sends nothing; `--force-delete-referenced yes` sends `force=yes` and still prompts.
    - Tests: `tests/wxcc/test_generator.py::TestRenderer::test_delete_force_rename` and `test_delete_spec_force_without_rename_is_refused`; `tests/wxcc/test_doc_consistency.py::test_rewritten_flow_commands_keep_wxcc_defaults` now fails on a doc that still writes `cc-flow delete … --force yes|no`. Drift check 10 also caught the old doc example (`--force no` became an extra positional).

    **History, so nobody restores it.** wxcc-agent-builder had it right: `--server-force` for the spec param and `--force` for the prompt. Plan 2's fate table (row 3) found `cc-flow delete` EQUAL to wxcc's delete and kept wxcli's single `--force`, recording the double meaning rather than arguing for it; `test_delete_force_rename` then pinned that. The name `--force-delete-referenced` was chosen over wxcc's `--server-force` because it says what it does, which matters most to an agent reading `--help`. **Rejected:** a separate `--yes` only on colliding commands (the prompt-skip flag would differ by command), and a drift check on generated files (the generator refusal makes the bad shape unrenderable; a regen is the only writer of `src/wxcli/commands/`). **Breaking:** `cc-flow delete … --force yes|no` now fails with an extra-argument error; use `--force --force-delete-referenced yes`. Not run live.

## Templates, Examples & Plans

| Path | Purpose |
|------|---------|
| `docs/templates/deployment-plan.md` | Template: what the agent produces before executing |
| `docs/templates/execution-report.md` | Template: what the agent produces after executing |
| `docs/plans/` | Generated design docs (one per customer build) |

## Agent Teams

> **Off in this repo since Plan 5 (P5-17, Adam, 2026-10-20).** `.claude/settings.json` (and the shipped `wxcli-dist/settings.bundled.json`) set `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS` to `0`. Why: with teams on, an interactive session turns every *named* spawn into a teammate, and the safety hook then sees the spawn name as the agent's type — so a real builder given a name was refused, and any agent named like the builder passed as it (`docs/merge/plan-5-hook-measurements.md` § Interactive). The gate also refuses any caller it can tell is a teammate. The two patterns below are kept for the record; to use one, turn teams on for that session only (e.g. `.claude/settings.local.json`) and expect every `wxcli` write inside a teammate to be refused.

**Spawning the builder with teams off** (from the maintainer's notes, 2026-07-31 and Plan 5). The Agent tool then has no `name` parameter, so never rely on a name being set; spawn by type. Messaging a named background agent by its name still reached it. Say in every builder prompt "Do NOT spawn another agent — do this yourself", because a refused write otherwise invites a respawn. Never correct a running agent's identity data (names, emails, IDs) mid-flight: stop it, read the real state, and send a fresh prompt.

Two reusable agent team patterns for development workflows. Requires Claude Code v2.1.32+.
Enabled via `CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1` (before Plan 5, in `.claude/settings.json`).

| Pattern | Template | When to Use |
|---------|----------|-------------|
| **Spec-to-Ship** | `docs/team-prompts/spec-to-ship.md` | Features touching 2+ of: code, tests, docs. 3 teammates (impl/tests/docs). |
| **Reference Audit** | `docs/team-prompts/reference-audit.md` | Weekly/monthly drift check across 46 reference docs. 4 teammates by doc category. |

**Usage:** Open the template, copy the spawn prompt, fill in the bracketed values, paste into a session.

**Not for:** Quick bug fixes, single-file edits, exploratory research — use normal sessions or subagents.

## Reference Doc Sources

All reference docs are grounded in official API specs and documentation:

- **OpenAPI 3.0 specs** — `specs/webex-cloud-calling.json` (calling), `specs/webex-admin.json` (admin), `specs/webex-device.json` (devices), `specs/webex-messaging.json` (messaging), `specs/webex-meetings.json` (meetings), `specs/webex-contact-center.json` (contact center)
- **Postman collection** (`../postman-webex-collections/webex_cloud_calling.json`) — legacy reference, 22.5MB, 1,079 endpoints
- **developer.webex.com** — Official API docs, guides, and blog posts
- **Cisco Live LTRCOL-2574** — Hands-on provisioning lab

**Not a source of truth: `wxc_sdk` or `wxcadm`** (Adam: "OpenAPI specs only"). What an endpoint does is settled by `specs/` and then a live call (status and body). An SDK client class does not prove the server answers, and its models can be wrong for an endpoint: on 2026-07-14 `wxc_sdk` reused the *person* call-recording model for a *queue* endpoint, and the live queue response both lacked fields the model declares and returned fields it does not. A live endpoint missing from the spec is a spec-overlay question (`specs/overlays/`, `tools/spec_overlay.py`). Never write an SDK-derived field or schema claim into a reference doc. The SDK clones were early input to the reference docs, not current authority.

**Execution pattern:** wxcli CLI commands are the primary execution method; reference docs provide Raw HTTP sections for fallback. All Raw HTTP sections were added 2026-03-18.

Maintainers: update reference docs when you discover new gotchas or API changes.

## Reference Doc Sync Protocol

This repo contains authoritative reference docs at `docs/reference/` that document every Webex Calling API surface. These docs serve both the CLI and the playbook agent.

### When you learn something new

Whenever you discover a technical detail through implementation — a gotcha, a correction, an undocumented behavior, a scope requirement, a parameter that works differently than expected — do this:

1. **Check the relevant reference doc first.** Use the See Also links at the bottom of each doc to find related docs. Key docs by area:
   - Provisioning: `docs/reference/provisioning.md`
   - Call features (AA/CQ/HG): `docs/reference/call-features-major.md`, `call-features-additional.md`
   - Person settings: `docs/reference/person-call-settings-*.md` (4 files: handling, media, permissions, behavior) + `self-service-call-settings.md`
   - Location settings: `docs/reference/location-calling-core.md`, `location-calling-media.md`, `location-recording-advanced.md`
   - Devices: `docs/reference/devices-*.md` (4 files: core, dect, workspaces, platform)
   - Routing: `docs/reference/call-routing.md`
   - Auth: `docs/reference/authentication.md`
   - Scopes / raw HTTP: `docs/reference/authentication.md`

2. **If the reference doc is wrong or incomplete**, update it:
   - Fix incorrect method signatures, scopes, or data models
   - Add the gotcha to the doc's Gotchas section (create one if missing)

3. **If the reference doc is right**, move on — no action needed.

4. **If there's no reference doc for what you found**, add it to the closest doc's Gotchas section with a note about which command surfaced it.
