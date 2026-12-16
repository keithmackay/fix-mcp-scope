# ABOUTME: Helper for the fix-mcp-scope skill: finds MCP servers and their per-project state.
# ABOUTME: Stdlib only; every function takes explicit home/project paths so tests never touch real config.
import json
from pathlib import Path

CONFIGURED_SCOPES = ("local", "project", "user")


def _read_json(path):
    path = Path(path)
    if not path.exists():
        return {}
    return json.loads(path.read_text())


def _project_entry(claude_json, project):
    projects = claude_json.get("projects", {})
    wanted = str(project)
    if wanted in projects:
        return projects[wanted]
    for key, entry in projects.items():
        if key.lower() == wanted.lower():
            return entry
    return {}


def _disabled_mcpjson_servers(home, project, entry):
    names = list(entry.get("disabledMcpjsonServers", []))
    settings_files = (
        Path(home) / ".claude" / "settings.json",
        Path(project) / ".claude" / "settings.json",
        Path(project) / ".claude" / "settings.local.json",
    )
    for settings_file in settings_files:
        names += _read_json(settings_file).get("disabledMcpjsonServers", [])
    return names


def _server(name, source, defined_in=None, plugin=None, disabled_for_project=False, manageable=True):
    return {
        "name": name,
        "source": source,
        "defined_in": defined_in,
        "plugin": plugin,
        "disabled_for_project": disabled_for_project,
        "manageable": manageable,
        "live": None,
    }


def _configured_servers(home, project, claude_json, entry):
    definitions = {
        "local": entry.get("mcpServers", {}),
        "project": _read_json(Path(project) / ".mcp.json").get("mcpServers", {}),
        "user": claude_json.get("mcpServers", {}),
    }
    disabled = set(entry.get("disabledMcpServers", []))
    disabled_mcpjson = set(_disabled_mcpjson_servers(home, project, entry))
    servers = {}
    warnings = []
    for scope in CONFIGURED_SCOPES:
        for name in definitions[scope]:
            if name in servers:
                winner = servers[name]["defined_in"]
                warnings.append(f"{name} is defined in {winner} and {scope} scope; {winner} takes precedence")
                continue
            is_disabled = name in disabled or (scope == "project" and name in disabled_mcpjson)
            servers[name] = _server(name, "configured", defined_in=scope, disabled_for_project=is_disabled)
    return list(servers.values()), warnings


def discover(home, project):
    claude_json = _read_json(Path(home) / ".claude.json")
    entry = _project_entry(claude_json, project)
    servers, warnings = _configured_servers(home, project, claude_json, entry)
    return {"project": str(project), "servers": servers, "warnings": warnings}
