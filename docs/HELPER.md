# mcp_scope.py reference

The helper behind the skill: `skill/scripts/mcp_scope.py`. Python 3, stdlib only. It never makes network calls and takes explicit `--home` / `--project` paths, so tests run against fake homes.

## Development

```
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest -q --cov=mcp_scope --cov-branch --cov-report=term-missing
```

`.coveragerc` turns on subprocess tracing, and `tests/integration/test_cli.py` passes the `COVERAGE*` variables through, so the command-line paths count towards coverage.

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

## `latest-context`

```
python3 skill/scripts/mcp_scope.py latest-context [--home HOME] [--project PROJECT]
```

Prints the most recent `/context` output found in the project's session transcripts (`~/.claude/projects/<project path with every non-alphanumeric character replaced by "-">/*.jsonl`, matched case-insensitively), exactly as recorded. Exit status 3 with `error: ...; run /context in a session for this project, then try again` if there is none.

How it finds it: Claude Code records `/context` twice, as a `system` / `local_command` record in colour (no per-tool tokens) and as a `user` record whose text starts `## Context Usage` and contains the markdown `### MCP Tools` table. Only the second is used; the colour copy and the `api-request-blob` copy are ignored. Newest transcript file first, newest record within a file; unparseable lines are skipped. The encoding rule is verified for paths made of letters, digits, `-`, `.` and `/`; paths with `_`, spaces, `@` or `!` are unverified.

## `measure`

```
python3 skill/scripts/mcp_scope.py measure [--home HOME] [--project PROJECT] [--context-file FILE] [--today YYYY-MM-DD]
```

Runs `discover`, reads `/context` output (from `--context-file` if given, otherwise from the transcript as `latest-context` does), and adds cost fields to each server. Output is the `discover` JSON plus a top-level `context` field (`transcript`, `file` or `none`) and `context_recorded`, the ISO timestamp (UTC) of the transcript record the `/context` output came from, or `null` for a file, for no output, or for a record without a timestamp. A caller that has just asked for a fresh `/context` should compare `context_recorded` with the current time and warn if it is old, because the transcript route cannot tell a new reading from a forgotten old one. With no `/context` output at all it still succeeds, adds a warning, and uses last-known costs.

Added to each server:

| Field | Meaning |
|-------|---------|
| `tokens` | Integer token cost, or `null` if unknown |
| `tokens_source` | `context` (measured now), `cache` (last-known) or `null` |
| `measured` | Date of the measurement (`--today` for a fresh one), or `null` |
| `needs_auth` | True if `/context` shows only the `authenticate` / `complete_authentication` stubs, or the cache says so |
| `display` | Ready-to-print cost: `5K`, `<1K`, `9K, measured 2026-12-01`, `5K, measured 2026-12-01, needs auth`, `needs auth`, or `?K` |

Rules worth knowing:

- Servers in `/context` are matched by normalising the display name (every character outside `A-Za-z0-9_-` becomes `_`) and comparing whole names, so `claude.ai Example Mail` never borrows the cost of `claude.ai Example Mail 1a2b3c4d`.
- Per-server cost is the sum of the rounded per-tool figures (`2k`, `7.1k`), so it is approximate.
- The figure is the schema cost of the server's tools when they are loaded on demand, not a guaranteed per-session cost: a session carries only tool names until a server is used.
- A server that needs auth shows only two stub tools; their total is not its real cost, so it is never recorded as one and never overwrites an earlier real measurement.
- `/context` only lists servers that are enabled and connected, so measure before disabling anything. Servers it does not list fall back to the cache; with no history they show `?K`.
- Every measurement is saved to `~/.claude/fix-mcp-scope-costs.json` (`{"version": 1, "servers": {name: {tokens, measured, needs_auth}}}`). A malformed cache is ignored with a warning and replaced on the next measurement. Output that is not recognisably a `/context` table gives a warning and falls back to the cache without touching it.

## `classify`

```
python3 skill/scripts/mcp_scope.py classify [--home HOME] [--project PROJECT] [--context-file FILE] [--today YYYY-MM-DD]
```

Runs `measure` (and so `discover`) and then decides what to do with each server. Output is the `measure` JSON with these fields added to every server:

| Field | Meaning |
|-------|---------|
| `decision` | `ENABLE_PROJECT` (leave enabled for this project), `ASK` (the skill should ask) or `REPORT_ONLY` (cannot be changed by this skill) |
| `reason` | Why, for `ENABLE_PROJECT` and `REPORT_ONLY`; `null` for `ASK` |
| `hints` | Context for the question: `["referenced in project docs"]` or empty |

Signals, strongest first; the first match supplies the reason:

