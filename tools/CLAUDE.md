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
| `tools/walk_test/` | Routing check ("walk test"): `run.sh` installs the shipped playbook in a scratch folder and runs 16 requests through headless `claude -p` sessions, with a `PreToolUse` hook (`hook.py`, `onFailure: "block"`) that is an allowlist: it records and blocks every tool except `Read` and `ToolSearch` (agents, skills, MCP tools, anything Claude Code adds later). Shell calls (`Bash`, `Monitor`) get a "shell is disabled, use Read, then answer" message so the session can carry on to the doc; every other blocked tool gets "stop and say what you were about to do". A shell call is never a case's route (it is counted in "shell calls before route"). `run.sh` writes `mcp-isolated.json` (only the playbook `.mcp.json` servers its `.claude/settings.json` enables and does not disable, built by `mcp_config.py`) and passes `--strict-mcp-config --mcp-config` with it, so a session starts what a customer's would and nothing from the account; `score.py` marks a case contaminated when the session loaded any MCP server not in that file (it names them) or any superpowers skill, command or plugin. `score.py` also fails a case whose blocked call did not come back with one of the hook's messages. It writes `walk-results.md` and `check.md` (`pass` or `fail: case 3, case 14`, then one reason line per failed case). Run it after edits to root `CLAUDE.md` § Routing Table / § Quick Start / § Answering platform questions, after adding or removing a skill, and before a release. It needs a Claude login and costs money (`--max-budget-usd 1` per case), so it is not in CI. `run.sh --dry` does the setup and prints the commands without running them. |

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

Why the generated CLI looks the way it does. Recorded because each of these was
re-derived from scratch at least once after the reasoning was lost to a commit
message. If you are about to change one, read the row first.

**Which API options get a flag (Adam, 2026-10-19).** A command or flag exists only if it maps to
something that works live. The other half of the rule: an option measured to work is carried, even
when it looks redundant or its spec text is wrong, because the reader is an LLM and a missing
working option costs a capability while an extra flag costs a few help tokens. Measured to work →
add it, with help text saying what it did live, not the spec's wording. Untested → one cheap
read-only live check decides. Measured to do nothing (silently ignored) → no flag. The case: a
plan amendment (Task 3b) dropped `checkUiEnabled` (worked, opposite to its spec text) and `activityName`
(untested) along with `searchBy` (measured ignored); only `searchBy` should have gone.

### `--output` was missing from three of six command types (fixed 2026-07-25)

**What was found (state before this branch):** the renderer emitted `--output`
from only three of six render paths — `_render_list_command` (list, default
`table`), `_render_show_command` (show, default `json`), and
`_render_create_command` (create, default `id`). `_render_update_command`,
`_render_delete_command`, and `_render_action_command` emitted **no `--output`
at all**. Verified on `locations.py`'s `update`: it declared only `--json-body`
and `--debug`, so `wxcli locations update … -o json` failed with `No such
option`. The same gap covered some hand-written commands — `wxcli whoami -o
json` failed, as did `switch-org`, `clear-org`, and `cleanup run`.

**But `--output` was not simply absent everywhere else — on four hand-written
commands it already meant a filesystem path**, and adding a format flag there
would have collided two meanings onto one name:

| Command | `--output` means |
|---|---|
| `analyze` (`org_health_cli.py:28`) | required `Path` — *"Directory to write results.json into"* |
| `report`, `user_diff`, `user_notice` (`cucm.py:2857, 2991, 3054`) | output **filename** for assessment-report / user-diff / user-notice |
| `preflight`, `decisions`, `inventory`, `next_batch`, `execution_status`, `rollback_ops`, `dry_run` (`cucm.py:1463, 1585, 2224, 2380, 2513, 2603, 2661`) | already a proper `table\|json` format flag — nothing to do |

Those four path-valued commands kept their path meaning and received `--fields`
only — this is still true today; check what an `--output` *means* before
assuming a command lacks one. (Corrected 2026-07-25 after external review:
`decisions`'s `--output` is a *format* flag — `help="Output format: table
(default) or json"` — not a report-writer filename; the writers are three,
not four.)

**There was no design reason. It grew.** `--output` originally existed only on
the read commands (list, show). On **2026-03-24, `a795b58`** — *"fix: add -o
json to create commands"* — create was added, because create returns an id
you script against. The word *fix* is the tell: a gap noticed in use and
patched, not a design being implemented. Nobody revisited update/delete/action
— until this branch.

**The fix, 2026-07-25:** all six render paths now call one shared helper,
`_render_output_options` (`command_renderer.py:84`), from `_render_list_command`
(`:414`), `_render_show_command` (`:524`), `_render_create_command` (`:655`),
`_render_update_command` (`:762`), `_render_delete_command` (`:881`), and
`_render_action_command` (`:989`). Every generated command now carries both
`--output` and `--fields`; the same four hand-written gaps (`whoami`,
`switch-org`, `clear-org`, `cleanup run`) were closed the same way, so
`locations update … -o json` and `whoami -o json` both work now. Measured, not
asserted: commit `60b27b7` regenerated all 9 specs and reported **"Commands
with no --output: was 595, now 0,"** with the drift gate at `result: PASS` /
`gate exit: 0`.

**Lesson:** an option present on most commands but not all is worse for an
agent than one that does not exist — it teaches a rule that breaks
unpredictably, costing a failed call plus a `--help` round trip each time.
That is why this was fixed outright rather than left as a documented quirk.

### The projection flag is `--fields` — not `--query`, not `--filter`

**Decided 2026-07-25.** The generator turns every spec parameter into a CLI
option, so any name we add globally must be free across all 1,872 commands or it
collides with something Cisco already named.

| Candidate | Commands already declaring it | Failure mode if reused |
|---|---|---|
| `--query` | **2** — `cc_search.py:14` (graphQL query string), `fs_flows.py:741` (flow search text, required; module retired 2026-10-13, ADR-11) | Both bind the Python name `query` → duplicate argument → `SyntaxError`, module fails to import. **Loud.** |
| `--filter` | **65**, across 35 CC modules | Spec ones bind `filter_param`, so a renderer-added `filter` raises no Python error — two Click options share one flag string and silently shadow. **Silent, on 65 commands.** |
| `--project` | 26 | Same class |
| **`--fields`** | **0 commands, 0 doc citations** | — |

`--fields` was chosen because it is free everywhere, so the flag is uniform on
every command with **no per-command suppression logic and no exceptions**. It
also describes what it does.

**If a future spec revision introduces a `fields` parameter**, the fix is the
`_SUPPRESS_SPEC_PAGING_NAMES`-style guard (`command_renderer.py:40`) or a
`cli_name_overrides` entry for that endpoint — *not* renaming `--fields`, which
would break every doc and skill citing it and trip `drift_check` check 6. The
tree-wide duplicate-flag scan in the ergonomics plan's Task 7 step 4 is what
catches it; keep that scan in every future regen.

**One collision already exists in the spec today, not just hypothetically:**
`webex-contact-center.json`'s `GET /v1/{orgId}/functions` (tag `Functions`)
declares a spec parameter literally named `fields`. It is inert only because
that tag is in `skip_tags` for an unrelated reason (colon-action paths,
`tools/field_overrides.yaml:588`) — if `Functions` were ever un-skipped,
`_check_reserved_collisions` (`command_renderer.py:328`) raises
`ReservedParamCollisionError` at generation time instead of silently emitting
a duplicate `fields` function argument. The tree-wide duplicate-flag scan
above is the standing backstop for this and any other case a regen surfaces.

**Note for anyone reading `docs/plans/llm-cli-ergonomics.md`:** it recommends
`--filter` on the grounds that `--query` is taken twice. The observation is
correct and the conclusion is inverted — see the table above. Its `--output`
finding is real and valuable; its token figures are file bytes ÷ 4 and are not
measurements; its claim that request-template generation does not exist is false
(see `locations.py:147`); and the `--input-json` flag it proposes duplicates the existing `--json-body`.

### Upstream refresh, 2026-07-26 — +16 ops, −3 ops, and the first live `--fields` collision

Landed from `stash@{0}` rather than a `tools/update-specs.py` pull: the refresh
had been stashed by the CLI-ergonomics plan because that plan's regen was
flags-only and gated on **zero** command-name changes, while this refresh
legitimately renames one. It was therefore reviewed as a name diff instead.
7 spec files changed (+15,534 / −12,907); only 3 changed semantically.

**Baseline moved — 176 command sets / 1872 commands → 178 / 1886.** Do not treat
the old numbers as current; `drift_check` check 3 enforces the published figure
in `CLAUDE.md` and `README.md`.

**The reviewed name diff — 15 additions, 1 removal, all accounted for:**

| Change | Cause |
|---|---|
| `archive-users show` → `list` | Upstream replaced item `GET /identity/organizations/{orgId}/v1/ArchivedUser/{useruuid}` with collection `GET .../ArchivedUser`. `list` requires `--filter` (SCIM `eq` on `username` or `id`) and takes no positional org ID |
| `announcements` +4 | file-URI and upload-URL operations |
| `data-policies` +5 *(new group)* | new tag `Call Settings Configurable Storage Region` |
| `cc-campaign-group` +1 *(new group)* | new tag `Campaign Group` |
| `cc-contact-list` +2, `cc-flow` +2 | join existing groups |
| `virtual-extensions` — **no name change** | upstream merged the `PUT` onto the correct item path and dropped a stray trailing-slash duplicate; only the URL changed |

The other 2 removals were inert: `POST /v1/{orgId}/functions/{id}:test` is under
the `Functions` tag, already in `skip_tags`; the third was the trailing-slash
path above, not a real removal.

**Group names were chosen BEFORE regenerating** so it only ran once. Neither new
tag had a `cli_name_overrides` entry, so the generator would have auto-derived
`campaign-group` (breaking the `cc-` prefix all 26 other Contact Center groups
use) and `call-settings-configurable-storage-region` (by a wide margin the
longest name in the CLI). Both entries go in `_global`, not a per-spec block —
verified neither tag appears in more than one spec, and the per-spec blocks
exist only to resolve cross-spec tag collisions. `data-policies` is named for
its resource: all 5 ops are `/telephony/config/dataPolicies*`.

**Storage region moved off the call recording vendor endpoints.** Upstream
deleted `storageRegion` and `orgStorageRegionEnabled` from the bodies of both
`PUT /telephony/config/callRecording/vendor` and
`PUT /telephony/config/locations/{locationId}/callRecording/vendor` — verified
by diffing the resolved request-body schemas old vs new, not inferred from the
generated diff. That is what the new `data-policies` group replaces it with.
This surfaced as `drift_check` check 6 ("docs cite flags that don't exist"),
which per known issue #22 can equally mean the CLI regressed — it did not here,
and the spec diff is the evidence. `docs/reference/location-recording-advanced.md` § 1.7 records the move.

### `param_name_overrides` — renaming a spec param's flag without changing the wire (added 2026-07-26)

The `--fields` section above predicted this: *"If a future spec revision
introduces a `fields` parameter, the fix is a guard or an override entry — not
renaming `--fields`."* The 2026-07-26 refresh made it real, and the prediction
held. `ReservedParamCollisionError` fired at generation time and stopped the
regen dead:

```
PATCH v3/campaign-management/campaigns/{campaignId}/contacts/{contactId}
(command 'update-contacts') declares query parameter 'fields' ...
```

**Why neither existing escape hatch worked.** The error message told the reader
to "add a rename for this parameter (field_overrides.yaml / cli_name_overrides)"
— but no such mechanism existed; `cli_name_overrides` maps *tags to group
names*. `omit_query_params` would have worked mechanically but is global and
silent, converting a deliberate loud guard into a silent drop everywhere.

**Why dropping Cisco's parameter was the wrong instinct.** The two are not the
same operation: the spec's `fields` is *server-side* selection of which contact
fields the API returns, while `--fields` is a *client-side* JMESPath post-filter
over whatever already arrived. Dropping the spec one loses a capability
`--fields` cannot supply — and worse, if the endpoint returns a reduced default
set, no client-side filter can recover the missing fields (the `--calling-data`
trap in the root `CLAUDE.md`). They clash only on **spelling**, so the fix is to
spell them differently.

**The mechanism.** `_apply_param_name_overrides` (`command_renderer.py`) runs
once in `render_command_file` before any renderer, so a rename is visible to
every render path *and* to `_check_reserved_collisions`. It rewrites only
`EndpointField.python_name`, which is what the flag string is built from;
request assembly keys the params dict off `qp.name`, so the wire is unchanged.
Shipped entry:

```yaml
"Contact List Management":
  param_name_overrides:
    update-contacts:
      fields: contact-fields
```

Result: `--contact-fields` and `--fields` coexist on one command, and the
request still sends `fields=`.

**It cannot rot** — the same contract `verb_semantics_ack` has. Naming a command
the tag no longer renders, targeting a parameter upstream dropped, or renaming
onto another reserved name each raise `ParamNameOverrideError` at generation
time. Proven by the real before/after (the regen failed, then succeeded
unchanged apart from the entry) and by 6 tests in the tracked
`tests/test_field_overrides.py`, including a control asserting the unrenamed
case still fails loudly, so the others cannot pass for the wrong reason.

### The drift gate skips *gitignored* modules, not merely untracked ones (fixed 2026-07-26)

> **2026-10-13:** the `fs_*` modules this section uses as its example were retired
> (ADR-11). The gitignore-based rule below is unchanged and still general; the
> fs-specific `FS_MODULES` audit that used to print beside check 13 was removed.

