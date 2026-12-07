#!/usr/bin/env python3
"""Drift gate — mechanical coherence checks between specs, CLI, skills, and docs.

Report-only by default (always exits 0); --enforce exits 1 on any failure.
Checks (docs/arch/target-architecture.md §A6):
  1. Spec <-> CLI parity: every non-skipped tracked-spec op has >=1 registered
     command; every registered command URL maps to a live spec op or a
     keep_endpoints entry in tools/field_overrides.yaml. An op that
     `operation_overrides` skips or blocks (a blocked stub has no URL) is a
     deliberate gap, listed with its reason by --write-gaps.
  2. Reference existence: every `wxcli <group> [<command>]` token in code spans
     of .claude/{skills,agents,rules}/**, docs/reference/**, CLAUDE.md,
     README.md resolves against the built CLI. docs/reference/** is in scope
     because CLAUDE.md's Mandatory Grounding Rule requires the agent to read
     those docs before answering — they are the most load-bearing prose here.
  3. Published counts: "N command groups" / "N OpenAPI specs" claims in
     CLAUDE.md / README.md match measured fresh-clone values, AND the two
     files do not contradict each other. Groups are counted as distinct
     command sets (aliases excluded — see distinct_command_sets). Three
     phrasings are harvested, not one: `N command groups`, `N CLI command
     groups`, and the bare `N groups` (CLI context required, see
     harvest_count_claims). The original single pattern could see only the
     first, so README shipped 178 and 176 at once while this check read 0.
     The contradiction oracle is deliberately independent of the measurement:
     two published values disagreeing is a defect whichever one is right.
  4. Unreferenced groups: every registered group is referenced by the skills
     layer or declared on CLAUDE.md's out-of-skill-scope list.
  5. Stale overlays: no specs/overlays/** path has been published upstream. An
     overlay claims "live API serves this, published spec omits it"; once
     upstream ships the path that claim is obsolete and the entry must go.
  6. Flag existence: every `--flag` cited after a resolvable `wxcli <group>
     <command>` in those same code spans is accepted by that command. Check 2
     proves the command name resolves; it never looks at flags, so docs could
     (and did) tell an operator to type options the generator had made
     positional arguments.
  7. Prose flags: every backticked `--flag` anywhere in those same files —
     not just ones trailing a resolvable `wxcli <group> <command>` — exists
     on at least one command somewhere in the CLI. This is the command-free
     complement to check 6: weaker, because with no command in front of the
     flag it can only prove the flag exists *somewhere*, never that it is the
     right flag for the command actually named nearby (`--media-type` on
     `cc-ewt show` is real only on `cc-tasks create`, and passes this check
     regardless). Flags documented on purpose as non-existent — to warn an
     operator away from reaching for one — are allowlisted per file/flag
     rather than flagged as drift.

  8. Untracked modules: a src/wxcli/commands/*.py module that is present and
     not gitignored, but not staged. Separate from check 1 — the command
     exists, only the `git add` is missing.

  9. Table columns: every accessor in a generated list command's `columns=`
     exists on the item schema of the 200 response, resolved through the key
     that command actually extracts with. Unlike checks 6/7 — which prove a
     documented flag exists — this one catches a defect an operator cannot
     see: the command exits 0 and prints a table whose columns are blank,
     because the API returns phoneNumber/clusterId and the table asked for
     id/name. -o json was always correct; only the table lied.

  10. Positional arguments: every documented `wxcli <group> <command> ...`
      example in those same code spans supplies the number of positional
      (typer.Argument) values the command actually declares — not too many,
      not too few, and none at all on a command that takes zero. Checks 6/7
      prove a documented FLAG exists; nothing checks positionals, so docs
      could (and did) pass a resource ID positionally to a command whose real
      positional is something else, or none at all — the copy-pasted example
      aborts immediately. A bare `wxcli <group> <command>` with no arguments,
      cited outside a fenced block, is a reference-table mention rather than
      a runnable example and is reported separately, never failed.

  11a. Required flags: a documented example supplies every option the command
      declares `typer.Option(...)`. Check 10 counts positionals only, so an
      example can have the right argument count and still abort. Read off the
      RENDERED command, never the spec — auto_inject_from_config makes 12
      spec-required parameters legitimately absent from --help. Fenced
      examples fail; inline mentions are counted separately.

  11b. Argument kinds: a doc placeholder (CLUSTER_ID, TEMPLATE_ID) names the
      resource the positional actually takes. Two tiers — a specific declared
      kind that disagrees is mechanical and gated; a bare `UUID` argument can
      only be judged by its producer command, which is a heuristic and is
      reported, never failed. Arguments whose declared kind contradicts their
      own parameter name (79 of 1049) are excluded and reported separately:
      there the CLI's help is wrong, not the doc.

  12. Command naming: no shipping command name whose obvious reading is wrong
      is unacknowledged — a `-N` suffix the generator minted for a collision,
      or a bare verb whose URL targets something other than the group's
      headline resource. CRITICAL+HIGH fails, MEDIUM is reported. Existing
      debt is acknowledged per operation in field_overrides.yaml's
      `naming_ack`, which is re-validated every run so it cannot rot.
      Classification lives in tools/verb_naming.py.

  13. Runnable generated examples: the auto-generated `Example:` line in a
      generated command's docstring — the one `--help` prints — names every
      flag the command HAS, so when the declaring spec marks a body field or
      query parameter REQUIRED and the generator emitted no flag for it, the
      example looks complete and still cannot succeed. Live anchor:
      `location-settings create` omitted `address` and 400'd with
      {location.address.null}; 99 of 1,410 commands printing an example were
      in that state. Check 11a cannot cover this — it scans hand-written
      markdown against the rendered CLI, while the broken string lives in a
      generated module's docstring 11a never reads, and its requiredness comes
      off the rendered Typer signature, where a flagless field has no node to
      find. Disjoint corpora, disjoint oracles. Only spec-REQUIRED fields are
      considered, so a flagless OPTIONAL field cannot fire it.

  14. Skeleton completeness: the `--generate-json-body` skeleton a generated
      module ships never renders a nested object/array as the scalar "..."
      and never omits a field the spec marks required. Both were live
      truncations in openapi_parser (a depth cutoff, 147 cases; `ordered[:8]`,
      which dropped a REQUIRED field on 5 commands) — so the documented escape
      hatch for exactly the bodies check 13 flags was itself emitting a body
      the API rejects. The bounds that remain there return a type-correct
      empty container rather than dropping a property, so this check stays
      satisfiable on a pathological schema.

  15. Inert overrides: no entry in tools/field_overrides.yaml is configuration
      that cannot apply — a tag block, tag_overrides entry or
      cli_name_overrides entry keyed on a tag no spec on disk generates, a
      per-command key naming a command its tag does not render, or one family
      declared in BOTH a top-level block and a tag_overrides entry (where the
      shallow merge drops the top-level copy), or an `operation_overrides`
      entry on an operation no tag renders (or that no longer resolves).
      This is the quietest defect in the file: it parses, every existing
      test passes, and it does nothing.
      Six blocks were inert that way for months — the shadowed-block class was
      also, by accident, the only thing holding check 9 at 0 on call-queue.
      Deliberate exceptions are declared in `inert_tag_ack` and re-validated,
      so an ack whose tag returns fails instead of lingering.

  16. Inert `--all`: no list command carries a `--all` that cannot walk
      anything on an endpoint whose own 200 schema declares a paging total.
      `--all` is uniform on all 507 list commands and reaches a pager on 264;
      the other 243 are inert BY DESIGN, because the spec says the endpoint
      does not page. Nothing verified that. Where a spec under-declares — no
      paging parameter, no Link header — the command renders inert and returns
      page one, while `rest_get`'s runtime warning still fires off the body
      total, so the CLI reports truncation and offers no flag that fixes it.
      The oracle is the RENDERED module (a fetch block with no all_pages
      branch), so fixing the generator retires findings rather than rotting
      them. `/count` paths are excluded — measured: 5 of 7 raw hits are
      `availableMembers/count`, where the total is the answer. Acked per
      operation in `undeclared_paging_ack`, re-validated every run.

  17. Registry counts: prose claiming the size of an in-repo registry — the
      CUCM transform mappers, the analyzers, the preflight checks — agrees
      with the registry, read by ast rather than imported. Check 3 covers the
      published "N command groups" figure; this covers counts a docstring or a
      SKILL.md states about a list that lives beside it. Measured before it
      existed: mappers were claimed as 20 twice and 26 twice, and no source
      anywhere named the real preflight count.

  18. Reference-doc shape: every docs/reference/*.md satisfies the structural
      rules in that directory's own CLAUDE.md — in-document `](#anchor)` links
      land on a real heading, the file ends with exactly one newline, and a
      `## See Also` section exists. This is the only check that reads a doc as
      a DOCUMENT rather than as a carrier of wxcli commands, and it catches a
      rot the others structurally cannot: devices-core.md's contents list
      pointed at `#5-raw-http` / `#6-gotchas` long after those headings became
      `## 6.` / `## 7.`, so four links landed nowhere while checks 2/6/7/10/11
      all read that file and reported it clean. Hand-repaired once (a016cea)
      and drifted straight back, which is the argument for a machine reading
      it. Conventions with legitimate exceptions on disk — no Sources, no
      Gotchas, no contents list, See Also not last — are ADVISORY and never
      fail: a gate that fails on a judgement call is a gate someone switches
      off.

  19. Spec-delta acknowledgment: every operation the generator renders is
      recorded in tools/spec_semantics.json — its request-body field paths
      (nested), its parameters, requiredness, enums, and a hash of each
      description — and recomputed from specs/*.json on every run. The other
      17 checks all verify that every REFERENCE points at something real;
      this is the other direction, at FIELD level: everything real is still
      referenced, and still means what the docs say it means. Three tiers,
      split by measurement over the last 8 upstream refreshes rather than by
      taste (see docs/architecture/cli-surface-decisions.md, "Check 19"). GATED — structural deltas: an
      operation, field, tag, requiredness or enum appearing, disappearing or
      moving (median 34 per refresh, max 215; no judgement involved). GATED —
      an ID-kind flip: a description that called a value a name now calls it
      an ID, or the reverse (3 across 8 refreshes, all 3 the real
      cc-dial-number defect, 0 false positives among the other 446 prose
      deltas in the same window). ADVISORY — all other prose, with constraint
      changes named apart from rewording (median 20 per refresh, max 307;
      judging which of those changed a meaning is precisely what a gate must
      not fail on).
      Refreshing the snapshot IS the acknowledgment, and the refresh prints
      the delta it records, so acknowledging is the act of looking. There is
      deliberately no ack list: the snapshot is a complete mirror re-validated
      in both directions, so an entry for an operation upstream deleted is a
      finding rather than a line nobody re-reads.

  20. Reference-doc coverage: every registered command SET is cited by at
      least one docs/reference/*.md, or declared on CLAUDE.md's
      out-of-skill-scope list. Check 4 is the same question one layer over —
      does the SKILLS layer claim this group — off the same oracle and the
      same declaration list, and neither answer implies the other:
      `ai-receptionist` has a reference doc only because someone chose to
      write one, and nothing required it. Keyed on the MODULE, so an alias
      counts as coverage for the set it mounts (call-features-additional.md
      documents `customer-assist` under `cx-essentials`).

  21. Confirmation gates: every generated command whose real semantics are
      destructive (DELETE, or a PUT/POST the verb classifier calls a delete)
      carries the confirm prompt the renderer emits for destructive ops.

  22. Command-name lock: every VISIBLE command name in
      tools/command_name_lock.json still targets the operation(s) it was
      locked to, still exists, and every visible name is locked. Check 1
      proves every spec operation has SOME command; nothing proved an
      existing name still points where it pointed last week. Measured
      2026-09-08: upstream inserted /group/meetings before /meetings, and
      because the bare verb goes to the first operation reached,
      `meetings create` moved from POST /meetings to
      POST /group/meetings/controls with check 1 at 0. A stable name with a
      changed meaning is the quietest break the CLI can ship — exit 0, wrong
      endpoint, live org. The lock is refreshed ADDITIVELY
      (--refresh-name-lock refuses when a locked name moved), so an
      unattended run can lock new names but cannot acknowledge a
      repurposing; --force is the human's override and sync_guard.py
      (Phase C) fails a run whose lock diff is not purely additive.

  23. Inert --offset/--limit: a GET list command must not send its --offset
      or --limit value under a query-param name the spec op does not declare
      when the op DOES declare a name for that concept (an offset/page name,
      or a page-size name). The renderer sent `start`/`max` everywhere, so on
      the 105 Contact Center page-numbered lists and the 5 SCIM lists both
      flags were ignored and the command exited 0 with the first page
      (`cc-queue list --limit 2` -> `?max=2` -> 17 rows). --offset routed
      through fetch_from_offset counts as translated. An op declaring no such
      name gives the CLI nothing to translate to and is out of scope.
  24. Walker page/size params: a page walker (follow_page_param,
      fetch_from_offset, follow_scim) must not send a page or page-size
      query-param name the spec op does not declare — a page name when the
      op declares a page name of its own, a size name when the op declares
      any paging name. follow_page_param always sent `pageSize`; the
      Flows endpoints read `size`, returned their default 10, and the
      short-page stop ended the walk (`cc-flow list --all`: 10 of 56). Names
      come from the page_param=/size_param= kwargs (auth.py defaults
      page/pageSize) or follow_scim's startIndex/count; follow_pagination
      (Link header) sends no name and is exempt.
  25. Single resource rendered as a list: a GET whose path ends in a path
      parameter, optionally with a `:action` (`/flows/{flowId}`,
      `/flows/{flowId}:export`), must not render through the list extractor
      when the spec's 200 object declares a property that extractor drops
      (anything but the extracted key and a paging envelope such as `meta`
      or a total). `cc-flow export` emitted only `nodes` (an export that
      cannot be re-imported) and `cc-flow list-validate` dropped
      `valid: false`. A collection keyed by a path id (`{data, meta}`) drops
      nothing and passes; a bare-array response has no key and is exempt.
  26. Contact Center base64 org id: a block that builds its URL on
      get_cc_base_url() or get_flow_store_base_url() must not send, as the
      `orgId` query param or inside its URL, a name assigned from
      get_org_id()/resolve_org_id() (the saved base64 Webex id) and never
      from get_cc_org_id()/decode_webex_id(). The CC host wants the bare
      UUID and answered 401 `Token does not have access to OrgId:Y2lz…` to
      14 commands in 6 groups (`cc-queue-stats list`, `cc-subscriptions` x8,
      …). Calling-host blocks are out of scope; no spec is read.
  27. Unreachable list key: a GET list command extracting
      `result.get("<key>", result.get("data", …))` must reach at least one
      array its spec's 200 response declares (any media type, `*/*`
      included) — `<key>` or the `data` fallback. The seven CC bulk exports
      declare `resources` under `*/*` only and extracted `items`:
      `cc-global-vars list` printed 0 of 9 rows. A response that declares
      object properties but NO array fails too — the extractor drops every
      field (`user-settings list-outbound-billing-plan` printed `[]` for
      `{"enabled": true}`). Several arrays pass when any is reachable; a
      bare-array response is exempt; a response declaring no properties at
      all is skipped and counted.
  28. Wrong product label: a command group's `typer.Typer(help="…")` must be
      exactly "Manage Webex <Product>: <group>." for a product
      (command_renderer.SPEC_PRODUCT) of some spec declaring an operation the
      group's commands call. The CLI-name-prefix guess labelled `asset` and
      `channel` (Contact Center host) and every admin/device/messaging group
      "Manage Webex Calling <group>." (D07/D08). A group two specs render
      accepts either product; the generator picks one by a fixed rule
      (command_renderer.group_label_spec). Groups with no matching spec op,
      ops only in a spec SPEC_PRODUCT lacks, or no readable label are
      skipped and counted.
  29. Documented value of the wrong type: a documented `--flag value` that
      feeds a query param (flag_query_map), or a top-level key of an inline
      `--json-body '{…}'` (body_schema), whose spec type is integer/number
      (or format int64/int32) must be a number. `contact-center-core.md`
      documented `cc-agents list-activities --from "2026-03-01T00:00:00Z"`
      against an int64 epoch-ms `from`. Placeholders (`FROM_PARAM`,
      `<epoch-ms>`, `$FROM`, `{{from}}`, `...`, any value with no digit)
      never fire; a path two specs declare fires only when no spec types the
      name non-numeric. Invocations with no block or spec op, and a
      `--json-body` that is not inline JSON, are skipped and counted.
  30. Documented --json-body with unknown keys: every top-level key of an
      inline `--json-body '{…}'` must be a property of the operation's
      request body (body_schema; `$ref`/`allOf` resolved, nested allOf too).
      `contact-center-routing.md` documented `cc-captures create` with
      `from`/`to`/`filters` against a body that takes only `query`, and
      `cc-dial-number create` with `dialNumber` for `dialledNumber`. A
      `oneOf`/`anyOf` of closed branches accepts their union; an open
      (`additionalProperties`), discriminator-only, `JsonValue` or
      property-less schema is skipped. Keys the spec's own request example
      or a `Patchable fields:` list in its description names are accepted,
      and keys of a SCIM 2.0 operation (path under /identity/scim/) compare
      case-insensitively (RFC 7643 §2.1). Unparseable bodies (`$(cat f.json)`, `file://`, `@file`, `-`, invalid
      JSON) are counted separately, never fired.
  31. List extractor drops part of one object: a GET list command that calls
      no page walker (the spec declares no paging) must not extract one
      property of a 200 object that declares another non-envelope property —
      a scalar sibling or a second array. `detect_command_type` called a
      settings object with any array property a list, so `call-queue
      list-night-service` printed `[]` for the whole night-service object and
      `user-settings list-privacy` dropped every privacy switch (live
      2026-10-13) while check 27 passed: the key did name a declared array.
      Paging metadata (`meta`, totals, `start`/`limit`, SCIM `schemas`) is not
      data. A paged command (it calls a page walker) is a collection by
      declaration and fires only when it extracts an array of scalars while
      dropping an array of objects (`device-dynamic-settings list` took
      `upgradeChannelList` and dropped `devices`). Extractors that reach
      nothing are check 27's; a path several specs declare passes if any
      describes a clean collection.
  32. Request body declared as a query parameter: a POST/PUT/PATCH spec op
      with no requestBody and a query parameter whose schema is an object
      (`$ref` to one or `type: object`; not `style: deepObject`) put its body
      in the query. Its command must not send that parameter as a query
      param, require it as an option, send no body, or (one parameter with
      properties) lack --generate-json-body. The CC team / skill-profile /
      agent-profile writes did all four (live 2026-10-13: `cc-team create`
      exit 2 without `--team-dto`, 400 with it); the parser now moves such a
      parameter into the body (ADR-16). Examined = every write command with
      a spec op, so an upstream fix reads 0, never BLIND.
  33. Truncation note recommends a flag the command does not offer: every
      command that calls rest_get/fetch_from_offset prints "the server has
      more pages" and names the `remedies=` it passes (default read from
      auth.py; a runtime with no such parameter named --all and --offset on
      every call). `--all` must be a visible option that reaches a page
      walker; `--offset` a visible option the command does not refuse. Live
      2026-10-13: `licenses show … --limit 2` advised --all (show has none);
      `people list` advised --offset, which /v1/people ignores (ADR-18).
  34. Retired wxcc CLI names (wxcc's drift check 5, Plan 2 Task 18), in two
      halves, both gated: (i) no `wxcc-flow <word>` / `wxcc-toolkit <word>`
      command inside a code span of the docs check 2 scans — those tools stop
      shipping and every flow command is a `wxcli` command now; (ii) every
      "New command" cell of docs/merge/wxcc-flow-command-map.md (rows 1-60,
      H1-H10, F1-F11) names a registered group + command, extension commands
      included, and no row key is missing. Each half prints its own examined
      count; a missing map is BLIND. wxcc's check 2 (every emitted URL maps to
      a spec operation) needed no port: check 1's CLI-ahead-of-spec fires on a
      planted invented URL (docs/merge/plan-2-decisions.md, Task 18).
  35. A documented command's request surface the docs never mention
      (tools/doc_gap.py): for every command a docs/reference/ file cites, each
      request-body property, query parameter and enum value of its spec
      operation must appear in a `## ` section that cites it. Gated only for a
      gap absent from tools/doc_gap_baseline.json (the 2026-11-02 debt
      snapshot, shrink-only: --refresh-doc-gap-baseline). A baseline entry
      that is no longer a gap is ADVISORY. Closes the hole where Cisco adds a
      field or value to an existing command and the weekly sync releases it
      with no doc (CUSTOM_MESSAGING on `channel create`, 2026-10-13).
  36. Query-parameter enum missing from --help: a query option whose spec
      schema resolves (through `$ref`, and `items` for an array) to an enum
      must list every value in its `help=`, compared case-insensitively.
      `parse_parameters` read `enum` off the raw schema, so `pstn
      list-available-numbers --action` (`$ref`) and `cc-tasks list
      --channel-types` (`items`) lost their choices, and a list of more than 12
      values said "(use --help for choices)" (audit F7; live 2026-11-10 a wrong
      guess cost a 400, and a 500 on the pstn command). An option a
      per-operation `param_help` override replaces is skipped and counted, never
      a finding. Examined = enum query options.
  37. readOnly request property rendered as a flag: a POST/PUT/PATCH command
      must not write `body["<name>"]`, and its `--generate-json-body` skeleton
      must not carry the top-level key, for a request property that resolves
      `readOnly: true` (own schema or `$ref`). `createdTime` and
      `lastUpdatedTime` of the shared Contact Center DTOs were flags on 22
      commands; the server ignores them (audit F6, live 2026-11-10). Top level
      only. Examined = write commands with a spec op and a body.
  38. Composed object/array body property rendered as a text flag: for every
      `body["<name>"] = <option>` write whose option is a scalar
      `typer.Option`, the spec property is resolved through `$ref`, `allOf`,
      `oneOf` and `anyOf`; one that resolves to an object or an array fires.
      `{allOf: [{$ref: <object>}]}` had no `type` key, so `ai-receptionist
      create` offered `--default-action DEFAULT_ACTION` and its Example was
      that call (audit F2). A composed enum missing from the help is an
      ADVISORY line, never a failure. Examined = scalar body flags.
  39. `oneOf`/`anyOf` request body read as `allOf`: for a write whose body is a
      top-level `oneOf`/`anyOf` (a) the rendered `_missing = [...]` is a subset
      of the branches' required intersection, (b) every enum that varies by
      branch is fully listed in the help, (c) the skeleton and the minimal
      Example equal `_schema_to_example` of the FIRST branch. `cc-agent-summaries
      create` required `--interaction-id` AND `--agent-ci-user-id` together and
      offered only `AGENT` (audit F3). Examined = oneOf/anyOf write commands.
  40. Request body shape: for a POST/PUT/PATCH/DELETE whose spec body is an
      object or an array, the top-level JSON type the flag path builds
      (`body = {}`, `body = [patch_op]`, or the "JSON array" refusal) equals
      the type of the parser's RESOLVED schema; an array of JSON Patch
      operations also needs a flag for each required item key, and any other
      array must not wrap `patch_op` elements. One patch operation, string and
      untyped bodies are skipped and counted. `meetings update-meetings --title
      X` sent `[{"title": "X"}]` for an object body (HTTP 400 live) and
      `cc-journey delete-person-id-workspace-id` sent `[{"value": ...}]` for an
      array of strings (audit F1). Examined = write commands with such a body.
  41. Positional order: the `typer.Argument` parameters of a command, in
      declaration order, equal the order their `{placeholders}` have in the
      command's `url = f"..."`. `cc-flow publish` took `FLOW_ID PROJECT_ID`
      for `.../project/{project_id}/flows/{flow_id}:publish` while its sibling
      `export` took `PROJECT_ID FLOW_ID` (audit F5). Pure source check, no spec.
      Examined = commands with two or more arguments that appear in the URL.
  42. Header parameters sent: every non-transport `in: header` parameter of a
      command's spec operation (path-level included, `$ref` resolved;
      transport = Authorization, Content-Type, Accept, Content-Length,
      TrackingId) is written into `headers["<Name>"]` with every session call
      passing `headers=`, or is a required `X-ORGANIZATION-ID` auto-injected
      from `get_cc_org_id`, or is an optional `X-ORGANIZATION-ID` on one of
      the two operations `HEADER_OPTIONAL_ORG_EXCEPTIONS` names (re-validated:
      a stale entry is a finding). `meetings list-group-meetings` had no
      `--host-email` and `cc-agent-wellbeing create` never sent its required
      org header (audit F4). Examined = commands whose op declares such a header.

Note: checks 13 and 14 share one pass (check_generated_help) over the same
join of shipped source to declaring spec, and both index specs PER FILE. They
skip an operation whose declaring specs disagree rather than unioning them —
unioning is how check 9's predecessor reported a confident 0 over a live-broken
command.

Note: checks 2, 10, 11a and 11b share `command_heads`, which reads BOTH
`wxcli <group> <command>` and the prefixless `<group> <command>` form that
skill quick-reference tables use. Keying only on the literal `wxcli` hid 14
dead references and 10 broken examples while every check reported 0.

Fresh-clone semantics: only git-tracked specs count. Command modules count
unless a gitignore rule excludes them, so a newly generated module is
counted — and reported by check 8 — rather than silently treated as absent.
"""
import argparse
import ast
import datetime
import fnmatch
import hashlib
import json
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Callable, NamedTuple

if not __package__:
    # Run as `python tools/drift_check.py`: Python put tools/ (not the repo root)
    # on sys.path, so `from tools import …` fails — and the bare fallbacks below
    # are not enough, because generate_commands itself imports `tools.openapi_parser`.
    # Make the repo root importable so every `tools.` import works in script form.
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

try:  # runnable as `python tools/drift_check.py` and as an imported module
    from tools.spec_overlay import load_overlay, merge_overlay, superseded_paths
    from tools import verb_naming
except ImportError:  # pragma: no cover
    from spec_overlay import load_overlay, merge_overlay, superseded_paths
    import verb_naming

REPO = Path(__file__).resolve().parent.parent
SPECS_DIR = REPO / "specs"
COMMANDS_DIR = REPO / "src" / "wxcli" / "commands"
MAIN_PY = REPO / "src" / "wxcli" / "main.py"
OVERRIDES = REPO / "tools" / "field_overrides.yaml"
ALLOWLIST = REPO / "tools" / "drift_check_allowlist.txt"

HTTP_METHODS = {"get", "put", "post", "patch", "delete"}
URL_BASES = (
    "https://webexapis.com",       # SCIM paths hang off the bare domain (no /v1)
    "https://analytics-calling.webexapis.com",
    "{cc_base_url}",
    "{fs_base_url}",               # Flow Store (command_renderer.BASE_URL_FS)
)  # normalize_path() strips a leading /v1 from whatever remains


def tracked_files(*patterns: str) -> set[str]:
    out = subprocess.run(["git", "ls-files", "--", *patterns],
                         capture_output=True, text=True, cwd=REPO, check=True)
    return {line for line in out.stdout.splitlines() if line}


_IGNORE_CACHE: dict[tuple[str, ...], set[str]] = {}


def ignored_files(paths) -> set[str]:
    """Subset of `paths` that a gitignore rule excludes — one batched git call.

    git check-ignore consults the index, so a tracked path is never reported
    even when a pattern matches it; this can only ever flag files a fresh clone
    would not have. Exit 1 means "no path matched", a normal answer here.
    """
    key = tuple(sorted(paths))
    if key not in _IGNORE_CACHE:
        if not key:
            return _IGNORE_CACHE.setdefault(key, set())
        out = subprocess.run(["git", "check-ignore", "--stdin"],
                             input="\n".join(key), capture_output=True,
                             text=True, cwd=REPO)
        if out.returncode not in (0, 1):
            raise RuntimeError(f"git check-ignore failed: {out.stderr.strip()}")
        _IGNORE_CACHE[key] = {line for line in out.stdout.splitlines() if line}
    return _IGNORE_CACHE[key]


_MODULE_STATE: dict[str, set[str]] | None = None


def module_state() -> dict[str, set[str]]:
    """Classify src/wxcli/commands/*.py module stems: countable vs untracked.

    "countable" is what the published counts and checks 1/3/6 are built from. A
    module counts unless a gitignore rule excludes it — a gitignored module
    (e.g. a stale local copy of the retired Flow Store fs_*.py, still matched
    by .gitignore; ADR-11) exists only on one machine, and counting it would
    make the published "N command groups" claim unreproducible.

    Index membership is deliberately NOT the test. A freshly generated module
    is legitimately required but untracked until `git add`; treating it as
    absent made check 1 report phantom "spec->CLI missing" entries for commands
    that existed and were correct, and froze the command-set count. That third
    state — present, not ignored, not staged — is "untracked", reported on its
    own by check 8. Tracked stems stay countable even if the file is missing
    locally, since a fresh clone would still have it.
    """
    global _MODULE_STATE
    if _MODULE_STATE is None:
        tracked = {Path(f).stem for f in tracked_files("src/wxcli/commands/*.py")}
        on_disk = {f"src/wxcli/commands/{p.name}" for p in COMMANDS_DIR.glob("*.py")}
        ignored = {Path(p).stem for p in ignored_files(on_disk)}
        present = {Path(p).stem for p in on_disk}
        _MODULE_STATE = {"countable": (tracked | present) - ignored,
                         "untracked": present - ignored - tracked}
    return _MODULE_STATE


def tracked_specs() -> set[str]:
    """Tracked OpenAPI specs — files directly under specs/, not specs/overlays/.

    git's pathspec `specs/*.json` matches across directories, so overlay
    fragments (specs/overlays/*.overlay.json) would otherwise be counted as
    specs and parsed as if they were one.
    """
    return {f for f in tracked_files("specs/*.json")
            if Path(f).parent.name == "specs"}


def normalize_path(path: str) -> str:
    """Normalize an API path for matching: params -> {}, strip /v1 prefix."""
    path = re.sub(r"\{[^}]*\}", "{}", path)
    if path.startswith("/v1/"):
        path = path[3:]
    return path.rstrip("/") or "/"


# ---------------------------------------------------------------- spec side

def load_overrides() -> dict:
    """Minimal YAML subset parser for the keys drift_check needs.

    field_overrides.yaml uses plain nested maps/lists for skip_tags and
    keep_endpoints; avoiding a PyYAML dependency keeps this runnable in CI.
    """
    skip_tags: dict[str, list[str]] = {}
    skip_reasons: dict[tuple[str, str], str] = {}   # (spec, pattern) -> comment
    keep_endpoints: list[str] = []
    spec_authority: dict[str, dict[str, str]] = {}
    naming_ack: dict[str, dict[str, str]] = {}
    section = None      # skip_tags|keep_endpoints|spec_authority|naming_ack|None
    subkey = None
    for raw in OVERRIDES.read_text().splitlines():
        comment = raw.split("#", 1)[1].strip() if "#" in raw else ""
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip())
        stripped = line.strip()
        if indent == 0:
            section = stripped.rstrip(":") if stripped.endswith(":") else None
            subkey = None
            continue
        if section == "skip_tags":
            if stripped.endswith(":") and indent == 2:
                subkey = stripped.rstrip(":")
                skip_tags.setdefault(subkey, [])
            elif stripped.startswith("- ") and subkey:
                pattern = stripped[2:].strip().strip('"').strip("'")
                skip_tags[subkey].append(pattern)
                skip_reasons[(subkey, pattern)] = comment
        elif section == "keep_endpoints":
            if stripped.startswith("- "):
                keep_endpoints.append(stripped[2:].strip().strip('"').strip("'"))
        elif section == "spec_authority":
            if stripped.endswith(":") and indent == 2:
                subkey = stripped.rstrip(":").strip().strip('"').strip("'")
                spec_authority.setdefault(subkey, {})
            elif indent >= 4 and ":" in stripped and subkey:
                k, _, v = stripped.partition(":")
                spec_authority[subkey][k.strip()] = v.strip().strip('"').strip("'")
        elif section == "naming_ack":
            # same two-level shape as spec_authority: a quoted
            # "<kind> <METHOD> <path>" key, then command/severity beneath it.
            if stripped.endswith(":") and indent == 2:
                subkey = stripped.rstrip(":").strip().strip('"').strip("'")
                naming_ack.setdefault(subkey, {})
            elif indent >= 4 and ":" in stripped and subkey:
                k, _, v = stripped.partition(":")
                naming_ack[subkey][k.strip()] = v.strip().strip('"').strip("'")
    return {"skip_tags": skip_tags, "skip_reasons": skip_reasons,
            "keep_endpoints": keep_endpoints, "spec_authority": spec_authority,
            "naming_ack": naming_ack}


def tag_is_skipped(tag: str, spec_name: str, skip_tags: dict) -> bool:
    patterns = skip_tags.get("_global", []) + skip_tags.get(spec_name, [])
    return any(fnmatch.fnmatch(tag, pat) for pat in patterns)


def load_operation_overrides() -> dict:
    """The raw `operation_overrides` block of field_overrides.yaml.

    Read with PyYAML, not load_overrides()'s line parser: entries are three
    levels deep and keys like "PATCH /{orgId}/…" need real quoting. Task 9's
    rule is that the gate resolves them with the generator's own resolver
    (see _gap_overrides), never a second parser.
    """
    import yaml   # the drift-gate CI job installs pyyaml (see check 15)
    return (yaml.safe_load(OVERRIDES.read_text()) or {}).get(
        "operation_overrides") or {}


def _gap_overrides(raw: dict, spec: dict, spec_name: str) -> dict:
    """{(METHOD, spec path): (label, reason)} for ops `operation_overrides`
    takes out of the CLI on purpose.

    `skip` renders nothing; `blocked` renders a visible stub that refuses to
    run and carries no URL, so check 1 can no more see it than a skip. `warn`
    still makes the call and covers its op normally. Resolution is
    generate_commands.resolve_operation_overrides, so the gate keys an entry
    exactly as the generator does. A block the resolver refuses is ignored
    here; check 15 reports the error.
    """
    out = {}
    for key, inner in _resolved_op_overrides(raw, spec, spec_name).items():
        for kind in ("skip", "blocked"):
            if kind in inner:
                out[key] = (f"operation_overrides {kind}",
                            " ".join(str(inner[kind]).split()))
    return out


def _multipart_ops(raw: dict, spec: dict, spec_name: str) -> set:
    """{(METHOD, spec path)} an `operation_overrides` `multipart` entry
    renders as a file upload (`rest_post_multipart`), exactly the set
    generate_tag passes to parse_tag as `multipart_ops`."""
    return {key for key, inner in _resolved_op_overrides(raw, spec, spec_name).items()
            if inner.get("multipart")}


def _resolved_op_overrides(raw: dict, spec: dict, spec_name: str) -> dict:
    """generate_commands.resolve_operation_overrides, or {} when the block
    is empty or the resolver refuses it (check 15 reports that)."""
    if not raw:
        return {}
    try:
        from tools import generate_commands as gc
    except ImportError:  # pragma: no cover — runnable as a bare script
        import generate_commands as gc
    try:
        return gc.resolve_operation_overrides(raw, spec, spec_name)
    except gc.OperationOverrideError:
        return {}


def load_spec_ops(skip_tags: dict, specs: dict[str, dict] | None = None,
                  operation_overrides: dict | None = None) -> tuple[dict, dict]:
    """Return ({(method, norm_path): (spec, tag)} non-skipped, same for skipped).

    Multipart/form-data operations count as deliberately skipped — the
    generator cannot render file uploads (parse_tag returns them as
    skipped_uploads); they are a known limitation, not drift. The exception
    is an op whose `operation_overrides` entry carries `multipart`: the
    generator renders it, so it is an ordinary op that check 1 must find.

    An `operation_overrides` skip or blocked op is skipped too, as
    (spec, "operation_overrides <kind>", reason) — a third element, because
    its reason is per operation rather than per tag.

    `specs` ({file name: spec}) and `operation_overrides` replace the
    tracked specs and field_overrides.yaml; tests pass both.
    """
    if operation_overrides is None:
        operation_overrides = load_operation_overrides()
    if specs is None:
        specs = {}
        for rel in sorted(tracked_specs()):
            spec = json.loads((REPO / rel).read_text())
            # Overlays supply endpoints upstream omits but the live API
            # serves, so the CLI built from them is parity-correct rather
            # than "ahead of spec".
            specs[Path(rel).name] = merge_overlay(spec, load_overlay(REPO / rel))
    ops, skipped = {}, {}
    for spec_name, spec in sorted(specs.items()):
        gaps = _gap_overrides(operation_overrides, spec, spec_name)
        uploads = _multipart_ops(operation_overrides, spec, spec_name)
        for path, methods in spec.get("paths", {}).items():
            for method, op in methods.items():
                if method.lower() not in HTTP_METHODS or not isinstance(op, dict):
                    continue
                tag = (op.get("tags") or ["(untagged)"])[0]
                key = (method.upper(), normalize_path(path))
                content = op.get("requestBody", {}).get("content", {})
                gap = gaps.get((method.upper(), path))
                if gap:
                    skipped.setdefault(key, (spec_name, *gap))
                elif ("multipart/form-data" in content
                      and (method.upper(), path) not in uploads):
                    skipped.setdefault(key, (spec_name, f"{tag} [multipart upload]"))
                elif tag == "(untagged)":
                    # generator iterates tags; untagged ops are structurally
                    # ungeneratable (upstream spec bug) — deliberate gap
                    skipped.setdefault(key, (spec_name, "(untagged) [ungeneratable]"))
                elif tag_is_skipped(tag, spec_name, skip_tags):
                    skipped.setdefault(key, (spec_name, tag))
                else:
                    ops.setdefault(key, (spec_name, tag))
    return ops, skipped


# ----------------------------------------------------------------- CLI side

def parse_registrations() -> dict[str, str]:
    """Registered group name -> module name (manifest + hand-written + aliases).

    The hand-written seams and the aliases used to be scraped out of main.py by
    matching literal `app.add_typer(...)` calls. Lazy-loading (2026-07-27) moved
    every one of those calls into commands/_lazy.py, where they are now declared
    as DATA — `HAND_WRITTEN_GROUPS` / `ALIASES` — and mounted on demand.

    Reading the declarations instead of the call sites is both the fix and the
    better parse: a list of tuples cannot drift from the mounting order the way
    a regex over call syntax can. Scraping call sites is what made this break —
    the gate went blind to 5 groups and 3 aliases and invented 274 dead
    references, while `wxcli configure` worked perfectly the whole time.
    """
    groups = {}
    registry = COMMANDS_DIR / "_registry.py"
    if registry.exists():
        for mod, grp in re.findall(r'\("(\w+)", "([\w-]+)"\)', registry.read_text()):
            groups[grp] = mod
    lazy = COMMANDS_DIR / "_lazy.py"
    src = lazy.read_text() if lazy.exists() else MAIN_PY.read_text()

    def _pairs(block: str) -> list[tuple[str, str]]:
        m = re.search(rf"^{block}\s*=\s*\[(.*?)^\]", src, re.S | re.M)
        return re.findall(r'\("([\w-]+)",\s*"([\w-]+)"\)', m.group(1)) if m else []

    for module, group in _pairs("HAND_WRITTEN_GROUPS"):
        groups[group] = module
    # An alias is a second top-level name for an already-registered group,
    # sharing the same Typer app — so it resolves to the same module.
    for base, alias in _pairs("ALIASES"):
        if base in groups:
            groups[alias] = groups[base]
    return groups


def parse_extensions() -> list[tuple[str, str]]:
    """(group, module) for every hand-written module that mounts extra commands
    onto an existing group through `register(app)` — `GROUP_EXTENSIONS` in
    commands/_lazy.py, read as data like `HAND_WRITTEN_GROUPS`. Every surface
    builder merges these modules into their group, so the checks see
    `converged-recordings download` and `cc-flow show-node-template` exactly as
    they see a generated command.
    """
    lazy = COMMANDS_DIR / "_lazy.py"
    if not lazy.exists():
        return []
    m = re.search(r"^GROUP_EXTENSIONS\s*=\s*\[(.*?)^\]", lazy.read_text(), re.S | re.M)
    return re.findall(r'\("([\w-]+)",\s*"([\w-]+)"\)', m.group(1)) if m else []


def parse_extension_commands() -> set[tuple[str, str]]:
    """(group, command) for every `@app.command` inside an extension module's
    `register()` — the commands `parse_extensions()` mounts."""
    out: set[tuple[str, str]] = set()
    for group, module in parse_extensions():
        path = COMMANDS_DIR / f"{module}.py"
        if not path.exists():
            continue
        for node in ast.parse(path.read_text()).body:
            if isinstance(node, ast.FunctionDef) and node.name == "register":
                for inner in ast.walk(node):
                    if isinstance(inner, ast.FunctionDef):
                        out.update((group, name) for name, _h in command_names(inner))
    return out


def _merge_extensions(surface: dict, parse) -> dict:
    """Merge each extension module's parse into its group's entry in `surface`."""
    for group, module in parse_extensions():
        if group in surface:
            surface[group].update(parse(module))
    return surface


def parse_module_commands(module: str) -> dict[str, list[tuple[str, str]]]:
    """Parse a command module: command name -> [(METHOD, norm_path), ...]."""
    path = COMMANDS_DIR / f"{module}.py"
    if not path.exists():
        return {}
    src = path.read_text()
    commands: dict[str, list[tuple[str, str]]] = {}
    blocks = re.split(r"(@\w+\.command\((?:\"[^\"]*\")?\)?)", src)
    for i in range(1, len(blocks), 2):
        deco, body = blocks[i], blocks[i + 1]
        named = re.search(r"\.command\(\"([^\"]+)\"", deco)
        if named:
            name = named.group(1)
        else:
            func = re.search(r"def\s+(\w+)\s*\(", body)
            if not func:
                continue
            name = func.group(1).replace("_", "-")
        urls, current = [], None
        for m in re.finditer(
                r"url = f?\"([^\"]+)\""
                r"|rest_(get|put|post|patch|delete)(?:_multipart)?\("
                r"|follow_pagination\(", body):
            if m.group(1):
                current = m.group(1)
                for base in URL_BASES:
                    if current.startswith(base):
                        current = current[len(base):]
                        break
            elif current is not None:
                method = (m.group(2) or "get").upper()
                urls.append((method, normalize_path(current)))
        commands.setdefault(name, []).extend(dict.fromkeys(urls))
    # nested sub-typers (e.g. cucm.py mounts cucm_config as `config`) are
    # commands from the reference checker's point of view
    for sub in re.findall(r"app\.add_typer\(\w+,\s*name=\"([^\"]+)\"", src):
        commands.setdefault(sub, [])
    return commands


def parse_module_flags(module: str) -> dict[str, set[str]]:
    """Parse a command module with ast: command name -> accepted flags.

    ast rather than the regex used by parse_module_commands: flag decls sit in
    help-string company (escaped quotes, "):" inside prose) that desyncs naive
    quote matching, and only the parse tree distinguishes typer.Option (a flag)
    from typer.Argument (positional — citing it as --flag is the bug this check
    exists to catch).
    """
    path = COMMANDS_DIR / f"{module}.py"
    if not path.exists():
        return {}
    out: dict[str, set[str]] = {}
    for node in ast.walk(ast.parse(path.read_text())):
        if not isinstance(node, ast.FunctionDef):
            continue
        # Every decorator name: a renamed command stacks its hidden alias
        # FIRST. Keyed on the first decorator alone, the visible name had no
        # entry, which check_flags reads as "a mounted sub-typer" and skips.
        cmd_names = [n for n, _hidden in command_names(node)]
        if not cmd_names:
            continue
        flags = {"--help"}  # typer adds it to every command
        for default in node.args.defaults + list(node.args.kw_defaults):
            if not (isinstance(default, ast.Call)
                    and isinstance(default.func, ast.Attribute)
                    and default.func.attr == "Option"):
                continue
            # typer.Option(default, "--flag", "-f", ...) — args[0] is the
            # default value; every later positional string is a param decl.
            for arg in default.args[1:]:
                if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
                    continue
                # boolean pairs declare both names at once: "--x/--no-x"
                flags.update(p for p in arg.value.split("/") if p.startswith("-"))
        for name in cmd_names:
            out.setdefault(name, set()).update(flags)
    return out


def build_flag_surface() -> dict[str, dict[str, set[str]]]:
    """{group: {command: {flags}}} for countable modules — mirrors build_cli_surface."""
    countable = module_state()["countable"]
    surface = {}
    for group, module in parse_registrations().items():
        if module not in countable:
            continue
        surface[group] = parse_module_flags(module)
    _merge_extensions(surface, parse_module_flags)
    return surface


def build_cli_surface() -> tuple[dict, set[str]]:
    """Return ({group: {command: [(METHOD, path)]}} for countable modules,
    top-level command names from main.py)."""
    countable = module_state()["countable"]
    surface = {}
    for group, module in parse_registrations().items():
        if module not in countable:
            continue  # gitignored — absent on a fresh clone
        surface[group] = parse_module_commands(module)
    # extension modules (converged_recordings_export, cc_flow_authoring) mount
    # their commands onto a generated group via register() (_lazy.GROUP_EXTENSIONS)
    _merge_extensions(surface, parse_module_commands)
    top_level = set()
    main_src = MAIN_PY.read_text()
    for m in re.finditer(r"@app\.command\((?:\"([^\"]+)\")?\)\s*\ndef\s+(\w+)",
                         main_src):
        top_level.add(m.group(1) or m.group(2).replace("_", "-"))
    # call-form registration — app.command(name="init")(init_command). Not a
    # decorator, so the pattern above cannot see it; `init` is a real command.
    for m in re.finditer(r"app\.command\(name=\"([^\"]+)\"\)\(", main_src):
        top_level.add(m.group(1))
    return surface, top_level


def distinct_command_sets() -> int:
    """Distinct countable command modules behind the registered groups.

    Aliases (cx-essentials, users, licenses-api) mount an existing module under
    a second name — the same commands, not a separate command set. Published
    "N command groups" claims count command sets, so aliases are excluded.
    """
    countable = module_state()["countable"]
    return len({m for m in parse_registrations().values() if m in countable})


# ------------------------------------------------------------------ check 1

def check_parity(surface: dict, spec_ops: dict, skipped_ops: dict,
                 keep_endpoints: list[str]) -> dict:
    covered = {}
    for group, commands in surface.items():
        for command, ops in commands.items():
            for op in ops:
                covered.setdefault(op, []).append(f"{group} {command}")
    missing = [
        {"method": m, "path": p, "spec": spec, "tag": tag}
        for (m, p), (spec, tag) in sorted(spec_ops.items())
        if (m, p) not in covered
    ]
    kept = {normalize_path(k.split(" ", 1)[1]) if " " in k else normalize_path(k)
            for k in keep_endpoints}
    ahead = [
        {"method": m, "path": p, "commands": cmds}
        for (m, p), cmds in sorted(covered.items())
        if (m, p) not in spec_ops and (m, p) not in skipped_ops and p not in kept
        # hand-written modules with variable bases (converged export) are
        # chartered exceptions — their URLs can't be resolved statically
        and not p.startswith("{}")
    ]
    return {"missing_from_cli": missing, "cli_ahead_of_spec": ahead}


# ------------------------------------------------------------------ check 2

SCAN_PATTERNS = (".claude/skills/**", ".claude/agents/**", ".claude/rules/**",
                 "docs/reference/**", "docs/playbooks/**", "docs/templates/**",
                 "CLAUDE.md", "README.md")
# Check 34 (i) alone also reads examples: a guard, 0 hits today. Templates joined
# SCAN_PATTERNS in Plan 4 Task 3 (Plan 3 P3-4 follow-up), so checks 2, 6, 7, 10,
# 11a, 29 and 30 read them too.
LEGACY_SCAN_PATTERNS = SCAN_PATTERNS + ("docs/examples/**",)
TOKEN = re.compile(r"wxcli\s+([a-z0-9][a-z0-9_-]*)(?:\s+([a-z0-9][a-z0-9_-]*))?")
PLACEHOLDER = re.compile(r"[<>\[\]{}$|]")

# A citation that omits the literal `wxcli`. Skill quick-reference tables drop
# the prefix routinely (`| Get cluster details | `video-mesh show CLUSTER_ID` |`),
# and every check keyed on TOKEN/FLAG_CMD was blind to all of them: measured on
# this repo, 639 such spans head a registered group, 14 named a command that
# does not exist, and check 2 reported 0.
#
# Two restrictions keep this out of English prose, and both are load-bearing:
#   * anchored at the START of the span — `people list` mid-sentence is not a
#     citation, and 1232 spans match the shape while only 639 head a group;
#   * the second token must end on a word boundary, so the slash-notation
#     `emergency-services show/create/update` is prose, not a 1-argument
#     invocation of `show` (that exact span was this rule's only false
#     positive across the whole doc set).
# The caller adds the third: the first token must be a REGISTERED GROUP.
PREFIXLESS_HEAD = re.compile(
    r"^([a-z0-9][a-z0-9_-]*)[ \t]+([a-z0-9][a-z0-9_-]*)(?=[ \t]|$)")


def command_heads(span: str):
    """Yield (group, command|None, rest_text, prefixless) for each command head.

    One reader for every check that parses a documented invocation, so a
    citation is either visible to all of them or to none. Callers get the
    remaining argument text directly rather than an offset, because the
    prefixless match runs against a left-stripped copy and the two offset
    spaces would not line up.
    """
    for m in TOKEN.finditer(span):
        yield m.group(1), m.group(2), span[m.end():], False
    s = span.lstrip()
    if s.startswith("wxcli"):
        return  # already yielded above, in its canonical form
    m = PREFIXLESS_HEAD.match(s)
    if m:
        yield m.group(1), m.group(2), s[m.end():], True


def _quote_open(s: str) -> str | None:
    """Scan `s` from a clean start and return the quote char still open at the
    end, or None if every '/" is balanced. Ported from d1-positionals/
    detector.py's slice_invocation: a `"` inside an open `'...'` (and vice
    versa) does not count, and a backslash inside a double-quoted string
    escapes the next char rather than ending it."""
    quote = None
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if quote:
            if c == quote:
                quote = None
            elif c == "\\" and quote == '"' and i + 1 < n:
                i += 1
        elif c in "'\"":
            quote = c
        i += 1
    return quote


def code_spans(text: str, join_continuations: bool = False,
               join_quotes: bool = False, with_kind: bool = False):
    """Yield (line_number, span_text) for fenced blocks and inline code, or
    (line_number, span_text, in_fenced_block) when with_kind=True.

    join_continuations merges shell line-continuations into one span, reported
    at the first line. Check 6 needs it (a flag wrapped onto a `\\` line still
    belongs to the command above it); check 2 leaves it off, since the
    `wxcli <group> <command>` head it reads is always on the first line.

    join_quotes is check 10's addition: it also keeps buffering across a
    newline that falls INSIDE an open quote, e.g. a multi-line `--json-body
    '{ ... }'` block. Without it, a line-at-a-time reader ends the span at the
    unterminated `'{` and the invocation becomes untokenizable — measured on
    this repo's docs, 14 of check 10's 85 real findings sit inside exactly
    this shape and were silently dropped before this was added. check 6/7
    leave it off (default False) to keep their existing, already-tuned
    behaviour unchanged.

    with_kind is check 10's other addition: a bare `wxcli grp cmd` with zero
    arguments means something different depending on where it sits — a fenced
    block reads as a runnable example missing a required arg (actionable), an
    inline backtick reads as a reference-table mention (not actionable) — and
    no earlier caller needed that distinction, so it defaults off and leaves
    checks 2/6's 2-tuple unpacking untouched.
    """
    def _yield(lineno, span, fenced):
        return (lineno, span, fenced) if with_kind else (lineno, span)

    fence_open = None
    pending, pending_line = None, None
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            fence_open = None if fence_open else lineno
            if pending is not None:  # unterminated continuation at fence close
                yield _yield(pending_line, pending, True)
                pending, pending_line = None, None
            continue
        if fence_open:
            if line.lstrip().startswith("#"):  # shell comments are prose
                continue
            if not join_continuations:
                yield _yield(lineno, line, True)
                continue
            if pending is None:
                pending, pending_line = line.rstrip(), lineno
            else:
                pending += " " + line.strip()
            # `cmd --flag x \    # what this does` is a real continuation whose
            # `\` is not the last character. Recognising only a literal trailing
            # `\` ends the span here and hides every flag on the wrapped lines:
            # measured, README.md's `wxcli cucm report --brand ... \  # comment`
            # supplies --prepared-by on the NEXT line, and check 11a reported it
            # as missing. Only a comment introduced AFTER whitespace following
            # the backslash is stripped, so a `#` inside a quoted value is
            # untouched.
            pending = re.sub(r"\\[ \t]+#.*$", "\\\\", pending)
            if pending.endswith("\\"):
                pending = pending[:-1]
                continue
            # "wxcli" in pending: an apostrophe in unrelated PROSE sharing the
            # fence (e.g. "the user's inputs") opens a quote that never
            # closes and would otherwise swallow every following line up to
            # fence-close. Anchoring on "wxcli" restricts continuation to
            # buffers that already are a command line, matching the
            # detector's approach of re-starting quote-tracking at each
            # invocation rather than at the start of the fenced block.
            if (join_quotes and "wxcli" in pending
                    and _quote_open(pending) is not None):
                continue  # still inside an open quote — keep buffering
            yield _yield(pending_line, pending, True)
            pending, pending_line = None, None
        else:
            for span in re.findall(r"`([^`]+)`", line):
                yield _yield(lineno, span, False)
    if pending is not None:
        yield _yield(pending_line, pending, True)


def load_allowlist() -> set[str]:
    if not ALLOWLIST.exists():
        return set()
    return {line.strip() for line in ALLOWLIST.read_text().splitlines()
            if line.strip() and not line.startswith("#")}


def check_references(surface: dict, top_level: set[str]) -> tuple[list, dict, int]:
    """Validate wxcli tokens in code spans; also collect group reference counts.

    Returns (dead, group_refs, prefixless_subtotal). A dead command name is dead
    whether or not the doc wrote `wxcli` in front of it, so prefixless hits join
    the same failing list — but they are counted separately and printed on the
    check-2 line, so the widening stays visible instead of silently changing
    what a passing gate means.
    """
    dead, group_refs = [], {g: 0 for g in surface}
    prefixless = 0
    allow = load_allowlist()
    for rel in sorted(f for pat in SCAN_PATTERNS for f in tracked_files(pat)
                      if f.endswith(".md")):
        text = (REPO / rel).read_text()
        if rel.startswith(".claude/"):
            # check 4 asks "does the skills layer claim this group" — root
            # CLAUDE.md/README mentions (known-issue rows) don't count
            for g in surface:
                if f"`{g}`" in text or f"wxcli {g}" in text:
                    group_refs[g] += 1
        for lineno, span in code_spans(text):
            for group, command, _rest, no_prefix in command_heads(span):
                entry = f"{group} {command}" if command else group
                if no_prefix:
                    # the anti-prose guard: only a REGISTERED group may head a
                    # prefixless citation. Without it, 639 candidate spans
                    # become 1232 and ordinary English joins the findings.
                    if group not in surface:
                        continue
                elif PLACEHOLDER.search(f"wxcli {entry}"):
                    continue
                if group[-1] in "-_" or (command and command[-1] in "-_"):
                    continue  # truncated placeholder like `wxcli cc-<group>`
                # Bare "<group>"/"<group> <command>" exempt everywhere (a real
                # English-prose false positive, e.g. "wxcli commands", reads
                # the same way in any file). "ref <file> <group|entry>" scopes
                # an exemption to the ONE file that has a documented reason for
                # it — needed because a bare group entry silences that group
                # in every file, including ones where the same name is a real,
                # unrelated dead reference (found live: `user-call-settings`
                # exempted here for a deliberate negative example in
                # manage-devices/SKILL.md also hid 6 real dead refs in
                # person-call-settings-behavior.md).
                if (entry in allow or group in allow
                        or f"ref {rel} {group}" in allow
                        or f"ref {rel} {entry}" in allow):
                    continue
                if group in top_level:
                    continue
                if group not in surface:
                    kind = "group"
                elif command and command not in surface[group]:
                    kind = "command"
                else:
                    continue
                # A dead GROUP is reported as the group alone — the command name
                # is noise when the group it lives in does not exist. `ref`
                # otherwise shows the citation AS WRITTEN: printing a `wxcli`
                # the doc never had sends the reader grepping for a string that
                # is not there.
                cited = group if kind == "group" else entry
                dead.append({"file": rel, "line": lineno, "kind": kind,
                             "prefixless": no_prefix,
                             "ref": cited if no_prefix else f"wxcli {cited}"})
                prefixless += no_prefix
    return dead, group_refs, prefixless


# ------------------------------------------------------------------ check 3

# Three claim shapes, spelled out rather than collapsed into one loose regex.
# The original harvester was `(\d+)\s+command groups`, which can match only the
# first of them: "176 CLI command groups" has a word between the number and
# `command`, and "176 groups" has no `command` at all. README shipped 178 and
# 176 simultaneously and check 3 reported a confident 0 over both.
#
#   "178 command groups"      GROUP_CLAIM
#   "178 CLI command groups"  GROUP_CLAIM, one qualifier word
#   "178 groups"              BARE_GROUP_CLAIM, CLI context required
GROUP_CLAIM = re.compile(r"(\d+)\s+(?:[A-Za-z][A-Za-z-]*\s+)?command\s+groups\b")
BARE_GROUP_CLAIM = re.compile(r"(\d+)\s+groups\b")
SPEC_CLAIM = re.compile(r"(\d+)\s+OpenAPI(?:\s+3\.0)?\s+specs?\b")

# The bare form is the one that can pick up ordinary prose ("3 groups of
# users"), so it counts only on a line that already names the thing being
# counted. Both live citations qualify: "| **CLI** (178 groups) |" and "Run
# `wxcli --help` to see all 178 groups". The rule is LINE-scoped rather than a
# character window on purpose — a window is a magic number nobody can
# re-derive, a line is the unit the sentence is written in.
#
# The residual false positive is real and was measured, not assumed: a line
# reading "The CLI is used by 3 groups of users" DOES fire, while the same
# sentence without `CLI` does not. Neither published file contains such a line
# today, and the trade is deliberate — the alternative is the blind spot that
# let README ship two different numbers. If one is ever written, rephrase the
# prose or say "command groups"; do not loosen this rule.
CLI_CONTEXT = re.compile(r"\bwxcli\b|\bCLI\b")


def harvest_count_claims() -> list[dict]:
    """Every published count claim in CLAUDE.md + README.md, with its line.

    Scoped to those two files ONLY — they are what a reader outside the repo
    sees, and narrow scope is what makes the bare `N groups` form affordable.
    Every claim is kept individually (not deduplicated to a set of values) so
    both oracles in check_counts can name the file and line of each side.
    """
    claims = []
    for rel in ("CLAUDE.md", "README.md"):
        for lineno, line in enumerate((REPO / rel).read_text().splitlines(), 1):
            found = [(m, "command groups") for m in GROUP_CLAIM.finditer(line)]
            if CLI_CONTEXT.search(line):
                found += [(m, "command groups")
                          for m in BARE_GROUP_CLAIM.finditer(line)]
            found += [(m, "OpenAPI specs") for m in SPEC_CLAIM.finditer(line)]
            for m, kind in found:
                claims.append({"kind": kind, "file": rel, "line": lineno,
                               "value": int(m.group(1)), "text": m.group(0)})
    return claims


def check_counts(surface: dict) -> list:
    measured = {"command groups": distinct_command_sets(),
                "OpenAPI specs": len(tracked_specs())}
    claims = harvest_count_claims()
    mismatches = [
        {"file": c["file"], "line": c["line"], "claim": c["text"],
         "measured": measured[c["kind"]]}
        for c in claims if c["value"] != measured[c["kind"]]
    ]
    # Second, INDEPENDENT oracle: the published files disagreeing with each
    # OTHER is a defect whichever side is right. It does not consult `measured`
    # at all, so it still fires when the measurement itself is wrong — and a
    # self-contradiction is the shape a partially-blind harvester produces, so
    # this is the oracle that would have caught the 178/176 split even if the
    # widened patterns above had missed a fourth phrasing.
    for kind in ("command groups", "OpenAPI specs"):
        values = sorted({c["value"] for c in claims if c["kind"] == kind})
        if len(values) > 1:
            mismatches.append({
                "file": "CLAUDE.md + README.md", "line": 0,
                "claim": f"{kind} claimed as "
                         + " and ".join(str(v) for v in values),
                "measured": measured[kind],
                "contradiction": "; ".join(
                    f"{v} at " + ", ".join(f"{c['file']}:{c['line']}"
                                           for c in claims
                                           if c["kind"] == kind
                                           and c["value"] == v)
                    for v in values),
            })
    # NOTE: bare "N commands" phrases are deliberately not checked — they are
    # ambiguous (per-group and per-spec counts use the same wording). The
    # measured total is printed in the report header instead.
    return mismatches


# ------------------------------------------------------------------ check 4

OUT_OF_SCOPE_HEADING = re.compile(r"out.of.skill.scope", re.IGNORECASE)


def declared_out_of_scope() -> set[str]:
    """Backticked group names under CLAUDE.md's out-of-skill-scope heading."""
    text = (REPO / "CLAUDE.md").read_text()
    groups, in_section = set(), False
    for line in text.splitlines():
        if line.startswith("#"):
            in_section = bool(OUT_OF_SCOPE_HEADING.search(line))
            continue
        if in_section:
            groups.update(re.findall(r"`([a-z0-9*_-]+)`", line))
    return groups


def check_unreferenced(group_refs: dict) -> list:
    declared = declared_out_of_scope()
    return sorted(
        g for g, count in group_refs.items()
        if count == 0 and not any(fnmatch.fnmatch(g, d) for d in declared)
    )


# ------------------------------------------------------------------ check 5

def check_overlays() -> list:
    """Overlay paths upstream now publishes — the overlay entry must be deleted.

    An overlay asserts "the live API serves this but the published spec omits
    it". Once upstream publishes the path, that claim is obsolete and the
    overlay would silently shadow Cisco's own definition. Failing here is what
    stops an overlay outliving its purpose. See tools/spec_overlay.py rule 1.
    """
    stale = []
    for rel in sorted(tracked_specs()):
        raw = json.loads((REPO / rel).read_text())
        for p in superseded_paths(raw, load_overlay(REPO / rel)):
            stale.append({"spec": Path(rel).name, "path": p})
    return stale


# ------------------------------------------------------------------ check 6

# two literal words: a truncated head (`wxcli cc-<group> list`) cannot match,
# which is how check 6 stays out of check 2's territory without PLACEHOLDER.
FLAG_CMD = re.compile(r"wxcli\s+([a-z0-9][a-z0-9_-]*)\s+([a-z0-9][a-z0-9_-]*)")
FLAG_CITE = re.compile(r"(?<![\w=/-])(--[a-z0-9][a-z0-9-]*|-[a-zA-Z])(?![\w-])")


def arg_region(rest: str, strip_comment: bool = False) -> str:
    """The argument text belonging to this command — stop at a shell pipe,
    redirect, or chain, so flags past a `|` are not blamed on this command.

    `>` only ends the region OUTSIDE an angle-bracket placeholder: examples are
    written `--location-id <loc_id> --paging-id <pg_id>`, so treating the `>` of
    `<loc_id>` as a redirect would truncate the line and silently skip every
    flag after the first placeholder — which is most of them.

    strip_comment additionally stops at a `# trailing shell comment` (a `#`
    preceded by whitespace). Check 6 never needed this — its FLAG_CITE regex
    only matches `--flag`-shaped tokens, which a prose comment never is — but
    check 10 tokenizes and counts EVERY remaining word, so `wxcli locations
    list  # Get location IDs` without this became 4 phantom positionals on a
    zero-arg command. Off by default so check 6's tuned behaviour is
    untouched; check 10 passes strip_comment=True.
    """
    depth, quote = 0, None
    for i, ch in enumerate(rest):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "'\"":
            quote = ch
        elif ch == "<":
            depth += 1
        elif ch == ">":
            if depth:
                depth -= 1
            else:
                # Drop a file-descriptor digit immediately before the redirect:
                # `2>&1` would otherwise leave a bare `2`, which shlex reads as
                # its own word and check 10 counts as a phantom positional. It
                # hit EVERY line ending `2>&1` regardless of the real arguments
                # — 15 of teardown/SKILL.md's 16 findings were this artifact and
                # nothing else, on lines whose documented arguments were already
                # correct. Only a lone digit is stripped, so a real trailing
                # argument ending in a digit (`... SITE2 > out`) is untouched.
                end = i
                if end and rest[end - 1].isdigit() and (
                        end == 1 or not rest[end - 2].strip()):
                    end -= 1
                return rest[:end]
        elif ch in "|;" or rest.startswith("&&", i) or rest.startswith("$(", i):
            return rest[:i]
        elif strip_comment and ch == "#" and i > 0 and rest[i - 1].isspace():
            return rest[:i]
    return rest


def check_flags(surface: dict, flag_surface: dict) -> list:
    """Flags cited against a command that does not accept them.

    Deliberately does NOT skip PLACEHOLDER spans the way check 2 does:
    `--location-id <loc_id>` is the shape a copy-pasteable example takes, so
    skipping placeholders would blind this check to exactly the citations most
    likely to be typed.
    """
    dead = []
    allow = load_allowlist()
    for rel in sorted(f for pat in SCAN_PATTERNS for f in tracked_files(pat)
                      if f.endswith(".md")):
        text = (REPO / rel).read_text()
        for lineno, span in code_spans(text, join_continuations=True):
            for m in FLAG_CMD.finditer(span):
                group, command = m.group(1), m.group(2)
                if group in allow or f"{group} {command}" in allow:
                    continue
                if group not in surface or command not in surface[group]:
                    continue  # check 2 owns names that don't resolve
                real = flag_surface.get(group, {}).get(command)
                if real is None:
                    continue  # a mounted sub-typer, not a leaf command
                rest = arg_region(span[m.end():])
                nxt = rest.find("wxcli")
                if nxt != -1:
                    rest = rest[:nxt]
                for fm in FLAG_CITE.finditer(rest):
                    flag = fm.group(1)
                    if flag in real or f"{group} {command} {flag}" in allow:
                        continue
                    dead.append({"file": rel, "line": lineno,
                                 "ref": f"wxcli {group} {command}", "flag": flag})
    return dead


# ------------------------------------------------------------------ check 7

# The backticks must wrap the flag AND NOTHING ELSE. That is what keeps this
# check out of check 6's territory: `wxcli people create --license` is a command
# span and belongs to check 6, while `--license` alone is a prose citation and
# belongs here. It also drops `curl --header`-style spans, where the flag is a
# different tool's and the backticks wrap the whole invocation.
PROSE_FLAG = re.compile(r"`(--[a-z0-9][a-z0-9-]+)`")


def check_prose_flags(flag_surface: dict) -> list:
    """Backticked flags that exist on NO wxcli command anywhere.

    Check 6 can only judge a flag that trails a resolvable `wxcli <group>
    <command>` in a code span. A flag named in a sentence or a table cell has no
    command in front of it, so check 6 is blind to it by design. This check is
    the command-free complement, and it is deliberately weaker: with no command
    to check against, it can only say "no such flag anywhere", never "real flag,
    wrong command". A citation like `--media-type` on `cc-ewt show` (real on
    cc-tasks create, fiction there) passes this check and always will.

    It also cannot tell "use `--x`" from "there is NO `--x`". The repo documents
    several non-existent flags on purpose, to stop an agent reaching for one;
    those lines are some of the best docs here and a check that pressured
    someone into deleting them would make the playbook worse. They are
    allowlisted per file as `prose-flag <path> <flag>`.
    """
    real = {f for cmds in flag_surface.values() for fl in cmds.values() for f in fl}
    allow = load_allowlist()
    dead = []
    for rel in sorted(f for pat in SCAN_PATTERNS for f in tracked_files(pat)
                      if f.endswith(".md")):
        for lineno, line in enumerate((REPO / rel).read_text().splitlines(), 1):
            for m in PROSE_FLAG.finditer(line):
                flag = m.group(1)
                if flag in real or f"prose-flag {rel} {flag}" in allow:
                    continue
                dead.append({"file": rel, "line": lineno, "flag": flag})
    return dead


# ------------------------------------------------------------------ check 8

def check_untracked_modules() -> list:
    """Command modules on disk and not gitignored, but never `git add`ed.

    Its own check, not part of check 1: the generator did its job, so reporting
    these as "spec->CLI missing" blames the wrong thing and invites someone to
    skip-list an endpoint whose command already exists. A fresh clone still
    would not have the file, and main.py imports every _registry.py manifest
    entry unguarded, so a committed manifest entry with an uncommitted module
    breaks the CLI at import for everyone else.
    """
    registered = set(parse_registrations().values())
    return [{"module": m, "registered": m in registered}
            for m in sorted(module_state()["untracked"])]


# ------------------------------------------------------------------ check 9

# A dict or list never renders as a useful table cell (output.py's auto_columns
# skips them for the same reason), so only these can be a column.
SCALAR_TYPES = {"string", "integer", "number", "boolean"}


def _resolve_schema(spec: dict, schema, depth: int = 0) -> dict:
    """Resolve $ref / allOf / oneOf / anyOf into one schema dict."""
    if not isinstance(schema, dict) or depth > 8:
        return {}
    if "$ref" in schema:
        node = spec
        for part in schema["$ref"].lstrip("#/").split("/"):
            node = node.get(part, {}) if isinstance(node, dict) else {}
        return _resolve_schema(spec, node, depth + 1)
    for key in ("allOf", "oneOf", "anyOf"):
        if key not in schema:
            continue
        merged: dict = {}
        for sub in schema[key]:
            merged.update(_resolve_schema(spec, sub, depth + 1).get("properties", {}))
        out = {k: v for k, v in schema.items() if k != key}
        merged.update(out.get("properties", {}))
        out["properties"] = merged
        out.setdefault("type", "object")
        return out
    return schema


def spec_item_fields() -> dict:
    """{(METHOD, norm_path): {extraction key: {spec: {field: type}}}} — per spec.

    Provenance is kept rather than unioned. 60 operations declare a list-item
    schema in more than one tracked spec, and for 7 of them the specs disagree
    about the fields. Unioning made a column only one spec declared look valid
    no matter which spec the command was rendered from, which is how a live-
    broken `locations list` sat behind a passing gate: webex-device.json claims
    /locations returns displayName/locationId/countryCode, the live endpoint
    returns none of them, and the union let all three through.

    Collapsing happens later in `resolve_item_fields`, which consults the
    `spec_authority` overrides so the choice is declared instead of implicit.
    """
    out: dict[tuple[str, str], dict[str, dict[str, dict[str, str]]]] = {}
    for rel in sorted(tracked_specs()):
        spec = json.loads((REPO / rel).read_text())
        spec = merge_overlay(spec, load_overlay(REPO / rel))
        for path, methods in spec.get("paths", {}).items():
            for method, op in methods.items():
                if method.lower() not in HTTP_METHODS or not isinstance(op, dict):
                    continue
                content = op.get("responses", {}).get("200", {}).get("content", {})
                js = (content.get("application/json")
                      or content.get("application/json;charset=UTF-8") or {})
                schema = _resolve_schema(spec, js.get("schema"))
                if not schema:
                    continue
                by_key = out.setdefault((method.upper(), normalize_path(path)), {})
                arrays = ([("items", schema)] if schema.get("type") == "array"
                          else [(n, _resolve_schema(spec, p))
                                for n, p in schema.get("properties", {}).items()])
                for name, prop in arrays:
                    if prop.get("type") != "array" and "items" not in prop:
                        continue
                    item = _resolve_schema(spec, prop.get("items", {}))
                    fields = {f: _resolve_schema(spec, s).get("type", "string")
                              for f, s in item.get("properties", {}).items()}
                    if fields:
                        by_key.setdefault(name, {})[Path(rel).name] = fields
    return out


def resolve_item_fields(by_spec: dict, op_key: str,
                        authority: dict) -> tuple[dict, str | None]:
    """Collapse per-spec item fields into the one schema check 9 validates against.

    Returns (fields, unpinned_reason). A non-None reason means the specs
    disagree and no `spec_authority` entry decides between them — that is a
    gate failure in its own right, because any answer given would be a guess.

    `live_fields` on the entry are folded in afterwards: a spec can under-declare
    a real response, and a column proven live must not be failed for it.
    """
    pin = authority.get(op_key) or {}
    extra = _parse_live_fields(pin.get("live_fields", ""))
    if len(by_spec) == 1:
        return {**next(iter(by_spec.values())), **extra}, None
    sets = [set(f) for f in by_spec.values()]
    if set().union(*sets) == set.intersection(*sets):
        return {**next(iter(by_spec.values())), **extra}, None  # agree; nothing to decide
    if not pin:
        return {}, (f"{len(by_spec)} specs disagree "
                    f"({', '.join(sorted(by_spec))}) and no spec_authority entry "
                    f"decides between them")
    chosen = pin.get("spec", "union")
    if chosen == "union":
        merged: dict = {}
        for f in by_spec.values():
            merged.update(f)
        return {**merged, **extra}, None
    if chosen not in by_spec:
        return {}, (f"spec_authority names {chosen}, which declares no item "
                    f"schema for this operation (have: {', '.join(sorted(by_spec))})")
    return {**by_spec[chosen], **extra}, None


def _parse_live_fields(raw: str) -> dict[str, str]:
    """"orgId:string, address:object" -> {"orgId": "string", "address": "object"}."""
    out = {}
    for part in raw.split(","):
        name, _, typ = part.strip().partition(":")
        if name.strip():
            out[name.strip()] = (typ.strip() or "string")
    return out


def parse_module_columns(module: str, commands_dir: Path) -> list:
    """[(command, [(header, accessor)], extraction key, METHOD, norm_path)].

    Reads the generated file, not the generator: what an operator sees is what
    this module renders, and check 9 exists to prove those two agree.
    """
    path = commands_dir / f"{module}.py"
    if not path.exists():
        return []
    src = path.read_text()
    lines = src.splitlines()
    out = []
    for node in ast.walk(ast.parse(src)):
        if not isinstance(node, ast.FunctionDef):
            continue
        # Label by the name --help shows, not a renamed command's hidden alias.
        name = _visible_command_name(node)
        if name is None:
            continue
        columns = None
        for sub in ast.walk(node):
            if (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name)
                    and sub.func.id == "emit"):
                for kw in sub.keywords:
                    if kw.arg != "columns":
                        continue
                    try:
                        columns = ast.literal_eval(kw.value)
                    except ValueError:
                        columns = None
        if not columns:
            continue
        body = "\n".join(lines[node.lineno - 1:node.end_lineno])
        key = re.search(r'item_key="([^"]*)"', body) or re.search(
            r'items = result\.get\("([^"]*)"', body)
        url = re.search(r'url = f?"([^"]+)"', body)
        raw_url = url.group(1) if url else ""
        for base in URL_BASES:
            if raw_url.startswith(base):
                raw_url = raw_url[len(base):]
                break
        verb = re.search(r"rest_(get|put|post|patch|delete)(?:_multipart)?\(|follow_pagination\(", body)
        method = verb.group(1).upper() if verb and verb.group(1) else "GET"
        out.append((name, columns, key.group(1) if key else "items",
                    method, normalize_path(raw_url)))
    return out


def check_table_columns(commands_dir: Path = COMMANDS_DIR,
                        authority: dict | None = None) -> tuple[list, list, list]:
    """Table columns naming a field the endpoint's 200 item schema has no room for.

    The failure is silent by design of the CLI: the command exits 0 and prints
    a table that looks fine but has blank columns, while -o json was always
    correct. 224 of 513 list commands were in this state before the renderer
    started deriving defaults from the response schema.

    Two classes are deliberately not failures, and are returned separately:
      - dotted accessors ("owner.type"), which output.py:_resolve_accessor
        legitimately supports and this check cannot follow;
      - responses whose extracted item carries no scalar field at all — the
        payload nests one level deeper than the extractor reaches (`items[]
        .items`, Video Mesh). No column list can fix those, so flagging them
        would be permanent noise; nested extraction was cut deliberately.

    A third list IS a failure: operations whose specs disagree about the item
    schema with no `spec_authority` entry to settle it. Validating against a
    guess is what this check used to do implicitly, by unioning.
    """
    fields_by_op = spec_item_fields()
    authority = authority or {}
    countable = module_state()["countable"]
    findings, wrapper_only, unpinned = [], [], []
    for group, module in sorted(parse_registrations().items()):
        seen = set()
        for cmd, columns, key, method, path in parse_module_columns(module, commands_dir):
            if module not in countable or (group, cmd) in seen:
                continue
            seen.add((group, cmd))
            by_spec = (fields_by_op.get((method, path)) or {}).get(key)
            if not by_spec:
                continue  # hand-written command, or a schema declaring nothing
            item, reason = resolve_item_fields(by_spec, f"{method} {path}", authority)
            if reason:
                unpinned.append({"group": group, "command": cmd,
                                 "op": f"{method} {path}", "reason": reason})
                continue
            if not any(t in SCALAR_TYPES for t in item.values()):
                wrapper_only.append({"group": group, "command": cmd, "path": path})
                continue
            missing = [a for _, a in columns
                       if a and "." not in a and a not in item]
            if missing:
                findings.append({
                    "group": group, "command": cmd, "path": path,
                    "missing": missing,
                    "available": sorted(f for f, t in item.items()
                                        if t in SCALAR_TYPES),
                })
    return findings, wrapper_only, unpinned


# ----------------------------------------------------------------- check 10

# Prototyped as the standalone d1-positionals detector
# (docs/superpowers/quality-loop/artifacts/detectors/d1-positionals/detector.py)
# before being promoted here. The CLI-side signature parsing below
# (_typer_call / _is_bool_annotation / parse_module_signatures) is ported
# from it near-verbatim: parse_module_flags (above) records flag NAMES only,
# and nothing in this file records typer.Argument declarations at all, but
# telling a real positional from an option's value needs both — a flag's
# take-a-value-or-not, and the ordered, required-or-not positional list.
# The doc-side scan deliberately does NOT port the detector's own
# find_invocations/slice_invocation file walker: this file's own SCAN_PATTERNS
# + tracked_files + code_spans + FLAG_CMD + arg_region (all used already by
# checks 2/6/7) cover the same ground, so check 10 reuses them instead of
# scanning a second, slightly different way.


def _typer_call(default, attr: str):
    """Return the ast.Call if `default` is typer.<attr>(...), else None."""
    if (isinstance(default, ast.Call)
            and isinstance(default.func, ast.Attribute)
            and default.func.attr == attr):
        return default
    return None


def _is_bool_annotation(ann) -> bool:
    return isinstance(ann, ast.Name) and ann.id == "bool"


def parse_module_signatures(module: str,
                            commands_dir: Path = COMMANDS_DIR) -> dict[str, dict]:
    """command -> {"args": [(name, required)], "flags": {flag: takes_value}}.

    args is the ORDERED list of typer.Argument(...) params (required unless
    declared typer.Argument(None) / default=...). flags covers every
    typer.Option(...), each marked whether it consumes a following token —
    parse_module_flags (above) already answers "does this flag exist" for
    check 6; this answers "does citing it eat the next positional".

    commands_dir defaults to the real tree; tests override it the same way
    parse_module_columns (check 9) does, to probe a throwaway module without
    writing into src/wxcli/commands/.
    """
    path = commands_dir / f"{module}.py"
    if not path.exists():
        return {}
    out: dict[str, dict] = {}
    for node in ast.walk(ast.parse(path.read_text())):
        if not isinstance(node, ast.FunctionDef):
            continue
        # Every decorator name, not just the first: a renamed command stacks
        # its hidden alias FIRST, so keying on the first decorator recorded only
        # the alias, and documented calls of 102 renamed commands (e.g.
        # `cc-agents list-activities`) were invisible to doc_invocations.
        cmd_names = [n for n, _hidden in command_names(node)]
        if not cmd_names:
            continue
        params = node.args.args + node.args.kwonlyargs
        defaults = ([None] * (len(node.args.args) - len(node.args.defaults))
                    + list(node.args.defaults) + list(node.args.kw_defaults))
        args: list[tuple[str, bool]] = []
        flags: dict[str, bool] = {"--help": False}
        for param, default in zip(params, defaults):
            arg_call = _typer_call(default, "Argument")
            if arg_call is not None:
                # typer.Argument(...)  -> required (Ellipsis or no default)
                # typer.Argument(None) -> optional
                required = True
                if arg_call.args and isinstance(arg_call.args[0], ast.Constant):
                    if arg_call.args[0].value is None:
                        required = False
                for kw in arg_call.keywords:
                    if kw.arg == "default" and isinstance(kw.value, ast.Constant):
                        required = kw.value.value is ...
                args.append((param.arg, required))
                continue
            opt_call = _typer_call(default, "Option")
            if opt_call is None:
                continue
            takes_value = not _is_bool_annotation(param.annotation)
            names = [p for a in opt_call.args[1:]
                     if isinstance(a, ast.Constant) and isinstance(a.value, str)
                     for p in a.value.split("/") if p.startswith("-")]
            if not names:  # typer derives --param-name when none declared
                names = ["--" + param.arg.replace("_", "-")]
            for f in names:
                flags[f] = takes_value
        for name in cmd_names:
            rec = out.setdefault(name, {"args": list(args), "flags": {}})
            if not rec["args"] and args:
                rec["args"] = list(args)
            rec["flags"].update(flags)
    return out


def build_positional_surface() -> dict[str, dict[str, dict]]:
    """{group: {command: {"args": ..., "flags": ...}}} for countable modules —
    mirrors build_flag_surface, adding the positional side."""
    countable = module_state()["countable"]
    surface = {}
    for group, module in parse_registrations().items():
        if module not in countable:
            continue
        surface[group] = parse_module_signatures(module)
    _merge_extensions(surface, parse_module_signatures)
    return surface


def global_bool_flags(positional_surface: dict) -> set[str]:
    """Flags declared bool ANYWHERE. Used only when a documented flag is not
    declared on the command being cited, so an unknown --force/--debug does
    not eat the following positional and get mistaken for consuming it."""
    bools: set[str] = set()
    for cmds in positional_surface.values():
        for rec in cmds.values():
            for f, takes in rec.get("flags", {}).items():
                if not takes:
                    bools.add(f)
    return bools


def split_doc_positionals(tokens: list[str], flags: dict[str, bool],
                          global_bools: set[str]) -> tuple[list[str], bool, bool]:
    """Return (positional tokens, saw_ellipsis, unbalanced_brackets).

    `[OPTIONS]` / `[--include-audio]` / `[-d OUTPUT_DIR]` are usage-synopsis
    notation, not supplied arguments — dropped rather than treated as
    positionals. An opening bracket with no closer (a synopsis truncated at a
    `|`, e.g. `[--format jsonl|json-per-file]`) means the whole example is
    notation, not a runnable invocation — the caller skips it entirely.
    """
    positionals: list[str] = []
    ellipsis = unbalanced = False
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in ("...", "…"):
            ellipsis = True
            i += 1
            continue
        if t.startswith("[") or t.endswith("]"):
            if t.startswith("[") and not t.endswith("]"):
                unbalanced = True
            i += 1
            continue
        if t.startswith("--") or (len(t) > 1 and t.startswith("-")
                                  and not t[1:].replace(".", "").isdigit()):
            name = t.split("=", 1)[0]
            has_inline = "=" in t
            if name in flags:
                takes = flags[name]
            elif name in global_bools:
                takes = False
            else:
                takes = True  # convention: an unknown long flag takes a value
            if takes and not has_inline:
                if i + 1 < len(tokens) and not tokens[i + 1].startswith("-"):
                    i += 2
                    continue
            i += 1
            continue
        positionals.append(t)
        i += 1
    return positionals, ellipsis, unbalanced


# ---------------------------------------------------------------- check 11a

def parse_module_required_options(
        module: str, commands_dir: Path = COMMANDS_DIR) -> dict[str, list[set]]:
    """command -> [{every spelling of a REQUIRED option}].

    Required means `typer.Option(...)` — Ellipsis as the default. Click enforces
    these at PARSE time, so an example omitting one aborts before the command
    runs, exactly like a missing positional.

    Read the RENDERED command, never the spec. `auto_inject_from_config`
    (tools/field_overrides.yaml) supplies orgId from saved config, so a
    parameter the spec marks required is legitimately absent from --help; a
    spec-driven version of this check would report every one of those as a
    missing flag. Measured on this tree: 0 of 158 required options are
    request-body fields — all are query or path parameters — so `--json-body`
    never substitutes for one, and neither does `--generate-json-body`, which
    Click never reaches until after it has enforced them.
    """
    path = commands_dir / f"{module}.py"
    if not path.exists():
        return {}
    out: dict[str, list[set]] = {}
    for node in ast.walk(ast.parse(path.read_text())):
        if not isinstance(node, ast.FunctionDef):
            continue
        # Every decorator name, as parse_module_signatures does: a renamed
        # command stacks its hidden alias FIRST, so keying on the first decorator
        # left the visible name (`cc-agents list-activities`) with no required
        # options and every citation of it unchecked.
        cmd_names = [n for n, _hidden in command_names(node)]
        if not cmd_names:
            continue
        params = node.args.args + node.args.kwonlyargs
        defaults = ([None] * (len(node.args.args) - len(node.args.defaults))
                    + list(node.args.defaults) + list(node.args.kw_defaults))
        required: list[set] = []
        for param, default in zip(params, defaults):
            call = _typer_call(default, "Option")
            if call is None:
                continue
            if not (call.args and isinstance(call.args[0], ast.Constant)
                    and call.args[0].value is ...):
                continue
            names = {p for a in call.args[1:]
                     if isinstance(a, ast.Constant) and isinstance(a.value, str)
                     for p in a.value.split("/") if p.startswith("-")}
            required.append(names or {"--" + param.arg.replace("_", "-")})
        for name in cmd_names:
            out.setdefault(name, required)
    return out


def build_required_surface() -> dict[str, dict[str, list[set]]]:
    """{group: {command: [{option spellings}]}} — mirrors build_positional_surface."""
    countable = module_state()["countable"]
    surface = {}
    for group, module in parse_registrations().items():
        if module not in countable:
            continue
        surface[group] = parse_module_required_options(module)
    _merge_extensions(surface, parse_module_required_options)
    return surface


def check_required_flags(surface: dict, positional_surface: dict,
                         required_surface: dict) -> tuple[list, int]:
    """Documented examples that omit an option the command declares REQUIRED.

    Check 10 counts positionals only, so an example can have the right argument
    count and still abort: `wxcli video-mesh show CLUSTER_ID --output json`
    supplies the one positional `show` declares and still dies on the missing
    `--from`/`--to`. The generated docstring's own Example line already gets
    this right, which makes the CLI its own oracle here.

    Only a FENCED example fails. An inline single-backtick citation is a
    reference-table entry naming a variant rather than an invocation — measured
    here, `wxcli xapi list --command` and `wxcli xapi list --status` sit in a
    decision-matrix cell whose whole job is to contrast the two flags, and
    demanding `--device-id` there would force a runnable command into a table
    that is not offering one. Flags mentioned in prose are check 7's territory,
    not this one. Inline hits are counted and printed, never failed.
    """
    findings: list[dict] = []
    bare_count = 0
    allow = load_allowlist()
    for inv in doc_invocations(surface, positional_surface):
        rel, group, command = inv["file"], inv["group"], inv["command"]
        required = required_surface.get(group, {}).get(command)
        if not required:
            continue
        if (group in allow or f"{group} {command}" in allow
                or f"required-flag {rel} {group} {command}" in allow):
            continue
        tokens = inv["tokens"]
        if "--help" in tokens:
            continue  # eager: Click prints help before enforcing anything
        if any(t in ("...", "…") for t in tokens):
            continue  # explicitly elided
        cited = {t.split("=", 1)[0] for t in tokens if t.startswith("-")}
        missing = [sorted(names)[0] for names in required if not (names & cited)]
        if not missing:
            continue
        if not inv["in_code"]:
            bare_count += 1
            continue
        findings.append({
            "file": rel, "line": inv["line"], "cmd": f"{group} {command}",
            "missing": missing, "prefixless": inv["prefixless"],
        })
    return findings, bare_count


def doc_invocations(surface: dict, positional_surface: dict):
    """Yield every documented invocation that resolves to a real leaf command.

    Each item: {file, line, group, command, tokens, in_code, prefixless, sig}.
    Checks 10 and 11 both consume this so a citation is parsed exactly once and
    the same way. The token-level corrections below each cost a debugging
    session to find (see docs/architecture/cli-surface-decisions.md § "Check 10"); duplicating the walk per
    check is how they come back on one check and not the other.

    Unresolved names are check 2's job and are skipped, exactly as check 6 skips
    them; a name mounted as a sub-typer (cucm's nested `config`) rather than a
    leaf command is skipped the same way (sig is None).
    """
    for rel in sorted(f for pat in SCAN_PATTERNS for f in tracked_files(pat)
                      if f.endswith(".md")):
        text = (REPO / rel).read_text()
        for lineno, span, in_code in code_spans(text, join_continuations=True,
                                                join_quotes=True, with_kind=True):
            for group, command, head_rest, no_prefix in command_heads(span):
                if command is None:
                    continue  # `wxcli <group>` alone — nothing to check
                if group not in surface or command not in surface[group]:
                    continue
                sig = positional_surface.get(group, {}).get(command)
                if sig is None:
                    continue
                rest = arg_region(head_rest, strip_comment=True)
                nxt = rest.find("wxcli")
                if nxt != -1:
                    rest = rest[:nxt]
                # A `\` immediately before an inline `# comment` is a real shell
                # line-continuation, but code_spans only recognizes one when it
                # is the line's literal last character — with prose trailing it,
                # the line is never joined and strip_comment's cut leaves a bare
                # `\` dangling. Left in, posix shlex reads it as an escaped
                # space and manufactures a phantom "" token.
                rest = rest.rstrip()
                if rest.endswith("\\"):
                    rest = rest[:-1].rstrip()
                try:
                    tokens = shlex.split(rest, posix=True)
                except ValueError:
                    continue  # unbalanced quote — not a tokenizable example
                yield {"file": rel, "line": lineno, "group": group,
                       "command": command, "tokens": tokens, "in_code": in_code,
                       "prefixless": no_prefix, "sig": sig}


def check_positionals(surface: dict, positional_surface: dict) -> tuple[list, int]:
    """Documented `wxcli <group> <command> ...` examples whose POSITIONAL
    argument count does not match what the command declares — too many, too
    few, or any positional at all on a command that takes none. Checks 2/6/7
    cover command names and flags; nothing else here checks positionals, and a
    mismatch here means a copy-pasted example aborts before doing anything.

    Returns (findings, bare_name_citation_count). A bare `wxcli <group>
    <command>` with NO arguments at all, cited with single backticks OUTSIDE a
    fenced block, is a reference-table mention ("see `wxcli people show`"),
    not a broken runnable example — counted separately and never a failure.
    The same bare citation INSIDE a fenced code block IS a failure: it reads
    as a copy-pasteable example missing a required argument.

    Unresolved group/command names are check 2's job and are skipped here
    exactly as check 6 skips them; a name mounted as a sub-typer (e.g. cucm's
    nested `config`) rather than a leaf command is skipped the same way
    check 6 skips it (real=None). Neither class has any actionable finding in
    this repo today (verified against d1-positionals/findings.tsv).
    """
    findings: list[dict] = []
    bare_count = 0
    allow = load_allowlist()
    global_bools = global_bool_flags(positional_surface)
    for inv in doc_invocations(surface, positional_surface):
        rel, lineno = inv["file"], inv["line"]
        group, command = inv["group"], inv["command"]
        sig, tokens, in_code, no_prefix = (inv["sig"], inv["tokens"],
                                           inv["in_code"], inv["prefixless"])
        # "positional <file> <group> <command>" — file-scoped, and a DIFFERENT
        # claim from check 2's "ref": it says this doc shows a deliberately
        # WRONG argument list (a "not like this" example), whereas "ref" says
        # the name is not a real citation. Sharing one key would let either
        # claim silence the other check.
        if (group in allow or f"{group} {command}" in allow
                or f"positional {rel} {group} {command}" in allow):
            continue
        positionals, ellipsis, unbalanced = split_doc_positionals(
            tokens, sig["flags"], global_bools)
        if unbalanced:
            continue  # truncated usage-synopsis notation, not an example
        declared = sig["args"]
        need = sum(1 for _, req in declared if req)
        total = len(declared)
        n = len(positionals)
        if n > total:
            kind = "positional_on_zero_arg" if total == 0 else "too_many"
        elif n < need:
            if ellipsis or "--help" in tokens:
                continue  # explicitly elided, or --help short-circuits
            if n == 0 and not in_code:
                bare_count += 1
                continue
            kind = "too_few"
        else:
            continue
        findings.append({
            "file": rel, "line": lineno, "cmd": f"{group} {command}",
            "supplied": n, "need": need, "total": total, "kind": kind,
            "prefixless": no_prefix,
        })
    return findings, bare_count


# ---------------------------------------------------------------- check 11b

ARG_KIND = re.compile(r"Webex ([A-Z][A-Z0-9_]*) id")
ARG_PRODUCER = re.compile(r"from: wxcli ([a-z0-9-]+) ([a-z0-9-]+)")
DOC_PLACEHOLDER = re.compile(r"^[A-Z][A-Z0-9_]*$")


def parse_module_arg_kinds(
        module: str, commands_dir: Path = COMMANDS_DIR) -> dict[str, list[dict]]:
    """command -> ordered [{kind, producer}] for each positional argument.

    Last session's argument-help work writes the ID *kind* and its producing
    command into the help string ("Webex HYBRID_CLUSTER id, from: wxcli
    video-mesh list") on 69.5% of the 1510 positional arguments; a further
    12.5% say only "UUID". That is what makes this checkable at all — a doc
    placeholder can finally be compared against a declared kind.
    """
    path = commands_dir / f"{module}.py"
    if not path.exists():
        return {}
    out: dict[str, list[dict]] = {}
    for node in ast.walk(ast.parse(path.read_text())):
        if not isinstance(node, ast.FunctionDef):
            continue
        # Every decorator name (see parse_module_required_options). `visible`
        # is the name --help shows — the first non-hidden one — so a CLI-side
        # report built from this surface names each function once, by the
        # name an operator can find, rather than once per alias.
        names = command_names(node)
        if not names:
            continue
        visible = _visible_command_name(node)
        params = node.args.args + node.args.kwonlyargs
        defaults = ([None] * (len(node.args.args) - len(node.args.defaults))
                    + list(node.args.defaults) + list(node.args.kw_defaults))
        args = []
        for param, default in zip(params, defaults):
            call = _typer_call(default, "Argument")
            if call is None:
                continue
            help_text = ""
            for kw in call.keywords:
                if kw.arg == "help" and isinstance(kw.value, ast.Constant):
                    help_text = kw.value.value or ""
            km = ARG_KIND.match(help_text)
            pm = ARG_PRODUCER.search(help_text)
            args.append({
                "param": param.arg,
                "kind": km.group(1) if km else None,
                "uuid": help_text.startswith("UUID"),
                "producer": f"{pm.group(1)} {pm.group(2)}" if pm else None,
                "visible": visible,
            })
        for name, _hidden in names:
            out.setdefault(name, args)
    return out


def build_arg_kind_surface() -> dict[str, dict[str, list[dict]]]:
    countable = module_state()["countable"]
    surface = {}
    for group, module in parse_registrations().items():
        if module not in countable:
            continue
        surface[group] = parse_module_arg_kinds(module)
    _merge_extensions(surface, parse_module_arg_kinds)
    return surface


# Words the CLI and its docs use for the SAME resource. English synonyms only —
# never a claim that two Webex resources are interchangeable. Without these,
# `PERSON_ID` against `Webex PEOPLE id` and `WORKSPACE_ID` against
# `Webex PLACE id` read as mismatches, and those two alone accounted for most
# of the first run's 240 findings.
KIND_SYNONYMS = (
    {"PEOPLE", "PERSON", "USER"},
    {"PLACE", "PLACES", "WORKSPACE"},
    {"HYBRID", "CLUSTER"},
)


def _tokens(text: str) -> set[str]:
    """Comparable word set, with English synonyms folded together. `WS_ID` still
    shares nothing with `PLACE`, so the caller treats "no overlap" as UNDECIDED
    unless the placeholder positively names a different known kind."""
    out = {t for t in text.upper().split("_") if t and t != "ID"}
    for group in KIND_SYNONYMS:
        if out & group:
            out |= group
    return out


def check_arg_kinds(surface: dict, positional_surface: dict,
                    kind_surface: dict) -> tuple[list, list, list]:
    """Doc placeholders that name a different resource than the argument takes.

    Returns (mismatches, advisories, mislabelled) — two doc-side tiers,
    deliberately not one number, plus the CLI-side mislabelled-argument list
    (each function once, under its visible name).

    TIER 1 (mismatches, GATED). The argument declares a specific kind and the
    placeholder positively names a DIFFERENT kind that exists elsewhere in this
    CLI. Both sides are then explicit and disagree, which is mechanical.
    Anything the placeholder does not map to a known kind is UNDECIDED and
    dropped — `WS_ID` against `Webex PLACE id` is a naming-convention gap, not
    a defect, and gating on it would fail the build on correct docs.

    TIER 2 (advisories, NEVER GATED). The argument declares only a bare `UUID`,
    so kind-matching cannot decide it — this is the `wxcli meetings show
    TEMPLATE_ID` shape, where the positional is a meeting and the placeholder
    says template. The only available signal is that the placeholder names a
    resource some OTHER command in the same group is named for, while the
    declared producer command is not. That is a heuristic about English, not a
    fact about the CLI, so it is reported and never failed.
    """
    known_kinds = {k["kind"] for cmds in kind_surface.values()
                   for args in cmds.values() for k in args if k["kind"]}
    kind_tokens = {k: _tokens(k) for k in known_kinds}
    # The CLI's own label is only usable where the CLI agrees with itself. 79 of
    # the 1049 kind-carrying arguments declare a kind their parameter NAME
    # contradicts — `location_id` help-typed "Webex PEOPLE id", `hunt_group_id`
    # typed LOCATION, `call_queue_id` typed HUNT_GROUP. On those, the doc is
    # usually right and the help is wrong, so comparing a placeholder against
    # the label reports correct docs as defects. They are excluded here and
    # reported on their own line as a CLI-side defect.
    suspect = {(g, c, a["param"])
               for g, cmds in kind_surface.items()
               for c, args in cmds.items() for a in args
               if a["kind"] and not (_tokens(a["param"]) & kind_tokens[a["kind"]])
               and any(_tokens(a["param"]) & kt for kt in kind_tokens.values())}
    mismatches: list[dict] = []
    advisories: list[dict] = []
    allow = load_allowlist()
    global_bools = global_bool_flags(positional_surface)
    for inv in doc_invocations(surface, positional_surface):
        rel, group, command = inv["file"], inv["group"], inv["command"]
        declared = kind_surface.get(group, {}).get(command)
        if not declared:
            continue
        if (group in allow or f"{group} {command}" in allow
                or f"arg-kind {rel} {group} {command}" in allow):
            continue
        supplied, _ellipsis, unbalanced = split_doc_positionals(
            inv["tokens"], inv["sig"]["flags"], global_bools)
        if unbalanced or len(supplied) != len(declared):
            continue  # count mismatch is check 10's finding, not this one
        for token, decl in zip(supplied, declared):
            if not DOC_PLACEHOLDER.match(token):
                continue  # a real value, not a placeholder — nothing to compare
            toks = _tokens(token)
            if not toks:
                continue
            if decl["kind"]:
                if (group, command, decl["param"]) in suspect:
                    continue  # the label itself is wrong — see `suspect` above
                if toks & kind_tokens[decl["kind"]]:
                    continue  # placeholder and kind agree
                named = sorted(k for k, kt in kind_tokens.items() if toks & kt)
                if not named:
                    continue  # UNDECIDED — placeholder names no known kind
                mismatches.append({
                    "file": rel, "line": inv["line"],
                    "cmd": f"{group} {command}", "arg": decl["param"],
                    "placeholder": token, "declared": decl["kind"],
                    "reads_as": named[0], "prefixless": inv["prefixless"],
                })
            elif decl["uuid"] and decl["producer"]:
                prod_cmd = decl["producer"].split(" ", 1)[1]
                if toks & _tokens(prod_cmd.replace("-", "_")):
                    continue  # placeholder matches the producer's own name
                # A renamed command's hidden alias is the SAME function, not a
                # sibling: same `visible` name on its kind-surface record.
                group_kinds = kind_surface.get(group, {})
                sibling = sorted(
                    c for c in surface.get(group, {})
                    if c != command and toks & _tokens(c.replace("-", "_"))
                    and not (group_kinds.get(c) and group_kinds[c][0].get(
                        "visible", c) == decl.get("visible", command)))
                if not sibling:
                    continue
                advisories.append({
                    "file": rel, "line": inv["line"],
                    "cmd": f"{group} {command}", "arg": decl["param"],
                    "placeholder": token, "producer": decl["producer"],
                    "sibling": sibling[0], "prefixless": inv["prefixless"],
                })
    mislabelled = []
    for g, c, p in sorted(suspect):
        arg = next(a for a in kind_surface[g][c] if a["param"] == p)
        if arg.get("visible", c) != c:
            continue  # a hidden alias of a function reported by its visible name
        declared = arg["kind"]
        reads = sorted(k for k, kt in kind_tokens.items() if _tokens(p) & kt)
        mislabelled.append({"group": g, "command": c, "arg": p,
                            "declared": declared, "reads_as": reads[0]})
    return mismatches, advisories, mislabelled


# ----------------------------------------------------------------- check 12

GATED_SEVERITIES = ("CRITICAL", "HIGH")


def build_naming_findings() -> list[dict]:
    """d3's List B + List C over the shipped CLI surface.

    Modules are deduplicated by MODULE, not by group: `users`, `cx-essentials`
    and `licenses-api` mount an existing module under a second name, and
    counting them twice inflated List C from 156 to 164 on the first run. With
    the dedupe, this reproduces the standalone detector's numbers exactly
    (42 / 156 / 129 HIGH / 27 MEDIUM), which is the cross-check that the port
    is faithful.
    """
    countable = module_state()["countable"]
    by_module: dict[str, list[str]] = {}
    for group, module in parse_registrations().items():
        if module in countable:
            by_module.setdefault(module, []).append(group)
    cmds = []
    for module, groups in by_module.items():
        cmds += verb_naming.parse_module(module, sorted(groups)[0])
    return (verb_naming.numeric_suffix_findings(cmds)
            + verb_naming.resource_mismatch_findings(cmds))


def check_naming(findings: list[dict], acked: dict) -> tuple[list, list, list]:
    """Returns (unacked, stale, advisory).

    `unacked` fails the build: a name whose obvious reading points somewhere
    else, which nobody has signed off on. `stale` also fails — an ack that no
    longer describes reality is the failure mode every exemption in this repo
    has hit at least once. `advisory` is the MEDIUM tier, reported only.

    THRESHOLD (Adam, 2026-07-28): CRITICAL+HIGH fails. CRITICAL alone would
    gate nothing — the only CRITICAL rows anywhere are the four
    `update-access-codes` commands he decided on 2026-07-14 to keep — and a
    gate that cannot fail is the confident-zero failure this repo has hit six
    times. Numeric suffixes fail regardless of severity: a `-N` name carries no
    meaning, so it is always a decision the generator could not make.

    The ack is keyed by OPERATION (`METHOD /path`) and carries the command name
    and severity it was written for, copying verb_semantics_ack exactly. That
    is what makes it un-rottable: rename the command, or have it reclassify,
    and the recorded values stop matching, so the entry must be revisited
    rather than silently covering a name nobody reviewed.
    """
    unacked, stale, advisory = [], [], []
    live: dict[str, dict] = {}
    for f in findings:
        key = f"{f['kind']} {f['op']}"
        live[key] = f
        if f["severity"] not in GATED_SEVERITIES:
            advisory.append(f)
            continue
        ack = acked.get(key)
        if ack is None:
            unacked.append(f)
            continue
        # "<group> <command>": the same command NAME exists in many groups, so
        # the group is part of what was acked.
        cited = f"{f['group']} {f['command']}"
        if ack.get("command") != cited:
            stale.append({**f, "reason": f"acked for command "
                          f"{ack.get('command')!r}, now {cited!r} — "
                          f"renamed; re-review and update or drop the ack"})
        elif ack.get("severity") != f["severity"]:
            stale.append({**f, "reason": f"acked at {ack.get('severity')!r}, "
                          f"now classifies {f['severity']!r}"})
    for key, ack in acked.items():
        if key not in live:
            kind, _, op = key.partition(" ")
            stale.append({"group": ack.get("command", "?").split(" ")[0],
                          "command": ack.get("command", "?"), "op": op,
                          "severity": ack.get("severity", "?"), "kind": kind,
                          "reason": "no longer flagged — the name was fixed or "
                                    "the operation is gone; delete this ack"})
    return unacked, stale, advisory


# ----------------------------------------------------------- checks 13 & 14

# tools/field_overrides.yaml: auto_inject_from_config. These query parameters
# are supplied from saved config at runtime, so a spec marking them required is
# satisfied with no flag — the same exception 11a's docstring records.
AUTO_INJECT = {"orgid"}

JSON_CONTENT_KEYS = ("application/json", "application/json;charset=UTF-8",
                     "application/json-patch+json")

_SEPARATE_SPECS: dict[str, dict] | None = None
_SPEC_OP_INDEX: dict[str, dict] | None = None


def _ref(spec: dict, schema: dict) -> dict:
    """Resolve one `$ref` safely — {} rather than KeyError on a dangling ref."""
    node = spec
    for part in schema["$ref"].lstrip("#/").split("/"):
        node = node.get(part, {}) if isinstance(node, dict) else {}
    return node if isinstance(node, dict) else {}


def load_specs_separately() -> dict[str, dict]:
    """{spec filename: parsed spec, overlays merged} — kept APART, never pooled.

    load_spec_ops() collapses all nine specs into one dict with `setdefault`, so
    the first spec to declare a path wins and the rest become invisible. That is
    correct for a parity count and fatal for a per-operation question: check 9's
    predecessor unioned two specs describing one endpoint and reported a
    confident 0 over a live-broken command. Checks 13/14 index per file and SKIP
    an operation whose declaring specs disagree, rather than guessing which is
    authoritative.
    """
    global _SEPARATE_SPECS
    if _SEPARATE_SPECS is None:
        _SEPARATE_SPECS = {}
        for rel in sorted(tracked_specs()):
            spec = json.loads((REPO / rel).read_text())
            _SEPARATE_SPECS[Path(rel).name] = merge_overlay(
                spec, load_overlay(REPO / rel))
    return _SEPARATE_SPECS


def spec_op_index() -> dict[str, dict[tuple[str, str], dict]]:
    """{spec filename: {(METHOD, normalized path): operation}} — one per spec."""
    global _SPEC_OP_INDEX
    if _SPEC_OP_INDEX is None:
        _SPEC_OP_INDEX = {}
        for name, spec in load_specs_separately().items():
            idx: dict[tuple[str, str], dict] = {}
            for path, methods in spec.get("paths", {}).items():
                for method, op in methods.items():
                    if method.lower() not in HTTP_METHODS or not isinstance(op, dict):
                        continue
                    idx.setdefault((method.upper(), normalize_path(path)), op)
            _SPEC_OP_INDEX[name] = idx
    return _SPEC_OP_INDEX


def _raw_body_schema(op: dict, spec: dict | None = None) -> dict | None:
    """The unresolved request-body schema node body_schema starts from — the
    first JSON content type openapi_parser.parse_request_body would pick —
    or None when the op declares no JSON body.

    Given `spec`, an op whose spec declares its body as a query parameter
    (query_body_param, check 32, ADR-16) answers with that parameter's
    schema: the generator renders it as the body, so checks 13/14/29/30
    judge the body the command actually sends."""
    content = op.get("requestBody", {}).get("content", {})
    node = next((content[k] for k in JSON_CONTENT_KEYS if k in content), None)
    if not node:
        lifted = query_body_param(op, spec) if spec is not None else None
        return lifted[1] if lifted else None
    return node.get("schema", {})


def body_schema(op: dict, spec: dict) -> dict | None:
    """Resolved request-body schema with allOf merged.

    Content-type selection copies openapi_parser.parse_request_body so this sees
    the same body the generator saw. Unlike check 9's `_resolve_schema` this
    keeps `required`, which is the entire oracle for checks 13 and 14.
    """
    schema = _raw_body_schema(op, spec)
    if schema is None:
        return None
    if "$ref" in schema:
        schema = _ref(spec, schema)
    if "allOf" in schema:
        props, required = {}, []
        for item in schema["allOf"]:
            if "$ref" in item:
                item = _ref(spec, item)
            props.update(item.get("properties", {}))
            required.extend(item.get("required", []))
        schema = {"type": "object", "properties": props,
                  "required": list(dict.fromkeys(required))}
    return schema or None


def required_body_fields(op: dict, spec: dict) -> list[str]:
    schema = body_schema(op, spec)
    if not schema:
        return []
    props = schema.get("properties", {})
    # A `required` entry naming no property is a spec bug, not a CLI gap.
    return [f for f in schema.get("required", []) if f in props]


def required_query_params(op: dict, spec: dict | None = None) -> list[str]:
    """Required `in: query` names on `op`. Given `spec`, a query parameter
    the generator renders as the request body (query_body_param, ADR-16) is
    not one: the command neither requires nor sends it."""
    lifted = query_body_param(op, spec) if spec is not None else None
    return [p["name"] for p in op.get("parameters", [])
            if isinstance(p, dict) and p.get("in") == "query"
            and p.get("required") is True and p.get("name")
            and not (lifted and p["name"] == lifted[0])]


def _composed_shape(spec: dict, node, depth: int = 0) -> str:
    """'object' | 'array' | 'scalar' for one property schema: `$ref` followed,
    and a schema with no `type` of its own read through its `allOf`, `oneOf` and
    `anyOf` members (the first member that is an object or an array decides).
    `_resolve_ref` is the bounded follower; a dangling `$ref` reads 'scalar'."""
    node = _resolve_ref(spec, node)
    if depth > 8 or not node:
        return "scalar"
    t = node.get("type")
    if t in ("object", "array"):
        return t
    if t is None and "properties" in node:
        return "object"
    if t is None:
        for key in ("allOf", "oneOf", "anyOf"):
            members = node.get(key)
            for member in members if isinstance(members, list) else ():
                shape = _composed_shape(spec, member, depth + 1)
                if shape != "scalar":
                    return shape
    return "scalar"


def _body_prop_candidates(spec: dict, schema, depth: int = 0) -> dict[str, list]:
    """{property name: [every schema that declares it]} for a body schema,
    `$ref` followed and `allOf`, `oneOf` and `anyOf` members all read: the
    candidates are what one property may be in ANY alternative."""
    schema = _resolve_ref(spec, schema)
    out: dict[str, list] = {}
    if depth > 8 or not schema:
        return out
    for key in ("allOf", "oneOf", "anyOf"):
        members = schema.get(key)
        for member in members if isinstance(members, list) else ():
            for name, props in _body_prop_candidates(spec, member, depth + 1).items():
                out.setdefault(name, []).extend(props)
    own = schema.get("properties")
    if isinstance(own, dict):
        for name, prop in own.items():
            out.setdefault(name, []).append(prop)
    return out


def field_shape(op: dict, spec: dict, name: str) -> str:
    """'object' | 'array' | 'scalar' for one top-level body property.

    A property declared only by composition (`allOf: [{$ref}]`) is read through
    its members, and a property of a top-level `oneOf`/`anyOf` body is found in
    its branches (audit F2/F3: this used to read only `type` and `properties`,
    so a composed object read as 'scalar')."""
    prop = (body_schema(op, spec) or {}).get("properties", {}).get(name)
    if prop is None:
        cands = _body_prop_candidates(spec, _raw_body_schema(op, spec) or {})
        prop = (cands.get(name) or [{}])[0]
    return _composed_shape(spec, prop)


def _const_key(node) -> str | None:
    sl = node.slice
    return sl.value if isinstance(sl, ast.Constant) and isinstance(sl.value, str) else None


def command_names(node: ast.FunctionDef) -> list[tuple[str, bool]]:
    """Every `@app.command` name on one function, as (name, hidden).

    102 generated functions carry two decorators (measured 2026-10-13): a
    hidden deprecated alias FIRST, then the visible name. Reading only the first
    decorator is fine for a resolvable key and wrong for a report an operator
    reads — `announcements generate-a-text` is not in --help at all while
    `tts-generate` is.
    """
    out = []
    for deco in node.decorator_list:
        call = deco if isinstance(deco, ast.Call) else None
        func = call.func if call else deco
        if not (isinstance(func, ast.Attribute) and func.attr == "command"):
            continue
        hidden = any(kw.arg == "hidden"
                     and isinstance(kw.value, ast.Constant)
                     and kw.value.value is True
                     for kw in (call.keywords if call else []))
        name = None
        if call and call.args and isinstance(call.args[0], ast.Constant):
            name = call.args[0].value
        else:
            for kw in (call.keywords if call else []):
                if kw.arg == "name" and isinstance(kw.value, ast.Constant):
                    name = kw.value.value
        out.append((name or node.name.replace("_", "-"), hidden))
    return out


def _visible_command_name(node: ast.FunctionDef) -> str | None:
    """The name `--help` shows: the first non-hidden decorator name, else the
    first name (a function whose every name is hidden), else None."""
    names = command_names(node)
    if not names:
        return None
    return next((n for n, hidden in names if not hidden), names[0][0])


class CommandFacts:
    """Everything checks 13/14 need about ONE generated command.

    Read off the SHIPPED source with `ast` — never by importing wxcli (a
    subagent once imported generated delete functions and four unconfirmed
    DELETEs reached a live org) and never by re-modelling the generator, which
    would go stale the moment an override changed. Reading the source is also
    what makes this immune to `param_name_overrides`: that renames the CLI flag
    and leaves the wire name, and the wire name is what `body[...]` writes.
    """

    def __init__(self, module: str, group: str, node: ast.FunctionDef,
                 src_lines: list[str]):
        self.module, self.group = module, group
        names = command_names(node)
        visible = [n for n, hidden in names if not hidden]
        self.command = visible[0] if visible else names[0][0]
        self.node = node
        self.doc = ast.get_docstring(node, clean=False) or ""
        self.lineno = node.lineno
        self._read_params()
        self._read_dict_writes()
        self._read_url(src_lines)
        self._read_examples()

    def _read_params(self):
        self.flags: dict[str, set[str]] = {}
        params = self.node.args.args + self.node.args.kwonlyargs
        defaults = ([None] * (len(self.node.args.args) - len(self.node.args.defaults))
                    + list(self.node.args.defaults) + list(self.node.args.kw_defaults))
        for param, default in zip(params, defaults):
            opt = _typer_call(default, "Option")
            if opt is not None:
                names = {p for a in opt.args[1:]
                         if isinstance(a, ast.Constant) and isinstance(a.value, str)
                         for p in a.value.split("/") if p.startswith("-")}
                self.flags[param.arg] = names or {"--" + param.arg.replace("_", "-")}
        self.has_json_body = "json_body" in self.flags

    def _read_dict_writes(self):
        """Which wire fields the function can actually set, and from what.

        A body field is REACHABLE iff the function contains `body["<wire>"] =
        <param>` or a `setdefault`. `setdefault(k, <literal>)` hard-wires a
        value with no flag — hunt_group does this for callPolicies/agents/
        enabled — and the field IS satisfied, so treating it as flagless would
        be a false positive. Any write this parse cannot resolve to a constant
        key sets `opaque_writes`, and the command is skipped rather than judged.
        """
        self.body_from: dict[str, str | None] = {}
        self.query_from: dict[str, str | None] = {}
        self.opaque_writes = False
        for n in ast.walk(self.node):
            tgt = dest = None
            if isinstance(n, ast.Assign) and len(n.targets) == 1 \
                    and isinstance(n.targets[0], ast.Subscript) \
                    and isinstance(n.targets[0].value, ast.Name):
                tgt, dest, val = n.targets[0], n.targets[0].value.id, n.value
            elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) \
                    and n.func.attr in ("setdefault", "update") \
                    and isinstance(n.func.value, ast.Name):
                dest = n.func.value.id
                if dest not in ("body", "params"):
                    continue
                if n.func.attr == "update" or not n.args \
                        or not isinstance(n.args[0], ast.Constant):
                    self.opaque_writes = True
                    continue
                key, val = n.args[0].value, (n.args[1] if len(n.args) > 1 else None)
                sink = self.body_from if dest == "body" else self.query_from
                sink.setdefault(key, val.id if isinstance(val, ast.Name) else None)
                continue
            if dest not in ("body", "params"):
                continue
            key = _const_key(tgt)
            if key is None:
                self.opaque_writes = True
                continue
            sink = self.body_from if dest == "body" else self.query_from
            sink.setdefault(key, val.id if isinstance(val, ast.Name) else None)

    def _read_url(self, src_lines: list[str]):
        """(METHOD, normalized path) pairs for this function.

        Per-function rather than `parse_module_commands`, which is regex over
        the whole module and merges same-named commands. Normalization and
        URL_BASES stripping stay the gate's.
        """
        seg = "\n".join(src_lines[self.node.lineno - 1:self.node.end_lineno])
        self.urls: list[tuple[str, str]] = []
        current = None
        for m in re.finditer(r'url = f?"([^"]+)"'
                             r'|rest_(get|put|post|patch|delete)(?:_multipart)?\('
                             r'|follow_pagination\(', seg):
            if m.group(1):
                current = m.group(1)
                for base in URL_BASES:
                    if current.startswith(base):
                        current = current[len(base):]
                        break
            elif current is not None:
                self.urls.append(((m.group(2) or "get").upper(),
                                  normalize_path(current)))
        self.urls = list(dict.fromkeys(self.urls))

    def _read_examples(self):
        self.example = None
        for line in self.doc.split("\n"):
            s = line.strip()
            if s.startswith("Example:"):
                self.example = s

    def example_tokens(self) -> list[str] | None:
        """Tokens of the printed example, via the gate's own arg_region + shlex.

        Reused rather than re-implemented: round 2 lost two agents to hand-rolled
        versions (a redirect's `2` counted as an argument; an unterminated quote
        silently truncated a scan).
        """
        if not self.example:
            return None
        body = self.example[len("Example:"):].strip()
        for group, command, head_rest, _ in command_heads(body):
            if command is None:
                continue
            rest = arg_region(head_rest, strip_comment=True).rstrip()
            if rest.endswith("\\"):
                rest = rest[:-1].rstrip()
            try:
                return shlex.split(rest, posix=True)
            except ValueError:
                return None
        return None


def parse_module_facts(module: str, group: str,
                       commands_dir: Path = COMMANDS_DIR) -> list[CommandFacts]:
    path = commands_dir / f"{module}.py"
    if not path.exists():
        return []
    text = path.read_text()
    lines = text.splitlines()
    return [CommandFacts(module, group, node, lines)
            for node in ast.walk(ast.parse(text))
            if isinstance(node, ast.FunctionDef) and command_names(node)]


def skeleton_lies(skel, schema: dict, spec: dict, path: str = ""):
    """Yield (json path, spec type, rendered value) where the skeleton flattens.

    `_schema_to_example` used to return the literal string "..." past depth 2.
    For a scalar leaf that is a correct placeholder; for an object or array it
    is a lie — `licenses update` printed `"properties":"..."` where `properties`
    is a three-field object, and an operator following the printed shape sends a
    string. The bounds that remain (a $ref cycle, _MAX_EXAMPLE_DEPTH) return
    `_empty_for`, i.e. `{}` or `[]`, so they degrade to a type-correct container
    and this check stays satisfiable on a pathological schema.
    """
    if "$ref" in schema:
        schema = _ref(spec, schema)
    t = schema.get("type") or ("object" if "properties" in schema else None)
    if t in ("object", "array") and not isinstance(skel, (dict, list)):
        yield path or "<root>", t, skel
        return
    if t == "object" and isinstance(skel, dict):
        props = schema.get("properties", {})
        for k, v in skel.items():
            if k in props:
                yield from skeleton_lies(v, props[k], spec,
                                         f"{path}.{k}" if path else k)
    elif t == "array" and isinstance(skel, list) and skel:
        yield from skeleton_lies(skel[0], schema.get("items", {}), spec,
                                 f"{path}[]")


def check_generated_help() -> tuple[list, list]:
    """Checks 13 and 14, in ONE pass: (bad_examples, bad_skeletons).

    Both read the same join — shipped generated source against the ONE spec
    that declares the operation — so they share the pass rather than paying for
    two. Splitting them would double a ~1s scan to answer the same question
    twice.

    Requiredness comes from the spec; reachability comes from the shipped
    source. Neither direction is inferred from the other, which is what lets a
    finding mean "the printed string cannot work" rather than "these two
    representations differ".
    """
    indexes = spec_op_index()
    specs = load_specs_separately()
    registrations = parse_registrations()
    countable = module_state()["countable"]

    # Alias groups share a module; count each command once under the canonical
    # (first, non-alias) group name.
    canonical: dict[str, str] = {}
    for group, module in sorted(registrations.items()):
        canonical.setdefault(module, group)
    for group, module in parse_extensions():
        if group in registrations:
            canonical.setdefault(module, group)

    bad_examples, bad_skeletons = [], []
    for module, group in sorted(canonical.items()):
        if module not in countable:
            continue
        module_src = (COMMANDS_DIR / f"{module}.py").read_text()

        for cf in parse_module_facts(module, group):
            if not cf.urls:
                continue                      # hand-written, no rest_* call
            write = [u for u in cf.urls if u[0] != "GET"] or cf.urls
            method, npath = write[0]
            declaring = [(name, idx[(method, npath)])
                         for name, idx in indexes.items()
                         if (method, npath) in idx]
            if not declaring:
                continue                      # in no tracked spec
            per_spec = {name: (required_body_fields(op, specs[name]),
                               required_query_params(op, specs[name]))
                        for name, op in declaring}
            if len({(tuple(sorted(b)), tuple(sorted(q)))
                    for b, q in per_spec.values()}) > 1:
                continue                      # specs disagree — never guess
            spec_name, op = declaring[0]
            spec = specs[spec_name]
            req_body, req_query = per_spec[spec_name]

            # -- check 14: the --generate-json-body skeleton -----------------
            m = re.search(rf"_BODY_SKELETON_{re.escape(cf.node.name.upper())}"
                          r"\s*=\s*('.*?'|\".*?\")\n", module_src)
            schema = body_schema(op, spec) if m else None
            if m and schema:
                try:
                    skel = json.loads(ast.literal_eval(m.group(1)))
                except (ValueError, SyntaxError):
                    skel = None
                    # A skeleton that will not parse is a DEFECT, not a reason
                    # to look away — `--generate-json-body` prints it verbatim
                    # for the caller to edit and pass back, so malformed JSON
                    # is unusable. Silently skipping it is how a check reports
                    # a confident 0 over the very thing it exists to catch.
                    bad_skeletons.append({
                        "group": group, "command": cf.command,
                        "kind": "skeleton-not-parseable",
                        "json_path": "(whole body)",
                        "spec_type": "n/a", "rendered": m.group(1)[:120],
                        "spec": spec_name})
                if skel is not None:
                    for jpath, stype, rendered in skeleton_lies(skel, schema, spec):
                        bad_skeletons.append({
                            "group": group, "command": cf.command,
                            "kind": "nested-object-as-scalar",
                            "json_path": jpath, "spec_type": stype,
                            "rendered": json.dumps(rendered), "spec": spec_name})
                    if isinstance(skel, dict):
                        for f in req_body:
                            if f not in skel:
                                bad_skeletons.append({
                                    "group": group, "command": cf.command,
                                    "kind": "required-field-omitted",
                                    "json_path": f,
                                    "spec_type": field_shape(op, spec, f),
                                    "rendered": "(absent)", "spec": spec_name})

            # -- check 13: the printed Example line --------------------------
            # Only spec-REQUIRED fields are ever considered, so an optional
            # field with no flag is structurally incapable of firing this — the
            # negative control the reference detector used to prove the check
            # is not merely flagging any absent flag.
            if not cf.example or not (req_body or req_query) or cf.opaque_writes:
                continue
            tokens = cf.example_tokens()
            if tokens is None:
                continue
            # An example that reaches for --json-body is NOT exempt: the inline
            # payload must itself carry every required field.
            #
            # 2026-07-28: this used to `continue` on "--json-body" in tokens,
            # calling it "the escape hatch". That skip made the check blind to
            # exactly the population it was built to police — the generator fix
            # rewrote all 99 unrunnable examples to pass --json-body, so 121
            # examples took the exemption and the check read a confident 0 over
            # them. Planting the live anchor's defect back (dropping the
            # required `address` object from `location-settings create`) did not
            # fire it. Same shape as check 9's spec union and check 3's regex:
            # an exemption wider than the evidence justifying it.
            inline_body = None
            if "--json-body" in tokens:
                jb = re.search(r"--json-body\s+'(\{.*?\})'\s*$", cf.example)
                if not jb:
                    continue          # not an inline literal — nothing to judge
                try:
                    inline_body = json.loads(jb.group(1))
                except ValueError:
                    inline_body = None
                if not isinstance(inline_body, dict):
                    continue
            if inline_body is not None:
                missing = [f"{f} ({field_shape(op, spec, f)})"
                           for f in req_body if f not in inline_body]
            else:
                missing = [f"{f} ({field_shape(op, spec, f)})"
                           for f in req_body if f not in cf.body_from]
            missing += [f"{q} (query)" for q in req_query
                        if q not in cf.query_from and q.lower() not in AUTO_INJECT]
            if missing:
                bad_examples.append({
                    "group": group, "command": cf.command, "module": module,
                    "line": cf.lineno, "example": cf.example, "missing": missing,
                    "spec": spec_name, "operation": f"{method} {npath}",
                    "json_body": cf.has_json_body})

    bad_examples.sort(key=lambda f: (f["group"], f["command"]))
    bad_skeletons.sort(key=lambda f: (f["kind"], f["group"], f["command"],
                                      f["json_path"]))
    return bad_examples, bad_skeletons


# ---------------------------------------------------------- deliberate gaps

GAPS_DOC = REPO / "docs" / "arch" / "deliberate-gaps.md"


def write_gaps_doc(skipped_ops: dict, overrides: dict) -> None:
    """Emit docs/arch/deliberate-gaps.md so 'no CLI' is classifiable as
    deliberate vs drift without re-running the coherence audit."""
    text = gaps_doc_text(skipped_ops, overrides)
    GAPS_DOC.parent.mkdir(parents=True, exist_ok=True)   # docs/arch/ is gitignored: absent in a fresh clone
    GAPS_DOC.write_text(text)
    print(f"wrote {GAPS_DOC.relative_to(REPO)} ({len(skipped_ops)} ops)")


def gaps_doc_text(skipped_ops: dict, overrides: dict) -> str:
    """The text of docs/arch/deliberate-gaps.md (write_gaps_doc writes it).

    A tag-level skip has one reason for the whole tag. An `operation_overrides`
    skip or blocked op carries its own (load_spec_ops' third element), so it
    is printed beside the op, under `## <spec> — operation_overrides <kind>`.
    """
    by_spec_tag: dict[tuple[str, str], list[str]] = {}
    per_op = set()
    for (method, path), (spec, tag, *why) in sorted(skipped_ops.items()):
        line = f"`{method} {path}`"
        if why:
            per_op.add((spec, tag))
            line += f" — {why[0]}"
        by_spec_tag.setdefault((spec, tag), []).append(line)
    skip_tags, reasons = overrides["skip_tags"], overrides["skip_reasons"]

    def reason_for(spec: str, tag: str) -> str:
        if tag.endswith("[multipart upload]"):
            return "multipart file upload — the generator cannot render these (parse_tag skipped_uploads)"
        if tag.endswith("[ungeneratable]"):
            return "untagged operation — the generator iterates tags, so this op cannot generate (upstream spec bug)"
        for scope in (spec, "_global"):
            for pat in skip_tags.get(scope, []):
                if fnmatch.fnmatch(tag, pat):
                    return reasons.get((scope, pat)) or "see tools/field_overrides.yaml"
        return "see tools/field_overrides.yaml"

    lines = [
        "# Deliberate CLI Gaps (generated)",
        "",
        "Emitted by `tools/drift_check.py --write-gaps` — do NOT edit by hand.",
        "Spec operations with no CLI command **on purpose**, per `skip_tags` and",
        "`operation_overrides` (skip, blocked) in `tools/field_overrides.yaml`.",
        "Anything missing from the CLI and not listed here is drift (drift-gate",
        "check 1).",
        "",
    ]
    head = len(lines)
    total = 0
    for (spec, tag), ops in sorted(by_spec_tag.items()):
        total += len(ops)
        lines.append(f"## {spec} — {tag} ({len(ops)} ops)")
        if (spec, tag) not in per_op:
            lines.append(f"Reason: {reason_for(spec, tag)}")
        lines.extend(f"- {op}" for op in ops)
        lines.append("")
    if overrides["keep_endpoints"]:
        lines.append("## CLI-ahead endpoints kept deliberately (`keep_endpoints`)")
        lines.extend(f"- `{k}`" for k in overrides["keep_endpoints"])
        lines.append("")
    lines.insert(head, f"**{total} skipped operations across {len(by_spec_tag)} spec/tag pairs.**")
    lines.insert(head + 1, "")
    return "\n".join(lines)


# ----------------------------------------------------------------- check 15

#: Registries whose size is claimed in prose, and where the claim is made.
#: Each entry: (label, source file, registry variable, [(file, regex) claims]).
#: The regex must capture the claimed number in group 1.
#:
#: Round-3 finding F17 measured the state before this check existed: mappers were
#: claimed as 20 in two places and 26 in two others (26 correct); analyzers as 13,
#: 14 and 15 (15 correct); preflight checks as 7, 8, 9 and 8 — and **no source
#: anywhere claimed the real number, 10**. Per the project's Source of Truth
#: Precedence, `--help` outranks the docs, so an agent trusting it under-counted
#: the analysis coverage it was verifying.
_REGISTRY_CLAIMS: list[tuple[str, str, str, list[tuple[str, str]]]] = [
    (
        "transform mappers",
        "src/wxcli/migration/transform/engine.py",
        "MAPPER_ORDER",
        [
            ("src/wxcli/commands/cucm.py", r"Run (\d+) transform mappers"),
            ("src/wxcli/migration/transform/engine.py",
             r"Orchestrates all (\d+) transform mappers"),
            ("src/wxcli/migration/CLAUDE.md", r"Phase 05 — (\d+) mappers"),
        ],
    ),
    (
        "analyzers",
        "src/wxcli/migration/transform/analysis_pipeline.py",
        "ALL_ANALYZERS",
        [
            ("src/wxcli/commands/cucm.py", r"Run (\d+) analyzers"),
            ("src/wxcli/migration/transform/analysis_pipeline.py",
             r"runs all (\d+) analyzers"),
            ("src/wxcli/migration/CLAUDE.md", r"Phase 06 — (\d+) analyzers"),
        ],
    ),
]

#: The preflight check registry is a dict literal inside a method, not a
#: module-level assignment, so it needs its own extractor.
_PREFLIGHT_CLAIMS: list[tuple[str, str]] = [
    ("src/wxcli/migration/preflight/runner.py",
     r"Orchestrates all (\d+) preflight checks"),
    ("src/wxcli/migration/preflight/CLAUDE.md", r"## The (\d+) Checks"),
    ("src/wxcli/migration/preflight/CLAUDE.md", r"\| (\d+) check functions"),
    ("src/wxcli/migration/preflight/CLAUDE.md", r"run (\d+) checks as pure functions"),
    ("src/wxcli/migration/preflight/CLAUDE.md", r"Phase 10 — checks\.py \((\d+) preflight checks\)"),
    ("src/wxcli/migration/CLAUDE.md", r"checks\.py \((\d+) preflight checks\)"),
    (".claude/skills/cucm-migrate/SKILL.md", r"Preflight runs (\d+) checks"),
]


def _list_literal_len(path: Path, var: str) -> int | None:
    """Length of a module-level list assigned to ``var``, via ast. No import."""
    try:
        tree = ast.parse(path.read_text())
    except (OSError, SyntaxError):
        return None
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        else:
            continue
        for t in targets:
            if isinstance(t, ast.Name) and t.id == var:
                if isinstance(node.value, (ast.List, ast.Tuple, ast.Set)):
                    return len(node.value.elts)
    return None


def _preflight_check_count() -> int | None:
    """Number of entries in ``PreflightRunner.run``'s ``all_checks`` dict."""
    path = REPO / "src/wxcli/migration/preflight/runner.py"
    try:
        tree = ast.parse(path.read_text())
    except (OSError, SyntaxError):
        return None
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id == "all_checks":
                if isinstance(node.value, ast.Dict):
                    return len(node.value.keys)
    return None


def check_registry_counts() -> list[dict]:
    """Prose that claims a registry's size but disagrees with the registry.

    The count is derived from the registry by ``ast`` — reading the source, never
    importing it. Runtime derivation was considered and rejected: the CLI mounts
    groups lazily (870ms -> 108ms startup, see docs/architecture/cli-surface-decisions.md), and importing
    the transform stack just to render a docstring would give that back. A gate
    check also covers the claims a runtime value cannot reach at all — the ones
    in CLAUDE.md and SKILL.md.
    """
    findings: list[dict] = []

    def _check(label: str, actual: int | None, claims: list[tuple[str, str]]) -> None:
        if actual is None:
            findings.append({
                "kind": "unreadable_registry",
                "label": label,
                "where": "-",
                "claimed": "-",
                "actual": "-",
                "detail": f"could not derive the {label} count from its registry",
            })
            return
        for rel, pattern in claims:
            p = REPO / rel
            if not p.exists():
                continue
            text = p.read_text()
            for m in re.finditer(pattern, text):
                claimed = int(m.group(1))
                if claimed != actual:
                    line = text[:m.start()].count("\n") + 1
                    findings.append({
                        "kind": "count_mismatch",
                        "label": label,
                        "where": f"{rel}:{line}",
                        "claimed": claimed,
                        "actual": actual,
                        "detail": (
                            f"claims {claimed} {label}, registry has {actual} "
                            f"— fix the prose or the registry"
                        ),
                    })

    for label, src, var, claims in _REGISTRY_CLAIMS:
        _check(label, _list_literal_len(REPO / src, var), claims)
    _check("preflight checks", _preflight_check_count(), _PREFLIGHT_CLAIMS)

    return findings


def check_inert_overrides() -> tuple[list, list]:
    """Override configuration in field_overrides.yaml that cannot apply.

    Two kinds, both of which parse, pass every existing test, and do nothing:

      * TAG-keyed — a top-level tag block, a `tag_overrides` entry or a
        `cli_name_overrides` entry naming a tag no spec on disk generates. Six
        blocks were inert this way until 2026-07-29, plus a table_columns block
        and a name mapping keyed on `Features: Customer Experience Essentials`
        after upstream renamed the tag, and four keyed on CLI GROUP names
        (`fs-flows`) instead of tags.
      * COMMAND-keyed — a per-command key inside a resolved tag block naming a
        command that tag does not render (`table_columns: {list-calls: ...}` in a
        group whose commands are list-calls-members / list-calls-me). The
        generator refuses these outright; this re-checks them from the gate, so
        the finding does not depend on somebody running a regen.

    Deliberately NOT flagged: `tag_merge` sources and `tag_op_excludes` keys. Both
    are "if this tag is present, correct it" — an absent tag makes them a no-op by
    design, and gating them would fight a legitimately defensive pattern. What
    bites is config that is supposed to change a name or a column TODAY.

    `inert_tag_ack` declares the exceptions (one today: the AI Assistant tag,
    removed upstream, whose name mapping is kept on purpose). Every ack is
    re-validated: an acked tag that resolves again is returned as a stale ack and
    fails, so the list cannot decay into an allowlist.

    Resolution is the GENERATOR's, imported rather than reimplemented — tags come
    from the same merge/skip pipeline and commands from the same parse_tag plus
    apply_endpoint_overrides, keyed on the same COMMAND_KEYED_OVERRIDES. A second
    copy of that logic here is how a check ends up disagreeing with the thing it
    is checking.

    Specs are read from DISK, not from git — unlike the rest of this file. A
    per-spec section keyed on a spec that is absent from disk is out of scope
    rather than inert, so its tags do not read as defects just because the
    spec is not present.
    """
    import yaml   # load_overrides()'s hand-rolled parser stays for the other
                  # checks; this one needs three levels of nesting and a folded
                  # scalar (command_help_notes), which a line parser reads wrong.
                  #
                  # This used to claim yaml "cannot be missing where this runs,
                  # since it is a hard runtime dependency in pyproject". That was
                  # false: CI's drift-gate job installed nothing on purpose, so
                  # the gate crashed with ModuleNotFoundError before check 1 and
                  # reported NOTHING while looking like an ordinary red build.
                  # The job now installs pyyaml explicitly — if you move this
                  # import or add another dependency, update that job too.
    try:
        from tools import generate_commands as gc
        from tools.openapi_parser import get_tags, load_spec, parse_tag
        from tools.postman_parser import apply_endpoint_overrides
    except ImportError:  # pragma: no cover — runnable as a bare script
        import generate_commands as gc
        from openapi_parser import get_tags, load_spec, parse_tag
        from postman_parser import apply_endpoint_overrides

    ovr = yaml.safe_load(OVERRIDES.read_text()) or {}
    acks = ovr.get("inert_tag_ack") or {}
    on_disk = sorted(p.name for p in SPECS_DIR.glob("*.json"))

    specs, generated = {}, {}
    for name in on_disk:
        spec = load_spec(str(SPECS_DIR / name))
        merge = gc.resolve_tag_merge(ovr.get("tag_merge"), name)
        if merge:
            gc.merge_tags(spec, merge)
        skip = gc.resolve_skip_patterns(ovr.get("skip_tags"), name)
        specs[name] = spec
        generated[name] = {t for t in get_tags(spec)
                           if not gc.should_skip_tag(t, skip)}
    everywhere = set().union(*generated.values()) if generated else set()

    top_blocks = {k: v for k, v in ovr.items()
                  if k not in gc.KNOWN_GLOBAL_KEYS and not k.startswith("_")
                  and isinstance(v, dict)}
    findings = []

    def resolves(spec_key: str, tag: str) -> bool | None:
        """True/False, or None when the spec is not on disk (out of scope)."""
        if spec_key == "_global":
            return tag in everywhere
        if spec_key not in generated:
            return None
        return tag in generated[spec_key]

    for tag, block in sorted(top_blocks.items()):
        if tag not in everywhere:
            findings.append({"kind": "tag", "where": "top-level block",
                             "spec": "*", "tag": tag,
                             "detail": f"keys={', '.join(sorted(block))}"})
    for family in ("tag_overrides", "cli_name_overrides"):
        for spec_key, tags in sorted((ovr.get(family) or {}).items()):
            for tag, val in sorted((tags or {}).items()):
                if resolves(spec_key, tag) is False:
                    detail = (f"keys={', '.join(sorted(val))}"
                              if isinstance(val, dict) else f"-> {val!r}")
                    findings.append({"kind": "tag", "where": family,
                                     "spec": spec_key, "tag": tag,
                                     "detail": detail})

    # The shallow-merge clash the generator also refuses: a family declared in
    # both forms for one tag, where tag_overrides wins and the top-level copy is
    # dropped whole — the original defect, one level down.
    for spec_key, tags in sorted((ovr.get("tag_overrides") or {}).items()):
        for tag, block in sorted((tags or {}).items()):
            clash = sorted(set(top_blocks.get(tag) or {}) & set(block or {}))
            if clash:
                findings.append({"kind": "clash", "where": "tag_overrides",
                                 "spec": spec_key, "tag": tag,
                                 "detail": f"declared twice: {', '.join(clash)}"})

    def parse(tag: str, spec: dict, excludes: dict, op_ovr: dict) -> list:
        # multipart_ops exactly as generate_tag passes them: an upload with a
        # `multipart` override renders, so it is neither inert nor nameless.
        endpoints, _ = parse_tag(
            tag, spec,
            omit_query_params=list(ovr.get("omit_query_params", [])),
            auto_inject_params=set(ovr.get("auto_inject_from_config", ["orgId"])),
            seen_operation_ids=set(), exclude_paths=excludes.get(tag),
            multipart_ops={k for k, v in op_ovr.items() if v.get("multipart")})
        return endpoints

    # Operation-keyed: an `operation_overrides` entry on an operation no tag
    # renders (Plan 2 Task 8 review, Minor 1). The resolver checks a key
    # against the SPEC, so an op whose tag is skipped, whose path is excluded,
    # or that parse_tag drops as a multipart upload passes the generator and
    # does nothing. A `skip` there is inert too: the op would not have rendered
    # anyway. A key the resolver refuses is reported, never raised. `_all`
    # applies to every operation and is never inert.
    raw_ops = ovr.get("operation_overrides") or {}
    op_resolved: dict[str, dict] = {}
    for name in on_disk:
        block = raw_ops.get(name) if isinstance(raw_ops, dict) else raw_ops
        if not block:
            continue
        try:
            op_resolved[name] = gc.resolve_operation_overrides(raw_ops, specs[name], name)
        except gc.OperationOverrideError as e:
            findings.append({"kind": "operation", "where": "operation_overrides",
                             "spec": name, "tag": "(unresolved)", "detail": str(e)})
            continue
        excludes = gc.resolve_tag_op_excludes(ovr.get("tag_op_excludes"), name)
        rendered = {(ep.method, ep.url_path)
                    for tag in sorted(generated[name])
                    for ep in parse(tag, specs[name], excludes, op_resolved[name])}
        by_op_id = {op.get("operationId"): (m.upper(), p)
                    for p, path_obj in specs[name].get("paths", {}).items()
                    for m, op in (path_obj or {}).items()
                    if isinstance(op, dict) and op.get("operationId")}
        for key in block:
            if key == "_all":
                continue
            m = gc._OP_KEY_RE.match(str(key))
            method, path = m.groups() if m else by_op_id[key]
            if (method, gc._path_to_url_path(path)) not in rendered:
                findings.append({"kind": "operation", "where": "operation_overrides",
                                 "spec": name, "tag": key,
                                 "detail": f"{method} {path} is not rendered by any tag"})

    # Command-keyed keys, per (spec, tag) that actually resolves. Names are
    # derived from the spec without its skipped operations, as the generator
    # derives them (_spec_without_skipped): a skipped op can hold a bare name.
    raw_tag_ovr = ovr.get("tag_overrides") or {}
    for name in on_disk:
        excludes = gc.resolve_tag_op_excludes(ovr.get("tag_op_excludes"), name)
        named_spec = gc._spec_without_skipped(specs[name], op_resolved.get(name, {}))
        for tag in sorted(generated[name]):
            block = dict(top_blocks.get(tag) or {})
            block.update((raw_tag_ovr.get("_global") or {}).get(tag, {}))
            block.update((raw_tag_ovr.get(name) or {}).get(tag, {}))
            if not any(f in block for f in gc.COMMAND_KEYED_OVERRIDES):
                continue
            endpoints = parse(tag, named_spec, excludes, op_resolved.get(name, {}))
            for ep in endpoints:
                apply_endpoint_overrides(ep, block)
            claimed = {ep.command_name for ep in endpoints}
            for family in gc.COMMAND_KEYED_OVERRIDES:
                entry = block.get(family)
                if not isinstance(entry, dict):
                    continue
                for cmd in sorted(k for k in entry if k not in claimed):
                    findings.append({"kind": "command", "where": family,
                                     "spec": name, "tag": tag,
                                     "detail": f"no command {cmd!r} in this tag"})

    acked_tags = {f["tag"] for f in findings if f["kind"] == "tag"} & set(acks)
    findings = [f for f in findings
                if not (f["kind"] == "tag" and f["tag"] in acks)]
    stale = [{"tag": t, "reason": " ".join(str(acks[t]).split())[:120]}
             for t in sorted(set(acks) - acked_tags)]
    return findings, stale


# ------------------------------------------- shared helpers for checks 23-33
#
# Checks 23-32 each compare a rendered command block (what the CLI sends) with
# the spec operation it renders (what the API declares); check 33 compares a
# block with its own options and the runtime in src/wxcli/auth.py. These helpers are the
# single reader for both sides. Contract: they NEVER raise on odd input — a
# missing response, a non-dict schema, an unreadable module or spec is
# returned as empty/None and the consuming check skips it (and counts it).

class CommandBlock(NamedTuple):
    module: str    # module stem, e.g. "cc_flow"
    group: str     # module.replace("_", "-") — NOT alias-resolved
    command: str   # from @app.command("…")
    method: str    # GET/POST/PUT/PATCH/DELETE; page walkers count as GET
    npath: str     # normalize_path() of the url with URL_BASES stripped
    text: str      # the whole block, decorator through the next decorator


class SpecOp(NamedTuple):
    spec_file: str  # e.g. "webex-contact-center.json"
    path: str       # raw spec path, un-normalized
    method: str     # upper-case
    op: dict
    spec: dict      # the whole (overlay-merged) spec, for $ref resolution


_BLOCK_URL = re.compile(r'(?<![\w.])url = f?"([^"]+)"')


def _strip_url_base(url: str) -> str:
    """`url` with the first matching URL_BASES prefix removed (un-normalized)."""
    for base in URL_BASES:
        if url.startswith(base):
            return url[len(base):]
    return url


_BLOCK_NAME =re.compile(r'@app\.command\("([^"]+)"')
# rest_* names the method (rest_post_multipart is a POST); the four page
# walkers in src/wxcli/auth.py (follow_pagination, follow_page_param,
# fetch_from_offset, follow_scim) all issue GET. Read, never imported.
_BLOCK_CALL = re.compile(
    r"\.(rest_(get|post|put|patch|delete)(?:_multipart)?|follow_pagination|follow_page_param"
    r"|fetch_from_offset|follow_scim)\(")


# What the two readers below could NOT parse on their most recent call, so a
# consuming check can print it beside its count instead of reporting a quiet 0:
#   "modules" — module stems that could not be read (iter_command_blocks)
#   "blocks"  — "module command" blocks naming a URL or a call but not both,
#               i.e. a render style the parser no longer recognises
#               (iter_command_blocks; a URL-less hidden alias is NOT counted)
#   "specs"   — spec files unreadable / not an object / no `paths` dict
#               (spec_ops_by_key)
# Each reader resets only its own keys. Read: `len(HELPER_SKIPS["blocks"])`.
HELPER_SKIPS: dict[str, list[str]] = {"modules": [], "blocks": [], "specs": []}


def iter_command_blocks(commands_dir: Path = COMMANDS_DIR) -> list[CommandBlock]:
    """Every command block in every non-`_` module that names a URL.

    Splits on `\\n(?=@app\\.command)` exactly as check 16 does, so a stacked
    hidden-alias decorator becomes its own URL-less block and is dropped — one
    block per command. Blocks with no URL, no command name, or no recognisable
    rest_*/walker call are dropped: there is nothing to compare them against.
    Unreadable modules and half-parsed blocks are named in HELPER_SKIPS.
    """
    blocks: list[CommandBlock] = []
    HELPER_SKIPS["modules"] = skipped_modules = []
    HELPER_SKIPS["blocks"] = skipped_blocks = []
    try:
        modules = sorted(Path(commands_dir).glob("*.py"))
    except OSError:
        return blocks
    for mod in modules:
        if mod.stem.startswith("_"):
            continue
        try:
            source = mod.read_text()
        except (OSError, UnicodeDecodeError):
            skipped_modules.append(mod.stem)
            continue
        for text in re.split(r"\n(?=@app\.command)", source):
            named = _BLOCK_NAME.search(text)
            url = _BLOCK_URL.search(text)
            call = _BLOCK_CALL.search(text)
            if not (named and url and call):
                if named and (url or call):
                    skipped_blocks.append(f"{mod.stem} {named.group(1)}")
                continue
            path = _strip_url_base(url.group(1))
            method = (call.group(2) or "get").upper()
            blocks.append(CommandBlock(
                module=mod.stem, group=mod.stem.replace("_", "-"),
                command=named.group(1), method=method,
                npath=normalize_path(path), text=text))
    return blocks


_SPEC_OPS_CACHE: dict[tuple, tuple[dict, list[str]]] = {}


def spec_ops_by_key(specs_dir: Path = SPECS_DIR) -> dict[tuple[str, str], list[SpecOp]]:
    """{(METHOD, normalized path): [SpecOp, …]} over every `webex-*.json`.

    Globbed from disk like check 16, and kept per declaring spec — never
    pooled — so a path two specs describe differently yields two entries and
    the consumer decides. The overlay `<specs_dir>/overlays/<stem>.overlay.json`
    is merged when present (additive, as the generator does), so a command
    rendered from an overlay operation is not mistaken for one with no spec op.
    An unreadable or non-object spec is skipped and named in
    HELPER_SKIPS["specs"]. Cached on the files' mtimes
    and sizes; callers must not mutate the result.
    """
    specs_dir = Path(specs_dir)
    try:
        files = sorted(specs_dir.glob("webex-*.json"))
        stamp = tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size)
                      for f in files + sorted(
                          (specs_dir / "overlays").glob("*.overlay.json")))
    except OSError:
        HELPER_SKIPS["specs"] = []
        return {}
    cached = _SPEC_OPS_CACHE.get(stamp)
    if cached is not None:
        HELPER_SKIPS["specs"] = list(cached[1])
        return cached[0]
    index: dict[tuple[str, str], list[SpecOp]] = {}
    skipped: list[str] = []
    for spec_file in files:
        try:
            spec = json.loads(spec_file.read_text())
        except (OSError, UnicodeDecodeError, ValueError):
            skipped.append(spec_file.name)
            continue
        if not isinstance(spec, dict):
            skipped.append(spec_file.name)
            continue
        overlay_file = specs_dir / "overlays" / f"{spec_file.stem}.overlay.json"
        try:
            overlay = (json.loads(overlay_file.read_text())
                       if overlay_file.exists() else {})
        except (OSError, UnicodeDecodeError, ValueError):
            overlay = {}
        if isinstance(overlay, dict) and isinstance(overlay.get("paths", {}), dict):
            try:
                merge_overlay(spec, overlay)
            except (AttributeError, TypeError):
                pass
        paths = spec.get("paths")
        if not isinstance(paths, dict):
            skipped.append(spec_file.name)
            continue
        for path, methods in paths.items():
            if not isinstance(methods, dict):
                continue
            for method, op in methods.items():
                if method.lower() not in HTTP_METHODS or not isinstance(op, dict):
                    continue
                index.setdefault((method.upper(), normalize_path(path)), []).append(
                    SpecOp(spec_file=spec_file.name, path=path,
                           method=method.upper(), op=op, spec=spec))
    _SPEC_OPS_CACHE.clear()   # one live snapshot; a rewritten spec invalidates
    _SPEC_OPS_CACHE[stamp] = (index, skipped)
    HELPER_SKIPS["specs"] = list(skipped)
    return index


# {id(spec): (spec, {id(op): path item})}. The spec itself is held so its id
# cannot be recycled while the entry lives.
_PATH_ITEM_CACHE: dict[int, tuple[dict, dict[int, dict]]] = {}


def _path_item_of(op: dict, spec: dict) -> dict:
    """The path item that declares `op` (by identity), or {}."""
    entry = _PATH_ITEM_CACHE.get(id(spec))
    if entry is None or entry[0] is not spec:
        found: dict[int, dict] = {}
        paths = spec.get("paths")
        for item in (paths.values() if isinstance(paths, dict) else ()):
            if not isinstance(item, dict):
                continue
            for method, candidate in item.items():
                if (isinstance(method, str) and method.lower() in HTTP_METHODS
                        and isinstance(candidate, dict)):
                    found[id(candidate)] = item
        entry = (spec, found)
        _PATH_ITEM_CACHE[id(spec)] = entry
    return entry[1].get(id(op), {})


def _resolve_ref(spec: dict, node, depth: int = 0):
    """Follow a `$ref` chain (bounded); non-dict or dangling -> {}."""
    while isinstance(node, dict) and isinstance(node.get("$ref"), str):
        if depth > 8:
            return {}
        node = _ref(spec, node)
        depth += 1
    return node if isinstance(node, dict) else {}


def _query_params(op: dict, spec: dict) -> dict[str, dict]:
    """{name: schema} for every `in: query` parameter on `op`, path-level ones
    included; the first declaration of a name wins (operation before path
    item). The schema is the parameter's `schema`, or the parameter itself
    when it has none.

    `$ref`'d parameters are resolved; a dangling ref or a non-dict entry is
    ignored. Path-level parameters are found by locating `op` (by identity) in
    `spec["paths"]`, so pass the op object a SpecOp carries, not a copy.
    """
    if not isinstance(op, dict) or not isinstance(spec, dict):
        return {}
    params = []
    for holder in (op, _path_item_of(op, spec)):
        declared = holder.get("parameters")
        if isinstance(declared, list):
            params += declared
    out: dict[str, dict] = {}
    for p in params:
        p = _resolve_ref(spec, p)
        name = p.get("name")
        if p.get("in") == "query" and isinstance(name, str):
            out.setdefault(name, p.get("schema", p))
    return out


def query_param_names(op: dict, spec: dict) -> set[str]:
    """Names of every `in: query` parameter on `op`, path-level ones included
    (see `_query_params`)."""
    return set(_query_params(op, spec))


# springfox renders a Scala collection as an object whose only properties are
# two of its methods, `empty` and `traversableAgain`; the wire is a JSON array
# (Plan 2 Task 14: 11 such schemas in specs/webex-cc-flow-store.json, e.g.
# SeqProject; bare lists live in docs/plans/eval/goldens/projects.txt (local-only) and
# versions.txt). Without this, check 27 fails the three page-walking lists.
_SCALA_SEQ_PLACEHOLDER = frozenset({"empty", "traversableAgain"})


def _is_array_schema(schema: dict) -> bool:
    t = schema.get("type")
    if t == "array" or (isinstance(t, list) and "array" in t):
        return True
    props = schema.get("properties")
    return isinstance(props, dict) and set(props) == _SCALA_SEQ_PLACEHOLDER


def _is_array_prop(spec: dict, node, depth: int = 0) -> bool:
    """A property that is an array — directly, via `$ref`, or composed:
    `allOf`/`oneOf`/`anyOf` with any member that resolves to an array."""
    node = _resolve_ref(spec, node)
    if depth > 8 or not node:
        return False
    if _is_array_schema(node):
        return True
    for key in ("allOf", "oneOf", "anyOf"):
        members = node.get(key)
        if isinstance(members, list) and any(
                _is_array_prop(spec, m, depth + 1) for m in members):
            return True
    return False


def _object_props(spec: dict, schema, depth: int = 0) -> dict:
    """Top-level properties of a schema, `$ref` and `allOf` resolved."""
    schema = _resolve_ref(spec, schema)
    if depth > 8 or not schema:
        return {}
    props: dict = {}
    parts = schema.get("allOf")
    for part in parts if isinstance(parts, list) else ():
        props.update(_object_props(spec, part, depth + 1))
    own = schema.get("properties")
    if isinstance(own, dict):
        props.update(own)
    return props


def _response_200_content(op: dict, spec: dict) -> dict | None:
    """The `content` map of `op`'s 200 response (`$ref` on the response
    resolved), or None when there is no op/spec, no 200 or no content."""
    if not isinstance(op, dict) or not isinstance(spec, dict):
        return None
    responses = op.get("responses")
    if not isinstance(responses, dict):
        return None
    resp = _resolve_ref(spec, responses.get("200", responses.get(200)))
    content = resp.get("content")
    return content if isinstance(content, dict) else None


def response_array_props(op: dict, spec: dict) -> set[str] | None:
    """Array-typed top-level properties of `op`'s 200 response.

    Reads EVERY media type, `*/*` included — the seven CC bulk exports declare
    only `*/*`, and a JSON-only reader saw nothing there (2026-10-13). `$ref`
    (on the response, the schema and each property) and `allOf` are resolved.
    Returns None when any media type's schema is itself an array (a bare list:
    there is no key to extract), and an empty set when there is no 200, no
    content or no usable schema.
    """
    content = _response_200_content(op, spec)
    if content is None:
        return set()
    found: set[str] = set()
    for media in content.values():
        if not isinstance(media, dict):
            continue
        schema = _resolve_ref(spec, media.get("schema"))
        if not schema:
            continue
        if _is_array_schema(schema):
            return None
        for name, prop in _object_props(spec, schema).items():
            if _is_array_prop(spec, prop):
                found.add(name)
    return found


_LIST_EXTRACTOR = re.compile(r'result\.get\("([^"]+)",\s*result\.get\("data"')


def list_extractor_key(block_text: str) -> str | None:
    """The key a list command extracts: `result.get("<key>", result.get("data", …))`."""
    m = _LIST_EXTRACTOR.search(block_text or "")
    return m.group(1) if m else None


_OPTION_DECL = re.compile(r"\b(\w+)\s*:\s*[^=\n]+?=\s*typer\.Option\(")
_FLAG_LITERAL = re.compile(r'"(--[A-Za-z0-9][\w-]*)"')
_PARAM_ASSIGN = re.compile(r'\bparams\["([^"]+)"\]\s*=\s*(?:str\(\s*)?(\w+)\b')


def _call_args(text: str, start: int) -> str:
    """Text of a call's arguments from `start` (just past its `(`) to the
    matching `)`, string-aware. Unbalanced -> the rest of the text."""
    depth, i, quote = 1, start, None
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return text[start:i]
        i += 1
    return text[start:]


def flag_query_map(block_text: str) -> dict[str, str]:
    """{"--flag": query-param name} for options that feed `params[…]`.

    Joins `var: T = typer.Option(…, "--flag", …)` (multi-line calls included)
    with `params["name"] = var` / `params["name"] = str(var)`. An option that
    never reaches `params`, or a param fed by anything but an option variable,
    is omitted.
    """
    text = block_text or ""
    var_flag: dict[str, str] = {}
    for m in _OPTION_DECL.finditer(text):
        args = _call_args(text, m.end())
        flag = _FLAG_LITERAL.search(args) if isinstance(args, str) else None
        if flag:
            var_flag.setdefault(m.group(1), flag.group(1))
    out: dict[str, str] = {}
    for m in _PARAM_ASSIGN.finditer(text):
        flag = var_flag.get(m.group(2))
        if flag:
            out.setdefault(flag, m.group(1))
    return out


# Paging totals a Webex response uses to say "there is more than this page".
# Same four spellings src/wxcli/auth.py's _body_says_more reads at runtime, so
# the static check and the runtime warning agree on what a total looks like.
PAGING_TOTALS = frozenset({"totalResources", "totalRecords",
                           "totalResults", "total"})


def _schema_props(node, spec: dict, depth: int = 0) -> set[str]:
    """Top-level property names of a (possibly $ref'd) schema."""
    if depth > 4 or not isinstance(node, dict):
        return set()
    ref = node.get("$ref")
    if ref:
        target = spec.get("components", {}).get("schemas", {}).get(
            ref.rsplit("/", 1)[-1], {})
        return _schema_props(target, spec, depth + 1)
    return set(node.get("properties") or {})


def check_undeclared_paging(acks: dict | None = None,
                            commands_dir: Path = COMMANDS_DIR,
                            specs_dir: Path = SPECS_DIR) -> tuple[list, list]:
    """A list command whose `--all` is inert on an endpoint that pages anyway.

    `--all` ships on every list command, but which of three fetch branches it
    gets is decided entirely by what the SPEC declares — `_pagination_style`
    reads paging query parameters and a `Link` response header, nothing else.
    An endpoint that really pages, described by a spec declaring neither,
    renders into the non-paginating branch where `--all` is accepted and does
    nothing. Flag exists, flag does not work; the command exits 0 with page one.

    The signal this check adds is the spec's own 200 SCHEMA: a response that
    declares a paging total (`totalResources` / `totalRecords` / `totalResults`
    / `total`) is a response that expects to be paged, whatever its parameter
    list says. Those are the same four keys `_body_says_more` reads at runtime,
    so a hit here is an endpoint the CLI will WARN about on stderr while
    offering no flag that fixes it.

    The oracle is the RENDERED command, not the spec — a module on disk whose
    fetch block calls `rest_get` with no `all_pages` branch is the inert case by
    construction, so a generator change that starts honouring the schema
    silently retires findings instead of leaving them to rot.

    `/count`-terminating paths are excluded, and that exclusion is measured, not
    defensive: 5 of the 7 raw hits are `.../availableMembers/count`, where
    `totalCount` IS the answer the endpoint exists to return. `totalCount` is
    deliberately absent from PAGING_TOTALS for the same reason.

    Acked per operation in `undeclared_paging_ack`, re-validated every run: an
    ack whose operation no longer qualifies — spec fixed, command regenerated
    onto a walking branch, endpoint gone — is returned as stale and fails, so
    the list cannot decay into an allowlist.

    Specs are globbed from DISK, which for most of this file would make the
    result non-reproducible from a clone if an untracked spec sat in specs/.
    None should: the one that did (webex-flow-store.json) was retired with its
    fs-* groups on 2026-10-13 (ADR-11), and a stray copy now fails every regen
    via command_renderer.SPEC_PRODUCT. If an untracked spec is ever sanctioned
    again, filter the specs here to tracked ones.
    """
    if acks is None:
        import yaml   # hard runtime dependency of wxcli itself — see check 15
        acks = (yaml.safe_load(OVERRIDES.read_text())
                or {}).get("undeclared_paging_ack") or {}
    inert: dict[tuple[str, str], list[str]] = {}
    for mod in sorted(commands_dir.glob("*.py")):
        if mod.stem.startswith("_"):
            continue
        for block in re.split(r"\n(?=@app\.command)", mod.read_text()):
            if 'all_pages: bool = typer.Option(False, "--all"' not in block:
                continue
            if "if all_pages:" in block or "and not all_pages:" in block:
                continue  # --all reaches a walker on this command
            named = re.search(r'@app\.command\("([^"]+)"', block)
            url = re.search(r'url = f?"([^"]+)"', block)
            if not (named and url):
                continue
            path = url.group(1)
            for base in URL_BASES:
                if path.startswith(base):
                    path = path[len(base):]
                    break
            inert.setdefault(("GET", normalize_path(path)), []).append(
                f"{mod.stem.replace('_', '-')} {named.group(1)}")

    findings = []
    for spec_file in sorted(specs_dir.glob("webex-*.json")):
        spec = json.loads(spec_file.read_text())
        for path, methods in (spec.get("paths") or {}).items():
            op = (methods or {}).get("get")
            if not isinstance(op, dict):
                continue
            if normalize_path(path).rstrip("/").rsplit("/", 1)[-1] == "count":
                continue
            key = ("GET", normalize_path(path))
            if key not in inert:
                continue
            resp = ((op.get("responses") or {}).get("200") or {})
            schema = ((resp.get("content") or {}).get(
                "application/json") or {}).get("schema") or {}
            declared = _schema_props(schema, spec) & PAGING_TOTALS
            if not declared:
                continue
            findings.append({
                "op": f"GET {key[1]}",
                "commands": sorted(set(inert[key])),
                "spec": spec_file.name,
                "declares": sorted(declared),
            })

    seen = {f["op"] for f in findings}
    findings = [f for f in findings if f["op"] not in acks]
    stale = [{"op": op, "reason": " ".join(str(acks[op]).split())[:140]}
             for op in sorted(set(acks) - seen)]
    return findings, stale


# ----------------------------------------------------------------- check 23

# What checks 23-33 looked at on their most recent call, keyed by check number,
# so main() can print "(examined N …)" beside a count and a vacuous 0 shows up
# in the unattended log: {"23": {"examined": N, "skipped": K}}.
CHECK_EXAMINED: dict[str, dict[str, int]] = {}


def record_examined(check: str, findings: list[dict], examined: int,
                    skipped: int, noun: str) -> list[dict]:
    """Record what check `check` examined; return `findings`, plus a gated
    blind-run finding when it examined nothing.

    Shared by checks 23-33. A check over zero items reports a confident 0 —
    indistinguishable from a clean tree — so a zero-examined run FAILS with a
    single `{"check", "error"}` finding instead (main() prints it as BLIND).
    `skipped` should include the HELPER_SKIPS entries the check's readers set.
    """
    CHECK_EXAMINED[check] = {"examined": examined, "skipped": skipped}
    if examined == 0:
        return list(findings) + [{
            "check": check,
            "error": f"examined 0 {noun} — helpers blind? (skipped {skipped})"}]
    return findings


def helper_skip_count(*keys: str) -> int:
    """What the shared readers could not parse on their last call, summed over
    the HELPER_SKIPS keys a check actually used (default: all three)."""
    keys = keys or ("modules", "blocks", "specs")
    return sum(len(HELPER_SKIPS.get(k) or ()) for k in keys)


# How main() prints each of checks 23-33: {"NN": (label, noun, formatter)}.
# The formatter renders ONE ordinary finding; print_check_findings renders the
# blind-run finding itself, so a formatter never sees a dict without its keys.
CHECK_PRINT: dict[str, tuple[str, str, Callable[[dict], str]]] = {}


def print_check_findings(check: str, findings: list[dict], limit: int = 20,
                         note: str = "", heading: str = "") -> None:
    """Print a check-23+ result: `[NN] <label>: N   (examined M <noun>, skipped
    K)`, then `note` when given (check 30's unparseable count), up to `limit`
    detail lines, then `... and N more (--json for all)`. `heading` replaces
    `[NN]` for a check printed in halves (check 34: keys 34i/34ii, both `[34]`).

    Never raises — the gate runs unattended, and a crash here exits 2:
      * a record_examined blind finding (`{"check", "error"}`) prints as
        `BLIND  <error>` without reaching the check's formatter;
      * a formatter that raises on an odd finding prints `FORMAT-ERROR  <repr>`
        (prefixed so it stays visible in an unattended log);
      * an unregistered check or one with no CHECK_EXAMINED entry prints
        generic text and zeros.
    """
    label, noun, fmt = CHECK_PRINT.get(check, (f"check {check}", "items", repr))
    stats = CHECK_EXAMINED.get(check) or {}
    print(f"{heading or f'[{check}]'} {label}: {len(findings)}"
          f"   (examined {stats.get('examined', 0)} {noun}, "
          f"skipped {stats.get('skipped', 0)})"
          + (f"   {note}" if note else ""))
    for f in findings[:limit]:
        if (isinstance(f, dict) and f.get("check") == check
                and "error" in f):   # record_examined's blind finding
            print(f"      BLIND  {f['error']}")
            continue
        try:
            line = fmt(f)
        except Exception:   # noqa: BLE001 — a print must never fail the gate
            line = f"FORMAT-ERROR  {f!r}"
        print(f"      {line}")
    if len(findings) > limit:
        print(f"      ... and {len(findings) - limit} more (--json for all)")

# The names an endpoint can declare for each window concept. `size` is a page
# size only beside `page`, and `count` only beside `startIndex` — alone each is
# too generic a word (openapi_parser._page_size_param says the same of `size`).
_OFFSET_NAMES = frozenset({"offset", "start", "startIndex", "page"})
_SIZE_NAMES = frozenset({"limit", "max", "pageSize"})


def _declared_window_names(flag: str, declared: set[str]) -> set[str]:
    if flag == "--offset":
        names = set(declared & _OFFSET_NAMES)
        # A page-style size alone still declares a page scheme: /v1/tasks
        # declares only `pageSize` and pages by `page` live (2026-10-13), so a
        # record offset sent as `start` there is inert.
        if "pageSize" in declared:
            names.add("pageSize")
        if "size" in declared and "page" in declared:
            names.add("size")
        return names
    names = set(declared & _SIZE_NAMES)
    if "size" in declared and "page" in declared:
        names.add("size")
    if "count" in declared and "startIndex" in declared:
        names.add("count")
    return names


def check_inert_window_flags(commands_dir: Path = COMMANDS_DIR,
                             specs_dir: Path = SPECS_DIR) -> list[dict]:
    """A list command's `--offset`/`--limit` sent under a name the endpoint does not read.

    Every generated list command carries both flags; the renderer used to send
    them as `max`/`start` regardless, so on the 105 Contact Center page-numbered
    endpoints (which read `page`/`pageSize`) both were ignored and the command
    exited 0 with page 0 (`cc-queue list --limit 2` -> `?max=2` -> 17 rows,
    live 2026-10-13). Flag exists, flag does not work.

    For each GET block carrying either flag, the query param the flag's value
    is written into (`params["X"] = offset|limit`, via flag_query_map) is
    compared with the spec op's declared query params. A finding needs all of:
      * the endpoint DECLARES a name for the concept — an offset/page name for
        `--offset`, a page-size name for `--limit` (see _declared_window_names);
      * no write of the flag's variable reaches a declared param;
      * for `--offset`, the block does not call `fetch_from_offset(` — the
        runtime translation of a record offset onto a page number.
    An endpoint declaring no such name is out of scope by construction: the
    spec gives the CLI nothing to translate to, and whether an undeclared
    `start` is honoured there (the 42 Link-cursor lists declaring only `max`)
    cannot be decided statically. That is a measured tightening, not an ack.

    A path several specs declare counts as declared if ANY of them declares the
    name (under-report rather than fail a correct command, as check 9 does).
    Blocks with no matching spec op (hand-written, CLI-ahead) are skipped and
    counted in CHECK_EXAMINED["23"]["skipped"].
    """
    findings: list[dict] = []
    examined = skipped = 0
    blocks = iter_command_blocks(commands_dir)
    index = spec_ops_by_key(specs_dir)
    for block in blocks:
        if block.method != "GET" or not (
                '"--offset"' in block.text or '"--limit"' in block.text):
            continue
        sops = index.get(("GET", block.npath))
        if not sops:
            skipped += 1
            continue
        examined += 1
        declared: set[str] = set()
        for sop in sops:
            declared |= query_param_names(sop.op, sop.spec)
        sends_map = flag_query_map(block.text)
        writes = [(m.group(1), m.group(2))
                  for m in _PARAM_ASSIGN.finditer(block.text)]
        for flag in ("--offset", "--limit"):
            sends = sends_map.get(flag)
            if sends is None or sends in declared:
                continue
            if not _declared_window_names(flag, declared):
                continue
            if flag == "--offset" and "fetch_from_offset(" in block.text:
                continue
            flag_vars = {var for name, var in writes if name == sends}
            if any(name in declared for name, var in writes if var in flag_vars):
                continue
            findings.append({
                "group": block.group,
                "command": block.command,
                "op": f"GET {sops[0].path}",
                "flag": flag,
                "sends": sends,
                "spec": ", ".join(sorted({s.spec_file for s in sops})),
            })
    return record_examined("23", findings, examined,
                           skipped + helper_skip_count(), "list commands")


CHECK_PRINT["23"] = (
    "list flags (--offset/--limit) sent as a query param the endpoint does not declare",
    "list commands",
    lambda f: (f"wxcli {f['group']} {f['command']}  {f['flag']} -> "
               f"{f['sends']}  {f['op']}  ({f['spec']})"))


# ----------------------------------------------------------------- check 24

# The page/size names each runtime walker sends, copied from
# src/wxcli/auth.py (follow_page_param / fetch_from_offset defaults,
# follow_scim's fixed names) — read, never imported. follow_pagination walks
# the server's Link header and sends no name of its own: exempt by construction.
_WALKER_DEFAULTS = {
    "follow_page_param": {"page_param": "page", "size_param": "pageSize"},
    "fetch_from_offset": {"page_param": "page", "size_param": "pageSize"},
}
_SCIM_WALKER_SENDS = {"page_param": "startIndex", "size_param": "count"}
# Any of these declared means the endpoint names its paging, so an undeclared
# size name is wrong. Wider than check 23's size set on purpose: check 24 only
# looks at blocks the renderer already gave a walker, so a bare `size`/`count`
# there is a page size, not a generic word.
_WALKER_SIZE_NAMES = frozenset({"pageSize", "size", "limit", "max", "count",
                                "perPage"})
_WALKER_CALL = re.compile(r"\.(follow_page_param|fetch_from_offset|follow_scim)\(")
_WALKER_KWARG = re.compile(r"\b(page_param|size_param)\s*=\s*([^,)\s]+)")
_STR_LITERAL = re.compile(r"""^(["'])([^"']*)\1$""")


def _balanced_call_args(text: str, start: int):
    """The argument text of the call whose `(` ends just before `start`, or
    None when the parens never balance (a half-written or truncated block).

    Same string-aware scan as `_call_args` (a backslash inside a string skips
    the next character, so `"x\\\\"` closes), but unbalanced means None, not
    "the rest of the text": `walker_sends` skips such a block."""
    args = _call_args(text, start)
    return args if len(args) < len(text) - start else None


def walker_sends(block_text: str):
    """[(walker, {"page_param": name, "size_param": name}), …] for every page
    walker call in a block, or None when any call cannot be read statically
    (unbalanced parens, or a page_param=/size_param= that is not a literal)."""
    calls = []
    for m in _WALKER_CALL.finditer(block_text):
        walker = m.group(1)
        args = _balanced_call_args(block_text, m.end())
        if args is None:
            return None
        if walker == "follow_scim":
            calls.append((walker, dict(_SCIM_WALKER_SENDS)))
            continue
        sends = dict(_WALKER_DEFAULTS[walker])
        for kw in _WALKER_KWARG.finditer(args):
            lit = _STR_LITERAL.match(kw.group(2))
            if not lit:
                return None
            sends[kw.group(1)] = lit.group(2)
        calls.append((walker, sends))
    return calls


def check_undeclared_walker_params(commands_dir: Path = COMMANDS_DIR,
                                   specs_dir: Path = SPECS_DIR) -> list[dict]:
    """A page walker sending a page or page-size name the endpoint does not read.

    `follow_page_param` always sent `pageSize`. The Contact Center Flows
    endpoints declare `size`, ignored the unknown name and returned their
    default 10, which the short-page stop read as the end — `cc-flow list
    --all` returned 10 of 56 and exited 0 (live, 2026-10-13).

    For each block calling `follow_page_param(`/`fetch_from_offset(`, the
    `page_param=`/`size_param=` kwargs (defaults `page`/`pageSize`, copied from
    src/wxcli/auth.py) — and for `follow_scim(` its fixed `startIndex`/`count`
    — are compared with the spec op's declared query params. A name fires when
    it is undeclared AND:
      * page param — the endpoint declares a page/offset name (`page`,
        `startIndex`, `offset`, `start`, or any `page*` name but `pageSize`,
        e.g. `pageNumber`);
      * size param — the endpoint declares ANY paging name (a page name above,
        any `page*` name, or `pageSize`/`size`/`limit`/`max`/`count`/`perPage`).
    The one relaxation is evidenced: `/v1/tasks` declares only `pageSize` yet
    pages by `page` live (2026-10-13), so an undeclared page name on an
    endpoint that declares NO page name is not a finding — the runtime's
    `_repeated_page` guard covers a page name the server ignores. A measured
    tightening, not an ack.

    A path several specs declare counts as declared if ANY of them declares the
    name. Blocks with no matching spec op, a walker call whose names cannot be
    read statically, or a walker inside a non-GET block are skipped and counted.
    """
    findings: list[dict] = []
    examined = skipped = 0
    blocks = iter_command_blocks(commands_dir)
    index = spec_ops_by_key(specs_dir)
    for block in blocks:
        if not _WALKER_CALL.search(block.text):
            continue
        if block.method != "GET":   # walker beside a non-GET call: unreadable
            skipped += 1
            continue
        calls = walker_sends(block.text)
        sops = index.get(("GET", block.npath))
        if calls is None or not sops:
            skipped += 1
            continue
        examined += 1
        declared: set[str] = set()
        for sop in sops:
            declared |= query_param_names(sop.op, sop.spec)
        page_names = (declared & _OFFSET_NAMES) | {
            n for n in declared if n.startswith("page") and n != "pageSize"}
        paging_names = page_names | (declared & _WALKER_SIZE_NAMES) | {
            n for n in declared if n.startswith("page")}
        concept = {"page_param": page_names, "size_param": paging_names}
        seen: set[tuple[str, str]] = set()
        for walker, sends in calls:
            for role in ("page_param", "size_param"):
                name = sends[role]
                if name in declared or not concept[role] or (walker, name) in seen:
                    continue
                seen.add((walker, name))
                findings.append({
                    "group": block.group,
                    "command": block.command,
                    "op": f"GET {sops[0].path}",
                    "walker": walker,
                    "param": name,
                    "spec": ", ".join(sorted({s.spec_file for s in sops})),
                })
    return record_examined(
        "24", findings, examined,
        skipped + helper_skip_count("modules", "blocks", "specs"),
        "page-walker commands")


CHECK_PRINT["24"] = (
    "page walkers using a page/size parameter the endpoint does not declare",
    "page-walker commands",
    lambda f: (f"wxcli {f['group']} {f['command']}  {f['walker']} sends "
               f"{f['param']}  {f['op']}  ({f['spec']})"))


# ----------------------------------------------------------------- check 25

# A path that ends in a path parameter, optionally followed by a `:action`
# (`/flows/{}`, `/flows/{}:export`) names ONE resource.
_SINGLE_RESOURCE_TAIL = re.compile(r"\{\}(?::[\w-]+)?$")
# Siblings a genuine collection carries beside its array: a paging/meta
# envelope, never data. Measured over the list commands at HEAD (2026-10-13):
# `meta` (81, CC/JDS), the bulk-export page fields (`totalResources`,
# `pageSize`, `pageNumber`, `rel`), SCIM (`totalResults`, `itemsPerPage`,
# `startIndex`, `schemas`), plus the totals and page objects the runtime's
# `_body_says_more` reads. `start`/`limit` added for check 31: the window echo
# of `GET /contacts/organizations/{orgId}/contacts/search` (`{result, start,
# limit, total}`, whose spec describes both as the request's offset and cap).
# Mirrored by tools/openapi_parser._LIST_ENVELOPE_KEYS, which decides the
# same thing at generation time.
_LIST_ENVELOPE_KEYS = frozenset({
    "meta", "totalResources", "pageSize", "pageNumber", "rel", "totalResults",
    "itemsPerPage", "startIndex", "schemas", "total", "totalCount",
    "totalRecords", "count", "pageInfo", "paging", "links", "_links",
    "start", "limit"})


def response_object_props(op: dict, spec: dict) -> set[str]:
    """Top-level property names of `op`'s 200 response object, over EVERY
    media type (`*/*` included), `$ref` and `allOf` resolved. Empty when there
    is no 200, no content or no usable schema. Never raises."""
    content = _response_200_content(op, spec)
    if content is None:
        return set()
    names: set[str] = set()
    for media in content.values():
        if isinstance(media, dict):
            names |= {n for n in _object_props(spec, media.get("schema"))
                      if isinstance(n, str)}
    return names


def check_single_object_list_render(commands_dir: Path = COMMANDS_DIR,
                                    specs_dir: Path = SPECS_DIR) -> list[dict]:
    """A GET on one resource rendered through the list extractor.

    `detect_command_type`'s "ends in `{param}` -> show" rule could not see
    `{flowId}:export`, so the array-property heuristic made it a list and the
    renderer emitted only `result["nodes"]` — a flow export that cannot be
    re-imported. `cc-flow list-validate` dropped `valid: false` the same way,
    and `cc-legacy-flows list` (an export) emitted only `associatedChannels`
    (2026-10-13). Exit 0, plausible output, most of the object gone.

    For each GET block whose path ends in `{}` or `{}:<action>` and that
    extracts `result.get("<key>", result.get("data", …))`, the spec op's 200
    object is read. A finding needs the object to declare a property the
    extractor drops: anything but the key it actually emits (the named key,
    or `data` via its fallback when the named key is absent) and a paging
    envelope (_LIST_ENVELOPE_KEYS). That is a measured tightening, not an
    ack — 18 ops at HEAD (2026-10-13) are genuine collections keyed by a
    path id
    (`…/workspace-id/{workspaceId}` -> `{data, meta}`,
    `…/availability/{clusterId}` -> `{items}`); listing them drops nothing.
    A bare-array response (response_array_props is None) has no key to
    extract and is out of scope by construction.

    A path several specs declare passes if ANY of them describes a bare array
    or a drop-nothing collection (under-report rather than fail a correct
    command, as checks 9/23/24 do). Blocks with no matching spec op, or whose
    response declares no properties at all, are skipped and counted.
    """
    findings: list[dict] = []
    examined = skipped = 0
    blocks = iter_command_blocks(commands_dir)
    index = spec_ops_by_key(specs_dir)
    for block in blocks:
        if block.method != "GET" or not _SINGLE_RESOURCE_TAIL.search(block.npath):
            continue
        sops = index.get(("GET", block.npath))
        if not sops:
            skipped += 1
            continue
        key = list_extractor_key(block.text)
        if key is None:
            examined += 1       # rendered as a single object: correct
            continue
        dropped: set[str] = set()
        collection = False
        for sop in sops:
            if response_array_props(sop.op, sop.spec) is None:
                collection = True       # bare array: nothing to drop
                continue
            props = response_object_props(sop.op, sop.spec)
            if not props:
                continue
            # The rendered extractor is result.get(key, result.get("data", …)):
            # with `key` absent and `data` present, it emits `data`.
            emitted = key if key in props or "data" not in props else "data"
            lost = props - {emitted} - _LIST_ENVELOPE_KEYS
            if not lost:
                collection = True
            dropped |= lost
        if not collection and not dropped:
            skipped += 1                # no declared shape: never guessed
            continue
        examined += 1
        if collection:
            continue
        findings.append({
            "group": block.group,
            "command": block.command,
            "op": f"GET {sops[0].path}",
            "extracts": key,
            "spec": ", ".join(sorted({s.spec_file for s in sops})),
        })
    return record_examined(
        "25", findings, examined,
        skipped + helper_skip_count("modules", "blocks", "specs"),
        "single-resource GETs")


CHECK_PRINT["25"] = (
    "single-resource GETs rendered through the list extractor",
    "single-resource GETs",
    lambda f: (f"wxcli {f['group']} {f['command']}  extracts {f['extracts']}  "
               f"{f['op']}  ({f['spec']})"))


# ----------------------------------------------------------------- check 26

# src/wxcli/config.py (read, never imported): get_org_id / resolve_org_id
# return the saved org id as stored — the base64 Webex id; get_cc_org_id /
# decode_webex_id return the bare UUID the Contact Center host wants.
_B64_ORG_CALL = re.compile(r"\b(?:get_org_id|resolve_org_id)\(")
_UUID_ORG_CALL = re.compile(r"(?:get_cc_org_id|decode_webex_id)\(")
# Any arguments: an argument added to either must not blind the check. The
# Flow Store base (command_renderer.BASE_URL_FS, Plan 2 Task 8) is a Contact
# Center host too and wants the same bare UUID.
_CC_BASE_CALL = re.compile(r"\bget_(?:cc|flow_store)_base_url\(")
_VAR_ASSIGN = re.compile(r"^[ \t]*(\w+)[ \t]*=[ \t]*(\S.*?)[ \t]*$", re.M)
_WALRUS_ASSIGN = re.compile(r"\b(\w+)[ \t]*:=[ \t]*(\S.*?)[ \t]*$", re.M)
_ORGID_QUERY_WRITE = re.compile(
    r"""\bparams\[\s*["']orgId["']\s*\]\s*=\s*(\S.*?)\s*$""", re.M | re.I)
_BARE_VALUE = re.compile(r"(?:str\(\s*)?(\w+)\s*\)?")
_URL_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def _sends_base64_org_id(text: str, url: str) -> bool:
    """True when the block sends a base64-org-id variable (or call) as the
    `orgId` query param or inside its URL."""
    b64: set[str] = set()
    uuid: set[str] = set()
    for name, rhs in _VAR_ASSIGN.findall(text) + _WALRUS_ASSIGN.findall(text):
        if _B64_ORG_CALL.match(rhs):
            b64.add(name)
        elif _UUID_ORG_CALL.match(rhs):
            uuid.add(name)
    # A name ever assigned the UUID is not judged (under-report, never guess
    # which assignment reaches the request).
    b64 -= uuid
    for value in _ORGID_QUERY_WRITE.findall(text):
        bare = _BARE_VALUE.fullmatch(value)
        if _B64_ORG_CALL.match(value) or (bare and bare.group(1) in b64):
            return True
    if _B64_ORG_CALL.search(url):
        return True
    return any(name in b64 for name in _URL_PLACEHOLDER.findall(url))


def check_cc_base64_org_id(commands_dir: Path = COMMANDS_DIR) -> list[dict]:
    """A Contact Center command sending the base64 Webex org id.

    The saved org id is the base64 Webex id. `_render_auto_inject_params`
    emitted `params["orgId"] = org_id` from `get_org_id()` on every host; the
    CC host wants the bare UUID and answered 401 `Token does not have access
    to OrgId:Y2lz…` to 14 commands in 6 groups (`cc-queue-stats list`,
    `cc-subscriptions` x8, …; live 2026-10-13). Exit 1 with a misleading
    "token" error on every CC runtime/analytics command that sent it.

    A block is Contact Center when it calls `get_cc_base_url()` or, for the
    Flow Store base (`BASE_URL_FS`), `get_flow_store_base_url()`. It fires
    when it sends, as the `orgId` query param (any case) or in its URL, a
    name assigned from `get_org_id()` / `resolve_org_id(…)` — or such a call
    inline — and that name is never assigned from `get_cc_org_id(…)` /
    `decode_webex_id(…)`. Path injection is in scope by the same rule
    (`_render_path_inject` emits `get_cc_org_id` under both hosts; neither
    tree has a base64 path instance today). Calling-host blocks send the
    base64 id correctly and are not examined. Needs no spec.
    """
    findings: list[dict] = []
    examined = 0
    for block in iter_command_blocks(commands_dir):
        if not _CC_BASE_CALL.search(block.text):
            continue
        examined += 1
        url_m = _BLOCK_URL.search(block.text)
        url = url_m.group(1) if url_m else ""
        if not _sends_base64_org_id(block.text, url):
            continue
        findings.append({"group": block.group, "command": block.command,
                         "op": f"{block.method} {_strip_url_base(url)}"})
    return record_examined("26", findings, examined,
                           helper_skip_count("modules", "blocks"),
                           "Contact Center commands")


CHECK_PRINT["26"] = (
    "Contact Center commands sending the base64 Webex org id as orgId",
    "Contact Center commands",
    lambda f: f"wxcli {f['group']} {f['command']}  {f['op']}")


# ----------------------------------------------------------------- check 27

def check_unreachable_list_key(commands_dir: Path = COMMANDS_DIR,
                               specs_dir: Path = SPECS_DIR) -> list[dict]:
    """A list command whose extractor cannot reach the response's array.

    The seven Contact Center bulk exports declare their 200 response only
    under `*/*`. `_get_response_schema` read JSON content types only, so
    `extract_response_list_key` never saw `resources` and the renderer fell
    back to `result.get("items", result.get("data", …))` — `cc-global-vars
    list` printed 0 of 9 rows, exit 0, with a false "more pages" note, and
    `cc-user-profiles list-acl` (six arrays, extracted `items`) printed `[]`
    (2026-10-13). Same loss with no array at all: the three
    `list-outbound-billing-plan` commands declare `{enabled}` through a
    response-level `$ref` the parser did not resolve, defaulted to a list, and
    printed `[]` for `{"enabled": true}` (live, 2026-10-13).

    For each GET block that extracts `result.get("<key>", result.get("data",
    …))`, the spec op's 200 array properties are read over every media type
    (response_array_props). A finding needs a non-empty set of arrays of which
    neither `<key>` nor `data` (the extractor's fallback) is one — OR no
    array but at least one object property (response_object_props): the
    extractor then drops every field. `spec_arrays` names the arrays it
    missed (empty for the no-array case) and `drops` every top-level property
    the response declares, i.e. what the command loses. A response with
    several arrays passes when ANY is reachable — a command may extract one
    on purpose, and so does one whose key or `data` names a declared
    non-array property (the extractor emits that sub-object). A bare-array
    response (None) is emitted by the extractor's own list branch and passes.

    A path several specs declare passes if ANY of them describes a bare array
    or a reachable array (under-report rather than fail a correct command, as
    checks 9/23-25 do). Blocks with no matching spec op, or whose response
    declares no properties at all in any spec (no schema, a bare `{}`), are
    skipped and counted: nothing to judge, never guessed.

    Overlap with check 25 is accepted, not suppressed: 25 judges a
    single-resource `{id}` GET whose object the extractor truncates; 27
    judges any list that emits nothing the response declares. A block can be
    both only if it is a single object on an `{id}` tail whose key ALSO
    misses — two distinct defects, one fix (render it as `show`) clears both.
    """
    findings: list[dict] = []
    examined = skipped = 0
    blocks = iter_command_blocks(commands_dir)
    index = spec_ops_by_key(specs_dir)
    for block in blocks:
        if block.method != "GET":
            continue
        key = list_extractor_key(block.text)
        if key is None:
            continue                # not rendered as a list: out of scope
        sops = index.get(("GET", block.npath))
        if not sops:
            skipped += 1
            continue
        reachable = {key, "data"}
        missed: set[str] = set()
        drops: set[str] = set()
        passes = False
        for sop in sops:
            arrays = response_array_props(sop.op, sop.spec)
            if arrays is None:
                passes = True       # bare array: the list branch emits it
                continue
            props = response_object_props(sop.op, sop.spec)
            # Reaching ANY declared property (an array, or an object under
            # the key / `data`) emits something real: not this check's class.
            if (props | arrays) & reachable:
                passes = True
                continue
            missed |= arrays
            drops |= props | arrays
        if not passes and not drops:
            skipped += 1            # no declared property: never guessed
            continue
        examined += 1
        if passes:
            continue
        findings.append({
            "group": block.group,
            "command": block.command,
            "op": f"GET {sops[0].path}",
            "extracts": key,
            "spec_arrays": sorted(missed),
            "drops": sorted(drops),
            "spec": ", ".join(sorted({s.spec_file for s in sops})),
        })
    return record_examined(
        "27", findings, examined,
        skipped + helper_skip_count("modules", "blocks", "specs"),
        "list commands")


CHECK_PRINT["27"] = (
    "list commands whose extractor cannot reach the response's array",
    "list commands",
    lambda f: (f"wxcli {f['group']} {f['command']}  extracts {f['extracts']}  "
               + (f"spec arrays: {', '.join(f['spec_arrays'])}  "
                  if f['spec_arrays'] else
                  f"no array, drops: {', '.join(f['drops'])}  ")
               + f"{f['op']}  ({f['spec']})"))


# ----------------------------------------------------------------- check 28

_GROUP_HELP = re.compile(r'typer\.Typer\([^)\n]*?\bhelp="((?:[^"\\\n]|\\.)*)"')
_REGISTRY_PAIR = re.compile(r'\(\s*"([A-Za-z0-9_]+)"\s*,\s*"([^"]+)"\s*\)')


def _registered_group_names(commands_dir: Path) -> dict[str, str]:
    """{module: registered CLI name} from `<commands_dir>/_registry.py`, read
    as text (never imported). Missing or unreadable -> {}."""
    try:
        text = (Path(commands_dir) / "_registry.py").read_text()
    except (OSError, UnicodeDecodeError):
        return {}
    return dict(_REGISTRY_PAIR.findall(text))


def check_wrong_product_label(commands_dir: Path = COMMANDS_DIR,
                              specs_dir: Path = SPECS_DIR) -> list[dict]:
    """A command group whose help names the wrong product.

    The group-help label was guessed from the CLI-name prefix (`cc-` ->
    Contact Center, else Calling): `asset` and `channel` call the Contact
    Center host and said "Manage Webex Calling asset."; every admin, device
    and messaging group (`rooms`, `devices`, …) announced itself as Webex
    Calling (findings D07/D08). The generator now writes "Manage Webex
    <Product>: <group>." from command_renderer.SPEC_PRODUCT.

    Per module, the accepted products are SPEC_PRODUCT of every spec that
    declares an operation one of its command blocks calls (method +
    normalized path). The module fires when its `typer.Typer(help="…")` is
    not EXACTLY "Manage Webex <p>: <name>." for some accepted p — so the
    pre-fix colon-less format fails too: the label is the generator's output
    or it has drifted. A module two specs render accepts either product (the
    generator picks one deterministically, command_renderer.group_label_spec;
    this check does not re-derive that choice). <name> is the module's
    group (module with `_` -> `-`, which is what the generator writes) or,
    if `_registry.py` registers it under another name, that name; findings
    report the registered name.

    Skipped and counted, never guessed or raised: a module none of whose
    blocks match a spec op (hand-written seams, aliases); one whose ops live
    only in a spec SPEC_PRODUCT does not know (a new upstream spec); one with
    no readable label.
    """
    try:
        from tools.command_renderer import SPEC_PRODUCT
    except Exception:   # noqa: BLE001 — unattended gate: report BLIND, not crash
        SPEC_PRODUCT = {}
    findings: list[dict] = []
    examined = skipped = 0
    blocks = iter_command_blocks(commands_dir)
    index = spec_ops_by_key(specs_dir)
    registered = _registered_group_names(commands_dir)
    products: dict[str, set[str]] = {}
    matched: set[str] = set()
    for block in blocks:
        mod = products.setdefault(block.module, set())
        for sop in index.get((block.method, block.npath)) or ():
            matched.add(block.module)
            product = SPEC_PRODUCT.get(sop.spec_file)
            if isinstance(product, str) and product:
                mod.add(product)
    for module in sorted(products):
        accepted = products[module]
        if module not in matched or not accepted:
            skipped += 1            # no spec op, or only in an unmapped spec
            continue
        try:
            source = (Path(commands_dir) / f"{module}.py").read_text()
        except (OSError, UnicodeDecodeError):
            skipped += 1
            continue
        found = _GROUP_HELP.search(source)
        if not found:
            skipped += 1            # no readable label: never guessed
            continue
        examined += 1
        label = found.group(1)
        group = module.replace("_", "-")
        names = {group, registered.get(module) or group}
        if any(label == f"Manage Webex {p}: {n}." for p in accepted for n in names):
            continue
        findings.append({"group": registered.get(module) or group,
                         "label": label, "expected": sorted(accepted)})
    return record_examined(
        "28", findings, examined,
        skipped + helper_skip_count("modules", "blocks", "specs"),
        "command groups")


CHECK_PRINT["28"] = (
    "command groups whose help names the wrong product",
    "command groups",
    lambda f: (f"wxcli {f['group']}  help \"{f['label']}\"  "
               f"expected product: {' or '.join(f['expected'])}"))


# ----------------------------------------------------------------- check 29

# A documented value counts as a number when it is one. JSON numbers count too
# (the --json-body branch compares the decoded value, not its text).
_NUMBER_VALUE = re.compile(r"^-?\d+(\.\d+)?$")
_NUMERIC_TYPES = ("integer", "number")
_NUMERIC_FORMATS = ("int64", "int32")
_FLAG_TOKEN = re.compile(r"^--?[A-Za-z]")


def _doc_value_is_placeholder(value: str) -> bool:
    """A documented value that stands for one the reader supplies.

    `FROM_PARAM`, `<epoch-ms>`, `$FROM`, `{{from}}`, `...` and anything quoting
    a backtick or a `#` never fire (Review Focus 2). Nor does a value with no
    digit at all — `epoch-ms`, `start-time`, `now`: a word names the value
    rather than being one, and a wrong-but-wordy value is a cheaper miss than
    a false positive on a gate that runs unattended. A literal `true`/`false`
    is a value, never a name, so it is not exempt.
    """
    v = value.strip()
    if v.lower() in ("true", "false"):
        return False
    return (not v or bool(DOC_PLACEHOLDER.match(v))
            or any(c in v for c in "<>${}`#")
            or "..." in v or "…" in v
            or not any(ch.isdigit() for ch in v))


def _numeric_type(spec: dict, schema) -> str | None:
    """'integer' / 'number' / 'integer (int64)' when `schema` (or the `$ref`
    it names) declares a scalar number, else None. An array of numbers is not
    a number — it is passed as a list."""
    schema = _resolve_ref(spec, schema)
    t, fmt = schema.get("type"), schema.get("format")
    if isinstance(t, list):
        t = next((x for x in t if x in _NUMERIC_TYPES), t[0] if t else None)
    if t in _NUMERIC_TYPES or fmt in _NUMERIC_FORMATS:
        base = t if t in _NUMERIC_TYPES else "integer"
        return f"{base} ({fmt})" if isinstance(fmt, str) and fmt else base
    return None


def _query_param_numeric(sop, name: str) -> str | None | bool:
    """Numeric type of query param `name` on one spec op; None if declared
    but not numeric; False if this spec does not declare it."""
    params = _query_params(sop.op, sop.spec)
    if name not in params:
        return False
    return _numeric_type(sop.spec, params[name])


def _body_prop_numeric(sop, key: str) -> str | None | bool:
    """As _query_param_numeric, for a top-level request-body property."""
    try:
        schema = body_schema(sop.op, sop.spec)
    except Exception:   # noqa: BLE001 — an odd body shape is skipped, never raised
        return False
    if not isinstance(schema, dict):
        return False
    props = schema.get("properties")
    if not isinstance(props, dict) or key not in props:
        return False
    return _numeric_type(sop.spec, props[key])


def _agreed_numeric(sops, lookup, name: str) -> str | None:
    """The numeric type every declaring spec agrees on, or None. A spec that
    declares the name non-numeric vetoes (under-report rather than fail a
    command one spec describes differently, as checks 9/23-28 do)."""
    found = None
    for sop in sops:
        kind = lookup(sop, name)
        if kind is False:
            continue
        if kind is None:
            return None
        found = found or kind
    return found


def _flag_values(tokens: list[str]):
    """Yield (flag, value) for every `--flag value` / `--flag=value` pair."""
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t.startswith("--"):
            if "=" in t:
                name, value = t.split("=", 1)
                yield name, value
            elif i + 1 < len(tokens) and not _FLAG_TOKEN.match(tokens[i + 1]):
                yield t, tokens[i + 1]
                i += 1
        i += 1


def _json_number_ok(value) -> bool | None:
    """True: a number (or a numeric string). None: nothing to judge (null,
    a placeholder string). False: a value of the wrong type."""
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return True
    if value is None:
        return None
    if isinstance(value, str):
        if _NUMBER_VALUE.match(value.strip()):
            return True
        return None if _doc_value_is_placeholder(value) else False
    return False


def _inline_json_body(value: str):
    """The decoded value of an inline `--json-body '{…}'` (or `'[…]'`), or
    None when the documented value is not inline JSON: `file://x`, `@file`,
    `$(cat f.json)`, `-` (stdin), a `{...}` sketch, or anything that does not
    parse. Shared by checks 29 and 30 so both read a body the same way."""
    text = value.strip()
    if not text.startswith(("{", "[")):
        return None
    try:
        return json.loads(text)
    except (ValueError, RecursionError):
        return None


def _invocation_resolver(blocks: list[CommandBlock], spec_index: dict,
                         registrations: dict[str, str] | None):
    """Return `resolve(inv) -> (block, spec ops)` for checks 29 and 30.

    The block is found by group + command — an alias group resolves through
    `registrations` (default parse_registrations(), `{}` if that raises) —
    and its spec ops by method + normalized path. Either is None when the
    invocation has no block (hand-written seams, hidden aliases) or the
    block no spec op.
    """
    if registrations is None:
        try:
            registrations = parse_registrations()
        except Exception:   # noqa: BLE001 — unattended gate: skip, not crash
            registrations = {}
    by_name: dict[tuple[str, str], CommandBlock] = {}
    for b in blocks:
        by_name.setdefault((b.group, b.command), b)
        by_name.setdefault((b.module, b.command), b)

    def resolve(inv: dict):
        group, command = inv.get("group"), inv.get("command")
        block = (by_name.get((group, command))
                 or by_name.get((registrations.get(group, ""), command)))
        sops = spec_index.get((block.method, block.npath)) if block else None
        return block, sops

    return resolve


def check_doc_value_types(invocations: list[dict], blocks: list[CommandBlock],
                          spec_index: dict,
                          registrations: dict[str, str] | None = None) -> list[dict]:
    """A documented value whose type contradicts the spec.

    `contact-center-core.md` documented `wxcli cc-agents list-activities
    --from "2026-03-01T00:00:00Z"`; the spec declares `from` integer/int64
    (epoch ms), so the documented example could only fail. Nothing compared a
    documented VALUE to the declared type — checks 6/10/11 judge names,
    counts and presence.

    For each documented invocation (doc_invocations) the command's block is
    found by group + command (an alias group resolves through
    `registrations`, default parse_registrations()), and its spec op by
    method + normalized path. `--flag value` pairs are mapped to query
    params through flag_query_map; top-level keys of an inline `--json-body
    '{…}'` are looked up in body_schema. When the spec type is integer/number
    (or format int64/int32) the value must match `^-?\\d+(\\.\\d+)?$` — a
    JSON number counts. A path two specs declare fires only when no declaring
    spec gives the name a non-numeric type.

    Placeholders never fire (_doc_value_is_placeholder). Skipped and counted,
    never raised: invocations with no block or no spec op (hand-written
    seams, hidden aliases), and a `--json-body` that is not inline JSON
    (`file://`, `$(cat …)`, `@file`) or does not parse.
    """
    findings: list[dict] = []
    examined = skipped = 0
    resolve = _invocation_resolver(blocks, spec_index, registrations)
    seen: set[tuple] = set()
    for inv in invocations:
        group, command = inv.get("group"), inv.get("command")
        block, sops = resolve(inv)
        if not sops:
            skipped += 1
            continue
        examined += 1
        flag_params = flag_query_map(block.text)
        checks: list[tuple[str, object, str | None]] = []
        for flag, value in _flag_values(list(inv.get("tokens") or ())):
            if flag == "--json-body":
                body = _inline_json_body(value)
                if not isinstance(body, dict):
                    skipped += 1        # file://, $(cat …), @file, or not JSON
                    continue
                for key, val in body.items():
                    kind = _agreed_numeric(sops, _body_prop_numeric, key)
                    if kind:
                        checks.append((f"--json-body {key}", val, kind))
                continue
            param = flag_params.get(flag)
            if param is None:
                continue
            kind = _agreed_numeric(sops, _query_param_numeric, param)
            if kind and not (_NUMBER_VALUE.match(value.strip())
                             or _doc_value_is_placeholder(value)):
                checks.append((flag, value, kind))
        for where, value, kind in checks:
            if not where.startswith("--json-body ") or _json_number_ok(value) is False:
                shown = value if isinstance(value, str) else json.dumps(value)
                key = (inv.get("file"), inv.get("line"), group, command, where, shown)
                if key in seen:
                    continue
                seen.add(key)
                findings.append({"file": inv.get("file"), "line": inv.get("line"),
                                 "group": group, "command": command,
                                 "where": where, "value": shown, "expected": kind})
    return record_examined(
        "29", findings, examined,
        skipped + helper_skip_count("modules", "blocks", "specs"),
        "documented invocations")


CHECK_PRINT["29"] = (
    "documented values whose type contradicts the spec",
    "documented invocations",
    lambda f: (f"{f['file']}:{f['line']}  wxcli {f['group']} {f['command']}  "
               f"{f['where']} {f['value']!r}  spec: {f['expected']}"))


# ----------------------------------------------------------------- check 30

def _closed_schema_keys(spec: dict, schema, depth: int = 0,
                        branch: bool = False) -> set[str] | None:
    """Every top-level key `schema` accepts, or None when it is not a closed
    list of keys (Review Focus 4). `$ref` and `allOf` resolve (nested allOf
    too, which body_schema's one-level merge does not see).

    None — the check cannot judge — when any part is open
    (`additionalProperties` present and anything but false; `{}` is open
    too), carries a `discriminator` with no `oneOf`/`anyOf` to enumerate the
    subtypes, is a `oneOf`/`anyOf` branch (`branch=True`) declaring no
    properties at all, or declares `valueType` as its ONLY property — the
    serialized Jackson `JsonNode` the CC spec names `JsonValue` ("Json Value
    schema"), which stands for any JSON at all (`asset update-asset`
    documents a CUSTOM_MESSAGING field, not `valueType`). A `oneOf`/`anyOf`
    whose branches are ALL closed
    accepts the union of their keys: a key no branch declares is rejected
    whichever branch the server picks, so it can fire without guessing the
    branch (`cc-agent-summaries create`, SummaryListRequest). One open
    branch makes the whole schema None.
    """
    schema = _resolve_ref(spec, schema)
    if depth > 8:
        return None
    if schema.get("additionalProperties", False) is not False:
        return None
    alternatives = [schema.get(k) for k in ("oneOf", "anyOf")]
    alternatives = [a for a in alternatives if a]
    if schema.get("discriminator") and not alternatives:
        return None
    props = schema.get("properties")
    keys = {k for k in props if isinstance(k, str)} if isinstance(props, dict) else set()
    if keys == {"valueType"}:
        return None
    parts = schema.get("allOf") or []
    if not isinstance(parts, list):
        return None
    for part in parts:
        sub = _closed_schema_keys(spec, part, depth + 1)
        if sub is None:
            return None
        keys |= sub
    for branches in alternatives:
        if not isinstance(branches, list):
            return None
        for b in branches:
            sub = _closed_schema_keys(spec, b, depth + 1, branch=True)
            if sub is None:
                return None
            keys |= sub
    if branch and not keys:
        return None
    return keys


def _body_example_keys(sop) -> set[str]:
    """Top-level keys of the spec's own request-body examples — the media
    type's `example`, each `examples[*].value`, and the schema's `example`.

    Some specs contradict themselves: `PATCH /groups/{groupId}` declares a
    SCIM `{schemas, Operations}` schema while its example (and the docs that
    follow it) send `{displayName, members: [{id, operation}]}`. A doc that
    matches the spec's own example is not contradicting the spec, so check
    30 accepts those keys too — it fires only where the doc agrees with the
    spec nowhere."""
    content = sop.op.get("requestBody", {}).get("content", {})
    node = next((content[k] for k in JSON_CONTENT_KEYS if k in content), None)
    if not isinstance(node, dict):
        return set()
    examples = node.get("examples")
    candidates = [node.get("example"),
                  _resolve_ref(sop.spec, node.get("schema", {})).get("example")]
    if isinstance(examples, dict):
        candidates += [_resolve_ref(sop.spec, e).get("value")
                       for e in examples.values()]
    keys: set[str] = set()
    for c in candidates:
        if isinstance(c, dict):
            keys |= {k for k in c if isinstance(k, str)}
    return keys


# "Patchable fields: name, description, logoType (MOMENTUM only), logoIconName"
# — an operation description that enumerates the fields it accepts.
_DESCRIBED_FIELDS = re.compile(r"\b\w+able fields?:\s*([^.\n]+)", re.I)
_LEADING_NAME = re.compile(r"\s*([A-Za-z_][A-Za-z0-9_]*)")


def _described_body_keys(sop) -> set[str]:
    """Field names the operation's own `description` lists as accepted
    (`Patchable fields: a, b, c`). `PATCH …/channel/{id}` lists `name` there
    while its ChannelPatchDTO schema omits it; a doc that renames a channel
    agrees with the spec's description, so check 30 accepts the key. Only an
    explicit `<…able> fields:` list counts — a key merely mentioned in prose
    (`status`, `question`) does not."""
    desc = sop.op.get("description")
    keys: set[str] = set()
    if isinstance(desc, str):
        for m in _DESCRIBED_FIELDS.finditer(desc):
            for item in m.group(1).split(","):
                name = _LEADING_NAME.match(item)
                if name:
                    keys.add(name.group(1))
    return keys


def _closed_body_keys(sop) -> set[str] | None:
    """The top-level keys one spec op's JSON request body accepts, or None
    when the check cannot judge: no JSON body (body_schema), no properties,
    or an open/composed schema _closed_schema_keys cannot close. A closed
    schema's keys are widened by what the spec itself says elsewhere: its
    own request examples (_body_example_keys) and a field list in the
    operation's description (_described_body_keys). Never raises: an odd
    shape is None."""
    try:
        if not isinstance(body_schema(sop.op, sop.spec), dict):
            return None
        keys = _closed_schema_keys(sop.spec, _raw_body_schema(sop.op, sop.spec))
        if not keys:
            return None
        return keys | _body_example_keys(sop) | _described_body_keys(sop)
    except Exception:   # noqa: BLE001 — an odd body shape is skipped, never raised
        return None


# Webex mounts its SCIM 2.0 service (RFC 7644) — and only that — under this
# prefix: /identity/scim/{orgId}/v2/{Users,Groups,Bulk,Schemas,…}.
_SCIM_PATH_PREFIX = "/identity/scim/"


def _is_scim_op(sop) -> bool:
    """True for an operation of the SCIM 2.0 protocol, whose attribute names
    are case-insensitive (RFC 7643 §2.1): `scim-bulk create` takes RFC 7644's
    `Operations` although the spec's request schema spells it `operations`
    (and the spec's own response example spells it `Operations`).

    Keyed on the spec PATH, not on a SCIM-looking schema: `PATCH
    /groups/{id}` (the Webex Groups API) also declares `{schemas,
    Operations}`, but it is not a SCIM endpoint and promises no case
    folding, so a wrong-case key there must still fire."""
    path = getattr(sop, "path", "")
    return isinstance(path, str) and path.startswith(_SCIM_PATH_PREFIX)


def check_doc_body_keys(invocations: list[dict], blocks: list[CommandBlock],
                        spec_index: dict,
                        registrations: dict[str, str] | None = None
                        ) -> tuple[list[dict], int]:
    """A documented `--json-body` whose top-level keys the request does not
    accept.

    `cc-dial-number create` was documented with `"dialNumber"`; the spec
    (and the API) take `dialledNumber`, so the example could only fail or
    be silently ignored. Checks 6/10/11 judge flag names and arguments, and
    check 29 judges the TYPES of keys the schema declares; nothing compared
    the keys themselves with the schema.

    For each documented invocation (doc_invocations) with a `--json-body`
    token, the block and spec ops are found as check 29 finds them
    (_invocation_resolver). The body is decoded with _inline_json_body; a
    top-level key in no declaring spec's request-body `properties` fires.
    A deliberately partial PATCH body is fine — only keys that exist are
    required, never all of them. Where the spec contradicts itself, a key
    the spec's own request example uses, or that the operation description
    lists as `Patchable fields: …`, is accepted too — the check fires only
    where the doc agrees with the spec nowhere. On a SCIM 2.0 operation
    (_is_scim_op) keys compare case-insensitively, per RFC 7643 §2.1.

    Skipped, never fired or raised:
      * an unparseable body — `"$(cat f.json)"`, `file://x`, `@file`, `-`,
        a `{...}` sketch, invalid JSON (Review Focus 3). Counted and
        returned as the second element: `(findings, skipped_unparseable)`;
      * a body that is not a JSON object (a top-level array);
      * an invocation with no block or spec op;
      * a body any declaring spec leaves unjudgeable — no `properties`, an
        open or a composed schema (_closed_body_keys, Review Focus 4).
    """
    findings: list[dict] = []
    examined = skipped = unparseable = 0
    resolve = _invocation_resolver(blocks, spec_index, registrations)
    seen: set[tuple] = set()
    for inv in invocations:
        bodies = [v for flag, v in _flag_values(list(inv.get("tokens") or ()))
                  if flag == "--json-body"]
        if not bodies:
            continue
        group, command = inv.get("group"), inv.get("command")
        _block, sops = resolve(inv)
        if not sops:
            skipped += len(bodies)
            continue
        for value in bodies:
            body = _inline_json_body(value)
            if body is None:
                unparseable += 1
                continue
            if not isinstance(body, dict):
                skipped += 1
                continue
            allowed: set[str] = set()
            for sop in sops:
                keys = _closed_body_keys(sop)
                if keys is None:
                    allowed = set()
                    break
                allowed |= keys
            if not allowed:
                skipped += 1
                continue
            examined += 1
            if any(_is_scim_op(sop) for sop in sops):
                folded = {k.lower() for k in allowed}
                unknown = sorted(k for k in body if k.lower() not in folded)
            else:
                unknown = sorted(k for k in body if k not in allowed)
            if not unknown:
                continue
            key = (inv.get("file"), inv.get("line"), group, command, tuple(unknown))
            if key in seen:
                continue
            seen.add(key)
            findings.append({"file": inv.get("file"), "line": inv.get("line"),
                             "group": group, "command": command,
                             "unknown": unknown, "allowed": sorted(allowed)})
    findings = record_examined(
        "30", findings, examined,
        skipped + helper_skip_count("modules", "blocks", "specs"),
        "documented --json-body examples")
    CHECK_EXAMINED["30"]["unparseable"] = unparseable
    return findings, unparseable


def _fmt_body_keys(f: dict) -> str:
    allowed = f["allowed"]
    shown = ", ".join(allowed[:8]) + (f", … +{len(allowed) - 8}" if len(allowed) > 8 else "")
    return (f"{f['file']}:{f['line']}  wxcli {f['group']} {f['command']}  "
            f"--json-body {', '.join(f['unknown'])}  (accepts: {shown})")


CHECK_PRINT["30"] = (
    "documented --json-body examples with keys the request does not accept",
    "documented --json-body examples",
    _fmt_body_keys)


# ----------------------------------------------------------------- check 31

# The four page walkers in src/wxcli/auth.py (read, never imported). The
# renderer emits one exactly when the spec declares paging (`ep.paginates` or
# a link/page/scim `pagination_style`), so a block that calls none is a
# command whose endpoint, by the spec's own account, does not page.
_ANY_WALKER_CALL = re.compile(
    r"\.(?:follow_pagination|follow_page_param|fetch_from_offset|follow_scim)\(")


def _array_item_kind(spec: dict, node) -> str | None:
    """"object" / "scalar" for an array property whose items say so; None
    when `node` is not an array or its items are undeclared or composed."""
    node = _resolve_ref(spec, node)
    if not _is_array_schema(node):
        return None
    items = _resolve_ref(spec, node.get("items"))
    if not items:
        return None
    if (items.get("type") == "object" or isinstance(items.get("properties"), dict)
            or isinstance(items.get("allOf"), list)):
        return "object"
    if items.get("type") in ("string", "integer", "number", "boolean"):
        return "scalar"
    return None


def _media_drops(spec: dict, media, key: str,
                 paged: bool = False) -> tuple[str, set[str]]:
    """Judge one media type of a 200 against the list extractor for `key`.

    Returns ("clean", ∅) for a bare array, an object whose only data is the
    one property the extractor emits, or an object the extractor reaches
    nothing in (check 27's class, judged there); ("drops", lost) when it emits
    one property and loses others; ("shapeless", ∅) when there is no schema
    or no property to judge. Paging metadata (_LIST_ENVELOPE_KEYS) is never
    counted as lost. On a `paged` block only one loss counts: the extractor
    emits an array of scalars while an array of objects (the records) is
    dropped — a paged collection's other siblings are per-page context.
    """
    if not isinstance(media, dict):
        return "shapeless", set()
    schema = _resolve_ref(spec, media.get("schema"))
    if not schema:
        return "shapeless", set()
    if _is_array_prop(spec, schema):
        return "clean", set()
    props = {n for n in _object_props(spec, schema) if isinstance(n, str)}
    if not props:
        return "shapeless", set()
    # The rendered extractor is result.get(key, result.get("data", …)).
    emitted = key if key in props else ("data" if "data" in props else None)
    if emitted is None:
        return "clean", set()
    lost = props - {emitted} - _LIST_ENVELOPE_KEYS
    if paged and lost:
        declared = _object_props(spec, schema)
        lost = ({n for n in lost
                 if _array_item_kind(spec, declared.get(n)) == "object"}
                if _array_item_kind(spec, declared.get(emitted)) == "scalar"
                else set())
    return ("drops", lost) if lost else ("clean", set())


def check_list_drops_object_fields(commands_dir: Path = COMMANDS_DIR,
                                   specs_dir: Path = SPECS_DIR) -> list[dict]:
    """A list command that emits one property of an object and drops the rest.

    `detect_command_type` calls a GET a list as soon as its 200 declares ANY
    array property, so a settings object that happens to carry an array was
    rendered through `result.get("<array>", …)` and everything else was
    thrown away. Live 2026-10-13: `call-queue list-night-service` printed
    `[]` while the server returned the whole night-service object (`[]` reads
    as "service off"); `user-settings list-privacy` and
    `list-simultaneous-ring` printed `[]` for objects whose scalars ARE the
    setting. Check 27 passed every one: the key did name a declared array.

    For each GET block that extracts `result.get("<key>", result.get("data",
    …))`, each spec op's 200 is read per media type (_media_drops). A finding
    needs every declaring spec to describe an object from which the
    extractor emits one property and drops another non-envelope property: a
    scalar sibling, or a second array. `drops` names what is lost. Paging
    metadata (`meta`, totals, the window echo `start`/`limit`, SCIM
    `schemas`, …: _LIST_ENVELOPE_KEYS) is not data.

    A block that calls a page walker (_ANY_WALKER_CALL) is a collection by the
    spec's own declaration: a single-object rendering would cost `--all`, so
    its siblings are per-page context (`people list` drops `notFoundIds` on
    purpose). It fires on one thing only — the extractor emits an array of
    SCALARS while an array of OBJECTS is dropped: the records themselves.
    `device-dynamic-settings list` (Link-paged supportedDevices) extracted
    `upgradeChannelList` (channel names) and dropped the 136 `devices`.

    Out of scope, by construction: an extractor that reaches nothing
    (neither `<key>` nor `data` is declared) — that is check 27's finding,
    not a second one here.
    A path several specs declare passes if ANY of them (in any media type)
    describes a bare array or a drop-nothing object — under-report rather
    than fail a correct command, as checks 9/23-27 do. Blocks with no
    matching spec op, or with no declared property in any spec, are skipped
    and counted. Overlap with check 25 (an `{id}`-tailed GET) is accepted:
    one fix — render it as a single-object read — clears both.
    """
    findings: list[dict] = []
    examined = skipped = 0
    blocks = iter_command_blocks(commands_dir)
    index = spec_ops_by_key(specs_dir)
    for block in blocks:
        if block.method != "GET":
            continue
        key = list_extractor_key(block.text)
        if key is None:
            continue                # not rendered as a list: out of scope
        paged = bool(_ANY_WALKER_CALL.search(block.text))
        sops = index.get(("GET", block.npath))
        if not sops:
            skipped += 1
            continue
        clean = False
        drops: set[str] = set()
        for sop in sops:
            content = _response_200_content(sop.op, sop.spec) or {}
            for media in content.values():
                verdict, lost = _media_drops(sop.spec, media, key, paged)
                if verdict == "clean":
                    clean = True
                drops |= lost
        if not clean and not drops:
            skipped += 1            # no declared shape: never guessed
            continue
        examined += 1
        if clean:
            continue
        findings.append({
            "group": block.group,
            "command": block.command,
            "op": f"GET {sops[0].path}",
            "extracts": key,
            "drops": sorted(drops),
            "spec": ", ".join(sorted({s.spec_file for s in sops})),
        })
    return record_examined(
        "31", findings, examined,
        skipped + helper_skip_count("modules", "blocks", "specs"),
        "list commands")


CHECK_PRINT["31"] = (
    "list commands that drop part of the response object",
    "list commands",
    lambda f: (f"wxcli {f['group']} {f['command']}  extracts {f['extracts']}  "
               f"drops: {', '.join(f['drops'])}  {f['op']}  ({f['spec']})"))


# ----------------------------------------------------------------- check 32

_WRITE_METHODS = ("POST", "PUT", "PATCH")
_REQUIRED_OPTION = re.compile(r'typer\.Option\(\s*\.\.\.\s*,\s*"--([\w-]+)"')
_WRITE_CALL = re.compile(r"\.rest_(?:post|put|patch)\(")


def _method_of(op: dict, spec: dict) -> str | None:
    """The upper-case HTTP method under which `op` (by identity) is declared."""
    for method, candidate in _path_item_of(op, spec).items():
        if candidate is op and isinstance(method, str):
            return method.upper()
    return None


def query_body_params(op: dict, spec: dict) -> list[tuple[str, dict]]:
    """[(name, schema node)] for every query parameter on a write `op` that
    the spec uses as the request body: the op is a POST/PUT/PATCH with no
    `requestBody`, and the parameter's schema resolves to an object (a `$ref`
    to one, `type: object`, or untyped with `properties`) and is not
    `style: deepObject` (a real, exploded object query param). Path-level
    parameters count; the operation's own declaration of a name wins.

    The gate's own copy of `openapi_parser._query_body_param` (ADR-16), kept
    independent so the check is an oracle for the generator rather than a
    restatement of it; `tests/test_drift_check_query_body.py` pins the two to
    the same answers. Pass the op object a SpecOp / spec index carries — the
    method is found by locating it in `spec["paths"]` by identity.
    """
    if not isinstance(op, dict) or not isinstance(spec, dict):
        return []
    if _method_of(op, spec) not in _WRITE_METHODS or op.get("requestBody"):
        return []
    params: list = []
    for holder in (op, _path_item_of(op, spec)):
        declared = holder.get("parameters")
        if isinstance(declared, list):
            params += declared
    out: list[tuple[str, dict]] = []
    seen: set[str] = set()
    for p in params:
        p = _resolve_ref(spec, p)
        name = p.get("name")
        if p.get("in") != "query" or not isinstance(name, str) or name in seen:
            continue
        seen.add(name)
        if p.get("style") == "deepObject":
            continue
        schema = _resolve_ref(spec, p.get("schema"))
        t = schema.get("type")
        if t == "object" or (t is None and isinstance(schema.get("properties"), dict)):
            out.append((name, p.get("schema")))
    return out


def query_body_param(op: dict, spec: dict) -> tuple[str, dict] | None:
    """The one query parameter the generator renders as the body, or None.
    With two or more there is no telling which is the body: none is lifted,
    and check 32 fires on the command that still sends them as query."""
    found = query_body_params(op, spec)
    return found[0] if len(found) == 1 else None


def count_query_body_spec_ops(specs_dir: Path = SPECS_DIR) -> int:
    """How many spec ops declare their body as a query parameter — the
    population check 32 guards, printed beside its count."""
    return sum(1 for sops in spec_ops_by_key(specs_dir).values()
               for sop in sops if query_body_params(sop.op, sop.spec))


def check_query_body_params(commands_dir: Path = COMMANDS_DIR,
                            specs_dir: Path = SPECS_DIR) -> list[dict]:
    """A write whose spec put the request body in the query, still rendered so.

    The Contact Center spec declares the DTO of six writes (POST/PUT of
    `/organization/{orgid}/team[/{id}]`, `/skill-profile[/{id}]`,
    `/agent-profile[/{id}]`) as a REQUIRED QUERY parameter whose schema is an
    object, with no `requestBody`. Rendered literally (live 2026-10-13):
    `cc-team create` required `--team-dto` even beside `--json-body` (exit 2),
    sent it as `?teamDTO=%7B…`, sent an empty body (400 "siteId: should not
    be null or blank"), and had no `--generate-json-body`. The parser now
    moves such a parameter into the body (ADR-16, `_lift_query_body`).

    For each POST/PUT/PATCH block with a spec op, the op's query-declared
    body parameters (query_body_params) are compared with what the block
    does. Defects: `sent as query param` (the block writes the name into
    `params`), `required option` (a `typer.Option(..., "--<flag>")` whose
    flag is the parameter's name), `no request body` (the rest_* call carries
    no `json=`), and — for a single parameter whose schema has properties —
    `no --generate-json-body`. Static only; no ack key (ADR-13 rules).

    Examined = every write block with a spec op, so an upstream spec that
    fixes the error reads a clean 0, never BLIND. A path several specs
    declare passes if any declares a real `requestBody` (under-report rather
    than fail a correct command). Blocks with no spec op are skipped and
    counted.
    """
    findings: list[dict] = []
    examined = skipped = 0
    blocks = iter_command_blocks(commands_dir)
    index = spec_ops_by_key(specs_dir)
    for block in blocks:
        if block.method not in _WRITE_METHODS:
            continue
        sops = index.get((block.method, block.npath))
        if not sops:
            skipped += 1
            continue
        examined += 1
        if any(sop.op.get("requestBody") for sop in sops):
            continue
        hits: dict[str, tuple] = {}
        for sop in sops:
            for name, schema in query_body_params(sop.op, sop.spec):
                hits.setdefault(name, (sop, schema))
        if not hits:
            continue
        text = block.text
        defects: list[str] = []
        if any(re.search(rf'params\[\s*["\']{re.escape(n)}["\']\s*\]', text)
               for n in hits):
            defects.append("sent as query param")
        squashed = {n.replace("-", "").replace("_", "").lower() for n in hits}
        if any(m.group(1).replace("-", "").lower() in squashed
               for m in _REQUIRED_OPTION.finditer(text)):
            defects.append("required option")
        calls = [_call_args(text, m.end()) for m in _WRITE_CALL.finditer(text)]
        if not calls or not all(re.search(r"\bjson\s*=", c) for c in calls):
            defects.append("no request body")
        if len(hits) == 1:
            sop, schema = next(iter(hits.values()))
            if (_object_props(sop.spec, schema)
                    and '"--generate-json-body"' not in text):
                defects.append("no --generate-json-body")
        if not defects:
            continue
        first = next(iter(hits.values()))[0]
        findings.append({
            "group": block.group,
            "command": block.command,
            "op": f"{block.method} {first.path}",
            "param": ", ".join(sorted(hits)),
            "defects": defects,
            "spec": ", ".join(sorted({s.spec_file for s in sops})),
        })
    return record_examined(
        "32", findings, examined,
        skipped + helper_skip_count("modules", "blocks", "specs"),
        "write commands")


CHECK_PRINT["32"] = (
    "write commands whose spec put the request body in the query",
    "write commands",
    lambda f: (f"wxcli {f['group']} {f['command']}  query param "
               f"{f['param']}: {', '.join(f['defects'])}  {f['op']}  "
               f"({f['spec']})"))


# ----------------------------------------------------------------- check 33

# The runtime calls that print the truncation note (src/wxcli/auth.py). Read,
# never imported.
_NOTE_METHODS = ("rest_get", "fetch_from_offset")
_NOTE_CALL = re.compile(r"\.(rest_get|fetch_from_offset)\(")
# What a runtime with no `remedies` parameter names: the pre-2026-10-13 note
# said "Re-run with --all …, or --offset N …" on every call, unconditionally.
_LEGACY_REMEDIES = ("all", "offset")
_PAGE_WALKERS = re.compile(r"\.(follow_pagination|follow_page_param|follow_scim)\(")
# The renderer's refusal of an ignored --offset (ADR-18): `if offset > 0:`
# followed, inside the if, by `raise typer.Exit(2)`.
_OFFSET_REFUSED = re.compile(
    r"^(\s*)if offset > 0:\n(?:\1\s+[^\n]*\n)*?\1\s+raise typer\.Exit\(2\)", re.M)
_HIDDEN_TRUE = re.compile(r"\bhidden\s*=\s*True\b")


def note_remedy_defaults(auth_src: str) -> dict[str, tuple] | None:
    """{"rest_get": (…), "fetch_from_offset": (…)}: what each note-printing
    method names when its caller passes no `remedies=` — the literal default
    of that parameter, or _LEGACY_REMEDIES when the method has none (the
    pre-fix runtime). None when the source does not parse, either method is
    missing, or a default is not a literal: the check cannot judge then."""
    try:
        tree = ast.parse(auth_src)
    except (SyntaxError, ValueError):
        return None
    found: dict[str, tuple] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.FunctionDef) or node.name not in _NOTE_METHODS:
            continue
        a = node.args
        positional = a.posonlyargs + a.args
        pairs = list(zip(positional[len(positional) - len(a.defaults):], a.defaults))
        pairs += [(arg, d) for arg, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None]
        named = {arg.arg for arg in positional + a.kwonlyargs}
        if "remedies" not in named:
            found[node.name] = _LEGACY_REMEDIES
            continue
        default = next((d for arg, d in pairs if arg.arg == "remedies"), None)
        try:
            value = ast.literal_eval(default) if default is not None else None
        except (ValueError, SyntaxError):
            return None
        if not isinstance(value, (tuple, list)):
            return None
        found[node.name] = tuple(value)
    return found if set(found) == set(_NOTE_METHODS) else None


def _call_remedies(args: str, default: tuple) -> tuple | None:
    """The remedies one note-printing call names: its literal `remedies=`, or
    `default`. None when the call does not parse or the value is not a
    literal."""
    try:
        call = ast.parse(f"_({args})", mode="eval").body
    except (SyntaxError, ValueError):
        return None
    for kw in getattr(call, "keywords", []):
        if kw.arg == "remedies":
            try:
                value = ast.literal_eval(kw.value)
            except (ValueError, SyntaxError):
                return None
            return tuple(value) if isinstance(value, (tuple, list)) else None
    return default


def _visible_option(text: str, flag: str) -> bool:
    """The block declares `flag` as an option that --help shows."""
    for m in _OPTION_DECL.finditer(text):
        args = _call_args(text, m.end())
        if f'"{flag}"' in args and not _HIDDEN_TRUE.search(args):
            return True
    return False


def check_paging_advice(commands_dir: Path = COMMANDS_DIR,
                        auth_py: Path | None = None) -> list[dict]:
    """The truncation note recommending a flag the command does not offer.

    `rest_get` and `fetch_from_offset` print "the server has more pages" and
    name the remedies their caller passes (`remedies=`); every generated
    command calls one of them. Live 2026-10-13 (ADR-18): `licenses show …
    --limit 2` printed "Re-run with --all", and `show` has no `--all`;
    `people list` advised `--offset 5`, which `/v1/people` ignores, so the
    note looped back to page one (the CLI now refuses that `--offset`).

    For every block that calls either method, the remedies each call names
    (its literal `remedies=`, else the default read from `auth_py`) are
    compared with what the block offers:
      * `--all` counts only if it is a visible option AND the block calls a
        page walker — a hidden inert `--all` (single-object `list*` reads) or
        a visible inert one (unpaged lists) is not a remedy;
      * `--offset` counts only if it is a visible option the block does not
        refuse (`if offset > 0: … raise typer.Exit(2)`).
    A runtime whose methods have no `remedies` parameter is the pre-fix one,
    which named both on every call. What it cannot see: whether an offered
    `--offset` is honoured by the server — a live-only fact, recorded in the
    `offset_ignored` set the generator reads, not here.

    Static only; no ack key (ADR-13 rules). Examined = blocks that call a
    note-printing method. A call whose `remedies=` is not a literal is
    skipped and counted; an unreadable runtime makes the run BLIND.
    """
    auth_py = Path(auth_py) if auth_py is not None else REPO / "src" / "wxcli" / "auth.py"
    findings: list[dict] = []
    examined = skipped = 0
    try:
        defaults = note_remedy_defaults(auth_py.read_text())
    except (OSError, UnicodeDecodeError):
        defaults = None
    if defaults is None:
        return record_examined("33", findings, 0, helper_skip_count("modules", "blocks"),
                               f"note-printing commands (runtime {auth_py.name} unreadable)")
    for block in iter_command_blocks(commands_dir):
        text = block.text
        calls = list(_NOTE_CALL.finditer(text))
        if not calls:
            continue
        advised: set[str] = set()
        readable = True
        for m in calls:
            args = _balanced_call_args(text, m.end())
            names = None if args is None else _call_remedies(args, defaults[m.group(1)])
            if names is None:
                readable = False
                break
            advised |= set(names)
        if not readable:
            skipped += 1
            continue
        examined += 1
        offered: set[str] = set()
        if _visible_option(text, "--all") and _PAGE_WALKERS.search(text):
            offered.add("all")
        refused = bool(_OFFSET_REFUSED.search(text))
        if _visible_option(text, "--offset") and not refused:
            offered.add("offset")
        wrong = sorted(advised & {"all", "offset"} - offered)
        if not wrong:
            continue
        why = []
        if "all" in wrong:
            why.append("no visible --all that reaches a page walker")
        if "offset" in wrong:
            why.append("refuses --offset (offset_ignored)" if refused
                       else "no visible --offset")
        findings.append({
            "group": block.group,
            "command": block.command,
            "advises": [f"--{r}" for r in wrong],
            "why": "; ".join(why),
        })
    return record_examined("33", findings, examined,
                           skipped + helper_skip_count("modules", "blocks"),
                           "note-printing commands")


CHECK_PRINT["33"] = (
    "truncation note recommends a flag the command does not offer",
    "note-printing commands",
    lambda f: (f"wxcli {f['group']} {f['command']}  advises "
               f"{', '.join(f['advises'])}: {f['why']}"))


# ----------------------------------------------------------------- check 34

# wxcc's drift check 5 (Plan 2 Task 18). `wxcc-flow` and `wxcc-toolkit` stop
# shipping: every flow command is a `wxcli` command now. The command word must
# start with a letter, so a flag (`--version`), a placeholder (`<command>`,
# `ACTIVITY`) or a version number is not a command, and the look-behind keeps
# a path (`~/.wxcc-flow/config.json`) or a longer name (`wxcc-flow-command-map`)
# out — that one needs no look-behind, `\s+` already refuses it.
LEGACY_CLI_TOKEN = re.compile(
    r"(?<![\w./-])(wxcc-flow|wxcc-toolkit)\s+([a-z][a-z0-9_-]*)")
COMMAND_MAP = Path("docs") / "merge" / "wxcc-flow-command-map.md"
# Task 21's row keys: 1-60 the wxcc manifest operations, H1-H10 the
# hand-written commands, F1-F11 the Custom Functions commands.
COMMAND_MAP_ROWS = frozenset([str(n) for n in range(1, 61)]
                             + [f"H{n}" for n in range(1, 11)]
                             + [f"F{n}" for n in range(1, 12)])
_MAP_ROW_KEY = re.compile(r"^(?:\d+|H\d+|F\d+)$")
_MAP_CELL_SPLIT = re.compile(r"(?<!\\)\|")   # `--force yes\|no` is one cell
_MAP_COMMAND_WORD = re.compile(r"^[a-z][a-z0-9-]*$")


def check_legacy_cli_tokens(patterns: tuple = None) -> list[dict]:
    """Half (i): a `wxcc-flow <word>` / `wxcc-toolkit <word>` command inside a
    code span of the docs check 2 scans (SCAN_PATTERNS).

    Read by the same code_spans as check 2 — fenced lines and inline code,
    shell comments in a fence skipped — so prose that names the old tool is not
    a finding, and a runnable example is. Scans LEGACY_SCAN_PATTERNS
    (SCAN_PATTERNS, which includes docs/templates, plus docs/examples). wxcc's docs moved
    in with Plan 3 (they sat under wxcc/, outside the scan set, in Plan 2); a
    moved doc fails the gate until it is rewritten through the command map.
    Examined = code spans read.
    """
    patterns = LEGACY_SCAN_PATTERNS if patterns is None else patterns
    findings: list[dict] = []
    spans = 0
    files = sorted({f for pat in patterns for f in tracked_files(pat)
                    if f.endswith(".md")})
    for rel in files:
        try:
            text = (REPO / rel).read_text()
        except (OSError, UnicodeDecodeError):
            continue
        for lineno, span in code_spans(text):
            spans += 1
            for m in LEGACY_CLI_TOKEN.finditer(span):
                findings.append({"file": rel, "line": lineno,
                                 "ref": f"{m.group(1)} {m.group(2)}"})
    return record_examined("34i", findings, spans, 0,
                           f"code spans in {len(files)} scanned docs")


def check_command_map(surface: dict, top_level: set, path: Path | None = None,
                      expected_rows=COMMAND_MAP_ROWS) -> list[dict]:
    """Half (ii): every "New command" cell of the wxcc-flow command map names a
    registered command, extension commands included (build_cli_surface merges
    _lazy.GROUP_EXTENSIONS).

    The command is the cell's first code span that starts with `wxcli `: its
    first word is a top-level command (`init`), a callback-only group
    (`configure`, which has no commands), or a registered group, and after a
    group with commands the next word must be one of them. A cell
    with no such span (`none`, a `python -m tools…` dev tool) is skipped and
    counted. A key of `expected_rows` with no row, or a repeated key, is a
    finding too, so a deleted row cannot pass quietly. A missing map makes the
    run BLIND: retire this half in the commit that retires the map.
    """
    path = REPO / COMMAND_MAP if path is None else Path(path)
    findings: list[dict] = []
    examined = skipped = 0
    try:
        text = path.read_text()
    except (OSError, UnicodeDecodeError):
        return record_examined("34ii", findings, 0, 0,
                               f"command-map rows ({path.name} unreadable)")
    seen: dict[str, int] = {}
    for lineno, line in enumerate(text.splitlines(), 1):
        cells = [c.strip() for c in _MAP_CELL_SPLIT.split(line)]
        if len(cells) < 5 or not _MAP_ROW_KEY.match(cells[1]):
            continue
        row = cells[1]
        seen[row] = seen.get(row, 0) + 1
        span = next((s for s in re.findall(r"`([^`]+)`", cells[3])
                     if s.startswith("wxcli ")), None)
        if span is None:
            skipped += 1
            continue
        examined += 1
        words = span.split()
        group = words[1]
        command = (words[2] if len(words) > 2
                   and _MAP_COMMAND_WORD.match(words[2]) else None)
        problem = None
        if group in surface:
            # A group with no commands is callback-only and runs by itself
            # (`wxcli configure`); any other group needs a command word.
            if command is None:
                if surface[group]:
                    problem = f"names group '{group}' but no command"
            elif command not in surface[group]:
                problem = f"command '{command}' is not registered in group '{group}'"
        elif group not in top_level:
            problem = f"'{group}' is neither a registered group nor a top-level command"
        if problem:
            findings.append({"row": row, "line": lineno, "cited": span,
                             "problem": problem})
    for row in sorted(set(expected_rows) - set(seen)):
        findings.append({"row": row, "line": 0, "cited": "",
                         "problem": "row missing from the map"})
    for row in sorted(r for r, n in seen.items() if n > 1):
        findings.append({"row": row, "line": 0, "cited": "",
                         "problem": f"row key appears {seen[row]} times"})
    return record_examined("34ii", findings, examined, skipped,
                           "command-map rows naming a wxcli command")


CHECK_PRINT["35"] = (
    "documented commands whose new request fields/values no doc section names",
    "documented commands",
    lambda f: f"{f['cmd']:40} {f['key'].split(' ', 2)[2]:40} {', '.join(f['docs'])}",
)
CHECK_PRINT["34i"] = (
    "(i) wxcc-flow / wxcc-toolkit commands in scanned docs",
    "code spans",
    lambda f: f"{f['file']}:{f['line']}  {f['ref']}  (rewrite via the command map)")
CHECK_PRINT["34ii"] = (
    "(ii) command-map rows whose new command does not resolve",
    "command-map rows",
    lambda f: (f"row {f['row']}"
               + (f" (line {f['line']}) `{f['cited']}`" if f["line"] else "")
               + f": {f['problem']}"))



# ----------------------------------------------------------------- check 36

# One rendered option per line: `name: str = typer.Option(None, "--flag", help="…")`.
_OPTION_LINE = re.compile(
    r'typer\.Option\(\s*(?:\.\.\.|None|True|False|"[^"]*")\s*,\s*'
    r'"--(?P<flag>[^"/\s]+)(?:/--[^"\s]+)?"(?P<rest>[^\n]*)')
_HELP_ARG = re.compile(r'help="((?:[^"\\]|\\.)*)"')


def _kebab(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "-", str(name)).lower()


def _squash(name: str) -> str:
    """A flag or wire name with everything but letters and digits dropped, so
    `--channel-types` and `channelTypes` compare equal."""
    return re.sub(r"[^a-z0-9]", "", str(name).lower())


def _param_enum(spec: dict, schema) -> tuple[list, bool]:
    """(enum values, is_array) for one parameter schema: `$ref` followed, and
    for `type: array` the resolved `items`. The gate's own copy of
    `openapi_parser._resolve_param_schema` (audit F7), kept independent so the
    check is an oracle for the generator rather than a restatement of it."""
    node = _resolve_ref(spec, schema)
    is_array = node.get("type") == "array"
    if is_array:
        node = _resolve_ref(spec, node.get("items"))
    values = node.get("enum")
    return (list(values) if isinstance(values, list) else []), is_array


def _option_helps(text: str) -> dict[str, str]:
    """{squashed flag: unescaped help text} for each option line of a block.
    An option with no `help=` string maps to ''."""
    out: dict[str, str] = {}
    for m in _OPTION_LINE.finditer(text):
        h = _HELP_ARG.search(m.group("rest"))
        help_text = (h.group(1).replace('\\"', '"').replace("\\\\", "\\")
                     if h else "")
        out.setdefault(_squash(m.group("flag")), help_text)
    return out


def check_query_enum_help(commands_dir: Path = COMMANDS_DIR,
                          specs_dir: Path = SPECS_DIR,
                          operation_overrides: dict | None = None) -> list[dict]:
    """A query option whose spec declares an enum must list every value in its
    `help=` (audit F7).

    `parse_parameters` read `enum` off the raw schema, so a choice list behind
    a `$ref` (`pstn list-available-numbers --action`) or under `items`
    (`cc-tasks list --channel-types`) never reached `--help`, and a list of
    more than 12 values was replaced by "(use --help for choices)". Live
    2026-11-10: a wrong guess at the missing choices cost a failed call
    (400, and 500 on the pstn command).

    For each command block with a spec op, every query parameter whose schema
    resolves (through `$ref`, and `items` for an array) to an enum is looked up
    among the block's options; each enum value must appear in that option's
    help, compared case-insensitively (the renderer folds case variants into
    one). A parameter with no option (auto-injected, or the unified paging
    flags) is not part of the population. An option a per-operation
    `param_help` override replaces is skipped and counted — that override
    replaces the help by design. A path several specs declare passes if any
    spec's reading is satisfied. No ack key (ADR-13 rules).

    Examined = options examined; blocks with no spec op and overridden options
    are skipped and counted.
    """
    if operation_overrides is None:
        operation_overrides = load_operation_overrides()
    findings: list[dict] = []
    examined = skipped = 0
    blocks = iter_command_blocks(commands_dir)
    index = spec_ops_by_key(specs_dir)
    for block in blocks:
        sops = index.get((block.method, block.npath))
        if not sops:
            skipped += 1
            continue
        helps = _option_helps(block.text)
        per_param: dict[str, list[tuple]] = {}
        for sop in sops:
            resolved = _resolved_op_overrides(
                operation_overrides, sop.spec, sop.spec_file).get(
                    (sop.method, sop.path), {})
            overridden = set((resolved.get("param_help") or {}))
            for name, schema in _query_params(sop.op, sop.spec).items():
                if _squash(name) not in helps:
                    continue
                values, is_array = _param_enum(sop.spec, schema)
                if not values:
                    continue
                per_param.setdefault(name, []).append(
                    (sop, values, is_array, name in overridden))
        for name, readings in per_param.items():
            if all(r[3] for r in readings):
                skipped += 1
                continue
            examined += 1
            help_text = helps[_squash(name)].lower()
            missing_by_spec = []
            for sop, values, is_array, overridden in readings:
                if overridden:
                    continue
                missing = [str(v) for v in values if str(v).lower() not in help_text]
                if not missing:
                    missing_by_spec = []
                    break
                missing_by_spec.append((sop, missing, is_array))
            if not missing_by_spec:
                continue
            sop, missing, is_array = missing_by_spec[0]
            findings.append({
                "group": block.group,
                "command": block.command,
                "op": f"{block.method} {sop.path}",
                "param": name,
                "array": is_array,
                "missing": missing,
                "spec": ", ".join(sorted({s.spec_file for s, _, _ in missing_by_spec})),
            })
    return record_examined(
        "36", findings, examined,
        skipped + helper_skip_count("modules", "blocks", "specs"),
        "enum query options")


CHECK_PRINT["36"] = (
    "query options whose --help omits a choice the spec declares",
    "enum query options",
    lambda f: (f"wxcli {f['group']} {f['command']} --{_kebab(f['param'])}"
               f"{' (array)' if f['array'] else ''}  missing: "
               f"{', '.join(f['missing'][:8])}"
               f"{' ...' if len(f['missing']) > 8 else ''}  {f['op']}  ({f['spec']})"))


# ----------------------------------------------------------------- check 37

def _readonly_props(spec: dict, op: dict) -> list[str]:
    """Top-level request-body properties of `op` that resolve `readOnly: true`
    (their own schema, or the one they `$ref`)."""
    props = _object_props(spec, body_schema(op, spec))
    return [name for name, prop in props.items()
            if isinstance(prop, dict)
            and (prop.get("readOnly") is True
                 or _resolve_ref(spec, prop).get("readOnly") is True)]


def check_readonly_flags(commands_dir: Path = COMMANDS_DIR,
                         specs_dir: Path = SPECS_DIR) -> list[dict]:
    """A write command that offers a server-assigned (`readOnly`) body field
    (audit F6).

    `parse_request_body` ignored `readOnly: true`, so `createdTime` and
    `lastUpdatedTime` of a shared Contact Center DTO became flags on 22
    commands and keys of every `--generate-json-body` skeleton. The server
    ignores them (live 2026-11-10, `cc-work-types create --created-time 1000`
    returned the server's own clock): extra flags that at best do nothing.

    For each POST/PUT/PATCH block with a spec op, the top-level request
    properties that resolve `readOnly: true` (every declaring spec must agree)
    are compared with what the block does. Defects: `flag write` (a
    `body["<name>"] = …` line) and `skeleton key` (the command's
    `_BODY_SKELETON_<FUNCTION>` constant has the name as a top-level key).
    Top level only: a nested readOnly property is part of a nested object the
    caller may be echoing back. No ack key (ADR-13 rules).

    Examined = every write block with a spec op that declares a body with
    properties, so a spec that drops its readOnly markers reads a clean 0.
    Blocks with no spec op are skipped and counted.
    """
    findings: list[dict] = []
    examined = skipped = 0
    blocks = iter_command_blocks(commands_dir)
    index = spec_ops_by_key(specs_dir)
    sources: dict[str, str] = {}
    for block in blocks:
        if block.method not in _WRITE_METHODS:
            continue
        sops = index.get((block.method, block.npath))
        if not sops:
            skipped += 1
            continue
        if not any(_object_props(sop.spec, body_schema(sop.op, sop.spec))
                   for sop in sops):
            continue
        examined += 1
        names = set.intersection(*(set(_readonly_props(sop.spec, sop.op))
                                   for sop in sops))
        if not names:
            continue
        text = block.text
        writes = sorted(n for n in names if re.search(
            rf'body\[\s*["\']{re.escape(n)}["\']\s*\]\s*=', text))
        skeleton_keys: list[str] = []
        fn = re.search(r"^def (\w+)\(", text, re.M)
        if fn:
            if block.module not in sources:
                try:
                    sources[block.module] = (
                        Path(commands_dir) / f"{block.module}.py").read_text()
                except (OSError, UnicodeDecodeError):
                    sources[block.module] = ""
            m = re.search(rf"^_BODY_SKELETON_{re.escape(fn.group(1).upper())}"
                          r"\s*=\s*('.*?'|\".*?\")\s*$", sources[block.module], re.M)
            if m:
                try:
                    skel = json.loads(ast.literal_eval(m.group(1)))
                except (ValueError, SyntaxError):
                    skel = None
                if isinstance(skel, dict):
                    skeleton_keys = sorted(n for n in names if n in skel)
        if not (writes or skeleton_keys):
            continue
        defects = []
        if writes:
            defects.append("flag write")
        if skeleton_keys:
            defects.append("skeleton key")
        findings.append({
            "group": block.group,
            "command": block.command,
            "op": f"{block.method} {sops[0].path}",
            "props": sorted(set(writes) | set(skeleton_keys)),
            "defects": defects,
            "spec": ", ".join(sorted({s.spec_file for s in sops})),
        })
    return record_examined(
        "37", findings, examined,
        skipped + helper_skip_count("modules", "blocks", "specs"),
        "write commands with a request body")


CHECK_PRINT["37"] = (
    "write commands that offer a readOnly (server-assigned) body field",
    "write commands",
    lambda f: (f"wxcli {f['group']} {f['command']}  {', '.join(f['props'])}: "
               f"{', '.join(f['defects'])}  {f['op']}  ({f['spec']})"))


# ----------------------------------------------------------------- check 38

# Advisory lines a check reports but never fails on: {"NN": [finding, ...]},
# reset by each call of the check that owns the key.
CHECK_ADVISORIES: dict[str, list[dict]] = {}

# `name: str = typer.Option(None, "--flag", …` — the parameter AND its flag.
_PARAM_OPTION = re.compile(
    r'^\s+(?P<param>\w+): \w+ = typer\.Option\(\s*(?:\.\.\.|None|True|False|"[^"]*")'
    r'\s*,\s*"--(?P<flag>[^"/\s]+)', re.M)
_BODY_WRITE = re.compile(
    r'body\[\s*["\'](?P<name>[^"\']+)["\']\s*\]\s*=\s*(?P<param>\w+)\s*$', re.M)


def _composed_enum(spec: dict, node, depth: int = 0) -> list | None:
    """The enum a property resolves to through `$ref`, `allOf`, `oneOf` and
    `anyOf` (ordered union over members), or None when it has none."""
    node = _resolve_ref(spec, node)
    if depth > 8 or not node:
        return None
    if isinstance(node.get("enum"), list):
        return list(node["enum"])
    values: list = []
    for key in ("allOf", "oneOf", "anyOf"):
        members = node.get(key)
        for member in members if isinstance(members, list) else ():
            values += _composed_enum(spec, member, depth + 1) or []
    return list(dict.fromkeys(values)) or None


def check_composed_property_flags(commands_dir: Path = COMMANDS_DIR,
                                  specs_dir: Path = SPECS_DIR) -> list[dict]:
    """A body property that is an object or an array, rendered as a scalar flag
    (audit F2).

    `parse_request_body` resolved a property's direct `$ref` but typed anything
    without a `type` key as "string", so `{allOf: [{$ref: <object>}]}` became
    `--default-action DEFAULT_ACTION` on `ai-receptionist create`: the text was
    written into the body where the API wants an object, and the generated
    `Example:` line was that exact call. Check 13 is satisfied by any flag, so
    a wrong flag passed it.

    For every `body["<name>"] = <param>` write of a POST/PUT/PATCH block whose
    `<param>` is a scalar `typer.Option`, the spec property is resolved through
    `$ref`, `allOf`, `oneOf` and `anyOf` (a `oneOf`/`anyOf` body is read across
    its branches); one that resolves to an object or an array fires. Every
    declaring spec must agree (under-report rather than fail a correct
    command). ADVISORY, never gated: a property that resolves to an enum
    through composition whose option help omits a value
    (`CHECK_ADVISORIES["38"]`). No ack key (ADR-13 rules).

    Examined = body writes joined to a property the spec declares; blocks with
    no spec op are skipped and counted.
    """
    findings: list[dict] = []
    advisories: list[dict] = []
    examined = skipped = 0
    blocks = iter_command_blocks(commands_dir)
    index = spec_ops_by_key(specs_dir)
    for block in blocks:
        if block.method not in _WRITE_METHODS:
            continue
        sops = index.get((block.method, block.npath))
        if not sops:
            skipped += 1
            continue
        flags = {m.group("param"): m.group("flag")
                 for m in _PARAM_OPTION.finditer(block.text)}
        helps = _option_helps(block.text)
        cands = [_body_prop_candidates(sop.spec, _raw_body_schema(sop.op, sop.spec) or {})
                 for sop in sops]
        seen: set[str] = set()
        for m in _BODY_WRITE.finditer(block.text):
            name, param = m.group("name"), m.group("param")
            if param not in flags or name in seen:
                continue
            props = [c.get(name) for c in cands]
            if not any(props):
                continue
            seen.add(name)
            examined += 1
            shapes = [_composed_shape(sop.spec, p)
                      for sop, plist in zip(sops, props) for p in plist or ()]
            if shapes and all(sh in ("object", "array") for sh in shapes):
                findings.append({
                    "group": block.group, "command": block.command,
                    "op": f"{block.method} {sops[0].path}",
                    "field": name, "flag": f"--{flags[param]}",
                    "shape": shapes[0],
                    "spec": ", ".join(sorted({s.spec_file for s in sops}))})
                continue
            # Advisory: a composed property's enum must reach the help.
            help_text = helps.get(_squash(flags[param]), "").lower()
            for sop, plist in zip(sops, props):
                for p in plist or ():
                    if not isinstance(p, dict) or not (
                            "$ref" in p or any(k in p for k in
                                               ("allOf", "oneOf", "anyOf"))):
                        continue
                    values = _composed_enum(sop.spec, p)
                    missing = [str(v) for v in values or ()
                               if str(v).lower() not in help_text]
                    if missing:
                        advisories.append({
                            "group": block.group, "command": block.command,
                            "op": f"{block.method} {sops[0].path}",
                            "field": name, "flag": f"--{flags[param]}",
                            "missing": missing, "spec": sop.spec_file})
                        break
                else:
                    continue
                break
    CHECK_ADVISORIES["38"] = advisories
    return record_examined(
        "38", findings, examined,
        skipped + helper_skip_count("modules", "blocks", "specs"),
        "scalar body flags")


CHECK_PRINT["38"] = (
    "composed body properties rendered as a text flag",
    "scalar body flags",
    lambda f: (f"wxcli {f['group']} {f['command']} {f['flag']}  "
               f"{f['field']} is an {f['shape']}  {f['op']}  ({f['spec']})"))


# ----------------------------------------------------------------- check 39

def _schema_required(spec: dict, schema, depth: int = 0) -> list[str]:
    """`required` of a schema, `$ref` followed and `allOf` members merged."""
    schema = _resolve_ref(spec, schema)
    if depth > 8 or not schema:
        return []
    out = list(schema.get("required") or [])
    members = schema.get("allOf")
    for member in members if isinstance(members, list) else ():
        out += _schema_required(spec, member, depth + 1)
    return list(dict.fromkeys(out))


def _top_level_alternatives(spec: dict, op: dict) -> tuple[list, dict] | None:
    """(branch schemas, the body's own non-branch part) when `op`'s request
    body is a top-level `oneOf`/`anyOf`, else None."""
    node = _resolve_ref(spec, _raw_body_schema(op, spec) or {})
    for key in ("oneOf", "anyOf"):
        members = node.get(key)
        if isinstance(members, list) and members:
            return members, {k: v for k, v in node.items() if k != key}
    return None


def _block_skeleton(block: "CommandBlock", commands_dir: Path,
                    sources: dict[str, str]):
    """The parsed `_BODY_SKELETON_<FUNCTION>` constant of `block`'s command, or
    None (no such constant, or it is not JSON)."""
    fn = re.search(r"^def (\w+)\(", block.text, re.M)
    if not fn:
        return None
    if block.module not in sources:
        try:
            sources[block.module] = (
                Path(commands_dir) / f"{block.module}.py").read_text()
        except (OSError, UnicodeDecodeError):
            sources[block.module] = ""
    m = re.search(rf"^_BODY_SKELETON_{re.escape(fn.group(1).upper())}"
                  r"\s*=\s*('.*?'|\".*?\")\s*$", sources[block.module], re.M)
    if not m:
        return None
    try:
        return json.loads(ast.literal_eval(m.group(1)))
    except (ValueError, SyntaxError):
        return None


# The runnable example's `--json-body '<minimal skeleton>'`. In the source the
# docstring's newlines are the two characters backslash-n.
_EXAMPLE_JSON = re.compile(
    r"\\nExample: wxcli [^\n]*?--json-body '(?P<j>\{.*?\})'(?=\\n|\"\"\")")


def check_oneof_bodies(commands_dir: Path = COMMANDS_DIR,
                       specs_dir: Path = SPECS_DIR) -> list[dict]:
    """A `oneOf`/`anyOf` request body read as if it were `allOf` (audit F3).

    `_resolve_schema_node` merged a top-level `oneOf` body's branches with
    `dict.update` and concatenated their `required` lists, so
    `cc-agent-summaries create` required `--interaction-id` AND
    `--agent-ci-user-id` together and its `--search-type` offered only the last
    branch's value; `cc-tasks create-tasks` marked `--channel` required on the
    one branch its own help says it does not apply to. Check 30 accepts "a
    `oneOf` of closed branches accepts their union" by design, check 13 passes
    because every unioned field has a flag.

    For a POST/PUT/PATCH block whose spec request body is a top-level
    `oneOf`/`anyOf`:

      (a) `kind: required` — the rendered `_missing = [...]` must be a subset of
          the intersection of the branches' required fields (plus the body's
          own);
      (b) `kind: enum` — every enum that varies by branch must be fully listed
          in that option's help, compared case-insensitively;
      (c) `kind: example` / `skeleton` — the `Example: … --json-body '<minimal>'`
          must equal `_schema_to_example(first branch, required_only=True)` and
          the `_BODY_SKELETON_<FUNCTION>` constant `_schema_to_example(first
          branch)`: one valid body, never a mix of branches.

    Every declaring spec must agree (a finding needs every reading to fail).
    No ack key (ADR-13 rules). Examined = blocks whose spec op has such a body;
    blocks with no spec op are skipped and counted.
    """
    from tools.openapi_parser import _schema_to_example

    findings: list[dict] = []
    examined = skipped = 0
    blocks = iter_command_blocks(commands_dir)
    index = spec_ops_by_key(specs_dir)
    sources: dict[str, str] = {}
    for block in blocks:
        if block.method not in _WRITE_METHODS:
            continue
        sops = index.get((block.method, block.npath))
        if not sops:
            skipped += 1
            continue
        readings = [(sop, alt) for sop in sops
                    if (alt := _top_level_alternatives(sop.spec, sop.op))]
        if not readings:
            continue
        examined += 1
        helps = _option_helps(block.text)
        miss = re.search(r"_missing = \[f for f in (\[[^\]]*\]) if", block.text)
        try:
            rendered = list(ast.literal_eval(miss.group(1))) if miss else []
        except (ValueError, SyntaxError):
            rendered = []
        skeleton = _block_skeleton(block, commands_dir, sources)
        ex = _EXAMPLE_JSON.search(block.text)
        try:
            example = json.loads(ex.group("j")) if ex else None
        except ValueError:
            example = None

        per_kind: dict[str, list[list[str]]] = {}
        for sop, (branches, own) in readings:
            spec = sop.spec
            req_sets = [set(_schema_required(spec, b)) | set(_schema_required(spec, own))
                        for b in branches]
            shared = set.intersection(*req_sets)
            per_kind.setdefault("required", []).append(
                sorted(f for f in rendered if f not in shared))
            # (b) enums that vary by branch
            enums: dict[str, list[tuple]] = {}
            for b in branches:
                for name, props in _body_prop_candidates(spec, b).items():
                    values = _composed_enum(spec, props[0])
                    if values:
                        enums.setdefault(name, []).append(
                            tuple(str(v) for v in values))
            bad = []
            for name, per_branch in enums.items():
                if len(set(per_branch)) < 2:
                    continue
                flag = helps.get(_squash(name))
                if flag is None:
                    continue
                union = list(dict.fromkeys(v for e in per_branch for v in e))
                gone = [v for v in union if v.lower() not in flag.lower()]
                if gone:
                    bad.append(f"{name}: {', '.join(gone)}")
            per_kind.setdefault("enum", []).append(bad)
            # (c) the first branch alone
            props = {**(own.get("properties") or {}),
                     **{n: ps[0] for n, ps in
                        _body_prop_candidates(spec, branches[0]).items()}}
            props = {n: p for n, p in props.items()
                     if not (isinstance(p, dict) and (
                         p.get("readOnly") is True
                         or _resolve_ref(spec, p).get("readOnly") is True))}
            first = {"type": "object", "properties": props,
                     "required": list(dict.fromkeys(
                         _schema_required(spec, own) + _schema_required(spec, branches[0])))}
            full = _schema_to_example(first, spec)
            minimal = _schema_to_example(first, spec, required_only=True)
            per_kind.setdefault("skeleton", []).append(
                ["differs"] if skeleton is not None and skeleton != full else [])
            per_kind.setdefault("example", []).append(
                ["differs"] if example is not None and example != minimal else [])
        for kind, per_spec in per_kind.items():
            if per_spec and all(per_spec):
                fields = per_spec[0]
                findings.append({
                    "group": block.group, "command": block.command,
                    "op": f"{block.method} {readings[0][0].path}",
                    "kind": kind, "fields": fields,
                    "spec": ", ".join(sorted({s.spec_file for s, _ in readings}))})
    return record_examined(
        "39", findings, examined,
        skipped + helper_skip_count("modules", "blocks", "specs"),
        "oneOf/anyOf request bodies")


CHECK_PRINT["39"] = (
    "oneOf/anyOf request bodies read as allOf",
    "oneOf/anyOf request bodies",
    lambda f: (f"wxcli {f['group']} {f['command']}  {f['kind']}: "
               f"{', '.join(f['fields'])}  {f['op']}  ({f['spec']})"))


# ----------------------------------------------------------------- check 40

_BODY_WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")
# What a rendered block's flag path (the `else:` of `if json_body:`) builds.
# `body = {}` is an object; `body = [patch_op]` an array whose elements are
# patch operations; the "JSON array" refusal is a command that sends an array
# only when --json-body supplies it.
_FLAG_BODY_OBJECT = re.compile(r"^\s+body = \{\}\s*$", re.M)
_FLAG_BODY_PATCH = re.compile(r"^\s+body = \[patch_op\]\s*$", re.M)
_FLAG_BODY_ARRAY_REFUSAL = re.compile(r"body is a JSON array; pass it with --json-body")


def check_body_shape(commands_dir: Path = COMMANDS_DIR,
                     specs_dir: Path = SPECS_DIR) -> list[dict]:
    """The top-level JSON type a command's flag path sends must be the type the
    spec's request body declares (audit F1).

    `parse_operation` chose the patch-array renderer from the media type alone,
    so a PATCH whose body is a plain object (`meetings update-meetings`, HTTP
    400 live 2026-11-10) or an array of strings (`cc-journey
    delete-person-id-workspace-id`) was built as `[patch_op]`. Check 13 judges
    the `Example:`, 14 the skeleton, 30 documented keys, 32 where the body is
    declared; none reads the SHAPE the flags build.

    For a POST/PUT/PATCH/DELETE block whose spec op declares a JSON body:

      kind `type` — what the flag path builds (object, or array) differs from
          the type of the parser's RESOLVED schema (`openapi_parser
          .request_body_shape`: `$ref` followed, and an `allOf` composed;
          the gate's raw `body_schema` would see the springfox placeholder);
      kind `item` — an `op_array` body (an array of JSON Patch operations)
          whose block has no `patch_op["<key>"]` for a required item key, or
          an `array` body (any other array) whose flags wrap `patch_op`
          elements the spec does not declare.

    Exempt, counted as skipped: `op` (one patch operation, which the wire wraps
    in an array), `string` and `untyped` bodies, and a block whose flag path is
    not one of the three recognised builds. Every declaring spec must agree (a
    finding needs every reading to fail). No ack key (ADR-13 rules). Examined =
    blocks whose spec op declares an object, array or op_array body.
    """
    from tools.openapi_parser import _classify_body, _request_body_schema

    findings: list[dict] = []
    examined = skipped = 0
    blocks = iter_command_blocks(commands_dir)
    index = spec_ops_by_key(specs_dir)
    for block in blocks:
        if block.method not in _BODY_WRITE_METHODS:
            continue
        sops = index.get((block.method, block.npath))
        if not sops:
            skipped += 1
            continue
        readings = []
        for sop in sops:
            try:
                schema = _request_body_schema(sop.op, sop.spec)
                if schema is None:
                    continue
                readings.append((sop, *_classify_body(sop.spec, schema)))
            except (KeyError, TypeError, AttributeError):
                continue
        if not readings:
            continue
        built: set[str] = set()
        if _FLAG_BODY_OBJECT.search(block.text):
            built.add("object")
        if _FLAG_BODY_PATCH.search(block.text) or _FLAG_BODY_ARRAY_REFUSAL.search(block.text):
            built.add("array")
        judged = [r for r in readings if r[1] in ("object", "array", "op_array")]
        if not judged or len(built) != 1:
            skipped += 1
            continue
        examined += 1
        sent = next(iter(built))
        patch_elements = bool(_FLAG_BODY_PATCH.search(block.text))
        per_kind: dict[str, list[dict | None]] = {"type": [], "item": []}
        for sop, shape, resolved in judged:
            declared = "object" if shape == "object" else "array"
            per_kind["type"].append(
                {"declared": declared, "sent": sent, "fields": [],
                 "spec": sop.spec_file} if declared != sent else None)
            missing: list[str] = []
            if sent != "array":
                pass   # the type rule has already fired; no elements are built
            elif shape == "op_array":
                missing = [k for k in (resolved.get("required") or [])
                           if f'patch_op["{k}"]' not in block.text]
            elif shape == "array" and patch_elements:
                missing = ["patch_op"]
            per_kind["item"].append(
                {"declared": declared, "sent": sent, "fields": missing,
                 "spec": sop.spec_file} if missing else None)
        for kind, per_spec in per_kind.items():
            if per_spec and all(per_spec):
                first = per_spec[0]
                findings.append({
                    "group": block.group, "command": block.command,
                    "op": f"{block.method} {judged[0][0].path}", "kind": kind,
                    "declared": first["declared"], "sent": first["sent"],
                    "fields": first["fields"],
                    "spec": ", ".join(sorted({p["spec"] for p in per_spec}))})
    return record_examined(
        "40", findings, examined,
        skipped + helper_skip_count("modules", "blocks", "specs"),
        "request bodies")


CHECK_PRINT["40"] = (
    "request body shape",
    "request bodies",
    lambda f: (f"wxcli {f['group']} {f['command']}  {f['kind']}: spec declares "
               f"{f['declared']}, flags send {f['sent']}"
               + (f" (missing: {', '.join(f['fields'])})" if f['fields'] else "")
               + f"  {f['op']}  ({f['spec']})"))


# ----------------------------------------------------------------- check 41

_POSITIONAL_ARG = re.compile(r"^    (\w+)\s*:\s*[\w\[\], .|]+=\s*typer\.Argument\(", re.M)
_URL_FSTRING_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def check_positional_order(commands_dir: Path = COMMANDS_DIR) -> list[dict]:
    """A command's positional arguments must follow the URL (audit F5).

    The spec lists an operation's path parameters in whatever order its author
    typed them, and the renderer used to take that order: `cc-flow publish`
    read `FLOW_ID PROJECT_ID` for `.../project/{project_id}/flows/{flow_id}`
    while `cc-flow export` on the same resource read `PROJECT_ID FLOW_ID`, so
    an agent that learned one built the other backwards and sent a flow id
    where a project id belongs. Checks 10/11b judge a DOCUMENTED call against
    the declaration; none judges the declaration against the URL.

    A pure source check, no spec: for each command block, the `typer.Argument`
    parameters (declaration order) that also appear as `{name}` in a
    `url = f"..."` of the block must be in the order of their first
    placeholder in that URL. An argument the URL does not mention (a body or
    query value) is not judged; a block with fewer than two such arguments has
    no order to judge and is skipped and counted. With several URLs in a block
    (a paged walker), each is judged and one finding names the first that
    disagrees. No ack key (ADR-13 rules). Examined = blocks with two or more
    arguments that appear in a URL.
    """
    findings: list[dict] = []
    examined = skipped = 0
    for block in iter_command_blocks(commands_dir):
        args = _POSITIONAL_ARG.findall(block.text)
        urls = _BLOCK_URL.findall(block.text)
        if len(args) < 2 or not urls:
            skipped += 1
            continue
        judged = False
        bad = None
        for url in urls:
            in_url = [n for n in _URL_FSTRING_PLACEHOLDER.findall(url) if n in args]
            wanted = list(dict.fromkeys(in_url))
            if len(wanted) < 2:
                continue
            judged = True
            declared = [a for a in args if a in wanted]
            if declared != wanted and bad is None:
                bad = {"declared": declared, "url": wanted}
        if not judged:
            skipped += 1
            continue
        examined += 1
        if bad:
            findings.append({
                "group": block.group, "command": block.command,
                "arguments": bad["declared"], "url_order": bad["url"]})
    return record_examined(
        "41", findings, examined,
        skipped + helper_skip_count("modules", "blocks"),
        "multi-argument commands")


CHECK_PRINT["41"] = (
    "positional order vs URL",
    "multi-argument commands",
    lambda f: (f"wxcli {f['group']} {f['command']}  arguments "
               f"{' '.join(a.upper() for a in f['arguments'])}, "
               f"URL order {' '.join(a.upper() for a in f['url_order'])}"))


# ----------------------------------------------------------------- check 42

# The two operations whose OPTIONAL `X-ORGANIZATION-ID` header is deliberately
# not rendered: the call already returns the same 200 without it, so an option
# would change nothing a working command does. Keyed (METHOD, raw spec path),
# re-validated on every run: an entry whose operation vanished, or whose header
# is gone or became required, is a `stale-exception` finding, and an optional
# X-ORGANIZATION-ID on any THIRD operation that is not sent is `dropped`.
HEADER_OPTIONAL_ORG_EXCEPTIONS: dict[tuple[str, str], str] = {
    ("GET", "/search/v2/meta"): (
        "cc-search-metadata list. Live 2026-11-10: header=real, none and "
        "query=real all 200 with the same body; header=bogus 401. Read, not "
        "needed. docs/audit/claude-fable-5-2/live_f4_headers_round3.md § 5"),
    ("PUT", "/v1/data/updateExternal"): (
        "external-data-updates update. Untested live; follows /search/v2/meta "
        "by analogy (same header, same optional declaration, same CC host). "
        "docs/audit/claude-fable-5-2/live_f4_headers_round3.md § 5"),
}

_ORG_HEADER_INJECT = re.compile(
    r'headers\["X-ORGANIZATION-ID"\] = get_cc_org_id\(api\.session\)', re.I)


def _spec_header_params(sop: SpecOp) -> dict[str, bool]:
    """{header name: required} for the op, path-level parameters included,
    `$ref` resolved, transport headers excluded (the parser's own reader)."""
    from tools.openapi_parser import parse_header_parameters
    paths = sop.spec.get("paths") if isinstance(sop.spec, dict) else None
    item = paths.get(sop.path) if isinstance(paths, dict) else None
    try:
        fields = parse_header_parameters(sop.op, item if isinstance(item, dict) else {},
                                         sop.spec)
    except (KeyError, TypeError, AttributeError):
        return {}
    return {f.name: f.required for f in fields}


def check_header_params(commands_dir: Path = COMMANDS_DIR,
                        specs_dir: Path = SPECS_DIR,
                        exceptions: dict | None = None) -> list[dict]:
    """Every non-transport `in: header` parameter of a command's spec operation
    is sent (audit F4).

    `parse_parameters` read `in: path` and `in: query` only, so a header fell
    through: `meetings list-group-meetings` could not name the host by email,
    and `cc-agent-wellbeing create` never sent its required
    `X-ORGANIZATION-ID`. Check 19 records every header in the spec snapshot
    but never compares it with the rendered command; checks 11a/13 read only
    query and body.

    For each block with a spec op, each header outside the transport set
    (`openapi_parser.TRANSPORT_HEADERS`) must be one of:

      written — `headers["<Name>"] = …` in the block, and every session call
          in the block passes `headers=` (kind `not-passed` otherwise);
      auto-injected — a REQUIRED `X-ORGANIZATION-ID` written as
          `get_cc_org_id(api.session)` (kind `not-injected` when it is written
          from anything else);
      excepted — an OPTIONAL `X-ORGANIZATION-ID` on an operation named in
          `HEADER_OPTIONAL_ORG_EXCEPTIONS`.

    Anything else is `dropped`. Every declaring spec must fail for a finding
    (as checks 38-40). The exceptions are re-validated: an entry no spec op
    matches with an optional X-ORGANIZATION-ID is `stale-exception`. No ack
    key (ADR-13 rules). Examined = blocks whose spec op declares a
    non-transport header; a block with no spec op is skipped and counted.
    """
    exceptions = HEADER_OPTIONAL_ORG_EXCEPTIONS if exceptions is None else exceptions
    findings: list[dict] = []
    examined = skipped = 0
    index = spec_ops_by_key(specs_dir)
    for block in iter_command_blocks(commands_dir):
        sops = index.get((block.method, block.npath))
        if not sops:
            skipped += 1
            continue
        # A spec that declares no header is a reading the block satisfies.
        readings = [(sop, _spec_header_params(sop)) for sop in sops]
        if not any(h for _, h in readings):
            continue
        examined += 1
        calls = len(_BLOCK_CALL.findall(block.text))
        passed = block.text.count("headers=headers")
        per_spec = []
        for sop, headers in readings:
            bad: dict[str, list[str]] = {}
            for name, required in headers.items():
                is_org = name.lower() == "x-organization-id"
                if is_org and not required and (sop.method, sop.path) in exceptions:
                    continue
                if f'headers["{name}"] = ' not in block.text:
                    bad.setdefault("dropped", []).append(name)
                elif is_org and required and not _ORG_HEADER_INJECT.search(block.text):
                    bad.setdefault("not-injected", []).append(name)
                elif passed < calls:
                    bad.setdefault("not-passed", []).append(name)
            per_spec.append((sop, bad))
        if all(bad for _, bad in per_spec):
            sop, bad = per_spec[0]
            for kind, names in bad.items():
                findings.append({
                    "group": block.group, "command": block.command, "kind": kind,
                    "headers": names, "op": f"{block.method} {sop.path}",
                    "spec": ", ".join(sorted({s.spec_file for s, _ in per_spec}))})
    for (method, path), why in sorted(exceptions.items()):
        live = any(
            any(n.lower() == "x-organization-id" and not req
                for n, req in _spec_header_params(sop).items())
            for sop in index.get((method, normalize_path(path)), [])
            if sop.path == path)
        if not live:
            findings.append({
                "group": "-", "command": "-", "kind": "stale-exception",
                "headers": ["X-ORGANIZATION-ID"], "op": f"{method} {path}",
                "spec": why})
    return record_examined(
        "42", findings, examined,
        skipped + helper_skip_count("modules", "blocks", "specs"),
        "header-bearing commands")


CHECK_PRINT["42"] = (
    "header parameters sent",
    "header-bearing commands",
    lambda f: (f"wxcli {f['group']} {f['command']}  {f['kind']}: "
               f"{', '.join(f['headers'])}  {f['op']}  ({f['spec']})"))


# ----------------------------------------------------------------- check 18

REFERENCE_DIR = REPO / "docs" / "reference"
# docs/reference/ files that are not API reference docs and are exempt from the
# shape rules: the directory's own CLAUDE.md, its TODO list, and the migration
# spec TEMPLATE (a skeleton to copy, deliberately not a reference doc).
NON_REFERENCE_DOCS = {"CLAUDE.md", "TODO.md", "migration-spec-template.md"}

_FENCE = re.compile(r"^\s*(```|~~~)", re.M)
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_INDOC_LINK = re.compile(r"\]\(#([^)]+)\)")


def strip_fences(text: str) -> str:
    """Blank out fenced code blocks, preserving line count.

    Both harvests below must ignore fences: a bash example's `# comment` is not
    a heading, and a `](#anchor)` inside a fence is sample text, not a live
    link. Lines are replaced rather than removed so reported line numbers stay
    true to the file.
    """
    out, in_fence, marker = [], False, ""
    for line in text.split("\n"):
        hit = _FENCE.match(line)
        if hit and not in_fence:
            in_fence, marker = True, hit.group(1)
            out.append("")
            continue
        if in_fence:
            out.append("")
            if line.strip().startswith(marker):
                in_fence = False
            continue
        out.append(line)
    return "\n".join(out)


def _heading_walk(body: str) -> list[tuple[int, int, str, str, str]]:
    """`(line_no, level, display_text, base, slug)` per heading; see heading_entries."""
    entries, seen = [], {}
    for line_no, line in enumerate(body.split("\n"), 1):
        m = _HEADING.match(line)
        if not m:
            continue
        display = m.group(2).strip()
        text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", m.group(2))   # [label](url) -> label
        text = text.replace("`", "")
        text = re.sub(r"[*_~]", "", text)
        text = re.sub(r"[^\w\s-]", "", text, flags=re.UNICODE)
        base = re.sub(r"\s", "-", text.strip().lower())
        n = seen.get(base, 0)
        seen[base] = n + 1
        entries.append((line_no, len(m.group(1)), display, base,
                        base if n == 0 else f"{base}-{n}"))
    return entries


def heading_entries(body: str) -> list[tuple[int, int, str, str]]:
    """Every heading as `(line_no, level, display_text, slug)`, in document order.

    `body` is already `strip_fences`-ed, so line numbers are true to the file.
    The slug mirrors GitHub's slugger: strip inline code and link syntax, drop
    emphasis and punctuation, lowercase, spaces to hyphens. Repeated heading
    text gets the `-1`, `-2` … suffix GitHub appends, so the slug here is the
    one a link must use. `display_text` is the heading as written (trailing
    `#`s removed). tools/section_map.py builds its links from this.
    """
    return [(ln, lvl, text, slug) for ln, lvl, text, _base, slug
            in _heading_walk(body)]


def heading_slugs(body: str) -> set[str]:
    """Every anchor GitHub would mint for this document's headings.

    A repeated heading accepts both the suffixed slug and the unsuffixed base,
    so a link written either way passes.
    """
    return {s for _ln, _lvl, _text, base, slug in _heading_walk(body)
            for s in (slug, base)}


def check_reference_doc_shape(
        reference_dir: Path = None) -> tuple[list, list]:
    """Structural conformance of docs/reference/**, per that directory's CLAUDE.md.

    Two tiers, and the split is the whole point. GATED are the rules every
    reference doc already satisfies and that a machine can judge with no
    taste involved:

      * every in-document `](#anchor)` lands on a heading in the same file
      * the file ends with exactly one newline
      * a `## See Also` section exists
      * a doc that carries a generated section map (`<!-- section-map:`) has a
        CURRENT one: the map's line numbers are absolute, so an edit above a
        section makes it point at the wrong lines (refresh with
        `tools/section_map.py --write`)

    The anchor rule is the one with teeth. It is the only check in this gate
    that reads a doc as a DOCUMENT rather than as a carrier of wxcli commands,
    and it catches a rot nothing else can see: devices-core.md's contents list
    pointed at `#5-raw-http` and `#6-gotchas` while the headings had long since
    become `## 6.` and `## 7.`, so four links silently landed nowhere. That
    was hand-repaired once (commit a016cea) and drifted straight back, which
    is the argument for checking it mechanically instead of by eye.

    ADVISORY are conventions with real exceptions on disk — a doc may
    legitimately have no gotchas to record, and a short one needs no contents
    list. A doc of 32,768 bytes or more with no section map at all is also
    ADVISORY. They are reported so a gap is visible, never failed, because a
    gate that fails on a judgement call is a gate someone switches off.
    """
    from tools import section_map  # noqa: PLC0415 — section_map imports this module
    root = REFERENCE_DIR if reference_dir is None else Path(reference_dir)
    failures, advisories = [], []
    for path in sorted(root.glob("*.md")):
        if path.name in NON_REFERENCE_DOCS:
            continue
        raw = path.read_text()
        body = strip_fences(raw)
        slugs = heading_slugs(body)
        h2 = [_HEADING.match(ln).group(2).strip() for ln in body.split("\n")
              if _HEADING.match(ln) and _HEADING.match(ln).group(1) == "##"]
        lower = [h.lower() for h in h2]

        for n, line in enumerate(body.split("\n"), 1):
            for anchor in _INDOC_LINK.findall(line):
                if anchor not in slugs:
                    failures.append({"file": f"docs/reference/{path.name}",
                                     "line": n, "kind": "dead anchor",
                                     "detail": f"](#{anchor}) matches no heading"})

        trailing = len(raw) - len(raw.rstrip("\n"))
        if trailing != 1:
            failures.append({
                "file": f"docs/reference/{path.name}",
                "line": raw.count("\n") + 1, "kind": "trailing newlines",
                "detail": f"file ends with {trailing} newline(s), expected 1"})

        if not any("see also" in h for h in lower):
            failures.append({"file": f"docs/reference/{path.name}", "line": 0,
                             "kind": "missing section",
                             "detail": "no `## See Also` section"})
        elif "see also" not in lower[-1]:
            advisories.append({"file": f"docs/reference/{path.name}",
                               "detail": f"`## See Also` is not the last section "
                                         f"(last is {h2[-1]!r})"})

        if not any(h.startswith("source") for h in lower):
            advisories.append({"file": f"docs/reference/{path.name}",
                               "detail": "no `## Sources` section"})
        if not any("gotcha" in h for h in lower):
            advisories.append({"file": f"docs/reference/{path.name}",
                               "detail": "no `## Gotchas` section"})
        if not any("table of contents" in h or h == "contents" for h in lower):
            advisories.append({"file": f"docs/reference/{path.name}",
                               "detail": f"no contents list ({len(h2)} sections)"})

        # A doc this big is read by line range, not top to bottom: the generated
        # map (tools/section_map.py) is how an agent finds the range. A map that
        # exists but is stale is GATED: its numbers are absolute, so any edit
        # above a section sends an agent to the wrong lines, and the map ships.
        # A big doc with no map stays advisory (maps are piloted on three docs).
        marker = next((n for n, ln in enumerate(body.split("\n"), 1)
                       if ln.startswith(section_map.MAP_START)), None)
        if marker is not None:
            try:
                current = section_map.is_current(raw)
            except ValueError:  # a block with no closing marker is stale too
                current = False
            if not current:
                failures.append({
                    "file": f"docs/reference/{path.name}", "line": marker,
                    "kind": "stale section map",
                    "detail": "line ranges no longer match the headings; run "
                              f"tools/section_map.py --write {path.name}"})
        elif len(raw.encode("utf-8")) >= section_map.LARGE_DOC_BYTES:
            advisories.append({"file": f"docs/reference/{path.name}",
                               "detail": f"no section map "
                                         f"({len(raw.encode('utf-8'))} bytes)"})
    return failures, advisories


# ----------------------------------------------------------------- check 19

SPEC_SNAPSHOT = REPO / "tools" / "spec_semantics.json"

# "The NAME of the location" vs "The ID of the location" — the whole of the
# 2026-08-03 cc-dial-number defect. The flag existed before and after and every
# other check passed, so nothing in the gate could see it. Anchored on the
# `<kind> of` phrase rather than on the presence of the words: the loose form
# fires 26 times on one historical refresh (mostly `"" -> "Name."`), the
# anchored form fires 3 times across 8 refreshes and all 3 are this defect.
KIND_PHRASE = re.compile(r"\b(?:the\s+)?(names?|ids?|identifiers?|uuids?)\s+of\b",
                         re.I)
# A sentence that states an API RULE rather than describing a value. This is
# the class the 2026-08-03 update-person change belongs to ("either a telephone
# number or extension must already be assigned…").
CONSTRAINT_WORDS = re.compile(
    r"\b(must|cannot|can't|may not|is required|are required|only if|"
    r"not allowed|not supported|no longer supported)\b", re.I)
SCHEMA_DEPTH = 6
# Sorted-constraint join character: a control byte no description contains, so
# two constraint sets cannot hash equal by accident of concatenation.
_SEP = "\x1f"


def _short_hash(text: str) -> str:
    """6 hex of sha256 over whitespace-collapsed text.

    Collapsed because upstream reflows descriptions constantly: the 2026-08-03
    refresh rewrote 22,328 lines of webex-cloud-calling.json while changing the
    semantics of exactly four operations. A hash over raw bytes would have
    reported the whole spec as changed and taught everyone to ignore it.
    """
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:6]


def describe_kind(text: str) -> str | None:
    """`name` / `id` when a description says what the value IS, else None."""
    m = KIND_PHRASE.search(text or "")
    if not m:
        return None
    return "name" if m.group(1).lower().rstrip("s") == "name" else "id"


def constraint_sentences(text: str) -> list[str]:
    """Sorted, deduped sentences of a description that state a rule.

    Whitespace is collapsed BEFORE splitting, not after, so a description
    upstream rewraps is byte-different and constraint-identical. Splitting on
    raw newlines is the tempting version and it is reflow-sensitive: one added
    line break inside a sentence changes the set without changing a word.
    Markdown bullet markers survive the collapse and still separate items,
    which is what keeps the four `* …` NOTE bullets on `Update a Person`
    distinguishable from one run-on paragraph.
    """
    flat = " ".join((text or "").split())
    out = set()
    for s in re.split(r"(?<=[.!?])\s+|\s+(?=[*•]\s)|^(?=[*•]\s)", flat):
        s = (s or "").strip()
        if s and CONSTRAINT_WORDS.search(s):
            out.add(s)
    return sorted(out)


# One snapshot line per field, encoded so that WHAT changed is readable off the
# encoding itself rather than recovered by re-reading the spec:
#
#     !          the spec marks this field required
#     ~name|~id  the description says it is a name / an identifier
#     #xxxxxx    hash of the description text
#     %xxxxxx    hash of the constraint sentences inside that description
#     =a|b|c     enum values
#
# The kind marker exists so an ID-kind flip is a STRUCTURAL comparison against
# the snapshot (`~name` -> `~id`), not a text diff against text the snapshot
# does not keep. Enum goes last because its values are arbitrary API tokens; a
# fixed-width hash and a two-word kind vocabulary make the prefix unambiguous.
_FIELD_VALUE = re.compile(r"^(!?)(?:~(name|id))?(?:#([0-9a-f]{6}))?"
                          r"(?:%([0-9a-f]{6}))?(?:=(.*))?$", re.S)


def encode_field(required: bool, desc: str, enum) -> str:
    out = "!" if required else ""
    kind = describe_kind(desc)
    if kind:
        out += f"~{kind}"
    if (desc or "").strip():
        out += f"#{_short_hash(desc)}"
    cons = constraint_sentences(desc)
    if cons:
        out += f"%{_short_hash(_SEP.join(cons))}"
    if enum:
        out += "=" + "|".join(sorted(str(v) for v in enum))
    return out


def decode_field(value: str) -> dict:
    """Parse an encoded field back into its parts.

    A value the grammar cannot parse is reported as malformed rather than
    silently read as an empty field — a hand-edited snapshot must fail loudly,
    not quietly disable the comparison for that field.
    """
    m = _FIELD_VALUE.match(value or "")
    if not m:
        return {"required": False, "kind": None, "desc": None,
                "constraints": None, "enum": None, "malformed": value}
    return {"required": bool(m.group(1)), "kind": m.group(2),
            "desc": m.group(3), "constraints": m.group(4),
            "enum": m.group(5), "malformed": None}


def _deref(spec: dict, node, seen: frozenset) -> tuple[dict, frozenset]:
    """Follow $ref chains into components/schemas, refusing to revisit a name.

    `seen` is per-BRANCH, not global: a schema legitimately reused by two
    sibling properties must expand under both. Only a cycle back into a schema
    already open on this branch is cut.
    """
    hops = 0
    while isinstance(node, dict) and "$ref" in node and hops < 10:
        name = node["$ref"].rsplit("/", 1)[-1]
        if name in seen:
            return {}, seen
        seen = seen | {name}
        node = (spec.get("components", {}).get("schemas") or {}).get(name) or {}
        hops += 1
    return (node if isinstance(node, dict) else {}), seen


def walk_body(spec: dict, schema, prefix: str = "", depth: int = 0,
              seen: frozenset = frozenset()):
    """Yield (dotted_path, required, description, enum) for every body field.

    Nested objects are walked, arrays contribute a `[]` segment, and allOf /
    oneOf / anyOf are flattened. Depth is bounded at SCHEMA_DEPTH; a schema
    deeper than that contributes nothing rather than looping, which is the same
    bounded-but-honest tradeoff check 14's skeleton walker makes.
    """
    schema, seen = _deref(spec, schema, seen)
    if depth > SCHEMA_DEPTH or not schema:
        return
    for comb in ("allOf", "oneOf", "anyOf"):
        for sub in schema.get(comb) or []:
            yield from walk_body(spec, sub, prefix, depth, seen)
    if schema.get("type") == "array" or "items" in schema:
        items, item_seen = _deref(spec, schema.get("items") or {}, seen)
        if items:
            yield from walk_body(spec, items, prefix + "[]", depth + 1, item_seen)
        return
    required = set(schema.get("required") or [])
    for name, sub in (schema.get("properties") or {}).items():
        path = f"{prefix}.{name}" if prefix else name
        sub, sub_seen = _deref(spec, sub, seen)
        yield (path, name in required, sub.get("description") or "",
               tuple(sub.get("enum") or ()))
        yield from walk_body(spec, sub, path, depth + 1, sub_seen)


def _json_body_schema(spec: dict, op: dict) -> dict:
    content = ((op.get("requestBody") or {}).get("content") or {})
    for key in content:
        if "json" in key.lower():
            return content[key].get("schema") or {}
    return {}


def spec_semantics(specs: dict[str, dict] | None = None,
                   skip_tags: dict | None = None) -> dict:
    """{spec_file: {"<METHOD> <norm_path>": {tag, summary, fields}}}.

    Scoped to the operations the generator actually renders — the same three
    exclusions load_spec_ops applies (untagged, skip_tags, multipart upload) —
    because a deliberate gap is not a surface whose meaning anyone maintains.
    Keyed PER SPEC FILE, never unioned: `Update a Person` is declared in three
    tracked specs and its meaning is maintained in exactly one of them (People
    is in skip_tags for admin and messaging). Unioning is how check 9's
    predecessor reported a confident 0 over a live-broken command.
    """
    if skip_tags is None:
        skip_tags = load_overrides()["skip_tags"]
    if specs is None:
        specs = {}
        for rel in sorted(tracked_specs()):
            raw = json.loads((REPO / rel).read_text())
            # overlays are merged for the same reason load_spec_ops merges
            # them: they are part of what the CLI is generated from.
            specs[Path(rel).name] = merge_overlay(raw, load_overlay(REPO / rel))
    out: dict[str, dict] = {}
    for spec_name in sorted(specs):
        spec = specs[spec_name]
        ops: dict[str, dict] = {}
        for path, methods in (spec.get("paths") or {}).items():
            for method, op in (methods or {}).items():
                if method.lower() not in HTTP_METHODS or not isinstance(op, dict):
                    continue
                tag = (op.get("tags") or ["(untagged)"])[0]
                if tag == "(untagged)" or tag_is_skipped(tag, spec_name, skip_tags):
                    continue
                if "multipart/form-data" in (
                        (op.get("requestBody") or {}).get("content") or {}):
                    continue
                fields = {"(operation)": encode_field(
                    False, op.get("description") or "", ())}
                for p in op.get("parameters") or []:
                    p, _ = _deref(spec, p, frozenset())
                    schema, _ = _deref(spec, p.get("schema") or {}, frozenset())
                    fields[f"{p.get('in', '?')}:{p.get('name')}"] = encode_field(
                        bool(p.get("required")), p.get("description") or "",
                        tuple(schema.get("enum") or ()))
                for name, req, desc, enum in walk_body(
                        spec, _json_body_schema(spec, op)):
                    fields[f"body:{name}"] = encode_field(req, desc, enum)
                ops[f"{method.upper()} {normalize_path(path)}"] = {
                    "tag": tag,
                    "summary": " ".join((op.get("summary") or "").split()),
                    "fields": dict(sorted(fields.items())),
                }
        if ops:
            out[spec_name] = dict(sorted(ops.items()))
    return out


def _field_deltas(spec: str, op: str, old: dict, new: dict,
                  structural: list, flips: list, prose: list) -> None:
    """Classify every field-level difference between two operation records."""
    def add(bucket, kind, field, detail):
        bucket.append({"spec": spec, "op": op, "field": field,
                       "kind": kind, "detail": detail})

    o_f, n_f = old.get("fields") or {}, new.get("fields") or {}
    for f in sorted(set(n_f) - set(o_f)):
        add(structural, "field_added", f, n_f[f] or "(no attributes)")
    for f in sorted(set(o_f) - set(n_f)):
        add(structural, "field_removed", f, o_f[f] or "(no attributes)")
    for f in sorted(set(o_f) & set(n_f)):
        if o_f[f] == n_f[f]:
            continue
        a, b = decode_field(o_f[f]), decode_field(n_f[f])
        if a["malformed"] is not None or b["malformed"] is not None:
            add(structural, "malformed_entry", f,
                f"cannot parse {a['malformed'] or b['malformed']!r}")
            continue
        if a["required"] != b["required"]:
            add(structural, "required_added" if b["required"]
                else "required_removed", f, "spec requiredness changed")
        if a["enum"] != b["enum"]:
            add(structural, "enum_changed", f,
                f"{a['enum'] or '(none)'} -> {b['enum'] or '(none)'}")
        # Every branch below is a consequence of one description moving, so the
        # most specific one that applies is the only one reported. Emitting all
        # of them would count a single change up to three times across two
        # tiers and inflate the number a reader uses to decide whether to look.
        said = False
        if a["kind"] != b["kind"] and a["kind"] and b["kind"]:
            add(flips, "kind_flip", f,
                f"description called it {a['kind']}, now calls it {b['kind']}")
            said = True
        elif a["kind"] != b["kind"]:
            add(prose, "kind_stated" if b["kind"] else "kind_dropped", f,
                f"{a['kind'] or '(unstated)'} -> {b['kind'] or '(unstated)'}")
            said = True
        if a["constraints"] != b["constraints"]:
            add(prose, "constraint_changed", f,
                "the rules stated in this description changed")
        elif a["desc"] != b["desc"] and not said:
            add(prose, "wording_changed", f, "description text changed")


def diff_spec_semantics(old: dict, new: dict) -> tuple[list, list, list]:
    """(structural, kind_flips, prose) between a snapshot and a recomputation.

    Three tiers, and the split was measured over the last 8 upstream refreshes
    rather than chosen by taste (see docs/architecture/cli-surface-decisions.md, "Check 19"):

    * STRUCTURAL — an operation, field, requiredness or enum appearing or
      disappearing. Median 14 per refresh, max 192. Nothing here needs a
      judgement: either the field exists or it does not. GATED.
    * KIND FLIP — a description that called a value a name now calls it an ID,
      or the reverse. 3 hits in 8 refreshes and all 3 were the real
      cc-dial-number defect; 0 false positives across the other 389 prose
      deltas. Mechanical, and it is the same defect class check 11b tier 1
      gates on the CLI side, arriving as a spec edit instead. GATED.
    * PROSE — every other description or summary change, with constraint
      changes named separately so they read first. Median 18 per refresh, max
      267, and "does this rewording change the meaning" is exactly the
      judgement call a gate must not fail on. ADVISORY.
    """
    structural, flips, prose = [], [], []
    for spec in sorted(set(old) | set(new)):
        o_ops, n_ops = old.get(spec) or {}, new.get(spec) or {}
        if spec not in new:
            structural.append({"spec": spec, "op": "(whole spec)",
                               "field": "", "kind": "spec_removed",
                               "detail": f"{len(o_ops)} operations were "
                                         "recorded here and the spec is gone"})
            continue
        if spec not in old:
            structural.append({"spec": spec, "op": "(whole spec)",
                               "field": "", "kind": "spec_added",
                               "detail": f"{len(n_ops)} operations, none recorded"})
            continue
        for op in sorted(set(n_ops) - set(o_ops)):
            structural.append({"spec": spec, "op": op, "field": "",
                               "kind": "operation_added",
                               "detail": f"{n_ops[op]['tag']} — "
                                         f"{n_ops[op]['summary'] or '(no summary)'}"})
        for op in sorted(set(o_ops) - set(n_ops)):
            structural.append({"spec": spec, "op": op, "field": "",
                               "kind": "operation_removed",
                               "detail": f"{o_ops[op].get('tag', '?')} — "
                                         f"{o_ops[op].get('summary') or '(no summary)'}"})
        for op in sorted(set(o_ops) & set(n_ops)):
            a, b = o_ops[op], n_ops[op]
            if a.get("tag") != b.get("tag"):
                structural.append({"spec": spec, "op": op, "field": "",
                                   "kind": "tag_changed",
                                   "detail": f"{a.get('tag')} -> {b.get('tag')}"})
            if a.get("summary") != b.get("summary"):
                prose.append({"spec": spec, "op": op, "field": "(summary)",
                              "kind": "summary_changed",
                              "detail": f"{a.get('summary')!r} -> "
                                        f"{b.get('summary')!r}"})
            _field_deltas(spec, op, a, b, structural, flips, prose)
    return structural, flips, prose


def load_spec_snapshot(path: Path = None) -> dict:
    path = SPEC_SNAPSHOT if path is None else path
    if not path.exists():
        return {}
    return json.loads(path.read_text())


def check_spec_semantics(snapshot: dict | None = None,
                         current: dict | None = None) -> tuple[list, list, list]:
    """Check 19 — no upstream spec change alters meaning without being recorded.

    The snapshot IS the acknowledgment, and deliberately not an ack LIST. An
    ack list records the entries someone chose to write down; a snapshot
    records every operation, so it is re-validated in BOTH directions on every
    run — an entry for an operation upstream deleted is a finding, not a
    lingering line nobody re-reads. That is the property tools/CLAUDE.md's
    exemption rule asks for, obtained structurally instead of by convention.

    A missing snapshot fails loudly with every operation reported as added,
    which is the safe direction: with nothing recorded, nothing was reviewed.
    """
    if snapshot is None:
        snapshot = load_spec_snapshot()
    if current is None:
        current = spec_semantics()
    return diff_spec_semantics(snapshot.get("specs") or {}, current)


def refresh_spec_snapshot(path: Path = None) -> int:
    """Rewrite the snapshot, printing what is being acknowledged.

    Printing is the point. The snapshot stores hashes, so its own diff shows
    that a description moved but not to what — this report is the only place
    the new text appears, and running it is therefore the act of looking.
    """
    path = SPEC_SNAPSHOT if path is None else path
    old = load_spec_snapshot(path)
    current = spec_semantics()
    structural, flips, prose = diff_spec_semantics(old.get("specs") or {}, current)
    print(f"spec-snapshot refresh: {len(structural)} structural, "
          f"{len(flips)} ID-kind flip(s), {len(prose)} prose delta(s)")
    for label, rows in (("STRUCTURAL", structural), ("ID-KIND FLIP", flips),
                        ("PROSE", prose)):
        for r in rows:
            where = f"{r['spec']} {r['op']}" + (f" {r['field']}" if r["field"] else "")
            print(f"  {label:12} {r['kind']:18} {where}\n"
                  f"               {r['detail']}")
    captured = (old.get("captured") if (old.get("specs") or {}) == current
                else datetime.date.today().isoformat())
    path.write_text(json.dumps({
        "_about": "Drift gate check 19. Regenerate with "
                  "`python -m tools.drift_check --refresh-spec-snapshot`; "
                  "never hand-edit. Field encoding: ! required, ~name/~id the "
                  "kind its description states, #hash of the description, "
                  "%hash of the rules stated in it, =enum values.",
        "captured": captured,
        "specs": current,
    }, indent=1, sort_keys=True) + "\n")
    shown = path.relative_to(REPO) if path.is_relative_to(REPO) else path
    print(f"wrote {shown} (captured {captured})")
    return 0


# ----------------------------------------------------------------- check 20

def command_sets() -> dict[str, list[str]]:
    """{module: [every registered name that mounts it]}, countable modules only.

    Keyed on the MODULE because an alias is a second name for one command set,
    not a second thing to document: `customer-assist` and `cx-essentials` share
    a Typer app, and call-features-additional.md documents the pair under the
    alias. Keying on the group name instead reports one of them as uncovered
    while the reader is holding its documentation.
    """
    countable = module_state()["countable"]
    sets: dict[str, list[str]] = {}
    for group, module in parse_registrations().items():
        if module in countable:
            sets.setdefault(module, []).append(group)
    return {m: sorted(g) for m, g in sorted(sets.items())}


def check_reference_doc_coverage(sets: dict[str, list[str]] | None = None,
                                 doc_texts: dict[str, str] | None = None,
                                 declared: set[str] | None = None) -> list:
    """Check 20 — every command set is reachable from docs/reference/.

    Check 4 is the same shape one layer over: it asks whether the SKILLS layer
    claims a group, and takes CLAUDE.md's out-of-skill-scope list as the
    escape hatch. This asks whether the REFERENCE docs do. Both matter and
    neither implies the other — the gap this closes is a group a skill routes
    to while no reference doc describes it, which is `ai-receptionist`'s
    situation in reverse: that group has a doc only because someone chose to
    write one, and nothing required it.

    The oracle is deliberately the same one check 4 uses — a backticked group
    name or a `wxcli <group>` citation — so the two checks cannot disagree
    about what "referenced" means. It is a weak oracle by design: check 2
    already proves every `wxcli <group> <command>` inside those docs resolves,
    so this one only has to prove the group is not INVISIBLE there.

    The escape hatch is CLAUDE.md's existing out-of-skill-scope table, not a
    second list. That table's own premise is that the playbook does not cover
    those groups, and a group the playbook does not cover needs neither a skill
    nor a reference doc — 6 of its 12 rows already give "No reference doc
    exists" as the reason. Widening one declaration to answer two questions is
    only safe because the questions have the same answer; if a group ever needs
    to be skill-routed AND deliberately undocumented, that needs its own table
    with its own reason, not a stretched row here.
    """
    if sets is None:
        sets = command_sets()
    if doc_texts is None:
        doc_texts = {rel: (REPO / rel).read_text()
                     for rel in sorted(tracked_files("docs/reference/**"))
                     if rel.endswith(".md")}
    if declared is None:
        declared = declared_out_of_scope()
    findings = []
    for module, groups in sets.items():
        if any(any(fnmatch.fnmatch(g, d) for d in declared) for g in groups):
            continue
        if any(f"`{g}`" in text or f"wxcli {g}" in text
               for g in groups for text in doc_texts.values()):
            continue
        findings.append({"module": module, "groups": groups})
    return findings


# ----------------------------------------------------------------- check 21

def parse_module_confirms(module: str) -> dict[str, bool]:
    """Parse a command module with ast: command name -> has a typer.confirm.

    `ast` rather than a substring test, and the distinction is measured: a
    substring test over the dumped function ("typer" and "confirm" both
    present) reports 208 gated commands where the parse tree reports 203,
    over-counting by 5 on commands whose HELP TEXT contains the word
    (05-safety.md 2). The gate must not inherit that.

    Keyed by `command_names` — EVERY decorator name on the function, not
    just the first. That asymmetry is 02-drift.md F1 and it bit
    this check during development: `parse_module_commands` (which
    `build_cli_surface` uses) emits an entry per decorator, so a renamed
    command appears under both its hidden legacy alias and its visible name,
    while the first decorator is only the alias. Keying on the first name left
    every renamed destructive command looking ungated and the check reported 15
    findings on a tree where all 15 were correctly gated.

    A confirm is a property of the FUNCTION, so both names share the function's
    answer. That keeps the key set aligned with `build_cli_surface` and makes
    the join below exactly check 1's join.
    """
    path = COMMANDS_DIR / f"{module}.py"
    if not path.exists():
        return {}
    out: dict[str, bool] = {}
    for node in ast.walk(ast.parse(path.read_text())):
        if not isinstance(node, ast.FunctionDef):
            continue
        names = command_names(node)
        if not names:
            continue
        gated = any(
            isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and n.func.attr == "confirm"
            for n in ast.walk(node))
        for name, _hidden in names:
            out[name] = gated
    return out


def build_confirm_surface() -> dict[str, dict[str, bool]]:
    """{group: {command: has_confirm}} — mirrors build_flag_surface exactly."""
    countable = module_state()["countable"]
    surface = {}
    for group, module in parse_registrations().items():
        if module not in countable:
            continue
        surface[group] = parse_module_confirms(module)
    _merge_extensions(surface, parse_module_confirms)
    return surface


def destructive_spec_ops(spec_ops: dict) -> dict:
    """{(METHOD, norm_path): verb} for every op the GENERATOR calls destructive.

    Deliberately the generator's own classifier (`classify_real_semantics`,
    tools/postman_parser.py) rather than a second opinion re-implemented here.
    A check that disagreed with the generator about what is destructive would
    fail on operations the generator was never asked to gate, and the argument
    would be about the classifier rather than about the missing guard. This
    check asserts one thing only: what the generator itself flags, it gates.

    Body resolution goes through the generator's own `_request_body_schema`
    for the same reason — a hand-rolled `content/application-json/schema` walk
    misses the shapes it handles, and `classify_real_semantics`'s second signal
    (every body field is delete-shaped) reads exactly those field names. Getting
    the body wrong would silently disable half the classifier and the check
    would under-report while looking clean.
    """
    from tools.openapi_parser import _request_body_schema
    from tools.postman_parser import classify_real_semantics

    out = {}
    for rel in sorted(tracked_specs()):
        spec = json.loads((REPO / rel).read_text())
        spec = merge_overlay(spec, load_overlay(REPO / rel))
        for path, methods in spec.get("paths", {}).items():
            for method, op in methods.items():
                if method.lower() not in HTTP_METHODS or not isinstance(op, dict):
                    continue
                key = (method.upper(), normalize_path(path))
                if key not in spec_ops:
                    continue  # skipped tag / multipart / untagged — not rendered
                schema = _request_body_schema(op, spec) or {}
                fields = [_NamedField(n) for n in (schema.get("properties") or {})]
                verb = classify_real_semantics(
                    op.get("summary") or op.get("operationId", ""), fields)
                if verb:
                    out.setdefault(key, verb)
    return out


class _NamedField:
    """classify_real_semantics reads `.name` off each body field, nothing else."""

    def __init__(self, name: str):
        self.name = name


def check_confirm_gates(surface: dict, spec_ops: dict,
                        confirms: dict | None = None,
                        destructive: dict | None = None) -> list:
    """Check 21 — a destructive operation's command carries a confirmation gate.

    02-drift.md F3: no check asserted this. The consequence was measured by
    mutation in audit Phase 4 — deleting every `_render_destructive_gate` call
    site from the renderer regenerates cleanly, drops all 24 confirms added on
    2026-08-04, and reports PASS with 415/415 tracked tests green. The guard
    the audit shipped was reversible in silence, and so are the 179 DELETE
    gates that predate it.

    Two artifacts, no third source of truth: the specs (through the
    generator's own classifier) and the generated modules (through `ast`).
    No network, no fixture, no import of `wxcli`.

    Scoped to `real_semantics` on purpose. `device-settings
    create-apply-line-key-template` is gated for SCOPE rather than
    destructiveness (`command_confirms` in field_overrides.yaml), and this
    check deliberately does not claim it — folding the two would make the
    check assert something its name does not say, which is the failure mode
    the audit spec calls out for check 20.
    """
    confirms = build_confirm_surface() if confirms is None else confirms
    destructive = (destructive_spec_ops(spec_ops) if destructive is None
                   else destructive)
    by_op: dict[tuple, list[tuple[str, str]]] = {}
    for group, commands in surface.items():
        for command, ops in commands.items():
            for op in ops:
                by_op.setdefault(op, []).append((group, command))
    findings = []
    for op, verb in sorted(destructive.items()):
        for group, command in by_op.get(op, []):
            if confirms.get(group, {}).get(command):
                continue
            findings.append({
                "method": op[0], "path": op[1], "verb": verb,
                "group": group, "command": command,
            })
    return findings


# ----------------------------------------------------------------- check 22

NAME_LOCK = REPO / "tools" / "command_name_lock.json"


def build_name_lock(commands_dir: Path = COMMANDS_DIR,
                    modules: list[str] | None = None) -> dict[str, dict[str, list[str]]]:
    """{module: {visible command: ["METHOD /path", ...]}}.

    Read off the SHIPPED source with CommandFacts (ast) — never by importing
    wxcli, never by re-modelling the generator. Hidden aliases are excluded on
    purpose: they are compatibility shims for a rename, not names an operator
    is taught, and locking them would make every deliberate rename fail twice.
    A command with no URL literal (hand-written seams) locks as [] and is
    compared as [] — equal to itself, so it can never fire spuriously. The lock
    covers every module `command_sets()` returns, i.e. every module a
    regeneration can write; hand-written seams mounted outside the registry
    (`converged_recordings_export`, `cc_flow_authoring`, `init_playbook`) and callback-only modules
    (`configure`, `update`, which register a bare callback in `main.py` rather
    than `@app.command`) lock as empty or not at all, and are regen-immune by
    construction.

    `modules` defaults to the countable registered modules; a caller rendering
    to a temp directory passes the stems it rendered (that directory has its
    own _registry.py, which command_sets() does not read).
    """
    if modules is None:
        modules = sorted(command_sets())
    lock: dict[str, dict[str, list[str]]] = {}
    for module in modules:
        cmds = {}
        for fact in parse_module_facts(module, module, commands_dir):
            cmds[fact.command] = sorted(f"{m} {p}" for m, p in fact.urls)
        lock[module] = dict(sorted(cmds.items()))
    return lock


def load_name_lock(path: Path | None = None) -> dict:
    path = NAME_LOCK if path is None else path
    if not path.exists():
        return {}
    return json.loads(path.read_text())


def check_name_lock(current: dict | None = None,
                    locked: dict | None = None) -> dict:
    """Check 22 — a locked command name still targets the operation it was
    locked to, still exists, and every visible name is locked.

    Four buckets, all gated. `unlocked` (a visible name not in the lock) is
    gated for the same reason check 19 has no ack list: the lock must be a
    complete mirror, or a name added last week is stealable next week with
    nothing watching. The refresh is additive, so keeping it complete costs
    the operator nothing when nothing moved.
    """
    if current is None:
        current = build_name_lock()
    if locked is None:
        locked = load_name_lock().get("modules") or {}
    out = {"retargeted": [], "removed": [], "removed_modules": [], "unlocked": []}
    for module, cmds in sorted(locked.items()):
        if module not in current:
            out["removed_modules"].append({"module": module, "commands": sorted(cmds)})
            continue
        for name, ops in sorted(cmds.items()):
            if name not in current[module]:
                out["removed"].append({"module": module, "command": name, "ops": ops})
            elif current[module][name] != ops:
                holder = next((n for n, o in current[module].items()
                               if o == ops and n != name), None)
                out["retargeted"].append({"module": module, "command": name,
                                          "locked": ops, "now": current[module][name],
                                          "now_held_by": holder})
    for module, cmds in sorted(current.items()):
        for name in sorted(cmds):
            if name not in (locked.get(module) or {}):
                out["unlocked"].append({"module": module, "command": name,
                                        "ops": cmds[name]})
    return out


def refresh_name_lock(path: Path | None = None, force: bool = False,
                      commands_dir: Path = COMMANDS_DIR,
                      modules: list[str] | None = None) -> int:
    """Rewrite the lock from the tree. ADDITIVE unless --force.

    Refuses — writes nothing, exits 1 — if any locked name moved or vanished.
    That refusal is the whole design: the unattended agent may run this every
    week to lock new names, and cannot use it to acknowledge a repurposing.
    A human accepting a deliberate rename or removal passes --force and says
    why in the commit message; sync_guard.py (Phase C) fails a run whose lock
    diff is not purely additive.
    """
    path = NAME_LOCK if path is None else path
    current = build_name_lock(commands_dir, modules)
    r = check_name_lock(current, load_name_lock(path).get("modules") or {})
    for a in r["unlocked"]:
        print(f"  LOCK      {a['module']} {a['command']}  {', '.join(a['ops']) or '(no url)'}")
    blocking = r["retargeted"] or r["removed"] or r["removed_modules"]
    if blocking:
        for x in r["retargeted"]:
            print(f"  MOVED     {x['module']} {x['command']}  locked {', '.join(x['locked'])}"
                  f"  now {', '.join(x['now'])}"
                  + (f"  (locked op now held by `{x['now_held_by']}`)" if x["now_held_by"] else ""))
        for x in r["removed"]:
            print(f"  REMOVED   {x['module']} {x['command']}  {', '.join(x['ops'])}")
        for x in r["removed_modules"]:
            print(f"  GONE      {x['module']}  ({len(x['commands'])} commands)")
        if not force:
            print("name-lock refresh REFUSED: a locked name moved or vanished. Pin it "
                  "back via tag_overrides -> command_name_overrides and regenerate, or "
                  "pass --force to accept a deliberate rename/removal (say why in the "
                  "commit).", file=sys.stderr)
            return 1
    path.write_text(json.dumps({
        "_about": "Drift gate check 22. Every visible command name -> the operations "
                  "it targets. Regenerate with `python -m tools.drift_check "
                  "--refresh-name-lock`; never hand-edit. The refresh is additive and "
                  "refuses when a locked name moves; --force accepts a deliberate change.",
        "modules": current,
    }, indent=1, sort_keys=True) + "\n")
    shown = path.relative_to(REPO) if path.is_relative_to(REPO) else path
    print(f"wrote {shown} ({len(r['unlocked'])} locked, {len(r['retargeted'])} moved, "
          f"{len(r['removed']) + len(r['removed_modules'])} removed"
          f"{' — FORCED' if blocking else ''})")
    return 0


def _print_name_lock_findings(r: dict, limit: int = 20) -> None:
    for x in r["retargeted"][:limit]:
        print(f"      MOVED    {x['module']} {x['command']}  locked {', '.join(x['locked'])}"
              f"  now {', '.join(x['now'])}"
              + (f"  (locked op now held by `{x['now_held_by']}`)" if x["now_held_by"] else ""))
    for x in r["removed"][:limit]:
        print(f"      REMOVED  {x['module']} {x['command']}  {', '.join(x['ops'])}")
    for x in r["removed_modules"][:limit]:
        print(f"      GONE     {x['module']}  ({len(x['commands'])} commands)")
    for x in r["unlocked"][:limit]:
        print(f"      UNLOCKED {x['module']} {x['command']}  — run "
              f"python -m tools.drift_check --refresh-name-lock")


# --------------------------------------------------------------------- main

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--enforce", action="store_true",
                        help="exit 1 on any failing check (default: report only)")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--write-gaps", action="store_true",
                        help="emit docs/arch/deliberate-gaps.md from skip_tags "
                             "and operation_overrides")
    parser.add_argument("--refresh-spec-snapshot", action="store_true",
                        help="rewrite tools/spec_semantics.json (check 19) and "
                             "print the delta it acknowledges")
    parser.add_argument("--refresh-name-lock", action="store_true",
                        help="rewrite tools/command_name_lock.json (check 22); "
                             "additive — refuses if a locked name moved")
    parser.add_argument("--force", action="store_true",
                        help="with --refresh-name-lock: accept moved/removed names")
    parser.add_argument("--refresh-doc-gap-baseline", action="store_true",
                        help="shrink tools/doc_gap_baseline.json (check 35) to the gaps "
                             "that still exist; refuses to add one unless --force")
    parser.add_argument("--name-lock-diff", metavar="DIR",
                        help="compare a rendered commands directory against the lock "
                             "and print what moved; exits 1 if anything did")
    args = parser.parse_args()

    if args.refresh_spec_snapshot:
        return refresh_spec_snapshot()
    if args.refresh_name_lock:
        return refresh_name_lock(force=args.force)
    if args.refresh_doc_gap_baseline:
        from tools import doc_gap  # noqa: PLC0415
        return doc_gap.refresh_baseline(force=args.force)
    if args.name_lock_diff:
        d = Path(args.name_lock_diff)
        stems = sorted(p.stem for p in d.glob("*.py") if not p.stem.startswith("_"))
        r = check_name_lock(build_name_lock(d, stems),
                            {m: c for m, c in (load_name_lock().get("modules") or {}).items()
                             if m in stems})
        print(f"name-lock diff vs {d}: {len(r['retargeted'])} moved, "
              f"{len(r['removed'])} removed, {len(r['unlocked'])} new")
        _print_name_lock_findings(r, limit=200)
        return 1 if (r["retargeted"] or r["removed"]) else 0

    overrides = load_overrides()
    spec_ops, skipped_ops = load_spec_ops(overrides["skip_tags"])
    surface, top_level = build_cli_surface()

    if args.write_gaps:
        write_gaps_doc(skipped_ops, overrides)

    parity = check_parity(surface, spec_ops, skipped_ops, overrides["keep_endpoints"])
    dead_refs, group_refs, prefixless_refs = check_references(surface, top_level)
    count_mismatches = check_counts(surface)
    unreferenced = check_unreferenced(group_refs)
    stale_overlays = check_overlays()
    flag_surface = build_flag_surface()
    dead_flags = check_flags(surface, flag_surface)
    prose_flags = check_prose_flags(flag_surface)
    untracked_mods = check_untracked_modules()
    # .get, not [] — a caller supplying a partial overrides dict must not crash
    # main(). Defaulting to {} is deliberately fail-CLOSED: with no authority
    # declared, every spec conflict reports as unpinned and check 9 fails, which
    # is the safe direction. Silently permissive is the bug this check exists for.
    bad_columns, wrapper_only, unpinned_specs = check_table_columns(
        authority=overrides.get("spec_authority") or {})
    positional_surface = build_positional_surface()
    bad_positionals, bare_citations = check_positionals(surface, positional_surface)
    required_surface = build_required_surface()
    missing_flags, bare_flag_citations = check_required_flags(
        surface, positional_surface, required_surface)
    kind_surface = build_arg_kind_surface()
    kind_mismatches, kind_advisories, mislabelled_args = check_arg_kinds(
        surface, positional_surface, kind_surface)
    naming_unacked, naming_stale, naming_advisory = check_naming(
        build_naming_findings(), overrides.get("naming_ack") or {})
    bad_examples, bad_skeletons = check_generated_help()
    inert_overrides, stale_inert_acks = check_inert_overrides()
    inert_paging, stale_paging_acks = check_undeclared_paging()
    registry_counts = check_registry_counts()
    doc_shape, doc_shape_advisory = check_reference_doc_shape()
    spec_structural, spec_flips, spec_prose = check_spec_semantics()
    undocumented_groups = check_reference_doc_coverage()
    ungated_destructive = check_confirm_gates(surface, spec_ops)
    name_lock_file = load_name_lock()
    name_lock = check_name_lock(locked=name_lock_file.get("modules") or {})
    name_lock_missing = not name_lock_file.get("modules")
    inert_window_flags = check_inert_window_flags()
    walker_params = check_undeclared_walker_params()
    single_object_lists = check_single_object_list_render()
    cc_base64_org_ids = check_cc_base64_org_id()
    unreachable_list_keys = check_unreachable_list_key()
    wrong_product_labels = check_wrong_product_label()
    invocations = list(doc_invocations(surface, positional_surface))
    command_blocks = iter_command_blocks()
    ops_by_key = spec_ops_by_key()
    doc_value_types = check_doc_value_types(invocations, command_blocks, ops_by_key)
    doc_body_keys, unparseable_bodies = check_doc_body_keys(
        invocations, command_blocks, ops_by_key)
    list_drops_object_fields = check_list_drops_object_fields()
    query_body_findings = check_query_body_params()
    query_body_spec_ops = count_query_body_spec_ops()
    paging_advice = check_paging_advice()
    legacy_cli_tokens = check_legacy_cli_tokens()
    # The map lives in docs/merge/, which is maintainer-only and not in the public
    # tree; without it half (ii) is not run (see check_command_map's docstring).
    command_map_present = (REPO / COMMAND_MAP).is_file()
    command_map_unresolved = (check_command_map(surface, top_level)
                              if command_map_present else [])
    from tools import doc_gap  # noqa: PLC0415 — doc_gap imports this module lazily
    doc_gaps, doc_gaps_closed = doc_gap.check_doc_gaps(sys.modules[__name__])
    query_enum_help = check_query_enum_help()
    readonly_flags = check_readonly_flags()
    composed_flags = check_composed_property_flags()
    oneof_bodies = check_oneof_bodies()
    body_shape = check_body_shape()
    positional_order = check_positional_order()
    header_params = check_header_params()

    results = {
        "1_spec_cli_parity": parity,
        "2_dead_references": dead_refs,
        "3_count_mismatches": count_mismatches,
        "4_undeclared_unreferenced_groups": unreferenced,
        "5_stale_overlays": stale_overlays,
        "6_dead_flags": dead_flags,
        "7_prose_flags": prose_flags,
        "8_untracked_modules": untracked_mods,
        "9_table_columns": bad_columns,
        "9_wrapper_only_responses": wrapper_only,
        "9_unpinned_spec_conflicts": unpinned_specs,
        "10_positional_mismatches": bad_positionals,
        "10_bare_name_citations": bare_citations,
        "11a_missing_required_flags": missing_flags,
        "11a_bare_name_citations": bare_flag_citations,
        "11b_arg_kind_mismatches": kind_mismatches,
        "11b_arg_kind_advisories": kind_advisories,
        "11b_mislabelled_arguments": mislabelled_args,
        "12_naming_unacked": naming_unacked,
        "12_naming_stale_acks": naming_stale,
        "12_naming_advisory": naming_advisory,
        "13_unrunnable_examples": bad_examples,
        "14_truncated_skeletons": bad_skeletons,
        "15_inert_overrides": inert_overrides,
        "15_stale_inert_acks": stale_inert_acks,
        "16_inert_all_flag": inert_paging,
        "16_stale_paging_acks": stale_paging_acks,
        "17_registry_count_claims": registry_counts,
        "18_reference_doc_shape": doc_shape,
        "18_reference_doc_advisory": doc_shape_advisory,
        "19_spec_structural_deltas": spec_structural,
        "19_spec_id_kind_flips": spec_flips,
        "19_spec_prose_advisory": spec_prose,
        "20_groups_without_a_reference_doc": undocumented_groups,
        "21_destructive_commands_without_a_confirm": ungated_destructive,
        "22_name_lock_retargeted": name_lock["retargeted"],
        "22_name_lock_removed": name_lock["removed"],
        "22_name_lock_removed_modules": name_lock["removed_modules"],
        "22_name_lock_unlocked": name_lock["unlocked"],
        "22_name_lock_missing": name_lock_missing,
        "23_inert_window_flags": inert_window_flags,
        "24_undeclared_walker_params": walker_params,
        "25_single_object_list_render": single_object_lists,
        "26_cc_base64_org_id": cc_base64_org_ids,
        "27_unreachable_list_key": unreachable_list_keys,
        "28_wrong_product_label": wrong_product_labels,
        "29_doc_value_type_mismatch": doc_value_types,
        "30_doc_body_unknown_keys": doc_body_keys,
        # Not a failure — the bodies check 30 could not read, so a run can
        # trend them (`--json` had only the findings list before).
        "30_doc_body_unparseable": unparseable_bodies,
        "31_list_drops_object_fields": list_drops_object_fields,
        "32_query_body_params": query_body_findings,
        "33_paging_advice": paging_advice,
        "34_legacy_cli_tokens": legacy_cli_tokens,
        "34_command_map_unresolved": command_map_unresolved,
        "35_doc_gaps": doc_gaps,
        "35_doc_gaps_closed_advisory": doc_gaps_closed,
        "36_query_enum_help": query_enum_help,
        "37_readonly_flags": readonly_flags,
        "38_composed_property_flags": composed_flags,
        "38_composed_enum_advisory": CHECK_ADVISORIES.get("38", []),
        "39_oneof_bodies": oneof_bodies,
        "40_body_shape": body_shape,
        "41_positional_order": positional_order,
        "42_header_params": header_params,
    }
    failed = bool(parity["missing_from_cli"] or parity["cli_ahead_of_spec"]
                  or dead_refs or count_mismatches or unreferenced
                  or stale_overlays or dead_flags or prose_flags
                  or untracked_mods or bad_columns or unpinned_specs
                  or bad_positionals or missing_flags or kind_mismatches
                  or naming_unacked or naming_stale
                  or bad_examples or bad_skeletons
                  or inert_overrides or stale_inert_acks
                  or inert_paging or stale_paging_acks
                  or registry_counts or doc_shape
                  or spec_structural or spec_flips or undocumented_groups
                  or ungated_destructive
                  or name_lock_missing or name_lock["retargeted"] or name_lock["removed"]
                  or name_lock["removed_modules"] or name_lock["unlocked"]
                  or inert_window_flags or walker_params
                  or single_object_lists or cc_base64_org_ids
                  or unreachable_list_keys or wrong_product_labels
                  or doc_value_types or doc_body_keys
                  or list_drops_object_fields or query_body_findings
                  or paging_advice
                  or legacy_cli_tokens or command_map_unresolved
                  or doc_gaps
                  or query_enum_help or readonly_flags
                  or composed_flags or oneof_bodies or body_shape
                  or positional_order or header_params)
    # kind_advisories is deliberately NOT in `failed` — tier 2 is a heuristic
    # about English, and a gate that fails on one gets switched off. spec_prose
    # (check 19 tier 3) is out for the same reason and was measured, not
    # assumed: 267 prose deltas landed in one historical refresh and judging
    # which of them changed a meaning is not a decision a machine can make.

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print(f"drift-check: {distinct_command_sets()} command sets "
              f"({len(surface)} registered names incl. aliases), "
              f"{sum(len(c) for c in surface.values())} commands, "
              f"{len(spec_ops)} non-skipped spec ops "
              f"({len(skipped_ops)} deliberately skipped)\n")
        print(f"[1] spec->CLI missing: {len(parity['missing_from_cli'])}   "
              f"CLI-ahead-of-spec: {len(parity['cli_ahead_of_spec'])}")
        for op in parity["missing_from_cli"][:15]:
            print(f"      MISSING {op['method']:6} {op['path']}  ({op['spec']}: {op['tag']})")
        if len(parity["missing_from_cli"]) > 15:
            print(f"      ... and {len(parity['missing_from_cli']) - 15} more (--json for all)")
        for op in parity["cli_ahead_of_spec"][:15]:
            print(f"      AHEAD   {op['method']:6} {op['path']}  ({', '.join(op['commands'])})")
        if len(parity["cli_ahead_of_spec"]) > 15:
            print(f"      ... and {len(parity['cli_ahead_of_spec']) - 15} more (--json for all)")
        print(f"[2] dead wxcli references: {len(dead_refs)}"
              f"   ({prefixless_refs} cited without the `wxcli` prefix)")
        for ref in dead_refs[:20]:
            print(f"      {ref['file']}:{ref['line']}  {ref['ref']}  (dead {ref['kind']})")
        if len(dead_refs) > 20:
            print(f"      ... and {len(dead_refs) - 20} more (--json for all)")
        print(f"[3] published-count mismatches: {len(count_mismatches)}")
        for cm in count_mismatches:
            if cm.get("contradiction"):
                print(f"      SELF-CONTRADICTION — {cm['claim']} "
                      f"(measured {cm['measured']})")
                print(f"        {cm['contradiction']}")
            else:
                print(f"      {cm['file']}:{cm['line']}: says \"{cm['claim']}\", "
                      f"measured {cm['measured']}")
        print(f"[4] unreferenced groups not on the out-of-scope list: {len(unreferenced)}")
        if unreferenced:
            print(f"      {', '.join(unreferenced)}")
        print(f"[5] stale overlays (upstream now publishes the path): {len(stale_overlays)}")
        for s in stale_overlays:
            print(f"      {s['spec']}: {s['path']} — delete this overlay entry")
        print(f"[6] non-existent flags cited: {len(dead_flags)}")
        for f in dead_flags[:20]:
            print(f"      {f['file']}:{f['line']}  {f['ref']}  {f['flag']}")
        if len(dead_flags) > 20:
            print(f"      ... and {len(dead_flags) - 20} more (--json for all)")
        print(f"[7] prose flags on no command: {len(prose_flags)}")
        for f in prose_flags[:20]:
            print(f"      {f['file']}:{f['line']}  {f['flag']}")
        if len(prose_flags) > 20:
            print(f"      ... and {len(prose_flags) - 20} more (--json for all)")
        print(f"[8] untracked modules present but not staged: {len(untracked_mods)}")
        for u in untracked_mods:
            print(f"      {u['module']}"
                  f"{' (registered in the CLI)' if u['registered'] else ''}"
                  f" — run git add src/wxcli/commands/{u['module']}.py")
        print(f"[9] list commands with columns the response cannot fill: {len(bad_columns)}"
              f"   ({len(wrapper_only)} wrapper-shaped responses excluded — no"
              f" column can fix those, use -o json)")
        for c in bad_columns[:20]:
            print(f"      wxcli {c['group']} {c['command']}  missing "
                  f"{', '.join(c['missing'])}  (have: {', '.join(c['available'][:6])})")
        if len(bad_columns) > 20:
            print(f"      ... and {len(bad_columns) - 20} more (--json for all)")
        if unpinned_specs:
            print(f"      {len(unpinned_specs)} unpinned spec conflicts — add a "
                  f"spec_authority entry in tools/field_overrides.yaml:")
            for u in unpinned_specs[:10]:
                print(f"        wxcli {u['group']} {u['command']}  {u['op']}"
                      f"  — {u['reason']}")
        print(f"[10] documented examples with a positional-argument mismatch: "
              f"{len(bad_positionals)}"
              f"   ({sum(p['prefixless'] for p in bad_positionals)} cited "
              f"without the `wxcli` prefix; {bare_citations} bare command-name "
              f"citations excluded — incomplete, not broken)")
        for p in bad_positionals[:20]:
            cite = p['cmd'] if p['prefixless'] else f"wxcli {p['cmd']}"
            print(f"      {p['file']}:{p['line']}  {cite}  "
                  f"supplied={p['supplied']} declared={p['need']}-{p['total']}"
                  f"  ({p['kind']})")
        if len(bad_positionals) > 20:
            print(f"      ... and {len(bad_positionals) - 20} more (--json for all)")
        print(f"[11a] documented examples missing a REQUIRED flag: "
              f"{len(missing_flags)}"
              f"   ({sum(f['prefixless'] for f in missing_flags)} cited without "
              f"the `wxcli` prefix; {bare_flag_citations} bare command-name "
              f"citations excluded — incomplete, not broken)")
        for f in missing_flags[:20]:
            cite = f['cmd'] if f['prefixless'] else f"wxcli {f['cmd']}"
            print(f"      {f['file']}:{f['line']}  {cite}  "
                  f"missing {' '.join(f['missing'])}")
        if len(missing_flags) > 20:
            print(f"      ... and {len(missing_flags) - 20} more (--json for all)")
        print(f"[11b] doc placeholders naming the wrong resource: "
              f"{len(kind_mismatches)}")
        for k in kind_mismatches[:20]:
            print(f"      {k['file']}:{k['line']}  wxcli {k['cmd']}  "
                  f"{k['arg']} is a {k['declared']}, cited as {k['placeholder']}"
                  f" (reads as {k['reads_as']})")
        if len(kind_mismatches) > 20:
            print(f"      ... and {len(kind_mismatches) - 20} more (--json for all)")
        print(f"[11b] ADVISORY — bare-UUID arguments whose placeholder names a "
              f"sibling command's resource: {len(kind_advisories)}"
              f"   (heuristic, never fails the build)")
        for k in kind_advisories[:20]:
            print(f"      {k['file']}:{k['line']}  wxcli {k['cmd']}  "
                  f"{k['arg']} comes from `{k['producer']}` but is cited as "
                  f"{k['placeholder']} — see `{k['cmd'].split()[0]} {k['sibling']}`")
        if len(kind_advisories) > 20:
            print(f"      ... and {len(kind_advisories) - 20} more (--json for all)")
        print(f"[11b] ADVISORY — arguments whose declared kind contradicts their "
              f"own name: {len(mislabelled_args)}"
              f"   (CLI-side; excluded from the gated count above)")
        for k in mislabelled_args[:10]:
            print(f"      wxcli {k['group']} {k['command']}  {k['arg']} is "
                  f"help-typed {k['declared']}, reads as {k['reads_as']}")
        if len(mislabelled_args) > 10:
            print(f"      ... and {len(mislabelled_args) - 10} more (--json for all)")
        print(f"[12] command names whose obvious reading is wrong, unacked: "
              f"{len(naming_unacked)}   (stale acks: {len(naming_stale)}; "
              f"{len(naming_advisory)} MEDIUM reported, not gated)")
        for n in naming_unacked[:20]:
            print(f"      wxcli {n['group']} {n['command']}  [{n['severity']}]"
                  f"  {n['url']}")
            print(f"        {n.get('why', 'numeric suffix carries no meaning')}")
            print(f"        rename via command_name_overrides (proposed: "
                  f"{n['proposed']}), or ack it in tools/field_overrides.yaml")
        if len(naming_unacked) > 20:
            print(f"      ... and {len(naming_unacked) - 20} more (--json for all)")
        for n in naming_stale[:20]:
            print(f"      STALE ACK  {n['kind']} {n['op']}  — {n['reason']}")
        print(f"[13] generated `Example:` lines that cannot succeed: "
              f"{len(bad_examples)}")
        for f in bad_examples[:20]:
            print(f"      wxcli {f['group']} {f['command']}  omits "
                  f"{', '.join(f['missing'])}  ({f['spec']}: {f['operation']})")
            print(f"        {f['example']}")
        if len(bad_examples) > 20:
            print(f"      ... and {len(bad_examples) - 20} more (--json for all)")
        print(f"[14] --generate-json-body skeletons that truncate: "
              f"{len(bad_skeletons)}")
        for s in bad_skeletons[:20]:
            print(f"      wxcli {s['group']} {s['command']}  {s['json_path']} "
                  f"is {s['spec_type']} in {s['spec']}, rendered {s['rendered']}"
                  f"  ({s['kind']})")
        if len(bad_skeletons) > 20:
            print(f"      ... and {len(bad_skeletons) - 20} more (--json for all)")
        print(f"[15] override entries that cannot apply: {len(inert_overrides)}"
              f"   (stale acks: {len(stale_inert_acks)})")
        for f in inert_overrides[:20]:
            print(f"      {f['kind'].upper():8} {f['where']}  spec={f['spec']}  "
                  f"tag={f['tag']!r}  {f['detail']}")
        if len(inert_overrides) > 20:
            print(f"      ... and {len(inert_overrides) - 20} more (--json for all)")
        for a in stale_inert_acks:
            print(f"      STALE ACK  inert_tag_ack[{a['tag']!r}] resolves now "
                  f"— delete the ack: {a['reason']}")
        print(f"[16] list commands whose `--all` is inert on a paging endpoint: "
              f"{len(inert_paging)}   (stale acks: {len(stale_paging_acks)})")
        for f in inert_paging[:20]:
            print(f"      {', '.join(f['commands'])}  {f['op']}  "
                  f"response declares {', '.join(f['declares'])}  ({f['spec']})")
        if len(inert_paging) > 20:
            print(f"      ... and {len(inert_paging) - 20} more (--json for all)")
        for a in stale_paging_acks:
            print(f"      STALE ACK  undeclared_paging_ack[{a['op']!r}] no longer "
                  f"qualifies — delete the ack: {a['reason']}")
        print(f"[17] prose counts that disagree with their registry: "
              f"{len(registry_counts)}")
        for f in registry_counts[:20]:
            print(f"      {f['where']}  {f['detail']}")
        if len(registry_counts) > 20:
            print(f"      ... and {len(registry_counts) - 20} more (--json for all)")
        print(f"[18] reference docs with a broken shape: {len(doc_shape)}")
        for f in doc_shape[:20]:
            where = f"{f['file']}:{f['line']}" if f["line"] else f["file"]
            print(f"      {where}  {f['kind']} — {f['detail']}")
        if len(doc_shape) > 20:
            print(f"      ... and {len(doc_shape) - 20} more (--json for all)")
        print(f"[18] ADVISORY — reference-doc conventions not followed: "
              f"{len(doc_shape_advisory)}   (style, never fails the build)")
        for f in doc_shape_advisory[:10]:
            print(f"      {f['file']}  {f['detail']}")
        if len(doc_shape_advisory) > 10:
            print(f"      ... and {len(doc_shape_advisory) - 10} more (--json for all)")
        print(f"[19] spec changes not in tools/spec_semantics.json: "
              f"{len(spec_structural)} structural, {len(spec_flips)} ID-kind "
              f"flip(s)")
        for f in (spec_structural + spec_flips)[:20]:
            where = f"{f['spec']} {f['op']}" + (f"  {f['field']}" if f["field"] else "")
            print(f"      {f['kind']:18} {where}")
            print(f"        {f['detail']}")
        if len(spec_structural) + len(spec_flips) > 20:
            print(f"      ... and {len(spec_structural) + len(spec_flips) - 20}"
                  f" more (--json for all)")
        if spec_structural or spec_flips:
            print("      review the change, then record it: "
                  "python -m tools.drift_check --refresh-spec-snapshot")
        print(f"[19] ADVISORY — spec prose that changed: {len(spec_prose)}"
              f"   ({sum(f['kind'] == 'constraint_changed' for f in spec_prose)}"
              f" change the rules a description states; never fails the build)")
        for f in sorted(spec_prose,
                        key=lambda r: r["kind"] != "constraint_changed")[:10]:
            where = f"{f['spec']} {f['op']}" + (f"  {f['field']}" if f["field"] else "")
            print(f"      {f['kind']:18} {where}")
        if len(spec_prose) > 10:
            print(f"      ... and {len(spec_prose) - 10} more (--json for all)")
        print(f"[20] command sets with no docs/reference/ coverage: "
              f"{len(undocumented_groups)}")
        for f in undocumented_groups:
            print(f"      {'/'.join(f['groups'])}  ({f['module']}.py) — write a "
                  f"docs/reference/ section or declare it out of scope in "
                  f"CLAUDE.md")
        print(f"[21] destructive commands with no confirmation gate: "
              f"{len(ungated_destructive)}")
        for f in ungated_destructive[:15]:
            print(f"      {f['method']:6} {f['path']}  -> {f['group']} "
                  f"{f['command']}  (real_semantics={f['verb']!r})")
        if len(ungated_destructive) > 15:
            print(f"      ... and {len(ungated_destructive) - 15} more")
        print(f"[22] command names that moved, vanished, or are unlocked: "
              f"{len(name_lock['retargeted'])} moved, {len(name_lock['removed'])} removed, "
              f"{len(name_lock['removed_modules'])} groups gone, "
              f"{len(name_lock['unlocked'])} unlocked"
              + ("   (NO LOCK FILE — run --refresh-name-lock)" if name_lock_missing else ""))
        _print_name_lock_findings(name_lock)
        print_check_findings("23", inert_window_flags)
        print_check_findings("24", walker_params)
        print_check_findings("25", single_object_lists)
        print_check_findings("26", cc_base64_org_ids)
        print_check_findings("27", unreachable_list_keys)
        print_check_findings("28", wrong_product_labels)
        print_check_findings("29", doc_value_types)
        print_check_findings("30", doc_body_keys,
                             note=f"({unparseable_bodies} unparseable, not checked)")
        print_check_findings("31", list_drops_object_fields)
        print_check_findings("32", query_body_findings,
                             note=f"({query_body_spec_ops} spec ops declare "
                                  f"their body as a query param)")
        print_check_findings("33", paging_advice)
        print_check_findings("34i", legacy_cli_tokens, heading="[34]")
        if command_map_present:
            print_check_findings("34ii", command_map_unresolved, heading="[34]",
                                 note=f"({COMMAND_MAP.as_posix()})")
        else:
            print(f"[34] (ii) command-map rows: not checked "
                  f"({COMMAND_MAP.as_posix()} is not in this tree)")
        print_check_findings("35", doc_gaps,
                             note=f"({len(doc_gap.load_baseline())} in the baseline)")
        print(f"[35] ADVISORY — baseline gaps now closed: {len(doc_gaps_closed)}"
              + ("   (shrink it: python -m tools.drift_check "
                 "--refresh-doc-gap-baseline)" if doc_gaps_closed else ""))
        print_check_findings("36", query_enum_help)
        print_check_findings("37", readonly_flags)
        print_check_findings("38", composed_flags)
        advisory_38 = CHECK_ADVISORIES.get("38", [])
        if advisory_38:
            print(f"[38] ADVISORY — composed enum missing from --help: "
                  f"{len(advisory_38)}   (not gated)")
            for f in advisory_38[:10]:
                print(f"      wxcli {f['group']} {f['command']} {f['flag']}  "
                      f"missing: {', '.join(f['missing'][:8])}  ({f['spec']})")
            if len(advisory_38) > 10:
                print(f"      ... and {len(advisory_38) - 10} more (--json for all)")
        print_check_findings("39", oneof_bodies)
        print_check_findings("40", body_shape)
        print_check_findings("41", positional_order)
        print_check_findings("42", header_params)
        print(f"\nresult: {'FAIL' if failed else 'PASS'}"
              f"{' (advisory — not enforcing)' if failed and not args.enforce else ''}")

    return 1 if (failed and args.enforce) else 0


# Exit codes are a SIGNAL, and they used to carry no information:
#   0 = ran, clean
#   1 = ran, found problems (with --enforce)
#   2 = DID NOT RUN — crashed before finishing
#
# Code 2 exists because of a real 11-day outage. `import yaml` at check 15 was
# unavailable in CI's drift-gate job, so the gate died before check 1 and
# reported nothing — and an unhandled traceback exits 1, which is byte-identical
# to "the gate ran and found problems". Four consecutive red builds were read as
# "we know why that's failing" when in fact nothing had been checked since
# 2026-07-25. A guard whose failure is indistinguishable from its success-with-
# findings is not a guard.
#
# KeyboardInterrupt and SystemExit are BaseException, not Exception, so Ctrl-C
# and main()'s own exit propagate untouched.
if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback
        traceback.print_exc()
        # Goes to stdout on purpose: `result:` is the line every reader and the
        # CI assertion greps for, so the crash must speak in the same place the
        # verdict normally does, not only in a stderr traceback.
        print("\nresult: CRASHED — the gate did not run to completion.")
        print("This is NOT a findings failure. Nothing above was verified; the "
              "checks that did not print did not run. Fix the crash, then judge "
              "the findings.")
        sys.exit(2)
