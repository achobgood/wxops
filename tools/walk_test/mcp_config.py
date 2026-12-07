"""The MCP servers a walk-test session may load: the ones a real customer gets.

A playbook ships `.mcp.json` (every server it knows) and `.claude/settings.json`
(`enabledMcpjsonServers` / `disabledMcpjsonServers`, which pick the ones Claude
Code actually starts). run.sh writes the filtered result to `mcp-isolated.json`
and passes it with `--strict-mcp-config`, so a session starts exactly the
servers a customer's session would, and nothing from the user's account.

Stdlib only.
"""
from __future__ import annotations

import json
from pathlib import Path


def _names(settings: dict, key: str):
    value = settings.get(key)
    return [str(n) for n in value] if isinstance(value, list) else None


def isolated_servers(mcp_json: dict, settings: dict) -> dict:
    """The `mcpServers` entries a session should load.

    A server is kept when it is not in `disabledMcpjsonServers` and, if
    `enabledMcpjsonServers` is present, is in it. With no enabled list, every
    server that is not disabled is kept.
    """
    servers = mcp_json.get("mcpServers")
    if not isinstance(servers, dict):
        return {}
    enabled = _names(settings, "enabledMcpjsonServers")
    disabled = set(_names(settings, "disabledMcpjsonServers") or [])
    return {
        name: config for name, config in servers.items()
        if name not in disabled and (enabled is None or name in enabled)
    }


def write_isolated(playbook: Path, out_file: Path) -> dict:
    """Read the playbook's two files, write `{"mcpServers": {...}}` to out_file."""
    mcp_json = json.loads((playbook / ".mcp.json").read_text(encoding="utf-8"))
    settings = json.loads((playbook / ".claude" / "settings.json").read_text(encoding="utf-8"))
    servers = isolated_servers(mcp_json, settings)
    out_file.write_text(json.dumps({"mcpServers": servers}, indent=2) + "\n", encoding="utf-8")
    return servers