`drift_check` excluded any command module absent from the git index
(`git ls-files`). The intent was right — `fs_*.py` are gitignored dev-only
modules that exist only on a developer's machine, and counting them would make
the published "N command groups" claim (which check 3 enforces) unreproducible
on CI or a fresh clone. But index membership is the wrong proxy for "gitignored
dev-only": it also swallows a **newly generated module that is legitimately
required and simply has not been `git add`ed yet**.

**Found live during the 2026-07-26 refresh.** With `data_policies.py` and
`cc_campaign_group.py` generated but unstaged, the gate reported
`[1] spec->CLI missing: 6` — naming six endpoints as having no CLI command when
all six existed and were correct — and froze the count at 176 instead of 178.
`git add` alone flipped it to `missing: 0` and 178, with no regeneration.

That failure is worse than wrong, it is *misleading*: "spec->CLI missing" reads
as "the generator failed", which invites adding those endpoints to `skip_tags`
or the out-of-scope table and cementing the opposite of the truth — the same
trap as known issue #22, where the gate blamed the docs and the docs were right.

**The fix:** `module_state()` classifies stems as
`countable = (tracked | on_disk) - ignored` and `untracked = on_disk - ignored -
tracked`, with `ignored` from one batched `git check-ignore --stdin`. Because
`git check-ignore` consults the index, a tracked path is never reported as
ignored — so no tracked module can be dropped by any future pattern change; the
`fs_*` behaviour is structurally preserved, not merely tested. The third state
gets its own **check 8**, which fails `--enforce`: not because a clone always
breaks (it only breaks when `_registry.py` is committed and the module is not,
since `main.py` imports every manifest entry unguarded), but because the gate's
premise is that its numbers are reproducible from a clone, and in that state they
are not. Now that these modules count, leaving it advisory would also let check
3 drift silently.

Guarded by `tests/test_drift_check_untracked.py`, tracked via a `.gitignore`
negation alongside the other artifact guards.

### Table columns come from the response schema, not from ID/Name (2026-07-27)

**The defect.** Every generated `list` renders a Rich table from a hardcoded
`columns=[(header, accessor)]` list, and `command_renderer.py` fell back to
`[("ID", "id"), ("Name", "name")]` whenever a tag had no override. Most Webex
list endpoints return neither — they return `phoneNumber`, `clusterId`,
`displayName`, `campaignId`, `trunkType`. **Measured on the tree before this
change: 215 of 513 list commands named at least one field the API cannot
return.**

It is the quietest possible failure. The command exits 0 and prints a table
that *looks* fine but has blank columns; when every column resolves empty,
`output.py`'s `auto_columns` fallback fires and balloons the table to 40+
auto-detected columns (seen on `cdr`). `-o json` was always correct. Only the
table lied — so nobody scripting against JSON ever hit it, and anyone reading a
table drew conclusions from blanks.

**Three root causes, and what was done about each:**

1. **The generic default was usually wrong** — fixed at the source.
   `_derive_default_columns` picks columns from the endpoint's own resolved 200
   item schema (an identifier, a human-readable label, then scalars in schema
   order, capped at 5). The ID/Name pair survives only as the last resort when
   no schema resolves — still 122 commands, all of which declare no item schema
   at all, so nothing better is knowable from the spec.
2. **The old-style override block leaked to siblings.** A tag's single
   `list: {table_columns: [...]}` entry applies to *every* list-shaped command
   in that tag, so `auto-attendant list-available-numbers-*` inherited the
   parent entity's five columns and rendered all five blank. Migrating a tag to
   the per-command `table_columns: {cmd: [...]}` style fixes it. `Transcripts`
   was migrated here; `Video Mesh` and `Session Types` had their blocks deleted
   outright (both were ID/Name on responses with neither, so the derived
   default is strictly better). **21 tags still use the old style** — that is
   latent, not broken: check 9 catches it the moment it produces a wrong column.
3. **Single-level extraction.** `list_key = ep.response_list_key or "items"`
   then one flat `result.get(list_key)`. Video Mesh nests 2-3 deep
   (`{items: [{orgId, from, to, items: [...real...]}]}`), so the table renders
   the *wrapper*. **Deliberately NOT built (Adam, 2026-07-27).** Measured
   precisely, only 14 commands extract an item with no scalar field at all, and
   they are almost entirely Video Mesh, which is not used here. Nested
   extraction would be built for effectively one other command
   (`call-routing list-usage-route-list`). The video-mesh skill instead tells
   operators to use `-o json`, which was always correct. Careful with the
   measurement if you revisit: a naive "extracted item contains an array" test
   over-counts badly — most of those hits are real records that merely carry a
   sub-array (`user_settings list-privacy` returns `monitoringAgents[]` with
   `displayName`/`email`/`id`/`type` *plus* a `numbers` array) and need a
   column fix, not an extraction fix.

**`emails[0]` never worked.** `wxcli people list` — the most-used list command
in the CLI — shipped an override of `[("Email", "emails[0]")]`.
`output.py:_resolve_accessor` splits on `.` and has no bracket syntax, so that
was a dict lookup for a key of that literal name and every Email cell rendered
blank. The accessor is `emails`: a list-valued accessor already yields its
first element (`output.py:144`). Verified before and after, not inferred.

**The monitoring union was settled live, not by reading.** Three commands
(`person-call-settings list`, `my-call-settings list-monitoring`,
`workspace-settings list-monitoring`) were left unfixed in the first pass
because the spec contradicted itself: `MonitoredElementItem` declares three
*object* properties (`member`/`callparkextension`/`speedDial`), while the
spec's own `example` shows flat records with `id`/`displayName` at the top
level. Guessing either way risked re-creating the exact bug being fixed. A live
configure→read→revert on a real monitored user settled it **2026-07-27: the
schema is right and the example is wrong** — every entry is wrapped
(`{"member": {"displayName": "Dev Patel", ...}}`). Each row populates exactly
one of the three keys, so the override carries one column per kind and lets the
others resolve empty on that row. Before the fix these rendered a single empty
`Value` column (every accessor missed, so `auto_columns` fired and found no
scalar to show). Two further facts from the same run, now in
`docs/reference/person-call-settings-behavior.md`: the API **omits**
`monitoredElements` entirely when nothing is monitored rather than returning
`[]`, and `availableEntriesCount` decrements while a target is monitored.

**A tag override must be keyed on the MERGED tag name.** The first attempt
keyed the `my-call-settings` entry on the spec tag `Call Settings For Me`;
`tag_merges` folds that tag plus three UserHub phase tags into `My Call
Settings`, and overrides resolve by the merged name. The entry parsed, the
YAML-validity tests passed, and the columns never applied — silently inert.
Caught only by diffing the regenerated file for the columns that should have
appeared. Check the `tag_merges` block before adding an override for any
group whose commands come from more than one spec tag.

**Gate check 9 makes it permanent.** `check_table_columns` re-runs the audit
over the *generated* files on every gate run: 215 findings at `HEAD`, 0 after.
Three exclusions, each of which was a real false positive first:
- **dotted accessors** (`owner.type`) — legitimately supported by
  `_resolve_accessor`; 3 of the first 67 triaged findings were exactly this;
- **cross-spec operations** — 151 operations are declared in more than one
  tracked spec (`/telephony/config/jobs/devices/callDeviceSettings/{}/errors`
  is in both `webex-cloud-calling.json` and `webex-device.json`, with a
  different `ItemObject` in each) and the generator rendered from exactly one.
  The check unions all declaring specs, so it under-reports rather than failing
  a correct command. A last-wins lookup produced 3 false positives here before
  this was fixed;
- **wrapper-shaped responses** — the root cause 3 class above. Counted and
  printed separately, never failed, so the decision stays visible.

Guarded by `tests/test_drift_check_columns.py` (tracked via a `.gitignore`
negation). Its harness borrows a registered module name — an earlier draft
borrowed `__init__`, which no group registers, and 6 of its 8 cases passed
without ever reaching the check. Proven by mutation: reverting the union to
last-wins fails the union case *and* the live-tree case.

### Two specs describe one endpoint differently — `spec_authority` (2026-07-27)

Continues the table-columns entry above. That change made check 9 derive columns
from the response schema; this one makes check 9 able to *see* when it is reading
the wrong schema.

**The defect.** `spec_item_fields()` keyed on `(METHOD, normalized_path)` and
**unioned** field names across every spec declaring that path. 60 operations
declare a list-item schema in more than one tracked spec. For 7 of them the specs
**disagree**, and the union meant a column only one spec declared always looked
valid — regardless of which spec the command was actually rendered from.

`GET /locations` is the worked example, and it is the most-run command in the
tool because it produces the IDs everything else needs:

| | `displayName` | `locationId` | `countryCode` | `name` | `address` |
|---|---|---|---|---|---|
| `webex-device.json` claims | ✅ | ✅ | ✅ | ❌ | ✅ |
| `webex-cloud-calling.json` claims | ❌ | ❌ | ❌ | ✅ | ❌ |
| **live response** | ❌ | ❌ | ❌ | ✅ | ✅ (object) |

The device spec is wrong **by invention**; the calling spec is right but wrong
**by omission**. `spec_sync.PREFERRED_ORDER` runs cloud-calling *then* device, so
the device spec wins the file — `locations.py` shipped its three invented columns
blank, and the union told check 9 they were fine.

**The fix.** Provenance is kept, and collapsing is declared, not implicit:
- `spec_authority` in `field_overrides.yaml`, per operation. `spec: <file>` picks
  one; `spec: union` keeps the old permissive behavior *where nothing has been
  verified* — deliberately weaker, and saying so is the point.
- `basis: live | unverified` records why. 1 of the 7 is `live`; the other 6 are
  `unverified` and say so rather than pretending.
- **A conflicting operation with no entry hard-fails.** That is the ratchet: a
  spec refresh introducing a new disagreement cannot land silently.

**`live_fields` — a spec can be wrong by omission too.** The calling spec declares
only `id`/`name`; the live response also carries `orgId`, `address`, `timeZone`,
`preferredLanguage`. Those could **not** go in `specs/overlays/` — overlays are
additive at the PATH level and must never shadow a path upstream already
publishes (`spec_overlay.py` rule 1, enforced by check 5). So they are declared
on the `spec_authority` entry, typed, with the capture date.

**Proven by mutation, not by reading:** removing the pin fails the gate; pinning
to a spec that lacks the operation fails; pinning to `webex-device.json`
reproduces the original 0-finding false negative **exactly**. If you change this,
re-run those three — a passing check 9 is exactly what the bug looked like.

### Renaming the 30 CRITICAL commands: 26, not 30 (2026-07-27)

Recorded **before** the work, because this decision has now been taken twice and
the second time nearly reversed the first.

**Scope: 26.** All 30 commands the `d3-verbs` detector rated CRITICAL, **minus the
four `update-access-codes`** (location, person, virtual-line, workspace).

**Why the four are excluded.** 2026-07-14 (Adam) deliberately kept those names —
see known issue #20. A 2026-07-27 audit rated them CRITICAL again and proposed
renaming. Rather than reverse a deliberate decision on argument alone, the prior
decision was decomposed into its two premises:

1. *"Renaming breaks anyone scripting `update-access-codes`"* — **now obsolete.**
   Every rename in this wave ships a hidden alias, so the old name keeps working.
2. *"The harm was the message, not the spelling"* — **still holds**, and the
   message was fixed in July: `--help` carries `DESTRUCTIVE: this PUT only
   deletes despite the summary above`, and success prints `Deleted.`

One premise expired; the other still supports the decision, so the decision
stands. **A decision is not void because one of its premises expired — re-check
each premise separately.**

**The disagreement was converted into a measurement rather than settled by
argument.** Goal 34 was added to `artifacts/goals-v2.json`, phrased as an admin
asking to *add* an access code, with `create-access-codes` correct and
`update-access-codes` as the trap. If the blind test picks the trap, that is
evidence to revisit July; if it does not, the decision stands on data. Neither
side of the argument knew the answer — that was the actual problem.

**Rejected alternatives, so they are not re-proposed:**
- *30 (rename all)* — reverses a deliberate, already-mitigated decision.
- *10 (only names hiding what they destroy)* — leaves `admin-recordings
  create-purge` reading as a create; 11 of the excluded 16 are cited in zero
  docs, so the sweep cost is near zero. At that price, take them.
- *0 (skip renames)* — leaves the DECT trap live. Not acceptable: `-1` means
  "one" on base stations and "multiple" on handsets, both destructive, and the
  multiple variant's own example body carries `"deleteAll": true`. An agent that
  correctly learns the convention from one resource destroys data on the other.

Mechanism: `tag_overrides -> command_name_overrides`, plus a hidden alias for the
old name. Typer registers one function under two names by stacking
`@app.command("new")` / `@app.command("old", hidden=True)` — verified directly,
not assumed: the new name appears in `--help`, the old name runs and does not.

### A table cell never silently drops data (2026-07-27)

`_resolve_accessor` used to `return current[0]` for any list-valued field, so a
user with three emails rendered as one — no ellipsis, no count, nothing. An agent
reads that table and tells an admin "their email is X", wrongly, with nothing
erroring. It affected every table in the CLI.

Resolution and rendering are now separate concerns. `_resolve_accessor` returns
the raw value; `_render_cell` decides how it looks:
- list → `first (+N more)`; a 3-element list must be visibly distinct from a
  1-element one **by looking at the cell alone**. Empty → `""`.