1. **Always-enabled list**: `~/.claude/fix-mcp-scope.json`, `{"always_enabled": ["claude.ai Slack", "playwright"]}` (exact display names). Missing file or key means none. A malformed file, or `always_enabled` that is not a list of strings, stops with `error: <path>: ...` (exit 2). Reason `on always-enabled list`.
2. **Transcript use**: a real tool call (an `assistant` record with a `tool_use` block named `mcp__<server>__<tool>`) anywhere in the project's transcripts, including nested subagent transcripts. Tool names that only appear in text, prompts, tool listings or `/context` dumps never count. Use at any time in the past counts, and the reason carries the last-used date (UTC): `actively used in the past (last used 2026-09-14)`, or without the date if the call has no timestamp. Server names are compared whole after normalisation, so a longer name never inherits a shorter one's use.
3. **Stack**: marker files and dependency names from a small table in the script: `vercel.json`, `vercel.ts`, `.vercel`, `vercel` or `@vercel/*` -> the Vercel connector and plugin server; `stripe` or `@stripe/*` -> the Stripe plugin server; `wrangler.*`, `wrangler` or `@cloudflare/*` -> the Cloudflare connector and plugin server. Dependencies are read from `package.json`, `requirements*.txt` and `pyproject.toml`, matched as whole package names (`stripe-mock` is not `stripe`). Markers and dependency files are searched for in the project directory and up to three levels below it (monorepos keep them in `apps/*` or `packages/*`), skipping `.git`, `node_modules`, `.venv`, `venv`, `__pycache__`, `dist`, `build`, `.next`, `.turbo` and `.worktrees`. An unreadable `package.json` adds a warning naming its path and is skipped. Reason `tech included in stack`.
4. **Docs mention** (hint only): a whole-word, case-insensitive match of the server's name (the connector name without `claude.ai `, or the plugin and server names, plus the technology name for servers in the stack table, so "Cloudflare" hints the "Cloudflare Developer Platform" connector) in `CLAUDE.md`, `README.md` or `docs/plans/*.md`. It never enables anything, because docs often name servers as examples; it only adds the hint to the question.

No signal means `ASK`. A server with `manageable: false` (the Chrome extension) is `REPORT_ONLY` whatever the signals say.

## `apply`

```
python3 skill/scripts/mcp_scope.py apply --plan PLAN.json [--home HOME] [--project PROJECT] [--dry-run]
```

`PLAN.json` is `{"actions": [{"name": "claude.ai Slack", "action": "disable"}, ...]}`. Actions: `enable`, `disable`, `remove`. Every problem in a plan is reported together and nothing is written if there is any: an unknown server name, an unknown action, two actions for one server, or a server this skill cannot change (the Chrome extension).

What it writes: **only** `projects["<project>"].disabledMcpServers` in `~/.claude.json`, and only for connectors and plugin servers (the one toggle that has been verified on a real machine). The project's existing key spelling is used. Everything else is handed off in the report under `handoff`, never executed:

| Request | Handoff |
|---------|---------|
| `enable` / `disable` on a configured server | `/mcp enable <name>` or `/mcp disable <name>` to run in the session |
| `remove` on a configured server | `claude mcp remove --scope <scope> <name>` (removes a definition that may hold credentials) |
| `remove` on a plugin server | `claude plugin uninstall <plugin id>` (removes the whole plugin: its servers, skills and agents) |
| `remove` on a connector | no command; done in your claude.ai settings |

Order of events for a real run: validate the plan; read `~/.claude.json` and refuse unless its bytes round-trip exactly through the serialisation Claude Code uses (`indent=2`, no trailing newline); refuse if the project has no entry; take a full byte-identical backup (see below); write a temporary file, check the original is unchanged since it was read, and rename it into place, keeping the file mode; run `discover` again and compare. Anything that did not take shows as `status: "FAILED"` with `failures`, never as success.

Report fields: `status` (`applied`, `dry-run`, `nothing-to-do` or `FAILED`), `changes`, `noops` (already in the requested state), `handoff`, `key_change` (`file`, `key`, `from`, `to`; present for `dry-run`, `applied` and `FAILED`), `backup` (directory, or `null`), `failures`, `needs_reconnect`, `session_commands` (one `/mcp enable|disable <name>` line per change, which applies the same change to the running session immediately) and `session_commands_compact` (`/mcp disable all` followed by `/mcp enable <name>` for every server that ends up enabled; empty unless strictly shorter than `session_commands`). `/mcp` accepts one server name or `all`, so these are the only forms; `/mcp enable all` is never used because it would also switch on opt-in built-ins such as `computer-use`.

A direct edit persists but does **not** change the running session: it takes effect on the next session start or reconnect. `needs_reconnect` is true after a real write and the skill must say so.

### Backups

Each real write first creates `~/.claude/fix-mcp-scope-backups/<timestamp>/` (mode 0700) with `claude.json` (a byte-identical copy of the file, mode 0600) and `manifest.json` (`kind`, project, file, `sha256_before`, and each change with its previous state). Nothing is deleted automatically. The backup is a safety net you can restore by hand; `undo` does not use the whole copy (see below).

## `undo`

```
python3 skill/scripts/mcp_scope.py undo [--home HOME] [--project PROJECT] [--backup TIMESTAMP]
```

Reverts the names the chosen `apply` changed, to the state recorded in its manifest. The default is the latest apply for the project that has not been undone; `--backup` names a specific one. It changes only those names, so anything Claude Code or you changed since (other servers, counters, other projects) is kept: `~/.claude.json` is rewritten constantly, so restoring a whole backup would erase that. `undo` takes its own backup first (`kind: "undo"`, never selected as something to undo), verifies by reading the file back, and then marks the manifest `undone`. A failed verification reports `FAILED` and leaves the apply undoable. Spike copies (directories without a manifest) and other projects' backups are ignored.

## Exit status

| Status | Meaning |
|--------|---------|
| 0 | Success (including `dry-run` and `nothing-to-do`) |
| 2 | A config or input file is missing, malformed, or not in the expected format (`error: <path>: ...`) |
| 3 | No `/context` output found (`latest-context`) |
| 4 | An invalid plan, or nothing to undo |
| 5 | The change was written but read-back verification disagreed (`status: "FAILED"`; the report is still printed) |
