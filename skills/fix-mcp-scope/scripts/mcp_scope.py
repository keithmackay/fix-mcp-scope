# ABOUTME: Helper for the fix-mcp-scope skill: finds MCP servers and their per-project state.
# ABOUTME: Stdlib only; every function takes explicit home/project paths so tests never touch real config.
import argparse
import datetime
import hashlib
import json
import os
import re
import sys
from pathlib import Path

CONFIGURED_SCOPES = ("local", "project", "user")
SOURCE_ORDER = ("configured", "plugin", "connector", "chrome")


class ConfigError(Exception):
    pass


class ContextNotFound(Exception):
    pass


class ContextFormatError(Exception):
    pass


class PlanError(Exception):
    pass


class UndoError(Exception):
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


def _project_key(claude_json, project):
    projects = claude_json.get("projects", {})
    wanted = str(project)
    if wanted in projects:
        return wanted
    return next((key for key in projects if key.lower() == wanted.lower()), None)


def _project_entry(claude_json, project):
    key = _project_key(claude_json, project)
    return claude_json["projects"][key] if key is not None else {}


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


CONTEXT_HEADING = "## Context Usage"


def _encode_project_path(project):
    return re.sub(r"[^A-Za-z0-9]", "-", str(project))


def project_transcript_dir(home, project):
    projects_dir = Path(home) / ".claude" / "projects"
    if not projects_dir.is_dir():
        return None
    wanted = _encode_project_path(project).lower()
    for candidate in projects_dir.iterdir():
        if candidate.is_dir() and candidate.name.lower() == wanted:
            return candidate
    return None


def _user_text(record):
    if record.get("type") != "user":
        return ""
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return content if isinstance(content, str) else ""


def _context_record_in(transcript):
    found = None
    with open(transcript) as lines:
        for line in lines:
            if CONTEXT_HEADING not in line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            text = _user_text(record)
            if text.startswith(CONTEXT_HEADING) and "### MCP Tools" in text:
                found = (text, record.get("timestamp"))
    return found


def latest_context_record(transcript_dir):
    transcripts = sorted(Path(transcript_dir).glob("*.jsonl"), key=lambda path: path.stat().st_mtime, reverse=True)
    for transcript in transcripts:
        found = _context_record_in(transcript)
        if found is not None:
            return found
    raise ContextNotFound(f"no /context output found in {transcript_dir}")


def latest_context_output(transcript_dir):
    return latest_context_record(transcript_dir)[0]


AUTH_STUB_TOOLS = {"authenticate", "complete_authentication"}
MCP_TABLE_HEADER = ["Tool", "Server", "Tokens"]


def _parse_token_count(value):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(k?)", value)
    if not match:
        raise ContextFormatError(f"cannot read token count {value!r}")
    number = float(match.group(1))
    return round(number * 1000) if match.group(2) else int(number)


def _mcp_table_rows(text):
    lines = text.splitlines()
    if "### MCP Tools" not in lines:
        raise ContextFormatError("no '### MCP Tools' section in /context output")
    rows = []
    for line in lines[lines.index("### MCP Tools") + 1 :]:
        if line.startswith("### "):
            break
        if line.startswith("|"):
            cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
            if not all(set(cell) <= {"-"} for cell in cells):
                rows.append(cells)
    if not rows or rows[0] != MCP_TABLE_HEADER:
        raise ContextFormatError(f"unexpected MCP Tools table header; expected {MCP_TABLE_HEADER}")
    return rows[1:]


def parse_context(text):
    servers = {}
    for row in _mcp_table_rows(text):
        if len(row) != 3:
            raise ContextFormatError(f"unexpected MCP Tools table row: {row}")
        tool, server, tokens = row
        entry = servers.setdefault(server, {"tokens": 0, "tools": 0, "real_tools": 0})
        entry["tokens"] += _parse_token_count(tokens)
        entry["tools"] += 1
        if tool.removeprefix(f"mcp__{server}__") not in AUTH_STUB_TOOLS:
            entry["real_tools"] += 1
    return {
        server: {"tokens": entry["tokens"], "tools": entry["tools"], "needs_auth": entry["real_tools"] == 0}
        for server, entry in servers.items()
    }