- dict → `key: value, key: value`, recursing. Previously a raw Python `repr`
  (`locations list` dumped `{'address1': '170 W Tasman Dr', ...}` into a column).
- Both recurse, so a list of dicts and a nested dict stay readable.

`-o json` and `-o text` are untouched and must stay that way — this is a table
presentation rule only, and JSON consumers depend on the full value. The
`auto_columns` fallback (`print_table`, `val is None or val == ""`) is unaffected:
a non-empty list was truthy before and after, and `[] == ""` is False in both.

### Argument help: value shape + which command produces it (2026-07-27)

The largest measured quality gap in the CLI, now closed. An argument used to
render as `LOCATION_ID  locationId  [required]` — the argument's own name echoed
back, in 1,499 of 1,508 cases. The score gap was entirely arguments:
argument-bearing commands averaged 1.36/5, argument-free commands 4.27/5, and all
234 perfect scores had zero arguments.

Now: `LOCATION_ID  Webex LOCATION id, from: wxcli locations list  [required]`.

| | before | after |
|---|---|---|
| carries a value shape | 9 / 1,508 | **88.1%** |
| names a producer command | 8 / 1,187 | **68.7%** |
| runnable example in help | 0 / 1,955 | present |
| median help screen | 180 tok | 203 tok |

Value shape comes from decoding the spec's base64 `example` to
`ciscospark://us/<KIND>/…` — 71 distinct kinds, which catches real traps: on
`locations update-floors` the `locationId` is a **WORKSPACE_LOCATION** id, not a
LOCATION id. The producer is resolved parent-collection-first
(`/locations/{locationId}/…` → the list command on `/locations`), with a
same-resource-shallower-path fallback. A "prefer the bare `list` name" ranking was
measured and REJECTED — it produced false pointers (`team-memberships` →
`memberships list`). Where nothing resolves, the help says nothing: a wrong
pointer is worse than none.

**`build_producer_index` must resolve overrides the way `main()` does.** It loads
the raw YAML, where the `_tag_ovr:*` keys are absent (they are synthesized at
runtime), so a lookup that relies on them alone silently skips everything under
`tag_overrides:` — including all 26 renames. Every producer pointer then cited
PRE-rename names, e.g. 212 arguments pointing at `location-settings list-1`, a
name that is no longer a visible command. Caught only because a rename made it
visible; there is no test that would have failed.

### Startup: lazy mounting, 870ms -> 108ms (2026-07-27)

Measured, interleaved round-robin, 12 samples/scenario, **84 of 84 runs proven to
exit 0 with non-empty stdout**, stdout byte count constant within each scenario:

| | before | after | rival `aws` |
|---|---|---|---|
| `wxcli --version` | 870.4ms | **108.0ms** | 374.4ms |
| `wxcli --help` | 872.7ms | **110.3ms** | — |
| `wxcli locations --help` | 860.2ms | **154.2ms** | — |

wxcli was 2.3x SLOWER than `aws`; it is now 3.5x faster. At 200 calls per agent
session, 174s -> 22s. The 870ms independently corroborates the 0.83s baseline.

`LazyTyper` (`commands/_lazy.py`) mounts groups on demand; `whoami`/`switch_org`
defer the `wxcli.auth` import, and `auth.py` defers `httpx` inside the methods
that make requests, so neither loads for `--version`.

**This blinded the drift gate, and the gate failed LOUD, which is why it was
caught.** `parse_registrations` found the 5 hand-written seams and 3 aliases by
regex-matching `app.add_typer(...)` call sites in main.py. Lazy-loading moved
those calls into `_lazy.py`: command sets read 178 -> 173 and check 2 reported
**274 dead references** while every one of those commands worked perfectly (197
top-level commands, verified by building the click tree directly). The parser now
reads the DECLARATIONS — `HAND_WRITTEN_GROUPS` / `ALIASES` — because a list of
tuples cannot drift from mounting order the way a regex over call syntax can.
Locked in by `tests/test_drift_check_registrations.py`.

### Check 10 — positional arguments, and the two parser bugs it needed (2026-07-27)

Documented examples supply positional arguments the command does not declare.
Checks 2/6/7 cover command names and flags; nothing covered positionals, which is
what makes an example runnable. Positionals are statically declared as
`typer.Argument(...)`, so the check is mechanical.

**Two classes, only one fails the gate.** 85 actionable (`positional_on_zero_arg`
54 + `too_many` 25 + `too_few` 6) are broken runnable examples — copy-paste and
they abort. 77 bare-name citations are prose like "run `wxcli people show`":
incomplete, not wrong, and they fail loudly at runtime. Reporting the combined
162 as one number overstates the work by ~2x; the gate fails on the 85 only.

Two parser bugs surfaced, both of which manufactured phantom positionals:

1. **`code_spans` ended a span at an unterminated quote.** A multi-line
   `--json-body '{ ... }'` block was truncated mid-JSON and the invocation became
   untokenizable — 14 real findings silently dropped. Fixed with
   `join_quotes=True` (opt-in; checks 6/7 keep their tuned behaviour).
2. **`arg_region` kept the file descriptor of a shell redirect.** `2>&1` left a
   bare `2`, which `shlex` reads as its own word and check 10 counted as an extra
   argument. It hit EVERY line ending in a redirect regardless of the real
   arguments — 17 findings in `teardown/SKILL.md` alone, on lines whose
   documented arguments were already correct. Only a LONE digit is stripped, so
   `... SITE2 > out` keeps SITE2.

Bug 2 was found by a subagent that REFUSED its instructions: told to fix 16
findings, it fixed 1, proved the other 15 were a tool bug by calling `arg_region`
directly, and declined to edit correct docs. Had it complied, it would have
corrupted 15 working examples to satisfy a broken check. **When a doc fix requires
contorting the doc — brace-grouping a redirect, reordering prose around an inline
code span — suspect the checker, not the doc.** Two such workarounds were applied
during this session and reverted once the parser was fixed.

### Checks 11a/11b/12, and the blind spot all of them shared (2026-07-28)

**One regex hid three checks' worth of findings.** `TOKEN` (check 2) and `FLAG_CMD`
(checks 6/7/10) both required a literal `wxcli`. Skill quick-reference tables routinely drop
it — `| Get cluster details | `video-mesh show CLUSTER_ID` |` — so every citation in that
form was invisible to every check. Measured: **639** prefixless spans head a registered
group, **14** named a command that does not exist, and check 2 reported **0**. `command_heads`
is now the single reader for checks 2, 10, 11a and 11b, so a citation is either visible to
all of them or to none.

Two guards make the widening safe, and both are load-bearing:
- **Anchored at the span start.** 1232 spans match `<word> <word>`; only 639 head a group.
- **The first token must be a REGISTERED GROUP.** Removing this guard alone takes check 2
  from 0 to **247** findings — ordinary English prose.
- Plus a word boundary after the command token, which is what stops
  `emergency-services show/create/update` (slash-notation prose) reading as a 1-argument
  invocation of `show`. That was the rule's only false positive across the whole doc set.

**Check 11a — a required FLAG is missing.** Check 10 counts positionals only, so an example
can have the right argument count and still abort: `wxcli video-mesh show CLUSTER_ID --output
json` supplies the one positional `show` declares and dies on the missing `--from`/`--to`.
98 commands declare at least one `typer.Option(...)`.

> **Read the RENDERED command, never the spec.** `auto_inject_from_config` supplies orgId
> from saved config, so a parameter the spec marks required is legitimately absent from
> `--help`. Measured: a spec-driven version of this check produces **12 false positives**
> (11 `orgId` + 1 `limitToLocationId`). Also verified: **0 of 158** required options are
> request-body fields — all are query or path parameters — so `--json-body` never substitutes
> for one, and neither does `--generate-json-body`, which Click never reaches until after it
> has enforced them. `tests/test_drift_check_naming.py` pins that 0.

Only FENCED examples fail. An inline single-backtick citation is a reference-table entry
naming a variant, not an invocation — `wxcli xapi list --command` / `--status` sit in a
decision-matrix cell contrasting the two flags, and demanding `--device-id` there would force
a runnable command into a table that is not offering one.

**Check 11b — the doc placeholder names the wrong resource.** Two tiers, deliberately not one
number. Tier 1 (gated) needs the declared kind and the placeholder to both be explicit and
disagree. Tier 2 (advisory, 16 today) is the bare-`UUID` case — `wxcli meetings show
TEMPLATE_ID`, where kind-matching cannot decide and the only signal is the producer command;
that is a heuristic about English and never fails the build.

> **The check found a CLI defect, not a doc defect.** Tier 1's first run reported **240**
> findings. They were overwhelmingly wrong, because **79 of the 1049 kind-carrying arguments
> declare a kind their own parameter name contradicts** — `location_id` help-typed
> "Webex PEOPLE id", `hunt_group_id` typed LOCATION, `call_queue_id` typed HUNT_GROUP. On
> those the doc is right and the help is wrong, so 79 arguments are excluded from tier 1 and
> reported on their own advisory line. Fixing them is generator work in the argument-help
> producer index. With the exclusion plus a small English-synonym set (PERSON/PEOPLE/USER,
> PLACE/PLACES/WORKSPACE), tier 1 goes 240 → 0, and a planted mismatch still fires.

**Validate by mutation, not by a clean run.** Every one of these was proven by making it
fail: check 2 finds 8 with the widening and 0 without, on identical docs; check 10 finds 10
and 0; check 11a fires on 11 when one file is reverted; check 11b tier 1 fires on 2 planted
placeholders. A check reporting 0 deserves more suspicion than one reporting many.

### `--all` is only as good as the spec's paging declaration (2026-07-29)

`--all` ships on **507** generated list commands. Which of three fetch branches a command
gets is decided entirely by what the spec **declares**, in `_pagination_style`
(`openapi_parser.py`) and the `ep.paginates` / `ep.pagination_style` fork in
`_render_list_command`. Measured on the tree, git-tracked modules only:

| Branch | Count | Behaviour |
|---|---|---|
| `paginates` (200 declares a `Link` header) | 53 | default `--limit 0` **already walks**; `--all` only matters once `--limit N` is passed, which otherwise collapses the command to a single fetch |
| `pagination_style` link / page / scim | 211 (110 / 96 / 5) | default is **one fetch**; only `--all` walks |
| neither | 243 | `--all` accepted and **inert**, deliberately — see the renderer comment at the `all_pages` option |

**The residual risk: a spec that under-declares.** The 243 inert commands are inert because
the spec says the endpoint does not page. Nothing verifies that claim. An endpoint that
really pages, described by a spec that declares no paging query parameter and no `Link`
header, renders into the third branch — and `--all` is then a silent no-op on a command
that truncates. "Flag exists ≠ flag works," which is this project's own recurring lesson.

**Partially mitigated at runtime, and that is worth knowing before building anything.**
`rest_get` calls `_warn_if_more_pages` on **every** GET including the inert branch, and
since `1f584d1` that reads both `Link: rel="next"` *and* a declared total in the body
(`totalResources` / `totalRecords` / `totalResults` / `total`, plus the same keys under
`meta`). So an under-declared endpoint that returns either signal still says so on stderr.
What it cannot do is offer a working remedy.

**Two live instances, found by a static scan of the 9 tracked specs** — operations whose
200 schema declares a total while `_pagination_style` returns `none`:

| Command | Response declares | What the CLI actually sends |
|---|---|---|
| `archive-users list` | `totalResults` (the SCIM spelling) | `--limit`→`max`, `--offset`→`start`, `--all` inert. SCIM pages on `startIndex`/`count`, so **all three controls are inert** and the truncation note named two remedies that cannot work on this command (since ADR-18 it names none: no page walker) |
| `org-contacts list` | `total` | `--limit`→`limit`, `--offset`→`start`, `--all` inert. Whether `start` is the offset name this endpoint reads is **unverified** |

Static evidence only — no live call was made against either. Confirming them needs a
collection larger than one page on each endpoint.

**If you build a detector, the false-positive class is already known.** The same scan
returns 5 more hits, all of them `.../availableMembers/count` operations (3 distinct paths,
2 of them declared in both `webex-cloud-calling.json` and `webex-device.json`). Their
`totalCount` is the answer the endpoint exists to give, not a paging total. Exclude
`/count`-terminating paths or the check reports 7 and means 2.

**DONE 2026-11-22 — `--limit`'s help is branch-aware (`command_renderer._limit_help`).** The
339 list commands that carried the generic string now say what the default does on their
branch: 61 Link (`paginates`) commands "0 (the default) fetches every page; N switches to one
request for up to N"; 119 that page without a declared Link "0 (the default) returns one page,
the server's default size; --all fetches every page"; 159 with no declared paging "0 (the
default) returns what the one request returns; the spec declares no paging". The page-numbered
(113) and SCIM (5) translations keep their own strings. Regen diff: only `--limit` lines (678,
117 modules); snapshot refreshed. `--all`'s string was left as is (not wrong, only silent on
the single-fetch default). The original finding, kept for the record:

**Was: DO THIS ON THE NEXT REGEN — `--limit`'s help string is wrong on 211 commands.**
Every list command ships one generic pair, emitted before the renderer picks a branch:

```
--all    Fetch every page, not just the first. Overrides --limit.
--limit  Max results (0=all for paginated endpoints, API default for non-paginated)
```

