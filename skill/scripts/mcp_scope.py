# ABOUTME: Helper for the fix-mcp-scope skill: finds MCP servers and their per-project state.
# ABOUTME: Stdlib only; every function takes explicit home/project paths so tests never touch real config.
import argparse
import json
import sys
from pathlib import Path

CONFIGURED_SCOPES = ("local", "project", "user")
SOURCE_ORDER = ("configured", "plugin", "connector", "chrome")


class ConfigError(Exception):
    pass


def _read_json(path):
    path = Path(path)
    if not path.exists():
        return {}
    text = path.read_text()
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise ConfigError(f"{path}: invalid JSON ({error})") from error
    if not isinstance(data, dict):
        raise ConfigError(f"{path}: expected a JSON object")
    return data


def _project_entry(claude_json, project):
    projects = claude_json.get("projects", {})
    wanted = str(project)
    if wanted in projects:
        return projects[wanted]
    for key, entry in projects.items():
        if key.lower() == wanted.lower():
            return entry
    return {}


def _settings_files(home, project):
    return (
        Path(home) / ".claude" / "settings.json",
        Path(project) / ".claude" / "settings.json",
        Path(project) / ".claude" / "settings.local.json",
    )


def _disabled_mcpjson_servers(home, project, entry):
    names = list(entry.get("disabledMcpjsonServers", []))
    for settings_file in _settings_files(home, project):
        names += _read_json(settings_file).get("disabledMcpjsonServers", [])
    return names


def _enabled_plugins(home, project):
    enabled = {}
    for settings_file in _settings_files(home, project):
        enabled.update(_read_json(settings_file).get("enabledPlugins", {}))
    return sorted(plugin_id for plugin_id, is_on in enabled.items() if is_on)


def _disabled_servers(entry):
    return set(entry.get("disabledMcpServers", []))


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
    disabled = _disabled_servers(entry)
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


def _install_for_project(installs, project):
    wanted = str(project).lower()
    for install in installs:
        if install.get("scope") == "project" and install.get("projectPath", "").lower() == wanted:
            return install
    for install in installs:
        if install.get("scope") == "user":
            return install
    return None


def _plugin_dir(home, install_path):
    parts = Path(install_path).parts
    for i in range(len(parts) - 1):
        if parts[i : i + 2] == (".claude", "plugins"):
            return Path(home, *parts[i:])
    return Path(install_path)


def _manifest_servers(plugin_dir):
    declared = _read_json(plugin_dir / ".claude-plugin" / "plugin.json").get("mcpServers", {})
    if isinstance(declared, dict):
        return declared, None
    if isinstance(declared, str):
        target = plugin_dir / declared
        if not target.exists():
            return {}, f"points mcpServers at {declared}, which does not exist"
        return _read_json(target).get("mcpServers", {}), None
    return {}, "declares mcpServers in a form discover does not read"


def _plugin_server_names(plugin_dir):
    from_mcp_json = _read_json(plugin_dir / ".mcp.json").get("mcpServers", {})
    from_manifest, problem = _manifest_servers(plugin_dir)
    return list(dict.fromkeys([*from_mcp_json, *from_manifest])), problem


def _plugin_servers(home, project, entry):
    installed = _read_json(Path(home) / ".claude" / "plugins" / "installed_plugins.json").get("plugins", {})
    disabled = _disabled_servers(entry)
    servers = []
    warnings = []
    for plugin_id in _enabled_plugins(home, project):
        install = _install_for_project(installed.get(plugin_id, []), project)
        if install is None:
            continue
        plugin_name = plugin_id.split("@")[0]
        try:
            server_names, problem = _plugin_server_names(_plugin_dir(home, install["installPath"]))
        except ConfigError as error:
            warnings.append(f"plugin {plugin_id}: {error}; its servers are not listed")
            continue
        if problem:
            warnings.append(f"plugin {plugin_id} {problem}; servers declared there are not listed")
        for server_name in server_names:
            name = f"plugin:{plugin_name}:{server_name}"
            servers.append(_server(name, "plugin", plugin=plugin_id, disabled_for_project=name in disabled))
    return servers, warnings


def _connector_servers(claude_json, entry):
    disabled = _disabled_servers(entry)
    return [
        _server(name, "connector", disabled_for_project=name in disabled)
        for name in claude_json.get("claudeAiMcpEverConnected", [])
    ]


def _chrome_servers(claude_json, entry):
    if not claude_json.get("cachedChromeExtensionInstalled"):
        return []
    name = "claude-in-chrome"
    return [_server(name, "chrome", disabled_for_project=name in _disabled_servers(entry), manageable=False)]


def _merge_servers(servers):
    ordered = sorted(servers, key=lambda server: (SOURCE_ORDER.index(server["source"]), server["name"]))
    merged = {}
    warnings = []
    for server in ordered:
        kept = merged.get(server["name"])
        if kept is None:
            merged[server["name"]] = server
        else:
            warnings.append(
                f"{server['name']} is used by both {kept['source']} and {server['source']} servers; "
                f"keeping {kept['source']}"
            )
    return list(merged.values()), warnings


def discover(home, project):
    claude_json = _read_json(Path(home) / ".claude.json")
    entry = _project_entry(claude_json, project)
    configured, configured_warnings = _configured_servers(home, project, claude_json, entry)
    plugin, plugin_warnings = _plugin_servers(home, project, entry)
    servers, merge_warnings = _merge_servers(
        configured + plugin + _connector_servers(claude_json, entry) + _chrome_servers(claude_json, entry)
    )
    return {
        "project": str(project),
        "servers": servers,
        "warnings": configured_warnings + plugin_warnings + merge_warnings,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(prog="mcp_scope")
    subcommands = parser.add_subparsers(dest="command", required=True)
    discover_parser = subcommands.add_parser("discover", help="list every MCP server and its state for a project")
    discover_parser.add_argument("--home", type=Path, default=Path.home())
    discover_parser.add_argument("--project", type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        inventory = discover(home=args.home, project=args.project)
    except ConfigError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(json.dumps(inventory, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