COST_CACHE_VERSION = 1


def _cost_cache_path(home):
    return Path(home) / ".claude" / "fix-mcp-scope-costs.json"


def load_cost_cache(home):
    try:
        return _read_json(_cost_cache_path(home)).get("servers", {}), []
    except ConfigError as error:
        return {}, [f"ignoring cost cache: {error}"]


def record_costs(home, observations, today):
    servers, _ = load_cost_cache(home)
    for name, observed in observations.items():
        known = servers.get(name)
        has_real_cost = known is not None and not known["needs_auth"]
        if not observed["needs_auth"]:
            servers[name] = {"tokens": observed["tokens"], "measured": today, "needs_auth": False}
        elif not has_real_cost:
            servers[name] = {"tokens": None, "measured": today, "needs_auth": True}
    path = _cost_cache_path(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": COST_CACHE_VERSION, "servers": servers}, indent=2) + "\n")
    path.chmod(0o600)


def format_token_count(tokens):
    if tokens < 500:
        return "<1K"
    return f"{int(tokens / 1000 + 0.5)}K"


def _normalize_server_name(name):
    return re.sub(r"[^A-Za-z0-9_-]", "_", name)


def _measurement(today, in_context, cached):
    shows_only_auth_stubs = in_context is not None and in_context["needs_auth"]
    if in_context is not None and not shows_only_auth_stubs:
        return {"tokens": in_context["tokens"], "tokens_source": "context", "measured": today, "needs_auth": False}
    needs_auth = shows_only_auth_stubs or (cached is not None and cached["needs_auth"])
    if cached is not None and cached["tokens"] is not None:
        return {"tokens": cached["tokens"], "tokens_source": "cache", "measured": cached["measured"], "needs_auth": needs_auth}
    return {"tokens": None, "tokens_source": None, "measured": None, "needs_auth": needs_auth}


def _display_cost(measurement):
    if measurement["tokens"] is None:
        return "needs auth" if measurement["needs_auth"] else "?K"
    text = format_token_count(measurement["tokens"])
    if measurement["tokens_source"] == "cache":
        text += f", measured {measurement['measured']}"
    if measurement["needs_auth"]:
        text += ", needs auth"
    return text


def measure_inventory(inventory, home, today, context_text=None):
    cached, warnings = load_cost_cache(home)
    in_context = {}
    if context_text is not None:
        try:
            in_context = parse_context(context_text)
        except ContextFormatError as error:
            warnings.append(f"could not read /context output: {error}")
    servers = []
    observations = {}
    for server in inventory["servers"]:
        observed = in_context.get(_normalize_server_name(server["name"]))
        if observed is not None:
            observations[server["name"]] = observed
        measurement = _measurement(today, observed, cached.get(server["name"]))
        servers.append({**server, **measurement, "display": _display_cost(measurement)})
    if observations:
        record_costs(home, observations, today)
    return {**inventory, "servers": servers, "warnings": inventory["warnings"] + warnings}


def load_always_enabled(home):
    path = Path(home) / ".claude" / "fix-mcp-scope.json"
    data = _read_json(path)
    if "always_enabled" not in data:
        return set()
    names = data["always_enabled"]
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise ConfigError(f"{path}: always_enabled must be a list of server names")
    return set(names)


def _called_servers(record):
    if record.get("type") != "assistant":
        return []
    message = record.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, list):
        return []
    servers = []
    for block in content:
        name = block.get("name") if isinstance(block, dict) and block.get("type") == "tool_use" else None
        if isinstance(name, str) and name.startswith("mcp__"):
            servers.append(name[len("mcp__") :].split("__", 1)[0])
    return servers


