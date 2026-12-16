# mcp_scope.py reference

The helper behind the skill: `skill/scripts/mcp_scope.py`. Python 3, stdlib only. It never makes network calls and takes explicit `--home` / `--project` paths, so tests run against fake homes.

## Development

```
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q --cov=mcp_scope --cov-branch --cov-report=term-missing
```

Coverage does not trace the subprocess that `tests/integration/test_cli.py` starts, so `main()` shows as uncovered even though those tests run it.

## `discover`

```
python3 skill/scripts/mcp_scope.py discover [--home HOME] [--project PROJECT]
```

`--home` defaults to `$HOME`, `--project` to the current directory. Read-only. Prints JSON to stdout:

```
{
  "project": "<absolute project path>",
  "servers": [ <server>, ... ],
  "warnings": [ "<text>", ... ]
}
```

Each server:

| Field | Meaning |
|-------|---------|
| `name` | The name used in `disabledMcpServers` and (normalised) in `/context`: `claude.ai Slack`, `plugin:stripe:stripe`, `playwright`, `claude-in-chrome` |
| `source` | `configured`, `plugin`, `connector` or `chrome` |
| `defined_in` | Configured servers only: `local`, `project` or `user`; otherwise `null` |
| `plugin` | Plugin servers only: the plugin id (`name@marketplace`); otherwise `null` |
| `disabled_for_project` | True if the project's `disabledMcpServers` lists it (configured `.mcp.json` servers also honour `disabledMcpjsonServers`) |
| `manageable` | False for report-only entries (the Chrome extension) |
| `live` | Always `null` here; filled in later from `/context` |

Order is by source (`configured`, `plugin`, `connector`, `chrome`), then name.

Rules worth knowing:

- Configured servers come from the project entry in `~/.claude.json` (`local`), the project's `.mcp.json` (`project`) and top-level `mcpServers` in `~/.claude.json` (`user`). The user-scope key is documented but unverified on a real machine.
- A server defined in two scopes is reported once, at `local` > `project` > `user`, with a warning.
- Plugin servers are listed only for plugins enabled in `enabledPlugins` (user, then project, then local settings; later wins). A project-scoped install for this project beats the user install. Servers come from the plugin's `.mcp.json` and the inline `mcpServers` in `.claude-plugin/plugin.json`. A manifest may give `mcpServers` inline or as a path relative to the plugin directory (the real stripe and cloudflare manifests use `"./.mcp.json"`); both are read, and a path to the default `.mcp.json` does not double-count. A path to a missing file, or any other form (a list, say), adds a warning and the servers declared there are not listed.
- Connectors come from `claudeAiMcpEverConnected`, which means "ever connected"; `live` stays unknown.
- The Chrome extension appears (report-only) when `cachedChromeExtensionInstalled` is true.
- The project entry is found by exact path, then case-insensitively; a project with no entry reports no project-level servers.

Errors: a malformed or non-object core file (`~/.claude.json`, either `settings.json`, `settings.local.json`, `.mcp.json`, `installed_plugins.json`) stops discovery: exit status 2, message `error: <path>: ...` on stderr, nothing on stdout. An empty file counts as having no content. A malformed file inside one plugin skips that plugin and adds a warning.
