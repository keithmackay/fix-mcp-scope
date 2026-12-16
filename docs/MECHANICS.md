# MCP scope mechanics

Where Claude Code stores enable/disable/scope state for each kind of MCP server. Written in Phase 1 from the official docs (code.claude.com/docs: mcp, settings, managed-mcp, plugins) and a live toggle experiment on Claude Code 2.1.311 (2026-12-16).

Evidence levels used below:

- **VERIFIED**: observed by diffing real config before and after a toggle.
- **DOCUMENTED**: stated in the official docs, not yet observed here.
- **UNVERIFIED**: inferred or not documented. Treat as unknown; do not write to it until tested.

## Server kinds and their display names

| Kind | Display name in config | Example |
|------|------------------------|---------|
| claude.ai connector | `claude.ai <Name>` | `claude.ai Slack` |
| Plugin-provided server | `plugin:<plugin>:<server>` | `plugin:stripe:stripe` |
| Configured server (local / user / `.mcp.json`) | the plain server name | `playwright` |
| Claude in Chrome | not yet observed | UNVERIFIED |

## The per-project toggle (connectors and plugin servers)

**VERIFIED.** `/mcp` writes to `~/.claude.json`, in the entry for the project:

```
projects["<absolute project path>"].disabledMcpServers = ["claude.ai Canva", "plugin:cloudflare:cloudflare"]
```

- **Disable** appends the display name. The key is created if missing.
- **Enable** removes the name. The key stays behind as `[]`; it is not deleted.
- The write is immediate and the server's tools disconnect/reconnect live in the session.
- No other file changes: `settings.json` is untouched, no `.mcp.json` or `.claude/` file is created.
- The cloudflare *plugin* stays `true` in `enabledPlugins`; only its server is switched off.
- Seen in the wild: 3 of 195 project entries in the real `~/.claude.json` carry this key, using the same name formats.

DOCUMENTED, not observed: servers that default to off (built-ins such as `computer-use`) use the opposite list, `enabledMcpServers`. Each server consults exactly one of the two lists. The docs do not say either list is meant to be hand-edited.

Project path key: the entry is keyed by the project's absolute path. A real file can contain keys with different casing for the same directory (e.g. `/Users/Example/...` vs `/Users/example/...`), so lookups must match the exact key Claude Code used for the cwd, falling back to a case-insensitive match, and never create a duplicate entry if one exists.

## Scope table

| Kind | Disable (this project) | Enable at project scope | Global enable | Local enable | Remove |
|------|------------------------|-------------------------|---------------|--------------|--------|
| Connector | VERIFIED: add to `disabledMcpServers` | VERIFIED: absent from that list | Default state: enabled everywhere unless a project lists it. No per-connector global switch. | Same as project: no distinct local scope | Account-level only (claude.ai settings); skill cannot do it |
| Plugin server | VERIFIED: add to `disabledMcpServers` | VERIFIED: absent from that list | Plugin enabled in `enabledPlugins` (user settings), DOCUMENTED | `enabledPlugins` in `.claude/settings.local.json`, DOCUMENTED | Uninstall the whole plugin: `claude plugin` CLI, DOCUMENTED; removes its skills and agents too |
| Configured: `.mcp.json` (project scope) | DOCUMENTED: `disabledMcpjsonServers` in any settings file | DOCUMENTED: `enabledMcpjsonServers` | n/a (shared with the repo) | n/a | Delete from `.mcp.json` |
| Configured: local scope | UNVERIFIED (docs say the `/mcp` toggle uses `disabledMcpServers`) | Defined in `projects[P].mcpServers` in `~/.claude.json`, DOCUMENTED | n/a | `projects[P].mcpServers` | Delete the entry |
| Configured: user scope | UNVERIFIED | Defined in `~/.claude.json`; the JSON key is not shown in the docs, UNVERIFIED (the real file has no user-scope servers to inspect) | Same as left | n/a | Delete the entry |
| Chrome extension | DOCUMENTED: `--no-chrome` per session; `deniedMcpServers` with `claude-in-chrome` | `--chrome`; `/chrome` sets the default | Default set by `/chrome`; storage key UNVERIFIED | n/a | n/a |

All-or-nothing switch for connectors: `"disableClaudeAiConnectors": true` in any settings scope, or env `ENABLE_CLAUDEAI_MCP_SERVERS=false` (DOCUMENTED).

Other relevant top-level keys in the real `~/.claude.json` (VERIFIED present, meaning only partly known):

- `claudeAiMcpEverConnected`: list of connector display names ever connected. Best available roster of connectors, but it is "ever", not "currently available".
- `mcpNeedsAuthNoticed`: server ids (`plugin:<plugin>:<server>`) that needed auth.

## Consequences for the skill design

1. **For connectors and plugin servers, "disabled" and "enabled" are one list.** The default is enabled everywhere, so "disable all, then enable what the project needs" becomes: add every server the project does not need to this project's `disabledMcpServers`, and leave the needed ones out of it.
2. **Global, local and project scope collapse for connectors.** They have no per-connector global setting and no local scope, so `[g]lobal` and `[l]ocal` can only mean "leave enabled in this project". The skill must say so rather than pretend. **Decided (Keith, 2026-12-16):** the skill offers only the choices that exist per kind. Connectors and plugin servers get `[e]nable here`, `[d]isable here`, `[r]emove` (connectors: point to claude.ai; plugin servers: uninstall the whole plugin, after an explicit confirm). `[g]lobal` / `[l]ocal` / `[p]roject` are offered only for configured servers, where they really differ.
3. **Plugin servers are finer-grained than plugins.** Disable the server through `disabledMcpServers`; only touch `enabledPlugins` for a whole-plugin change, because that also removes the plugin's skills and agents.
4. **Writing `~/.claude.json` directly is not documented as supported.** `/mcp disable|enable <server>|all` is the documented path, but a skill cannot run a slash command. Apply (Phase 5) must either write the file itself with backup and read-back, or print the exact `/mcp` commands for Keith to run. Direct writes still need testing: does a running session pick up a hand-edit, or does it need a restart; and does Claude Code overwrite the file on exit.
5. **Tokens:** `/context` per-server tokens are not documented. See the `/context` section below once a sample is captured.

## Open questions

- User-scope key name and the Chrome default storage key: need a real example (`claude mcp add --scope user` on a throwaway server, then diff) before writing to them.
- Do direct edits of `disabledMcpServers` apply live or only on restart?

## `/context` sample

Pending: Keith to paste real `/context` output; the MCP section will be reduced to a synthetic fixture.