def mcp_usage(transcript_dir):
    last_used = {}
    if transcript_dir is None:
        return last_used
    for transcript in Path(transcript_dir).rglob("*.jsonl"):
        with open(transcript) as lines:
            for line in lines:
                if '"mcp__' not in line:
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                date = str(record.get("timestamp") or "")[:10] or None
                for server in _called_servers(record):
                    last_used[server] = max(filter(None, [last_used.get(server), date]), default=None)
    return last_used


STACK_MARKERS = (
    {
        "technology": "Vercel",
        "servers": ("claude.ai Vercel", "plugin:vercel:vercel"),
        "files": ("vercel.json", "vercel.ts", ".vercel"),
        "dependencies": ("vercel", "@vercel/"),
    },
    {
        "technology": "Stripe",
        "servers": ("plugin:stripe:stripe",),
        "files": (),
        "dependencies": ("stripe", "@stripe/"),
    },
    {
        "technology": "Cloudflare",
        "servers": ("claude.ai Cloudflare Developer Platform", "plugin:cloudflare:cloudflare"),
        "files": ("wrangler.toml", "wrangler.json", "wrangler.jsonc"),
        "dependencies": ("wrangler", "@cloudflare/"),
    },
)
PACKAGE_JSON_DEPENDENCY_SECTIONS = ("dependencies", "devDependencies", "peerDependencies", "optionalDependencies")
STACK_SCAN_DEPTH = 3
SKIPPED_DIRECTORIES = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", ".turbo", ".worktrees"}


def _scan_project(project):
    root = Path(project)
    for current, directories, files in os.walk(root):
        depth = len(Path(current).relative_to(root).parts)
        yield Path(current), set(directories) | set(files), files
        directories[:] = [name for name in directories if name not in SKIPPED_DIRECTORIES] if depth < STACK_SCAN_DEPTH else []


def _package_json_dependencies(path, warnings):
    try:
        data = _read_json(path)
    except ConfigError as error:
        warnings.append(f"could not read package.json for stack detection: {error}")
        return set()
    names = set()
    for section in PACKAGE_JSON_DEPENDENCY_SECTIONS:
        if isinstance(data.get(section), dict):
            names.update(data[section])
    return names


def _is_python_dependency_file(name):
    return name == "pyproject.toml" or (name.startswith("requirements") and name.endswith(".txt"))


def _has_dependency(dependency, package_names, python_text):
    if dependency.endswith("/"):
        return any(name.startswith(dependency) for name in package_names)
    if dependency in package_names:
        return True
    return re.search(rf"(?<![\w-]){re.escape(dependency)}(?![\w-])", python_text, re.IGNORECASE) is not None


def stack_servers(project):
    warnings = []
    entry_names = set()
    package_names = set()
    python_texts = []
    for directory, entries, files in _scan_project(project):
        entry_names |= entries
        if "package.json" in files:
            package_names |= _package_json_dependencies(directory / "package.json", warnings)
        python_texts += [(directory / name).read_text(errors="replace") for name in files if _is_python_dependency_file(name)]
    python_text = "\n".join(python_texts)
    servers = set()
    for marker in STACK_MARKERS:
        has_file = any(name in entry_names for name in marker["files"])
        if has_file or any(_has_dependency(name, package_names, python_text) for name in marker["dependencies"]):
            servers.update(marker["servers"])
    return servers, warnings


def _search_terms(server):
    name = server["name"]
    if server["source"] == "connector":
        terms = [name.removeprefix("claude.ai ")]
    elif server["source"] == "plugin":
        _, plugin_name, server_name = name.split(":", 2)
        terms = [plugin_name, server_name]
    else:
        terms = [name]
    terms += [marker["technology"] for marker in STACK_MARKERS if name in marker["servers"]]
    return list(dict.fromkeys(terms))


def _project_docs_text(project):
    project = Path(project)
    files = [project / "CLAUDE.md", project / "README.md", *sorted((project / "docs" / "plans").glob("*.md"))]
    return "\n".join(file.read_text(errors="replace") for file in files if file.is_file())