`0=all for paginated endpoints` is TRUE on the 53 `paginates` commands and FALSE on the
211 that page but were not declared to — there `limit=0` sends no paging parameter and
returns exactly ONE page. So the help makes its strongest promise precisely where it does
not hold, on endpoints that really do paginate. `--all`'s string is not wrong, but it never
says the default is a single fetch, nor that it is a no-op on 243 commands.

`ep.paginates` / `ep.pagination_style` are already in scope where those params are appended
(above the branch fork), so the fix is branch-aware help text, not a new lookup. Deliberately
NOT applied on 2026-07-29: it is inert until a regen, and a renderer that disagrees with the
507 files on disk is a fresh inconsistency rather than a fix. `tests/fixtures/expected_output.py`
must be refreshed in the same commit (see `tests/test_generator_regression.py`'s header).

Until then the truthful version lives in `docs/reference/wxcli-behavior.md` § 1. Common Flags, which is the
surface an agent actually loads. This is worth more than documentation because every skill
has a mandatory `--help` gate — `--help` is the one place every agent looks, and today it
undersells the trap.

### Six override blocks that had never applied, and check 15 (2026-07-29)

Continues the table-columns entry above. That change made columns derive from the
response schema; this one is about override configuration that **cannot reach the
renderer at all**.

**The mechanism.** A tag can be configured in two places: a top-level block keyed on
the tag name, and an entry under `tag_overrides:`. `generate_commands.main()` used to
promote the top-level block **only if** `tag_overrides` did not already name that tag,
so when both existed the whole top-level block was discarded. It parsed, every test
passed, and it did nothing. Measured 2026-07-29: **6 blocks**, `table_columns` on 4
tags plus `add_query_params` and an old-style `list:` block on `Features:  Call Queue`
and another on `Recordings`.

**Merging alone would have been a regression, and was reverted once before this.** It
regenerates with zero command-name changes and then check 9 goes **0 → 15**: `Features:
Call Queue`'s block was the old-style folder-level `list:` form, which applies its four
columns to *every* list-shaped command in the tag — 17 there, and only the bare `list`
declares `extension`/`enabled`. That is root cause #2 above, and the shadowing had been
accidentally shielding the tree from it. So the blocks were fixed first and the merge
landed after.

**What each block turned out to be worth.** Re-verified against each endpoint's real
200-item schema, because a hand-written list is not automatically better than
`_derive_default_columns`:

| Block | Outcome |
|---|---|
| `Features:  Call Queue` `list:` | Migrated to per-command `table_columns: {list:}`. Same four columns as `Features:  Hunt Group` list, so the sibling entities read alike. |
| `Recordings` `list:` | Migrated to per-command form on all three list commands (same recordings resource, all four columns declared on each). Derived was reaching for meetingId / scheduledMeetingId / meetingSeriesId — three near-identical base64 IDs. |
| `DECT Devices Settings` | 5 of 6 entries **deleted** — four were byte-identical to the derived default and `list` was a strict subset. Kept `list-handsets`: derived reaches `accessCode`, the handset pairing code, which a default table should not print. |
| `Location Call Settings` | 6 available-numbers entries **deleted** (2 columns where derived declares the same 2 plus isMainNumber / tollFreeNumber / telephonyType — the shape the applied Hunt Group / Auto Attendant / Paging Group overrides already use). Kept both job lists, whose whole point is `latestExecutionStatus`; `list-delete-calling-location` is what the corrected teardown flow polls. |
| `Location Call Settings: Call Handling` | **Deleted entirely.** `list-access-codes` named no command in the group (the read is `show-access-codes`, not list-shaped), and the other two were strict subsets of derived. |
| `Workspace Call Settings` | `list: [directNumber, extension]` **deleted** — the bare `list` there is GET `/workspaces/{id}/features/callerId`, which extracts `types`; those fields belong to `list-numbers`, where derived already declares both. Kept `list-monitoring`, and this is the one that mattered: the live-verified monitoredElements union was applied to `person-call-settings list` and `my-call-settings list-monitoring` on 2026-07-27 and recorded as covering all three commands — the third never got it, because this block was shadowed, so `workspace-settings list-monitoring` shipped the [ID, Name] fallback, blank on every row and excused by check 9 as wrapper-shaped. |

**`add_query_params` was actively harmful, proven by regen diff.** It injected a
`hasCxEssentials` **query** param onto `delete-supervisors-config`, whose spec declares
`hasCxEssentials` in the **body**. Merged, the injected query param claims the CLI name,
`_used_param_names` then drops the body field as a flag (issue #19), and
`--has-cx-essentials` silently stops reaching the body the API reads — same flag in
`--help`, different wire. Its other half targeted `delete-supervisors-config-1`, where
the spec declares the parameter nowhere and the command is already unreliable (known
issue #8: 204 but the supervisor persists); confirming a query param there needs a
destructive live call. Block deleted.

**The defect is not the six blocks, it is silently inert configuration** — so the guard
is general, and it found eight more instances the moment it existed:

- 3 per-command keys naming commands that do not exist: `table_columns.list-calls` in
  `Call Controls` (the group renders `list-calls-members` / `list-calls-me` — re-pointed
  at both, sharing the bare `list`'s columns since the item schema is identical),
  `list-supported-devices-config` in `Device Call Settings` (deleted; the same rule
  already applies in `device-dynamic-settings`), `list-regions` in `Features: Call
  Recording` (deleted; that endpoint renders as the bare `list`, which already derives
  the same three fields).
- 5 tag keys naming tags nothing declares: a `table_columns` block and a
  `cli_name_overrides` entry both keyed `Features: Customer Experience Essentials`
  after upstream renamed the tag to `Features: Customer Assist` (the group ships as
  `customer-assist` from the derived name, with `cx-essentials` mounted as an alias in
  `_lazy.py` — re-keying would have *renamed* the group and inverted that alias), and
  four `fs-*` blocks keyed on CLI **group** names instead of tags.

**Two guards, each where its oracle is.** The generator hard-fails on a per-command key
that names no rendered command — it already did this for `command_name_overrides`, now
for all nine other command-keyed families — and refuses a family declared in both forms,
since the merge is shallow and would drop the top-level copy. **Check 15** covers what a
single-spec generator run structurally cannot see: a tag key no spec on disk declares.
It reads specs from **disk**, not from git, so a per-spec section for a spec absent
from disk is out of scope rather than inert, and it
imports the generator's own resolvers rather than reimplementing them.

`inert_tag_ack` declares the one deliberate exception — the `AI Assistant` tag, removed
upstream, whose name mapping is kept so a returning tag rebuilds under the group name
already mounted. Every ack is re-validated: if the tag comes back, the ack fails.

**Mutation-proven in both directions**, which for this check is the whole point: all
four finding kinds fire on a planted defect and return to 0 on revert, and five
mutations of the check body each fail a distinct test in
`tests/test_drift_check_inert.py` (18 cases, tracked via a `.gitignore` negation). That
suite's paired does-not-fire / does-fire cases exist because the check-9 suite once had
6 of 8 cases passing without reaching the check at all.

**Net CLI effect: 10 changed column lines across 6 modules, zero command renames,
check 9 still 0.**

### Three names that answered a different question (2026-07-29)

The last three round-1 audit caveats. All one failure mode: the command runs, exits
0, returns plausible data, and answers something other than what was asked.

**1. `cc-agents list` returned agent ACTIVITIES.** An event log over a required
`--from`/`--to` window of ≤24h, in the group whose name is the one an admin reaches
for. Renamed `list-activities`, hidden alias `list`, so the group now has no bare
`list` to mislead.

Round 1 recorded this as a **capability gap** — *"no command anywhere in the CLI
returns a contact-center agent roster."* **That claim is false**, and it was settled
by a live call because neither `--help` nor the spec could: `cc-users list` IS the
roster (`firstName`, `lastName`, `email`, `ciUserId`, `contactCenterEnabled`,
`siteId`, `teamIds`, `agentProfileId`, `skillProfileId`), and
`cc-users list-with-user-profile` is the same roster with profile permissions
expanded inline. So no `deliberate-gaps.md` entry was filed; the defect was
discoverability, and the fix is the rename plus pointers in
`contact-center-core.md` and the `contact-center` skill. Provenance worth keeping:
no detector found this. It surfaced only because a blind-test model disagreed with
the answer key on goal 17 and was right.

**2. `teams list` and `cc-team list` shipped byte-identical `short_help`.** A Webex
collaboration-space grouping and a Contact Center agent-routing grouping, different
APIs, four identical words. The root `CLAUDE.md` skill table carries two rows for
exactly this collision, which is the admission that the CLI's own output could not
tell them apart.

Fixed at the generator, because `short_help` is the spec's operation summary and
pinning two strings by hand invites the next spec sync to reintroduce it — and it
was never a two-command problem: **17 summaries / 35 command decorators**.
`_summary_qualifier` appends the product (`List Teams. (Messaging)` /
`List Teams. (Contact Center)`), and `SPEC_PRODUCT` derives that from the source
spec FILE rather than guessing from a name prefix.

Two things about the rule are easy to get wrong, both measured:
- **Index on CLI GROUP, not on spec.** 34 of the 51 summaries two specs share are
  ONE operation both declare (`GET /locations` is in cloud-calling and device) that
  renders into ONE group. Per-group they collapse to one entry with one product and
  never qualify. Qualifying them would attach an arbitrary product to a command that
  has only one.
- **Require 2+ PRODUCTS, not 2+ groups.** Same-product collisions
  (`my-call-settings` vs `user-settings`) gain nothing from a product label.
  Dropping this takes 17 → 40. The `len(groups) < 2` line is a redundant early-out,
  not a second condition — a first draft of the docstring claimed otherwise and the
  mutation probe disproved it.

A spec on disk with no `SPEC_PRODUCT` entry **raises** rather than being skipped,
so a future tracked spec cannot join silently. `webex-flow-store.json` used to map
to `None` (dev-only); since its retirement (2026-10-13, ADR-11) it has **no entry
on purpose** — that raise is now the guard that fails any regen if the retired
spec reappears in `specs/`.

**This is the same root area as findings D07/D08** (the group-help label still reads
`Manage Webex Calling teams` for a messaging group, from the CLI-name-prefix test at
the bottom of `command_renderer.py`). That line was deliberately left alone. When
D07/D08 lands it should READ `SPEC_PRODUCT` instead of the prefix test — not add a
second mapping beside it. **Landed 2026-10-13:** `render_command_file(spec_filename=…)`
reads `SPEC_PRODUCT`; the label is "Manage Webex <Product>: <group>." (the colon keeps
"Webex Devices: devices." readable). No spec → "Manage Webex <group>." (the regression
fixture).

**3. `call-settings-for-me-phase-5` was an internal build-milestone label shipped as
a command path.** 7 real commands behind a name that tells a customer they are
looking at work in progress, and tells an agent reading `wxcli --help` nothing at
all. All 7 ops are `/telephony/config/people/me/*` — the same surface the other four
`Call Settings For Me*` phase tags already fold into `My Call Settings`. Phase 5 was
simply never added to `tag_merge`. **Folded, not renamed: 178 groups → 177.**

**Folding was measured before it was done, and unpinned it was NOT safe.** Merging
into a 123-command tag perturbs name races (known issues #18/#22 — check what a bare
name POINTS AT, not merely that it survived; a name-set diff shows nothing here):

| | unpinned merge | shipped |
|---|---|---|
| `my-call-settings show` | silently moves preferredAnswerEndpoint → personalAssistant | unchanged |
| `my-call-settings update` | same | unchanged |
| `show/update-preferred-answer-endpoint` | renamed to `*-secondary-lines`, no alias | unchanged |

The `command_name_overrides` block is a **SWAP**, the same shape `Features:  Call
Queue` already uses: personalAssistant is named for its resource and the
preferred-answer pair is pinned back to the names it has always had. It works
because `generate_commands.py:278` already suppresses a hidden alias whose name
another command in the tag claims — no generator change was needed, and the
tree-wide invariant (no module registers one name twice) is asserted in
`tests/test_command_naming_residue.py`.

**Rejected: aliasing the old group name.** This is the one decision worth not
re-litigating. `my-call-settings show`/`update`/`list` are the Preferred Answer
Endpoint commands, so `call-settings-for-me-phase-5 show` behind a group alias would
have returned preferredAnswerEndpoint where it used to return personalAssistant —
read-only, exit 0, plausible JSON. That is precisely the failure mode this whole
wave exists to remove, so the old path was left to **fail loudly** instead
(live-verified: exit 2, `Error: No such command 'call-settings-for-me-phase-5'`) and
the 26 skill/doc citations were swept. Renaming the group rather than folding was
also rejected: the 7 ops are three unrelated feature clusters (personal assistant,
voicemail rules/PIN, hoteling guest) with no honest single resource name, so any new
group name would have been as arbitrary as the old one.

**The sweep found a doc defect worse than the naming one.** The
`manage-call-settings` skill documented `show`/`update` as *"own voicemail
settings"* in six places, with a voicemail request body
(`{"enabled", "sendUnansweredCalls"}`) — but that operation is personalAssistant,
whose body is `{enabled, presence, untilDateTime, transferEnabled, transferNumber,
alerting, alertMeFirstNumberOfRings}`. The self-service voicemail commands are
`show-voicemail-settings`/`update-voicemail-settings`, which the skill never cited.
It also documented the PIN field as `pin`; the spec says `passcode`. A doc that
teaches the wrong meaning for the right-looking command is the same defect class as
the name, one layer up — when sweeping citations, re-check what each one *claims the
command does*, not just that the path still resolves.

**Manifest pruning is manual, by design.** `update_manifest` upserts, so the vanished
tag left `call_settings_for_me_phase_5.py` on disk and in `_registry.py` after the
regen; check 12 then reported 3 unacked findings whose acks had just been deleted.
Deleting the module and its manifest line is part of removing a group — see the
docstring at `generate_commands.py:181`.

### Rich strips colour on a non-TTY but keeps box-drawing

**Verified 2026-07-25.** A common misreading is that constructing `Console()` is
enough for output to degrade gracefully when piped. It is not. Rendering a 1×1
table with stdout redirected produces
`'┏━━━━━━━┓\n┃ Name  ┃\n┡━━━━━━━┩\n│ Sales │\n└───────┘\n'` — no ANSI escapes,
but 24 of 40 characters are box-drawing. Suppressing them requires
`Table(box=None)` explicitly, and for help screens `typer.Typer(rich_markup_mode=None)`
(Typer 0.24.1 declares `None` as a supported value). `print_json`
(`output.py:74-76`) uses builtin `print()` and never involved Rich, so it is
unaffected — any claim of a repo-wide reduction is overcounting.

See `docs/superpowers/plans/2026-07-25-cli-plain-output.md`.

### Parsing `--help` from a script: four traps (found building check 6)

Each one gives a wrong answer, not an error:

1. **Rich wraps the Options panel to the terminal width.** At 80 columns a long flag wraps and a
   line parser reports it absent (`--enable-call-park-notification/--no-…` looked missing). Always
   set `COLUMNS=400 TERM=dumb`.
2. **Required options start with `*`** (`│ *  --start-time  TEXT`). A parser that keeps lines
   starting with `-` drops every required option. Strip the `*` first.
3. **The `Usage:` line wraps onto a second line whatever `COLUMNS` says** when the command name is
   long. Read positionals and their order from the **Arguments** panel, never from `Usage:`.
4. **zsh does not split an unquoted `$var`.** `for c in "locations list"; do wxcli $c --help; done`
   passes one argument and prints the root help, so the command looks missing. Use `${=c}` or an array.

Also: `cucm config set` shows up in a static parse as `cucm set` (a sub-app mounted under a group;
`cucm.py` is the only module with several Typer apps), so a name-only check can "resolve" a command
that does not exist. When `--help` and the source disagree, suspect the parser first.

### Check 19 — the granularity call, decided by measurement (2026-08-04)

Checks 1-18 all verify one direction: **every reference points at something
real**. Docs cite commands that exist (2, 6, 7, 10, 11), every spec *operation*
has a command (1), every group is skill-routed or declared out of scope (4),
prose counts match their registry (3, 17), reference docs are structurally sound
(18). Check 19 is the other direction, at **field** level: everything real is
still referenced, and still *means* what the docs say it means.

**Why it exists — three real changes that landed with the gate green.** The
2026-08-03 refresh brought 28 new AI Receptionist operations plus edits to four
other specs. `spec_sync.py` regenerated, `drift_check` reported `PASS`, and three
meaning changes went through unnoticed:

| | What changed | Why every existing check passed |
|---|---|---|
| `selectiveCallRecordingSettings` | A whole capability — record inbound/outbound × internal/external as four independent toggles — appeared on the call-recording body for people, virtual lines and workspaces | It added **body fields**, not operations. Check 1 detects a missing operation. The fields reached the CLI only as `--generate-json-body` skeleton content, and **no reference doc or skill mentions them to this day** |
| `cc-dial-number --location` | Cisco corrected the help text from "The **name** of the location" to "The **ID** of the location" | The flag existed before and after. Had a doc said "pass the location name", nothing would have caught it — this is the ID-kind confusion class check 11b already exists for, arriving as a spec edit |
| `update-person` | Gained two API constraints in its `description`: a telephone number or extension must already be assigned, and `callingData: true` requires a Calling license in the `licenses` array | `openapi_parser.py:694` reads `op.get("summary")`; an operation's `description` is rendered nowhere. **The CLI structurally cannot carry these**, so their only home is `docs/reference/provisioning.md`, and nothing noticed they were missing |

**The one decision that decides whether this is useful or noise is granularity**,
and it was settled by counting, not by argument. Every dimension was measured
across the last **8 consecutive upstream refreshes** (`ac9b724` → `a898c76`),
scoped to the operations the generator actually renders:

| Tier | median / refresh | max | total over the 8 | verdict |
|---|---|---|---|---|
| **structural** | 34 | 215 | 462 | **GATED** |
| **ID-kind flip** | 0 | 3 | 3 | **GATED** |
| prose | 20 | 307 | 446 | advisory |

Broken out, so the shape of each tier is visible rather than asserted — totals
across all 8 refreshes:

| Structural | | Prose | |
|---|---|---|---|
| `field_added` | 157 | `wording_changed` | 330 |
| `field_removed` | 154 | `summary_changed` | 60 |
| `operation_added` | 98 | `constraint_changed` | 47 |
| `operation_removed` | 24 | `kind_stated` | 7 |
| `tag_changed` | 18 | `kind_dropped` | 2 |
| `enum_changed` | 9 | | |
| `required_removed` | 2 | | |

Structural churn is bounded and always means something — 128 fields leaving
request bodies in one refresh is the *definition* of a change worth a human, and
the median refresh is 34 lines, which is a review, not a wall. Prose is the
larger and softer half, dominated by `wording_changed`, and "did this rewording
change the meaning" is exactly the judgement call rule 3 forbids failing a build
on. Two tiers, the same split check 11b and check 18 already use.

**The third tier — one prose class IS gated, and only because it measured
clean.** An ID-kind flip is mechanical: a description that said "the **name** of
X" now says "the **ID** of X". Two forms were tried and the loose one was
rejected on data:

| Detector | Hits per refresh, oldest → newest | What they were |
|---|---|---|
| *does the text mention id/name at all* | 26, 2, 0, 1, 0, 0, 1, 3 | mostly `"" -> "Name."` and `Team(s) -> Teams` — noise |
| *anchored on the `<kind> of` phrase* | 0, 0, 0, 0, 0, 0, 0, **3** | all 3 are the cc-dial-number defect; **0 false positives among the other 446 prose deltas** |

Constraint sentences (`must` / `cannot` / `only if`) get their own **advisory**
line rather than a gate, and that was measured too: 47 across the 8 refreshes,
22 of them in the worst one, and about half of those are restatements (`It is not
supported for responses with multiple objects` on four sibling parameters).
Detection is mechanical; deciding which is a real new rule is not. So case 3
above is *reported by name on every run* and never fails — and because the
refresh command prints it, it cannot vanish unseen.

**The residual risk, stated rather than hidden:** a refresh whose *only* change
is prose passes green. Two things bound it — the advisory line reports it on
every run until someone refreshes the snapshot, and refreshing prints it — but a
constraint-only refresh will not fail a build. That is the deliberate price of
rule 3, not an oversight.

**The snapshot is the acknowledgment, and deliberately not an ack list.**
`verb_semantics_ack` / `naming_ack` / `inert_tag_ack` / `undeclared_paging_ack`
all record the entries someone chose to write down, which is why each needs its
own staleness re-validation. `tools/spec_semantics.json` records **every**
operation, so it is re-validated in both directions for free: an entry for an
operation upstream deleted is a finding, not a line nobody re-reads. A second ack
mechanism on top would reintroduce exactly the blind spot the snapshot removes,
and `test_check_19_has_no_ack_list` pins that it stays absent.

**The encoding is what makes the flip detector structural.** One line per field:
`!` required, `~name`/`~id` the kind its description states, `#hash` of the
description, `%hash` of the rules stated in it, `=a|b|c` enum values. So a flip
is a comparison against the snapshot rather than a text diff against text the
snapshot does not keep. Enum is encoded last because its values are arbitrary API
tokens and could otherwise be read as a hash or a kind marker.

**Two things that would have made it noise, both fixed before shipping:**
- **Hashes collapse whitespace.** The same refresh rewrote 22,328 lines of
  `webex-cloud-calling.json` while changing four operations. Hashing raw bytes
  would have reported the whole spec as changed on day one.
- **Constraint sentences are split after collapsing, not on raw newlines.** The
  reflow-sensitive version changes the constraint set when upstream rewraps a
  paragraph without changing a word. Markdown bullet markers survive the
  collapse, so the four `* …` NOTE bullets on `Update a Person` stay separable.

**Refresh with** `python -m tools.drift_check --refresh-spec-snapshot`. It prints
every delta it is recording *before* writing, because the snapshot stores hashes
— its own diff shows that a description moved but not to what, and this report is
the only place the new text appears. Running it is therefore the act of looking.
It is idempotent: `captured` moves only when the surface actually changed.

**Proven by mutation in both directions** against the real tree, not only against
fixtures: deleting one `body:selectiveCallRecordingSettings` entry from the
snapshot fires `field_added`; reverting `body:location` to the pre-refresh
`~name` fires `kind_flip`; an empty snapshot reports all 9 specs rather than
passing. `tests/test_drift_check_semantics.py` (63 cases, tracked via a
`.gitignore` negation) carries all three 2026-08-03 changes inlined from the spec
diff rather than read out of git, so a shallow CI checkout still proves the gate
sees them.

### Check 20 — a reference doc is required, not optional (2026-08-04)

`docs/reference/ai-receptionist.md` exists because someone chose to write it.
Check 4 requires a group be routed by a **skill** or listed out-of-scope; nothing
required a doc. Check 20 closes that, on the same oracle and the same escape
hatch, so the two checks cannot disagree about what "referenced" means.

**Keyed on the MODULE, not the group name.** An alias is a second name for one
command set: `customer-assist` and `cx-essentials` share a Typer app, and
`call-features-additional.md` documents the pair under the alias. Keying on the
group name reports `customer-assist` as uncovered while the reader is holding its
documentation — that was the first draft's result, and it is a false positive of
exactly the shape that gets a check switched off.

**It found two real gaps on a tree where everything else was green:**
`cc-campaign-group` and `hot-desking-members`, both skill-routed by the root
`CLAUDE.md` disambiguation table and described by no reference doc at all. Both
are now documented (`contact-center-routing.md` §8, `person-call-settings-behavior.md`
§6), which is what makes the check green — not an exemption.

**One declaration answers both checks.** The root CLAUDE.md "Out-of-Skill-Scope
Command Groups" table is read by both: check 4 asks whether a skill claims the
group, check 20 asks whether a `docs/reference/*.md` describes it. The table's
premise is that the playbook does not cover the group, and a group the playbook
does not cover needs neither a skill nor a reference doc — 6 of its 12 rows
already give "No reference doc exists" as the reason. A group that must be
skill-routed *and* deliberately undocumented is a different decision and needs
its own table with its own reason; do not stretch a row here. Listing a group
there is a commitment that we intentionally do not route to it. It is **not** a
way to quiet the gate: if a group belongs in a skill, wire it into the skill
instead. Every entry states a reason. (This explanation sat above the table in
the root CLAUDE.md until 2026-11-22; it moved here because the root file ships
to every customer folder and the drift gate runs only in this repo. The root
keeps the table, a one-line purpose and the backtick maintainer note.)

### Check 22 — the command-name lock (2026-09-08)

**The blind spot.** Check 1 proves every spec operation has *a* command.
Nothing proved that an existing name still points where it pointed last week.
Measured by rendering the Meetings tag from the 2026-09-07 spec: upstream
inserted `/group/meetings*`, which sorts before `/meetings*`, and
`_derive_command_name` gives the bare verb to the first operation of each type
it reaches — so `meetings create` moved from `POST /meetings` to
`POST /group/meetings/controls` with check 1 at 0. Across the last two refresh
windows **every** added path sorted before an existing one (cloud-calling
20/20 and 25/25, contact-center 2/2 and 30/31, meetings 3/3), so this is the
expected weekly outcome, not an edge case.

**The mechanism.** `tools/command_name_lock.json` maps every visible command
name to the operation(s) it targets, read off the shipped source with
`CommandFacts` (ast — never by importing wxcli). Scope is every module
`command_sets()` returns — every module a regen can write; hand-written seams
mounted outside the registry (`converged_recordings_export`, `cc_flow_authoring`, `cc_functions_test`, `init_playbook`; the first three via `_lazy.GROUP_EXTENSIONS`)
and the callback-only `configure`/`update` modules lock as empty or not at all
and are regen-immune by construction. Check 22 fails when a locked
name targets something else, vanishes, or when a visible name is unlocked.
`--refresh-name-lock` is **additive**: it locks new names and refuses (exit 1,
writes nothing) when a locked name moved. `--force` is the human override for a
deliberate rename or removal; `tools/sync_guard.py` (Phase C) fails an
unattended run whose lock diff is not purely additive. `--name-lock-diff DIR` compares a
render in a temp directory against the lock, which is how a pin is decided
*before* regenerating into the tree.

**The fix for a move is a pin, not an ack.** Known issue #18 already
prescribes `tag_overrides -> command_name_overrides`; check 22 is what makes
the instruction binding when nobody is reading the regen diff. A pin is keyed
on the *derived* name, so it can only be written once the theft is visible —
pins are reactive. An operation-keyed pin applied inside the generator would be
preventive and is the recorded follow-up.

**Rejected:** locking hidden aliases (every deliberate rename would then fail
twice); making `unlocked` advisory (a name added one week is stealable the next
with nothing watching — the same reason check 19 has no ack list).

### Three Contact Center rendering defects, fixed in the generator (2026-10-13)

All three reproduced live on the sandbox tenant first, fixed at the generator,
regenerated, and re-verified live. A full regen into a temp dir changed exactly 8 modules
(`cc_agents`, `cc_ewt`, `cc_flow`, `cc_legacy_flows`, `cc_queue_stats`, `cc_search`,
`cc_subscriptions`, `cc_tasks`); every other module was byte-identical.

1. **CC `?orgId=` must be the bare UUID.** `_render_auto_inject_params` emitted
   `params["orgId"] = org_id` (the saved base64 Webex id) on every host. The CC host answers
   401 `Token does not have access to OrgId:Y2lz…`, so 14 commands in 6 groups failed
   (`cc-queue-stats list`, `cc-agents list-statistics`/`list-activities`, `cc-ewt show`,
   `cc-search create`, `cc-subscriptions` ×8, `cc-tasks list`). Under `BASE_URL_CC` it now
   emits `get_cc_org_id(api.session)` inside the same `if org_id is not None` guard, so "no
   saved org → param omitted, inferred from the token" is unchanged. `errors._MESSAGE_TIPS`
   maps that 401 text to an org-id tip instead of "token expired".
2. **A page walker must use the page-size name the spec declares.** `follow_page_param`
   always sent `pageSize`; the Flows endpoints take `size`, ignored the unknown name, and
   returned their default 10 — which the short-page stop read as the end (`cc-flow list
   --all`: 10 of 56). The parser now records `Endpoint.page_size_param` (`pageSize`, else
   `size`) and the renderer passes `size_param=` only when it differs, so the ~109
   `pageSize` commands render byte-identically. Opt-in paging envelopes
   (`includePagination`, `_OPT_IN_PAGE_ENVELOPE_PARAMS`) now default ON in list commands,
   because the bare array carries no total and the truncation note could not fire. Runtime
   side (`auth.py`): `_body_says_more` reads `pageInfo`, a page-numbered body with
   `totalPages` answers "more?" exactly (the last page no longer warns), the note names
   `--page N` on page-numbered endpoints (they ignore the `start` that `--offset` sends —
   verified on `cc-flow list` and `cc-queue list`), and a declared total can extend a walk
   past a server-capped short page but never cut one short.
3. **A GET on `{id}:<action>` is a single object, not a list.** `detect_command_type`'s
   "ends in `{param}` → show" rule cannot see `{flowId}:export`, so the array-property
   heuristic made it a list and the renderer emitted only `result["nodes"]` — an export that
   cannot be re-imported. Same shape: `cc-flow list-validate` dropped `valid: false`, and
   `cc-legacy-flows list` (also an export) emitted only `associatedChannels`.
   `parse_tag` now reclassifies these to `show` **after** naming, exactly as a
   `command_type_overrides` entry would, so no shipped name or alias moved.

**Those three "still open" items were closed the same day — see the next record.**

### Five more Contact Center defects, second pass (2026-10-13)

All fixed in the generator/runtime, regenerated, drift gate PASS, and live-verified read-only
on the sandbox tenant. Full regen into a temp dir before and after: only CC modules (+
`asset`/`channel`, which are CC) changed in behaviour; every other module changed in its
group-help line only.

1. **`--limit`/`--offset` were inert on the 105 page-numbered list commands** (sent as
   `max`/`start`; live `cc-queue list --limit 2` → `?max=2` → 17 rows). Kept on every list
   command and TRANSLATED — ADR-12 in `docs/architecture/02-decisions.md`. Renderer:
   `page_numbered` branch in `_render_list_command` (limit → page-size param, offset →
   `fetch_from_offset`). Runtime: `WebexSession.fetch_from_offset`. The note now names the
   absolute `--offset` everywhere (`_next_offset`), because `cc-tasks list` has no `--page`.
2. **`cc-flow list-search` 404 is a gateway no-route, not a CLI bug.** Empty-body 404 from
   `istio-envoy` (`GTWY_` trackingId) for every path/param variant; `…/flows` 200 on the same
   project. Documented in a `command_help_notes` entry and the routing doc. No code change.
3. **`/v1/tasks` pages by `page` although its spec declares only `pageSize`** — live `Link:
   rel="next"` carries `page=1&pageSize=100`; `--all` returned 226/226 unique in 2 requests.
   Guard added anyway: `follow_page_param` and `follow_scim` stop at the first page whose
   records repeat the previous page's (`_repeated_page`), before yielding it, and say
   INCOMPLETE. Before, such a server ran to the 1000-page cap.
4. **`cc-search create` works** (200, `{"data":{"task":{"tasks":[…]}}}`); the only defect was
   the docs, which showed `query` as a JSON object — it is a GraphQL string.
5. **The 7 `*/*`-typed CC bulk exports printed 0 rows** (`cc-global-vars list`: 0 of 9) plus a
   false "more pages" note. `_get_response_schema` read only JSON content types, so
   `extract_response_list_key` never saw `resources`. Widened for the KEY only
   (`wildcard=True`); type detection and columns deliberately not (would rename
   `reportable-count` and re-derive 67 tables). Runtime: `_items_of` knows `resources`;
   `_body_says_more` trusts bulk-export `rel` and never its `pageNumber` (live: page=0 → 1,
   page=1 → 2, page=2 → 2). Side effect caught in the regen diff: `cc-user-profiles
   list-acl` (a single object, printed `[]`) would have printed only `editableFolderIds`;
   pinned to `show` via `command_type_overrides`.

Plus, the same pass: **the group-help label reads `SPEC_PRODUCT`** (D07/D08, below) — "Manage
Webex <Product>: <group>." — instead of the CLI-name prefix test that called `asset`/`channel`
and every admin/device/messaging group "Webex Calling"; **`make_required`** (new per-command
override, body fields only, raises on an unknown name) pins `location` + `regionId` on
`cc-dial-number create` (spec: optional; API: 400 without each); and the CC 403 tip in
`errors.py` no longer claims PATs always get 403. `cc_ai_assistant.py` keeps its old-style
label: it is a kept CLI-ahead module (`keep_endpoints`) that no regen writes.

### A flat-object GET the parser could not see is rendered as `show` (2026-10-13)

`user-settings list-outbound-billing-plan` printed `[]` while the API returned
`{"enabled": true}` (verified live). Its 200 is a response-level `$ref`
(`#/components/responses/OutboundBillingPlanResponse`). `_get_response_schema`
does not resolve that, so `detect_command_type` saw no schema and fell back to
"no schema -> list", and the list extractor dropped the whole object. The
`virtual-line-settings` and `workspace-settings` twins had the same defect, as
did `guest-management list` (`/guests/count`, an object declared only under
`text/plain`).

`_declares_single_object` reads every media type and resolves response-level
`$ref`s. A list-classified GET whose 200 is one flat object, with properties and
no array, is re-rendered as `show` in `parse_tag`. This happens **after names
are derived**, using the same mechanism as the `{id}:action` rule above, so no
shipped name moved (check 22: 0 moved). If anything is in doubt, the list
rendering is kept: a bare array, an array property, an unresolvable `$ref`, or
an object with no properties. Measured across all 9 specs, the rule changes
exactly these 4 operations.

`_get_response_schema` itself was deliberately NOT widened. It also feeds
columns and create-id extraction, and changing those was not needed for this
fix. Drift check 27 gates this class of defect ("no array, drops: …").

**Extended the same day to objects that carry an array (ADR-14, drift check
31).** `_drops_object_fields` re-renders a list-classified GET as `show` when
the spec declares no paging for it and its 200 object holds, paging metadata
aside, more than one array or an array plus a scalar. 107 commands moved
(`call-queue list-night-service` had printed `[]` for a populated object, live).
`extract_response_list_key` now picks the array of records (no envelope array,
objects before scalars), which fixed `device-dynamic-settings list` and
`archive-users list`. `build_producer_index` still counts a `list-*`-named
single-object read as an ID producer, or 14 argument-help pointers would have
vanished. Paged endpoints keep the list rendering on purpose: see the ADR's
rejected alternatives before widening it.

### A request body the spec declares as a query parameter becomes the body (2026-10-13, ADR-16)

`parse_operation` first calls `_lift_query_body`: on a POST/PUT/PATCH with no
`requestBody` and exactly ONE query parameter whose schema is an object (not
`style: deepObject`), that schema becomes the op's JSON request body and the
parameter is dropped from the query (a copy of the op; the spec is untouched).
`Endpoint.lifted_query_params` carries the old flag name, which
`_render_lifted_query_flags` renders as a hidden, ignored option on create /
update / action / delete. Measured across all 9 specs this matches exactly 6
operations (`cc-team`, `cc-skill-profile`, `cc-desktop-profile` create/update);
nothing else in any spec declares an object-typed query parameter. Required DTO
fields follow the ordinary body rule — checked at runtime only when
`--json-body` is not given — so the spec's `required` list never becomes an
unbypassable Click option. Drift check 32 gates the class.

### A group two specs render gets ONE label, whatever the render order (2026-10-13)

Seven groups are rendered by two specs: `calling-metrics`, `events`,
`locations`, `meeting-qualities`, `webhooks`, `workspace-locations` and
`workspace-metrics`. Each spec writes the whole module, and the last writer
wins. All seven render identical commands from both specs; only the group-help
label differed, because it named the product of whichever spec was rendering
at that moment. A full `spec_sync.py --skip-update` regen rewrote 5 committed
labels. The weekly job regenerates in the fixed `PREFERRED_ORDER`, so on its
own it would have rewritten those 5 once and then stayed stable. The real
hazard was a one-spec regen (`generate_commands.py --spec X --all`): it
writes the label of spec X, which disagrees with what a full regen writes. The
next full regen would then flip the label back.

**The rule (`command_renderer.group_label_spec`).** The label names the
product of one spec, chosen from every spec that renders at least one command
into the group (`build_producer_index()["group_specs"]`):
- **`webex-admin.json` ranks last.** It is the umbrella spec. It re-declares
  operations that belong to a product spec, so the product spec names the
  group better.
- **Otherwise, the first spec in walk order wins.** Walk order is
  `spec_sync.PREFERRED_ORDER`, then the remaining specs sorted.

A spec that is not among the group's owners keeps its own product. That covers
test fixtures and specs outside `specs/`.

**Ownership is read from the repo's `specs/`.** That is where
`build_producer_index` looks, not where `--spec` points. A generator run
against a candidate spec stored elsewhere under the same filename therefore
labels groups by the committed specs' ownership. That stays true until the
candidate is copied into `specs/`.

**One definition for both uses.** `group_product`, the source of the
cross-product short_help qualifier, uses the same rule. So a group's label and
its qualifier can never name two different products.

**Rejected alternatives:**
- **"The spec that owns the most operations."** Measured: every one of the 7
  groups has the same command count from both specs. The count would have
  decided nothing, and the tie-break would have done all the work.
- **Matching today's committed labels exactly.** That needs Devices ranked
  ahead of Calling, which contradicts `PREFERRED_ORDER`. It also contradicts
  the `spec_authority` record for `GET /locations`: there the calling spec is
  right and the device spec invents fields.

The rule changed exactly one committed label: `locations` went from Devices
to Calling.

**Evidence:** a forward-order and a reverse-order regen into temp
directories were byte-identical. After a `spec_sync.py` regen,
`git status --porcelain src/wxcli/commands` is empty. Drift check 28 accepts
any owning spec's product, so it holds no opinion on the choice.

**Tests:** `tests/test_command_renderer.py::TestGroupHelpProduct` pins the rule
on a fixture index built from tiny specs. An upstream tag change cannot fail
it, which matters because the weekly routine runs the suite and may not edit
tests. One live test checks that every shipped label equals the label the
rule derives from the live index. It names no group.

### Check 30 — what it accepts beyond the schema, and why none can fire falsely (2026-10-13)

Check 30 (`check_doc_body_keys`) fails a documented `--json-body` whose top-level key is not a
property of the operation's request schema. The oracle is the spec, which this repo has
repeatedly found wrong against live behaviour, and the gate has no ack key. So every rule
below only **widens** what a doc may send, or **skips** a body the check cannot judge. Each
can hide a real mistake (a false negative). None can create a finding (a false positive).

| Rule | Example that needed it | Why it cannot fire falsely |
|---|---|---|
| **Keys from the spec's own request example** (media-type `example`, `examples[*].value`, schema `example`) | `PATCH /groups/{id}`: the schema says `{schemas, Operations}`, but its example and our docs send `members` | Widening only. A key is flagged only if the doc agrees with the spec nowhere |
| **A `<…able> fields:` list in the operation description** | `PATCH …/channel/{id}`: "Patchable fields: name, …", while ChannelPatchDTO omits `name` | Widening only. It needs an explicit list; one hit in all 9 specs. A word merely mentioned in prose does not count, because measured, that would have hidden 3 true positives |
| **`JsonValue` skipped** (only property `valueType`) | `asset update-asset`: a serialized Jackson JsonNode, meaning any JSON | Skip only, keyed on shape. 2 ops |
| **`oneOf`/`anyOf` of all-closed branches judged against the union of their keys** | `cc-agent-summaries create` (`SummaryListRequest`) | The union contains every branch, so a flagged key is rejected whichever branch the server picks. One open or property-less branch skips the body. 3 ops. This deviates from the plan's "skip oneOf", accepted in review |
| **SCIM keys compare case-insensitively**, on ops whose spec path starts with `/identity/scim/` | `scim-bulk create`: docs send RFC 7644's `Operations`; the request schema says `operations` (the spec's own response example says `Operations`) | Widening only. RFC 7643 §2.1 makes SCIM attribute names case-insensitive. The rule is keyed on the path, not on a SCIM-looking schema, so `PATCH /groups/{id}` (not SCIM) still fires on a wrong case |
| **Open schemas skipped** (`additionalProperties` present and not `false`, `{}` included), as are discriminator-only bases and property-less schemas | — | Skip only |

**The known false-negative hole.** Measured over all 870 request bodies: the example and description rules
widen 25 operations (counted once per spec), and a few of them admit response-only or wrapper keys. A doc sending any of
these would pass:
- `PUT /telephony/config/devices/{id}/settings`: `deviceCount`, `lastUpdateTime`, `updateInProgress`
- `PATCH ai-feature`: `links`
- workspace `callWaiting` PUT: `callWaiting`
- `POST /groups`: `orgId`, `description`

This is deliberate. A gate that misses a few keys beats one that blocks the unattended weekly
run on a spec contradiction.

**The trade-off left open.** The oracle is the spec and there is no ack key. So an upstream
refresh that drops a key the live API still accepts fails the gate, and the only way out is
a human doc edit. The widening rules above soften this; they do not remove it.

### State the hand-written commands carry, made explicit (2026-11-09)

*(Written as 12bf5f3b on a side branch and ported by hand onto main on 2026-11-22, after
`configure`'s auto-mode offer and `switch-org`'s no-"Unknown" change had landed there. Nothing
in either was changed by the port: `whoami` already reads a missing `targetOrgName` as absent,
which is what `switch-org <id>` now stores when the id cannot be looked up.)*

An audit for implicit state machines outside `wxcli cucm` (the CUCM ones are in
`src/wxcli/migration/CLAUDE.md` § State machines) found two that lost information:

**`wxcli init` — per-file state of the installed playbook.** The manifest has recorded a
sha256 per file since it was written, but nothing read the hashes back, so a file the user
edited after install looked exactly like an untouched one: refresh overwrote it (under
`--yes` too), a file retired upstream was deleted, and `--uninstall` deleted it. Each owned
file is now `pristine`, `edited` or `missing` (`init_playbook.owned_file_state`). Refresh
refuses while an edited file would be overwritten or removed and lists it; `--uninstall`
keeps edited files and lists them; `--force` overrides both. **`--yes` deliberately does
not**: it answers a question, it does not authorize data loss, and an agent runs `wxcli init
--yes` after `wxcli update`. **Rejected: skipping edited files and refreshing the rest.** It
leaves a skill one version behind the CLI it describes, silently. A missing file is restored
by refresh, as before (refresh is also the repair path).

**`wxcli whoami` — session state.** Three states were invisible: (1) a token from
`WEBEX_ACCESS_TOKEN` / `WEBEX_TOKEN` reported the expiry of the *saved* token, a different
token; (2) a saved token past its recorded 12h printed nothing, the same as "no record";
(3) the agent definition, `wxcli-behavior.md` and `authentication.md` all said to look for a
`Target:` line, which the emit()-based output has never printed, so an agent following them
concluded "single-org" and skipped confirming the target org. Now `tokenSource`
(`auth.token_source`, kept in the same order as `resolve_token`) and `partnerTarget` (saved
org ≠ the token's own org, compared on the decoded UUID) are always present, and
`tokenExpiresIn` states every case. `partnerTarget` exists because `configure` saves an org
for single-org tokens too, so `targetOrgId` alone cannot answer "is this a customer org?".
That port fixed three files; a 2026-11-22 follow-up fixed the rest that still named a
`Target:` / `Org:` line: two tips in `src/wxcli/errors.py` (the 403 tip and the Contact
Center "does not have access to OrgId" tip), README, the CUCM operator
runbook, `admin-org-management.md`, `admin-identity-scim.md`, `admin-partner.md` (twice),
`wxcc-provisioning-api.md` and `contact-center-core.md` gotcha 23a. The labelled lines were
real until 3503db67 (2026-07-25) moved whoami to emit(), so the dated 2026-07-25 sequence in
`wxcc-provisioning-api.md` keeps them, with a note.

**Follow-up, 2026-11-22: the token file and the expiry it recorded.** (1) `config.save_config`,
the only writer of `~/.wxcli/config.json` (`save_org`, `save_cc_region`,
`save_flow_store_url` and `configure` all go through it), wrote the bearer token with a plain
`open()`, so the file was 0o644 under the usual umask. It now creates the file 0o600, tightens
an existing one to 0o600 before writing the token into it, and creates a missing parent folder
0o700 (an existing folder is left as it is). Windows honours only the read-only bit, so this is
a POSIX guarantee. (2) `configure` stored `expires_at = now + 12h` for any pasted token. That
was made up: a developer.webex.com personal access token lasts 12 hours from when it was
issued (`authentication.md` § Personal Access Tokens), not from the paste, and integration and
service-app tokens last longer, so the countdown overstated a PAT and understated the rest.
Nothing `configure` receives carries the real expiry, so it now records none and removes the
`expires_at` the previous token left (it says nothing about the new one). `whoami` reports
`tokenExpiresIn` as `unknown — a developer.webex.com personal access token lasts 12 hours from
when it was issued; …` (`main.UNKNOWN_EXPIRY`), also for an unparseable record. A config
written before this change keeps its estimate, which `whoami` still reads and counts down.
**Rejected: keeping the estimate with a caveat.** An agent reads the number, not the caveat.

**Looked at and left alone, with the reason:** org-health's collect → analyze → report run
(file-based; `manifest.json` is written last and is the completion marker; a partial page is
announced on stderr and the skill tells the agent to re-run with `--all`); the spec-sync run
record's `outcome` (written by the routine, read by `spec-sync-liveness.yml` with an
allow-list, so a misspelled outcome fails loud as stale rather than passing); `cleanup`'s
location lifecycle (disable calling → wait → delete with 409 retries → CCP backend gate,
already explicit and tuned live); the update-check cache (explicit TTL with negative
caching); the pagination walkers in `auth.py` (every stop condition is named and tested).

### Query-parameter enums through `$ref`/`items`, and `readOnly` body fields (2026-11-10, audit F7 and F6, checks 36-37)

**F7.** `parse_parameters` read `enum` and `type` off the raw query schema. It now calls
`_resolve_param_schema` (follow `$ref`; for `type: array` return the resolved `items` with
`"_array": True`) and records `EndpointField.is_array`. `_enum_help` prints `Choices:` (or
`Choices (comma-separated):` for an array) and, over 12 values, no longer replaces the list with
"(use --help for choices)": the description may still be cut by `_clean_desc`, the choice list never is.
That also changed two body-field enums over 12 values (`cc-org-settings update --offer-code`,
`webhooks create --resource`) and `events list --resource`. Field type is still read from the raw
schema, so no option changes type. `pstn list --service-types` (array of `$ref` items) gained its one
choice too; the audit's counter had not followed a `$ref` under `items`.
Rejected: keeping "(use --help for choices)" for long lists (it sends the reader to the screen it is
already on); rendering an array parameter as repeated keys (that is U1, a separate decision).
**Live (2026-11-10, read-only):** the server enforces the set on `cc-tasks list` and
`cc-agents list-activities` (400 listing allowed values), and answers a wrong `pstn
list-available-numbers --action` with 500. **Spec only:** that an array option takes
comma-separated values (the CC descriptions say so; the pstn one is unmeasured).

**F6.** `_request_body_schema` (the one reader behind both the flag list and the skeleton) now drops
TOP-LEVEL properties whose own or `$ref`'d schema says `readOnly: true`, so `createdTime`,
`lastUpdatedTime` and `channelName` are neither flags nor skeleton keys on 22 commands. Nested
`readOnly` properties stay: they belong to an object a caller may echo back. Rejected: dropping
them at every depth (changes bulk and nested bodies nobody measured); a `field_overrides.yaml`
per-command list (the spec already says it). **Live (2026-11-10):** one of the 22,
`cc-work-types create --created-time 1000 --last-updated-time 1000`, returned the server's own clock,
so the flags did nothing. **Spec only** for the other 21.

**Compile guard.** `generate_tag` now `compile()`s each rendered module before writing it and raises
`RuntimeError` naming the module, so an uncompilable module (a duplicate argument, say) never reaches disk.

### Composed body properties and `oneOf` request bodies (2026-11-10, audit F2 and F3, checks 38-39)

**F2.** A body property written `allOf: [{$ref: X}]` (Cisco's way to hang a `description` on a
`$ref`) had no `type` key, so `parse_request_body` typed it "string": `ai-receptionist create`
offered `--default-action` and `--ai-agent` text flags (the generated `Example:` was that call) and
`call-recording update-vendor-call-recording` lost its `--failure-behavior` choices. New
`openapi_parser._resolve_property_schema` follows `$ref` and a single-branch `allOf: [X]`; an
object resolves to a flagless `object` field (`--json-body`, and the `Example:` switches to the
minimal skeleton), a scalar keeps its own description and gains the enum. Eleven properties, all
single-branch, so there is no `oneOf` branch. Modules changed: `ai_receptionist`, `call_recording`,
`call_controls` (`create-reject*`: `--action` now lists `busy, temporarilyUnavailable, ignore`).
Rejected: extending `_resolve_schema_node` (list-response item schemas use it; B5).
Known leftover, not in scope: `_schema_to_example` still reads a scalar `allOf` through
`_resolve_schema_node`, which merges only `properties`, so a skeleton shows `{}` for such a property
(`"action":{}`, `"failureBehavior":{}`).

**F3.** A top-level `oneOf` request body is a choice between shapes, but `_resolve_schema_node`
read it as `allOf`. `_request_body_schema` now sends a top-level `oneOf`/`anyOf` to the new
`_merge_alternatives`, which returns `(merged_for_flags, first_branch)`: `required` is the
INTERSECTION of the branches' required lists; an enum is the ordered UNION (a branch with no enum
means none); a property whose type differs between branches (a fixture-only case) becomes a flagless
object; when only the description differs the distinct descriptions are joined with " | ", and when
the enum varies by branch they are dropped (the first branch's text names only its own value).
`_request_body_schema(op, spec, *, for_example=False)`: `generate_body_example` passes
`for_example=True` and gets the FIRST branch alone, so an example is one valid body, never a mix;
`parse_request_body` and `declares_json_body` get the merged shape. `allOf` bodies (`cc-callbacks
update`) are unchanged. Modules changed: `cc_agent_summaries` (`--interaction-id` and
`--agent-ci-user-id` no longer required, `--search-type` lists three choices), `cc_tasks`
(`create-tasks`: `--channel` no longer required, `--channel-type` lists three; `create-messages`:
`--media-type` lists both; examples now `workItem`). Rejected: reading the union as required (the bug);
picking the last branch (what `dict.update` did); changing `_resolve_schema_node` (B5: four list
operations read through it, pinned by `test_response_item_schemas_unchanged`).
**Live-verified (sandbox, `docs/audit/claude-fable-5-2/live_f2_ai_receptionist.md`):** the old
`ai-receptionist create --default-action DEFAULT_ACTION --ai-agent AI_AGENT` is rejected with HTTP 400
(a string where the `DefaultAction` object is expected), so removing those flags removes a call that
cannot work. F3 (`docs/audit/claude-fable-5-2/live_f5_f3.md`, read-only): the server accepts the
`ORGANIZATION` shape of `cc-agent-summaries create` (200, empty `summaries`), so the old local refusal
blocked a request it accepts. **Spec only:** the new `--json-body` create succeeding, F2's enum
choices, and F3's `cc-tasks create-tasks` and `create-messages` (not probed).

### Request body shape follows the schema, not the media type (2026-11-10, audit F1, check 40)

`parse_operation` took `content_type = "application/json-patch+json"` from the media type
alone and `_render_update_command` then built `body = [patch_op]` plus a `--value` flag for
every such operation, whatever the body's schema was. New `Endpoint.body_shape`
(`openapi_parser._classify_body`, from the resolved top-level schema, every content type):

| `body_shape` | Schema | Flags build |
|---|---|---|
| `op` | one object, properties within {op, path, value, from}, including `op` | `[patch_op]` (unchanged: `devices update`, `device-configurations update`, byte-identical) |
| `op_array` | array whose items are that shape | the ITEM's properties as flags, `[patch_op]`; `--value` stays the one JSON-parsing flag |
| `object` | any other object | the ordinary object body `{…}`, never wrapped |
| `array` | any other array (`cc-journey delete-person-id-workspace-id`; the Flow Store `Seq` bodies of `cc-flow-prefs create/update/delete`) | no flags; no `--json-body` exits 1 with `This command's body is a JSON array; pass it with --json-body '[…]'`; the skeleton and the Example are arrays |
| `string`, `untyped` | `type: string` (`flows:consume`); no type (22 Flow Store `JsonPatch` bodies) | unchanged |

The json-patch content type is kept on an object body: an object body sent with it returned
200 live. Modules changed: `meetings` (`update-meetings`, `update-group-meetings`),
`cc_journey` (`update`, `update-person-id-workspace-id`, `delete-person-id-workspace-id`),
`cc_flow_prefs` (`create`, `update`, `delete`: they built `{}` where the Flow Store takes a
JSON array, so a bare call was refused by the server and now stops locally).
**Live-verified (sandbox, `docs/audit/claude-fable-5-2/live_f1_meetings_patch.md`):** an
object body to `PATCH /meetings/{id}` with the json-patch content type returns 200 and the
flag form's `[{"title": …}]` returns 400. That covers the `meetings update-meetings` object
body only. **Spec only, not run live:** the `--title` flag form after the fix,
`meetings update-group-meetings`, all three `cc-journey` shapes, and `cc-flow-prefs`.
Rejected: wrapping an object as `[object]` for every json-patch operation (the measured 400);
dropping the json-patch content type for objects (the object form with that type is the one
measured to work, and changing a header nobody measured is a second variable); making the
array command build a one-element array from flags (an array of strings has no field to
name). Known leftover, not in scope: a top-level `allOf` body that composes an array is read
by `_resolve_schema_node` as an object with no properties, so it classifies `untyped`;
no tracked spec has one.

### Positional IDs follow URL order, a BREAKING change on 7 commands (2026-11-10, audit F5, check 41)

A spec lists an operation's path parameters in whatever order its author typed them, and the
renderer took that order for the positional arguments. `cc-flow publish` therefore read
`FLOW_ID PROJECT_ID` while its URL is `.../project/{projectId}/flows/{flowId}:publish` and its
siblings `export`, `show`, `list-validate`, `delete` read `PROJECT_ID FLOW_ID`. An agent that
learned one built the other backwards and sent a flow id where a project id belongs (`export` with
the order swapped returns 404 "Flow ... not found", live 2026-10-13).

`command_renderer._order_path_vars_by_url` now sorts each endpoint's `path_vars` by the position of
`{var}` in `url_path`, right after `_infer_missing_path_vars` (whose second pass already used that
order for borrowed variables). The sort is stable and keeps a variable the template does not mention
after the ones it does, so an endpoint whose spec order already matched renders byte-identically.
Exactly 7 of the 278 multi-argument commands changed; a full regen touched only `cc_flow`,
`cc_legacy_flows` and `cc_tasks`. Check 22 reports `0 moved`: the lock keys operations, not argument
order.

**Release note (breaking; the next tag's annotated message carries it).** Old order to new order:

| Command | Old | New |
|---|---|---|
| `cc-flow publish` | `FLOW_ID PROJECT_ID` | `PROJECT_ID FLOW_ID` |
| `cc-flow create-lock` | `FLOW_ID PROJECT_ID` | `PROJECT_ID FLOW_ID` |
| `cc-flow create-unlock` | `FLOW_ID PROJECT_ID` | `PROJECT_ID FLOW_ID` |
| `cc-legacy-flows export-ui` (hidden alias `list`) | `FLOW_ID PROJECT_ID` | `PROJECT_ID FLOW_ID` |
| `cc-tasks create-accept-preview-task` | `TASK_ID CAMPAIGN_ID` | `CAMPAIGN_ID TASK_ID` |
| `cc-tasks create-skip` | `TASK_ID CAMPAIGN_ID` | `CAMPAIGN_ID TASK_ID` |
| `cc-tasks delete-preview-task` (hidden alias `create-remove`) | `TASK_ID CAMPAIGN_ID` | `CAMPAIGN_ID TASK_ID` |

A script that passes both IDs to one of these must swap them: the old order sends each id in the other's URL slot.
One side effect, measured in the regen diff: `cc-tasks delete-preview-task` builds its confirm prompt from the
LAST path argument, so it now reads "Remove Preview Task for <task id>?" (it used to name the campaign id).

**Rejected:** a hidden alias that keeps the old order (the two orders cannot be told apart by value,
so an alias would answer the old question wrongly, the failure this wave exists to remove);
sorting only the 7 commands by an override (the next spec refresh re-introduces the defect on a new
operation, which is what check 41 now catches); leaving the order and documenting it (the
"Argument-order trap" note that sat in `contact-center-routing.md`, which an agent only reads after
the wrong call). **Live-verified:** only the 2026-10-13 `export` 404 above. **Spec only:** the 7 new
orders were not called live; each follows the URL the command already sends.

### `in: header` parameters become options and are sent (2026-11-10, audit F4, check 42)

`parse_parameters` read `in: path` and `in: query` only, so every header parameter fell through: no
option, never sent. `meetings list-group-meetings` could not name a host by email,
`meeting-session-types list-session-types` could not be called by email at all, and
`cc-agent-wellbeing create`/`create-action` never sent a header the spec marks required.

**What changed.**
- Runtime (`src/wxcli/auth.py`): `_request` and all ten call methods a generated command can emit
  (`rest_get/put/post/patch/delete`, `rest_post_multipart`, `follow_pagination`,
  `follow_page_param`, `follow_scim`, `fetch_from_offset`) take keyword-only `headers=None`, passed
  to every page a walker requests. In `_request`, before the multipart branch drops `Content-Type`:
  a key in the transport set (`TRANSPORT_HEADERS`: Authorization, Content-Type, Accept,
  Content-Length, TrackingId, case-insensitive) raises `ValueError` (a generator bug, never user
  input); a `None` or non-ASCII value raises `WebexError` with a one-line message. `headers=None`
  sends exactly the old header set. `common.verify_write(..., headers=None)` re-reads with the
  same headers (passed only when given, so an older session fake still works).
- Parser: `parse_header_parameters(op, path_item, spec)` (op- and path-level, `$ref` resolved,
  op-level wins by case-insensitive name, transport set skipped) fills `Endpoint.header_params`;
  `parse_parameters` and its 5-tuple are unchanged. A required `X-ORGANIZATION-ID` goes to
  `Endpoint.auto_inject_headers`; an optional one is dropped (below).
- Renderer: `_apply_header_params` runs on each rendered command in `render_command_file` (and
  the multipart path). A command with neither list is returned unchanged, so every module without a
  header parameter is byte-identical (measured: a full regen changed exactly 10 modules and 39
  command blocks, every one header-bearing). For the rest: one option per header (kebab case;
  `--header-` prefix when the name is taken by a path argument, query option, body flag, lifted
  hidden flag, or an option the renderer injects), `headers = {}` plus one `if <p> is not None:
  headers["<Name>"] = <p>` after the URL line, `headers["X-ORGANIZATION-ID"] =
  get_cc_org_id(api.session)` for an injected one, and `headers=headers or None` on every session
  call and `verify_write`. `needs_cc_org_id` is also true when any endpoint injects a header.
- Gate: check 42. Commands changed (39): `admin-recordings` ×7, `cc-agent-wellbeing` ×2,
  `converged-recordings` ×3, `meeting-captions` ×1, `meeting-participants` ×2, `meeting-reports`
  ×2, `meeting-session-types` ×1, `meeting-tracking-codes` ×1, `meetings` ×16, `recording-report`
  ×4. The audit baseline (`count_header_params.baseline.json`) listed 38 non-TrackingId commands:
  its counter treated `admin-recordings create-query` as already exposed because that command has a
  BODY `--timezone`. That command is the one real collision, so its header is `--header-timezone`
  (the plan named `create`, whose body has no `timezone`).

**Live-verified (sandbox, `docs/audit/claude-fable-5-2/live_f4_headers_rerun.md`,
`live_f4_headers_round3.md`):** `timezone` on `GET /meetings/{id}` (`meetings show-meetings`);
`hostEmail` on `GET /meetings/{id}/breakoutSessions` (`list-breakout-sessions`); `personId` on
`GET /meetings/{id}/invitationSources` (`list-invitation-sources`); `email` on `GET
/admin/meeting/userconfig/sessionTypes` (`meeting-session-types list-session-types`, required in
practice); `X-ORGANIZATION-ID` on `GET /search/v2/meta` (read, but optional). In each, the same name
sent as a query value was ignored. **Not distinguishable live:** `hostEmail` on `/group/meetings`
(403 for every variant, token scope) and `password` on `GET /meetings/{id}` (an admin token needs
none). **Spec only:** `siteUrl`, `timezone` everywhere but `GET /meetings/{id}`, `hostEmail` and
`email` on every other operation, and both required `X-ORGANIZATION-ID` writes (writes needing a
webhook URL; not run). The doc rows say which (`> **Unverified:**`).

**`X-ORGANIZATION-ID` decision.** Required on 2 operations → auto-injected, no option. Optional on 2
(`cc-search-metadata list` = `GET /search/v2/meta`, `external-data-updates update` = `PUT
/v1/data/updateExternal`) → no option, nothing sent. Round 3 (§ 5 of
`live_f4_headers_round3.md`) shows the server reads the header (a bogus org → 401) but returns the
same 200 body without it, so sending or offering it would change nothing a working command does.
Only `/search/v2/meta` was tested; `external-data-updates update` follows by analogy (same header,
same optional declaration, same host). Check 42 names exactly those two in
`HEADER_OPTIONAL_ORG_EXCEPTIONS` with that evidence path, re-validates them every run (a vanished
op, or a header that became required, is `stale-exception`), and fires `dropped` on an optional
`X-ORGANIZATION-ID` on any third operation.

**Rejected:** per-operation location overrides (render a header as a query parameter where the
spec mis-declares it): every probe that could tell found the spec right, so none is built; add one
with `basis: live` only when a probe finds a mis-declared header. Rendering `TrackingId` (a
correlation id; 21 commands would gain an option nobody needs). An option for the optional
`X-ORGANIZATION-ID` (no measured effect on a working call; a partner, multi-org token was not
tested, and is the case to revisit). Threading headers through each renderer by hand (six render
paths plus multipart, each a chance to miss a call; a post-pass over the rendered text cannot miss
one, and it raises if a header-bearing command has no URL line or no session call). Extending
`parse_parameters`' 5-tuple (every caller would change for a field only the renderer reads).

### `configure` offers a Claude Code auto-mode rule; agents may not run `configure` (2026-11-10, D4)

**Why.** Auto mode paused on the work this project exists to do. It reads `autoMode` only from
`~/.claude/settings.json`, managed settings or `--settings` (never a project `.claude/`), and Claude's
own edit of it is refused as self-modification, so the rule can only come from a step the user runs.
Adam decided the scope: everything wxcli does in the configured org, deletes included.

**What changed.** `src/wxcli/claude_automode.py`: at the end of `configure` (the org read back through
its own `load_config`, so a previously saved org wins over `_resolve_org`) and after each `switch-org`
save, `offer_automode` prints two `[wxcli]`-prefixed entries (`environment`, `allow`) naming the org's
sanitised display name and id, then asks `y/n` with no default. It writes only when stdin AND stdout
are terminals and none of `CLAUDECODE`, `CLAUDE_CODE_ENTRYPOINT`, `AI_AGENT` is set; `n` removes
another org's `[wxcli]` entries; `clear-org` removes them all (same terminal-only guard). Writes are
atomic (temp file + `os.replace`), keep the mode and symlink, and keep one `.wxcli-backup`. Invalid
JSON or shape: nothing written, `configure` still exits 0. All three gate copies refuse any
`wxcli configure` for every caller, BEFORE the trusted-agent exemption. `tests/conftest.py` sets
`WXCLI_NO_AUTOMODE_OFFER=1`. Nothing here is live-verified against Claude Code's classifier: the
copy's effect on auto mode is the documented behaviour, not a measurement.

**Not a security boundary.** Anything that can type into a real terminal can answer the prompt. The
gate and the CLAUDE.md statement close the ordinary agent paths. **Rejected:** a project-level
`autoMode` (never read); Claude writing the rule (self-modification); a default answer (deletes are in
scope); passing the raw org name (a partner's customer names its org: `.`, `:` and quotes could end the
rule's sentence), or a Unicode `isalnum()` filter (review I1: look-alikes such as U+02BA `ʺ`, U+02D0
`ː`, U+A4F8 `ꓸ` and U+1427 `ᐧ` passed it), so the name is ASCII `[A-Za-z0-9 _-]` only; an org id that is not id-shaped (refused as `no-org`, it lands unquoted).

**Final-review fixes (2026-11-11).** I1, warn plus ask rule, Adam 2026-11-11: an agent may still run
`switch-org`/`clear-org`, but (a) the in-agent branches print one stderr line when the `[wxcli]` rule
names another org (any rule, for `clear-org`), (b) writing the allow rule also adds `permissions.ask`
`Bash(wxcli switch-org *)` and `Bash(wxcli clear-org *)` (a trailing ` *` matches the bare command too;
ask rules prompt even in auto mode; removed only with the last `[wxcli]` allow rule), and (c) both shell
gate copies return `ask` for the trusted agents' switch, catching a full path or `cd x &&` (documented:
a PreToolUse `ask` goes to the prompt in auto mode). Gate refusal rejected because CLAUDE.md documents
`switch-org <orgId>` in automation; warn-only rejected because the classifier never sees command output
or wxcli's target org. The Codex gate is unchanged: Codex 0.147.0 rejects `ask` as unsupported and falls
open, so there a builder's switch is not prompted (open; needs a Codex release that honours `ask`).
Also: `n` removes the rule for the offered org too (T6.5); `switch-org <id>` stores no name instead of
"Unknown" and skips the offer when the id cannot be looked up (`unconfirmed`, T6.8); settings.json is
re-read after the answer so edits made while the prompt waits survive (T6.3). Live-unverified: the ask
rules and the hook `ask` follow Claude Code's docs; no live auto-mode session has exercised them.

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
