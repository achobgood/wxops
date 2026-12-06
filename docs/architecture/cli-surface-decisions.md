# CLI Surface Decision Record

Moved from `tools/CLAUDE.md` § Decision Record — CLI Surface on 2026-12-06 (ICM cleanup), content unchanged. In the entries below, "this file", "above" and "below" refer to `tools/CLAUDE.md` as it was then; its Generator Rules, the drift-gate section ("When Cisco ships new endpoints") and the Known Issues stay there.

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