def docs_mentions(project, servers):
    docs = _project_docs_text(project)
    return {
        server["name"]
        for server in servers
        if any(re.search(rf"\b{re.escape(term)}\b", docs, re.IGNORECASE) for term in _search_terms(server))
    }


def _decide(server, always_enabled, usage, stack):
    if not server["manageable"]:
        return "REPORT_ONLY", "cannot be changed by this skill"
    if server["name"] in always_enabled:
        return "ENABLE_PROJECT", "on always-enabled list"
    normalized = _normalize_server_name(server["name"])
    if normalized in usage:
        last_used = usage[normalized]
        return "ENABLE_PROJECT", "actively used in the past" + (f" (last used {last_used})" if last_used else "")
    if server["name"] in stack:
        return "ENABLE_PROJECT", "tech included in stack"
    return "ASK", None


def classify_inventory(inventory, home, project):
    always_enabled = load_always_enabled(home)
    usage = mcp_usage(project_transcript_dir(home, project))
    stack, warnings = stack_servers(project)
    mentioned = docs_mentions(project, inventory["servers"])
    servers = []
    for server in inventory["servers"]:
        decision, reason = _decide(server, always_enabled, usage, stack)
        hints = ["referenced in project docs"] if server["name"] in mentioned else []
        servers.append({**server, "decision": decision, "reason": reason, "hints": hints})
    return {**inventory, "servers": servers, "warnings": inventory["warnings"] + warnings}


TOGGLE_ACTIONS = ("enable", "disable")
PLAN_ACTIONS = TOGGLE_ACTIONS + ("remove",)
TOGGLED_SOURCES = ("connector", "plugin")


def _handoff(server, action):
    name = server["name"]
    if action in TOGGLE_ACTIONS:
        commands = [f"/mcp {action} {name}"]
        note = "configured servers are not toggled by this helper; run the command in the session"
    elif server["source"] == "configured":
        commands = [f"claude mcp remove --scope {server['defined_in']} {name}"]
        note = "removes the server definition, which may hold credentials; run it deliberately"
    elif server["source"] == "plugin":
        commands = [f"claude plugin uninstall {server['plugin']}"]
        note = "uninstalls the whole plugin: all its servers, skills and agents"
    else:
        commands = []
        note = "connectors are removed in your claude.ai settings, not from Claude Code"
    return {"name": name, "action": action, "commands": commands, "note": note}


def _plan_problems(servers, actions):
    problems = []
    seen = set()
    for item in actions:
        name, action = item["name"], item["action"]
        if action not in PLAN_ACTIONS:
            problems.append(f"{name}: unknown action {action!r}")
        if name not in servers:
            problems.append(f"{name} is not a known server")
        elif not servers[name]["manageable"]:
            problems.append(f"{name} cannot be changed by this skill")
        if name in seen:
            problems.append(f"{name} has more than one action")
        seen.add(name)
    return problems


def plan_changes(inventory, actions):
    servers = {server["name"]: server for server in inventory["servers"]}
    problems = _plan_problems(servers, actions)
    if problems:
        raise PlanError("; ".join(problems))
    plan = {"changes": [], "noops": [], "handoff": []}
    for item in actions:
        name, action = item["name"], item["action"]
        server = servers[name]
        if action not in TOGGLE_ACTIONS or server["source"] not in TOGGLED_SOURCES:
            plan["handoff"].append(_handoff(server, action))
        elif server["disabled_for_project"] == (action == "disable"):
            plan["noops"].append({"name": name, "action": action, "reason": f"already {action}d"})
        else:
            plan["changes"].append({"name": name, "action": action, "was_disabled": server["disabled_for_project"]})
    return plan


BACKUP_DIRECTORY_NAME = "fix-mcp-scope-backups"


def _serialize_claude_json(data):
    return json.dumps(data, indent=2, ensure_ascii=False)


def _read_claude_json(path):
    if not path.exists():
        raise ConfigError(f"{path}: file not found")
    raw = path.read_bytes()
    data = _read_json(path)
    if _serialize_claude_json(data).encode() != raw:
        raise ConfigError(f"{path}: not in the format Claude Code writes; refusing to rewrite it")
    return raw, data


