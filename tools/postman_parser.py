"""Shared dataclasses and utilities for wxcli command generation.

Originally parsed Postman collections; now used by the OpenAPI parser pipeline.
Dead Postman-specific code removed 2026-03-18.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class EndpointField:
    name: str
    python_name: str
    field_type: str
    description: str
    required: bool = False
    default: Any = None
    enum_values: list[str] | None = None
    # `operation_overrides` per-operation `param_help`: this flag's --help text,
    # used in place of the description and enum choices. Set by
    # command_renderer._apply_param_help.
    help_override: str | None = None
    # A query parameter declared `type: array`: `enum_values` then come from
    # `items`, and the option takes the values comma-separated. Set from
    # openapi_parser._resolve_param_schema's `_array` marker (audit F7).
    is_array: bool = False


@dataclass
class ResponseField:
    """One property of a list response's item schema.

    Deliberately not an EndpointField: a response field never becomes a CLI
    flag, so it has no python_name. It exists to let the renderer pick default
    table columns the endpoint actually returns.
    """
    name: str
    field_type: str
    required: bool = False


@dataclass
class Endpoint:
    name: str
    method: str
    url_path: str
    path_vars: list[str]
    query_params: list[EndpointField]
    body_fields: list[EndpointField]
    command_type: str
    command_name: str
    raw_path: list[str] = field(default_factory=list)
    response_list_key: str | None = None
    response_id_key: str | None = None
    deprecated: bool = False
    json_body_example: str | None = None
    # The same body pruned to what the spec marks required — the minimum call
    # that can succeed, which is what the runnable Example line shows when no
    # flag can carry a required field.
    json_body_minimal_example: str | None = None
    # Places the skeleton above had to stop expanding. Empty means complete —
    # the skeleton generator has no silent truncation, so a non-empty list is
    # printed beside the skeleton rather than swallowed.
    json_body_truncations: list[str] = field(default_factory=list)
    auto_inject_params: list[str] = field(default_factory=list)
    auto_inject_path_params: list[str] = field(default_factory=list)
    content_type: str | None = None
    paginates: bool = False
    # 'link' | 'page' | 'scim' | 'none'. `paginates` stays as the link-style
    # boolean it always was, so nothing reading it changes meaning; this carries
    # the two styles it could never express.
    pagination_style: str = "none"
    # The page-SIZE query parameter a 'page'-style endpoint declares. Contact
    # Center mostly spells it `pageSize`, but the Flows endpoints spell it
    # `size` — and a server ignores the name it does not know, so a walker
    # sending `pageSize` there got the default page of 10 and stopped after
    # one page (cc-flow list --all returned 10 of 56, 2026-10-13).
    page_size_param: str = "pageSize"
    real_semantics: str | None = None
    # {extraction key -> item-schema fields}, list endpoints only. Keyed by the
    # key the generated code extracts with, so a response_list_keys override
    # applied after parse still resolves (see apply_endpoint_overrides).
    response_item_fields: dict[str, list[ResponseField]] = field(default_factory=dict)
    # {path var name -> {"example", "enum", "format"}}. Path vars are a bare
    # list of names, so everything the spec says about the VALUE was being
    # discarded — the renderer could only echo the name back as the argument's
    # own help. Kept as a side table rather than turning path_vars into objects
    # so ordering, URL substitution, and every existing path_vars consumer are
    # untouched. Absent for a var backfilled by _infer_missing_path_vars.
    path_var_meta: dict[str, dict] = field(default_factory=dict)
    # CLI flag names (kebab) of query parameters the spec used as the request
    # body, which the parser moved into the body (ADR-16,
    # openapi_parser._lift_query_body). Rendered as hidden options that are
    # accepted and ignored, so `--team-dto x --json-body …` keeps working.
    lifted_query_params: list[str] = field(default_factory=list)
    # This operation's resolved `operation_overrides` entry (skip / blocked /
    # warn / Task 10's keys), plus the spec-wide block under "_all". Filled by
    # generate_commands._attach_op_overrides before rendering.
    op_overrides: dict = field(default_factory=dict)
    # The operation declares a JSON request body, whatever its shape. A body
    # that is a bare array has no body_fields, and a DELETE renders
    # --json-body only for a body it knows exists.
    declares_json_body: bool = False
    # What the spec says the request body IS, whatever its content type (audit
    # F1): "op" (one JSON Patch operation), "op_array" (an array of them),
    # "object", "array", "string", "untyped" (no type at all), or None for no
    # body. The renderer's flag path builds the body from this, not from the
    # media type: only "op" and "op_array" are wrapped as `[patch_op]`.
    body_shape: str | None = None
    # The operation's `in: header` parameters outside the transport set
    # (openapi_parser.parse_header_parameters; audit F4). Each renders as an
    # option whose value the command sends as that header.
    header_params: list[EndpointField] = field(default_factory=list)
    # Header names the command fills itself and renders no option for:
    # `X-ORGANIZATION-ID` where the spec marks it required (the CC org UUID,
    # `get_cc_org_id`).
    auto_inject_headers: list[str] = field(default_factory=list)


# Known issue #20: command_type comes from the HTTP method, but Cisco models
# some deletes as PUT/POST with a delete-body — the verb says update, the
# operation deletes. Maps the operation's real verb to its success message.
DESTRUCTIVE_SEMANTICS = {
    "delete": "Deleted.",
    "remove": "Removed.",
    "purge": "Purged.",
    "clear": "Cleared.",
    "revoke": "Revoked.",
    "unassign": "Unassigned.",
    "cancel": "Cancelled.",
}

# A body field that can only take things away. Deliberately narrow: `numbers`
# on a PUT that also accepts additions is an update, not a delete.
_DELETE_SHAPED_FIELD = re.compile(r"^(delete|remove|purge|revoke|unassign)", re.I)


def summary_leading_verb(summary: str) -> str | None:
    """The first word of an operation summary, lowercased, if it is a word."""
    m = re.match(r"\s*([A-Za-z]+)", summary or "")
    return m.group(1).lower() if m else None


def classify_real_semantics(name: str, body_fields: list) -> str | None:
    """Return an operation's real destructive verb, or None if it isn't one.

    Two independent signals, because either alone misses real cases:

    1. The summary leads with a destructive verb. Catches the ops whose summary
       is honest even though the verb isn't ("Delete Outgoing Permission Access
       Code Location" on a PUT).
    2. Every body field is delete-shaped, so the operation *cannot* do anything
       but delete. Catches the ops whose summary is itself misleading — the
       person/virtual-line/workspace accessCodes PUTs say "Modify Access Codes"
       and accept only `deleteCodes`. Summary-scanning alone never sees these.

    Signal 2 requires *all* fields to be delete-shaped on purpose: `Modify Dial
    Patterns` takes `dialPatterns` (add or delete) plus `deleteAllDialPatterns`,
    which is a genuine update and must not be flagged.
    """
    verb = summary_leading_verb(name)
    if verb in DESTRUCTIVE_SEMANTICS:
        return verb
    names = [f.name for f in body_fields]
    if names and all(_DELETE_SHAPED_FIELD.search(n) for n in names):
        return "delete"
    return None


def camel_to_kebab(name: str) -> str:
    name = name.lstrip("$")
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1-\2", name)
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1-\2", s)
    return s.lower().lstrip("-")


def camel_to_snake(name: str) -> str:
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name)
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s)
    return s.lower().lstrip("_")


def _derive_command_name(
    command_type: str, raw_path: list[str], postman_name: str, seen_types: dict
) -> str:
    base = command_type.replace("settings-get", "show").replace("settings-update", "update")
    if base == "action":
        words = re.sub(r"[^a-zA-Z0-9 ]", " ", postman_name).lower().split()
        slug = "-".join(words[:3])
        return slug

    count = seen_types.get(base, 0)
    seen_types[base] = count + 1
    if count == 0:
        return base

    for seg in reversed(raw_path):
        if not seg.startswith(":") and seg.lower() not in (
            "config", "telephony", "locations", "v1", "features",
        ):
            suffix = camel_to_kebab(seg).strip("-")
            if suffix:
                return f"{base}-{suffix}"
    return f"{base}-{count}"


def _dedup_command_names(endpoints: list) -> None:
    """Post-process to fix duplicate command names by appending context from path."""
    from collections import Counter
    # Pass 1: try to disambiguate with a path segment
    name_counts = Counter(ep.command_name for ep in endpoints)
    dupes = {name for name, cnt in name_counts.items() if cnt > 1}
    if not dupes:
        return
    for ep in endpoints:
        if ep.command_name not in dupes:
            continue
        for seg in reversed(ep.raw_path):
            if seg.startswith(":"):
                continue
            candidate = camel_to_kebab(seg).strip("-")
            if candidate and candidate not in ep.command_name:
                ep.command_name = f"{ep.command_name}-{candidate}"
                break
    # Pass 2: if still duplicated, append numeric suffix
    name_counts = Counter(ep.command_name for ep in endpoints)
    dupes = {name for name, cnt in name_counts.items() if cnt > 1}
    if not dupes:
        return
    seen: dict[str, int] = {}
    for ep in endpoints:
        if ep.command_name in dupes:
            n = seen.get(ep.command_name, 0)
            seen[ep.command_name] = n + 1
            if n > 0:
                ep.command_name = f"{ep.command_name}-{n}"


def load_overrides(path: str | Path) -> dict:
    path = Path(path)
    if not path.exists():
        return {"skip_folders": [], "omit_query_params": [], "auto_inject_from_config": ["orgId"]}
    with open(path) as f:
        return yaml.safe_load(f) or {}


def apply_endpoint_overrides(ep: 'Endpoint', folder_overrides: dict) -> None:
    """Apply folder-level overrides to an endpoint (e.g. command_type, response_list_key, url)."""
    if not folder_overrides:
        return
    # Command name overrides (e.g. rename auto-generated names to human-friendly ones)
    name_overrides = folder_overrides.get("command_name_overrides", {})
    old_name = ep.command_name
    if old_name in name_overrides:
        ep.command_name = name_overrides[old_name]
        # Remembered so the renderer can emit the pre-rename name as a hidden
        # alias. A rename is user-facing: anything already scripted against the
        # old name must keep working, which is the condition the 26 CRITICAL
        # renames were approved under (docs/architecture/cli-surface-decisions.md, 2026-07-27).
        ep.original_command_name = old_name
    # URL overrides (e.g. fix incorrect paths)
    url_overrides = folder_overrides.get("url_overrides", {})
    if ep.command_name in url_overrides:
        ep.url_path = url_overrides[ep.command_name]
    # Command type overrides (e.g. reclassify list -> settings-get for singletons)
    type_overrides = folder_overrides.get("command_type_overrides", {})
    if ep.command_name in type_overrides:
        new_type = type_overrides[ep.command_name]
        ep.command_type = new_type
        if new_type in ("settings-get", "show"):
            ep.response_list_key = None
    # Drop query params the server ignores, measured live (Plan 2 Task 15c):
    # {command: {wire name: evidence}}. A silently ignored option is removed,
    # never kept as a trap. A name the operation does not declare raises, so
    # an entry cannot outlive the parameter it drops.
    drop_qp = folder_overrides.get("drop_query_params", {})
    if ep.command_name in drop_qp:
        want = set(drop_qp[ep.command_name] or {})
        have = {qp.name for qp in ep.query_params}
        unknown = sorted(want - have)
        if unknown:
            raise ValueError(
                f"drop_query_params for {ep.command_name!r} names query "
                f"parameter(s) {unknown} the operation does not declare "
                f"(has: {sorted(have)})")
        ep.query_params = [qp for qp in ep.query_params if qp.name not in want]
    # Add query params override (inject params the spec is missing)
    add_qp = folder_overrides.get("add_query_params", {})
    if ep.command_name in add_qp:
        for param_def in add_qp[ep.command_name]:
            ep.query_params.append(EndpointField(
                name=param_def["name"],
                python_name=camel_to_kebab(param_def["name"]),
                field_type=param_def.get("type", "str"),
                description=param_def.get("description", ""),
            ))
    # Make-optional overrides (spec says required but API allows alternatives)
    make_opt = folder_overrides.get("make_optional", {})
    if ep.command_name in make_opt:
        opt_names = set(make_opt[ep.command_name])
        for qp in ep.query_params:
            if qp.name in opt_names:
                qp.required = False
    # Make-required overrides (spec says optional but the API rejects the
    # request without it). Body fields only. A name that matches no body field
    # raises, so an entry cannot outlive the field it pins.
    make_req = folder_overrides.get("make_required", {})
    if ep.command_name in make_req:
        want = set(make_req[ep.command_name])
        have = {bf.name for bf in ep.body_fields}
        unknown = sorted(want - have)
        if unknown:
            raise ValueError(
                f"make_required for {ep.command_name!r} names body field(s) "
                f"{unknown} the operation does not declare (has: {sorted(have)})")
        for bf in ep.body_fields:
            if bf.name in want:
                bf.required = True
    # Page-number paging for a list whose render spec declares none (Plan 2
    # Task 14): `cc-flow-templates list` renders from the CC spec, which gives
    # GET /templates no paging parameters, while the Flow Store spec's copy of
    # the same path declares page/size and the gateway honours them (live,
    # 2026-10-19). This puts the command on the ADR-12 page walker exactly as
    # if its spec had declared them. Only the walker's own shape is accepted:
    # `page`, with a `pageSize` or `size` page size.
    paging = folder_overrides.get("paging", {})
    if ep.command_name in paging:
        cfg = paging[ep.command_name] or {}
        if cfg.get("page") != "page" or cfg.get("size") not in ("pageSize", "size"):
            raise ValueError(
                f"paging for {ep.command_name!r} must be {{page: page, size: "
                f"pageSize|size}} (the follow_page_param walker); got {cfg!r}")
        ep.pagination_style = "page"
        ep.page_size_param = cfg["size"]
    # Response list key overrides
    if ep.command_type == "list":
        keys_map = folder_overrides.get("response_list_keys", {})
        if ep.command_name in keys_map:
            ep.response_list_key = keys_map[ep.command_name]