def _replace_if_unchanged(path, expected_raw, new_raw, before_replace=None):
    temporary = path.with_name(path.name + ".fix-mcp-scope.tmp")
    try:
        temporary.write_bytes(new_raw)
        temporary.chmod(path.stat().st_mode & 0o777)
        if before_replace is not None:
            before_replace()
        if path.read_bytes() != expected_raw:
            raise ConfigError(f"{path}: changed while it was being updated; nothing was written")
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _write_backup(home, project, path, raw, changes, now, kind="apply"):
    directory = Path(home) / ".claude" / BACKUP_DIRECTORY_NAME / now
    directory.mkdir(parents=True, mode=0o700)
    backup_file = directory / "claude.json"
    backup_file.write_bytes(raw)
    backup_file.chmod(0o600)
    manifest = {
        "kind": kind,
        "created": now,
        "project": str(project),
        "file": str(path),
        "sha256_before": hashlib.sha256(raw).hexdigest(),
        "changes": changes,
    }
    manifest_file = directory / "manifest.json"
    manifest_file.write_text(json.dumps(manifest, indent=2) + "\n")
    manifest_file.chmod(0o600)
    return directory


def _with_changes(disabled, changes):
    names = list(disabled)
    for change in changes:
        if change["action"] == "disable":
            if change["name"] not in names:
                names.append(change["name"])
        else:
            names = [name for name in names if name != change["name"]]
    return names


def _verification_failures(inventory, changes):
    servers = {server["name"]: server for server in inventory["servers"]}
    failures = []
    for change in changes:
        expected = "disabled" if change["action"] == "disable" else "enabled"
        server = servers.get(change["name"])
        found = None if server is None else ("disabled" if server["disabled_for_project"] else "enabled")
        if found != expected:
            failures.append(f"{change['name']}: expected {expected} but found {found or 'missing'}")
    return failures


def apply_plan(home, project, actions, dry_run=False, now=None):
    plan = plan_changes(discover(home, project), actions)
    report = {**plan, "status": "nothing-to-do", "backup": None, "failures": []}
    if not plan["changes"]:
        return report
    path = Path(home) / ".claude.json"
    raw, data = _read_claude_json(path)
    key = _project_key(data, project)
    if key is None:
        raise ConfigError(f"{path}: no entry for {project}; open the project in Claude Code first")
    entry = data["projects"][key]
    previous = list(entry.get("disabledMcpServers", []))
    entry["disabledMcpServers"] = _with_changes(previous, plan["changes"])
    report["key_change"] = {
        "file": str(path),
        "key": f'projects["{key}"].disabledMcpServers',
        "from": previous,
        "to": entry["disabledMcpServers"],
    }
    if dry_run:
        return {**report, "status": "dry-run"}
    stamp = now or datetime.datetime.now().strftime("%Y%m%dT%H%M%S%f")
    backup = _write_backup(home, project, path, raw, plan["changes"], stamp)
    _replace_if_unchanged(path, raw, _serialize_claude_json(data).encode())
    failures = _verification_failures(discover(home, project), plan["changes"])
    return {
        **report,
        "status": "FAILED" if failures else "applied",
        "backup": str(backup),
        "failures": failures,
    }


def _backup_root(home):
    return Path(home) / ".claude" / BACKUP_DIRECTORY_NAME


def _same_project(recorded, project):
    return str(recorded).lower() == str(project).lower()


def _select_apply_backup(home, project, backup):
    root = _backup_root(home)
    if backup is not None:
        manifest_path = root / backup / "manifest.json"
        if not manifest_path.is_file():
            raise UndoError(f"no backup named {backup} in {root}")
        manifest = _read_json(manifest_path)
        if not _same_project(manifest["project"], project):
            raise UndoError(f"backup {backup} belongs to {manifest['project']}, not {project}")
        return root / backup, manifest
    candidates = []
    for directory in sorted(root.iterdir()) if root.is_dir() else []:
        manifest_path = directory / "manifest.json"
        manifest = _read_json(manifest_path) if manifest_path.is_file() else {}
        if manifest.get("kind") == "apply" and "undone" not in manifest and _same_project(manifest["project"], project):
            candidates.append((directory, manifest))
    if not candidates:
        raise UndoError(f"no apply backup found for {project} in {root}")
    return candidates[-1]


def _membership_failures(disabled, reverse):
    failures = []
    for change in reverse:
        expected = "disabled" if change["action"] == "disable" else "enabled"
        found = "disabled" if change["name"] in disabled else "enabled"
        if found != expected:
            failures.append(f"{change['name']}: expected {expected} but found {found}")
    return failures


def undo_apply(home, project, backup=None, now=None):
    directory, manifest = _select_apply_backup(home, project, backup)
    reverse = [
        {
            "name": change["name"],
            "action": "disable" if change["was_disabled"] else "enable",
            "was_disabled": change["action"] == "disable",
        }
        for change in reversed(manifest["changes"])
    ]
    path = Path(home) / ".claude.json"
    raw, data = _read_claude_json(path)
    key = _project_key(data, project)
    if key is None:
        raise ConfigError(f"{path}: no entry for {project}; open the project in Claude Code first")
    entry = data["projects"][key]
    entry["disabledMcpServers"] = _with_changes(entry.get("disabledMcpServers", []), reverse)
    stamp = now or datetime.datetime.now().strftime("%Y%m%dT%H%M%S%f")
    undo_backup = _write_backup(home, project, path, raw, reverse, stamp, kind="undo")
    _replace_if_unchanged(path, raw, _serialize_claude_json(data).encode())
    failures = _membership_failures(_read_claude_json(path)[1]["projects"][key]["disabledMcpServers"], reverse)
    if not failures:
        (directory / "manifest.json").write_text(json.dumps({**manifest, "undone": stamp}, indent=2) + "\n")
    return {
        "status": "FAILED" if failures else "undone",
        "undone_backup": str(directory),
        "backup": str(undo_backup),
        "restored": [{"name": change["name"], "state": "disabled" if change["action"] == "disable" else "enabled"} for change in reverse],
        "failures": failures,
    }


def project_context_record(home, project):
    transcript_dir = project_transcript_dir(home, project)
    if transcript_dir is None:
        raise ContextNotFound(f"no session transcripts found for {project}")
    return latest_context_record(transcript_dir)


def project_context_output(home, project):
    return project_context_record(home, project)[0]


def _read_context_file(path):
    try:
        return Path(path).read_text()
    except OSError as error:
        raise ConfigError(f"{path}: cannot read file ({error.strerror})") from error


def measure_project(home, project, today, context_file=None):
    inventory = discover(home=home, project=project)
    context_text = None
    origin = "none"
    recorded = None
    if context_file is not None:
        context_text = _read_context_file(context_file)
        origin = "file"
    else:
        try:
            context_text, recorded = project_context_record(home, project)
            origin = "transcript"
        except ContextNotFound as error:
            inventory["warnings"].append(f"no /context output available ({error}); costs are last-known values")
    measured = measure_inventory(inventory, home, today, context_text)
    return {**measured, "context": origin, "context_recorded": recorded}


def classify_project(home, project, today, context_file=None):
    return classify_inventory(measure_project(home, project, today, context_file), home, project)


def _read_plan(path):
    if not Path(path).is_file():
        raise ConfigError(f"{path}: file not found")
    actions = _read_json(path).get("actions")
    well_formed = isinstance(actions, list) and all(
        isinstance(item, dict) and isinstance(item.get("name"), str) and isinstance(item.get("action"), str)
        for item in actions
    )
    if not well_formed:
        raise PlanError(f'{path}: expected {{"actions": [{{"name": "...", "action": "enable|disable|remove"}}]}}')
    return actions


def _json_output(result):
    return json.dumps(result, indent=2) + "\n"


def _status_of(report):
    return 5 if report["status"] == "FAILED" else 0


def _run_discover(args):
    return _json_output(discover(home=args.home, project=args.project)), 0


def _run_latest_context(args):
    return project_context_output(args.home, args.project), 0


def _run_measure(args):
    return _json_output(measure_project(args.home, args.project, args.today, args.context_file)), 0


def _run_classify(args):
    return _json_output(classify_project(args.home, args.project, args.today, args.context_file)), 0


def _run_apply(args):
    report = apply_plan(args.home, args.project, _read_plan(args.plan), dry_run=args.dry_run)
    return _json_output(report), _status_of(report)


def _run_undo(args):
    report = undo_apply(args.home, args.project, backup=args.backup)
    return _json_output(report), _status_of(report)


def _add_project_arguments(parser):
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--project", type=Path, default=Path.cwd())


def _add_measure_arguments(parser):
    _add_project_arguments(parser)
    parser.add_argument("--context-file", type=Path, help="read /context output from this file")
    parser.add_argument("--today", default=datetime.date.today().isoformat(), help="date recorded as measured")


SKILL_MANIFEST = Path(__file__).resolve().parent.parent / ".claude-plugin" / "plugin.json"

HELP_EPILOG = """exit status:
  0  success (including dry-run and nothing-to-do)
  2  a config or input file is missing, malformed, or not in the expected format
  3  no /context output was found for the project
  4  an invalid plan, or nothing to undo
  5  a change was written but read-back verification disagreed (the report is still printed)

examples:
  mcp_scope.py classify
  mcp_scope.py apply --plan plan.json --dry-run
  mcp_scope.py undo
"""


def _version_text(manifest=SKILL_MANIFEST):
    try:
        return f"fix-mcp-scope v{_read_json(manifest)['version']}"
    except (ConfigError, KeyError):
        return "fix-mcp-scope (version unknown)"


def _build_parser():
    parser = argparse.ArgumentParser(
        prog="mcp_scope", epilog=HELP_EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--version", action="version", version=_version_text())
    subcommands = parser.add_subparsers(dest="command", required=True)
    discover_parser = subcommands.add_parser("discover", help="list every MCP server and its state for a project")
    _add_project_arguments(discover_parser)
    discover_parser.set_defaults(run=_run_discover)
    context_parser = subcommands.add_parser(
        "latest-context", help="print the latest /context output from the project's session transcripts"
    )
    _add_project_arguments(context_parser)
    context_parser.set_defaults(run=_run_latest_context)
    measure_parser = subcommands.add_parser("measure", help="discover servers and attach their token costs")
    _add_measure_arguments(measure_parser)
    measure_parser.set_defaults(run=_run_measure)
    classify_parser = subcommands.add_parser(
        "classify", help="measure servers and decide which to enable for the project and which to ask about"
    )
    _add_measure_arguments(classify_parser)
    classify_parser.set_defaults(run=_run_classify)
    apply_parser = subcommands.add_parser("apply", help="enable or disable servers for the project from a plan file")
    _add_project_arguments(apply_parser)
    apply_parser.add_argument("--plan", type=Path, required=True, help='JSON file: {"actions": [{"name", "action"}]}')
    apply_parser.add_argument("--dry-run", action="store_true", help="report the exact change and write nothing")
    apply_parser.set_defaults(run=_run_apply)
    undo_parser = subcommands.add_parser("undo", help="revert the servers a previous apply changed")
    _add_project_arguments(undo_parser)
    undo_parser.add_argument("--backup", help="timestamp of the apply to undo (default: the latest not yet undone)")
    undo_parser.set_defaults(run=_run_undo)
    return parser


def main(argv=None):
    args = _build_parser().parse_args(argv)
    try:
        output, status = args.run(args)
    except ConfigError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    except ContextNotFound as error:
        print(f"error: {error}; run /context in a session for this project, then try again", file=sys.stderr)
        return 3
    except (PlanError, UndoError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 4
    sys.stdout.write(output)
    return status


if __name__ == "__main__":
    sys.exit(main())
