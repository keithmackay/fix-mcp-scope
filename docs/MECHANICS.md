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
5. **Tokens:** `/context` per-server tokens are not in the docs but are present in the real output (see the `/context` section below), with caveats for unauthenticated and deferred servers.

## Open questions

- User-scope key name and the Chrome default storage key: need a real example (`claude mcp add --scope user` on a throwaway server, then diff) before writing to them.
- Do direct edits of `disabledMcpServers` apply live or only on restart?

## `/context` output (VERIFIED from a real capture, Claude Code 2.1.311)

`/context` does report tokens **per tool, per server**, in a markdown table. The docs do not describe this, so Phase 3's parser depends on an observed, undocumented format. Synthetic copy: `tests/fixtures/context_sample.md`.

```
### MCP Tools

| Tool | Server | Tokens |
|------|--------|--------|
| mcp__claude_ai_Example_Mail__create_draft | claude_ai_Example_Mail | 2k |
```

Facts for the parser:

- The section starts at `### MCP Tools` and ends at the next `### ` heading. Rows are `| tool | server | tokens |`.
- Token values are rounded strings: `94`, `721`, `2k`, `7.1k`. Summing them gives an approximate per-server total (a `2k` can be 1.95k to 2.05k).
- The `Server` column is the display name with every character outside `[A-Za-z0-9_-]` replaced by `_`: `claude.ai Claude Docs` -> `claude_ai_Claude_Docs`, `plugin:stripe:stripe` -> `plugin_stripe_stripe`, `claude-in-chrome` unchanged. Match config display names to `/context` servers by applying that same normalisation to the config name. Two servers can differ only by a suffix (`claude_ai_Example_Mail` vs `claude_ai_Example_Mail_1a2b3c4d`), so match whole names, never prefixes.
- The terminal view of `/context` is a different, colour-coded rendering that lists tool names **without** tokens. Only the markdown form has the numbers.
- The summary table has a line `MCP tools (deferred) | <n>k`. On the capture machine that was ~502k tokens (50%) of a 1m window, which dwarfs everything else. These tools are "loaded on-demand": session start carries only tool names plus the separate `MCP server instructions` line, so the per-server numbers are the **schema cost when tools are loaded**, not a guaranteed per-session cost. The skill's `(NK)` figures should be labelled accordingly rather than implying the whole amount is spent every session.
- Servers that need auth show only two stub tools, `authenticate` and `complete_authentication` (~170 to 240 tokens each). Their real cost is unknown until they are authenticated, so the skill must show `(?K)` or "needs auth" for them, not the stub total. Seen for several connectors and the stripe/vercel plugin servers.
- Servers that are disabled in the project do not appear at all, so measure **before** disabling. A server that is enabled in config but not yet reconnected into the live session is also missing (seen with the cloudflare plugin server right after re-enabling, even though `disabledMcpServers` was `[]`).
- Servers listed in `claudeAiMcpEverConnected` can be absent from `/context` (not currently connected).

**How the skill gets this output is unresolved.** Claude cannot run `/context` itself. Candidates, to settle in Phase 3: ask Keith to run `/context` first and read the latest `<local-command-stdout>` from the session JSONL; have Keith paste it; or test whether a non-interactive `claude -p "/context"` prints the same table.

## Live vs config

A config write is not a live reconnect. After a toggle through `/mcp`, tools disconnect and reconnect immediately. After a hand-edit of `~/.claude.json` the running session may keep its old state until Keith reconnects (`/mcp`) or restarts. Read-back verification (Phase 5) checks the config; the skill's final message must say a reconnect or restart is needed for the session to match.

## Findings from the first real-config discovery run (2026-12-16)

- The 19 servers visible in `/context` were all found. The roster in `claudeAiMcpEverConnected` also listed connectors that were not connected at the time (absent from `/context`), so `live` really is unknown until measured.
- A plugin enabled in `enabledPlugins` can still be missing from the live session (the cloudflare server after a re-enable), so config state and live state genuinely differ.
- Real plugin manifests (`.claude-plugin/plugin.json`) set `mcpServers` to the string `"./.mcp.json"`, a path relative to the plugin directory, not an inline object. An earlier check in this project only tested that the key was present and wrongly concluded it was inline. Discovery now follows the path.
- `installed_plugins.json` holds several entries per plugin (a `user` install plus `project` installs with a `projectPath`), and `installPath` is an absolute path on the machine that installed it, so discovery re-roots it under the given home's `.claude/plugins`.

## Findings from the Phase 3 real run (2026-12-16)

- **Where `/context` lives in a transcript.** Claude Code writes it twice to the session JSONL: a `system` / `local_command` record (`commandRun: {command: "context"}`) holding a colour-coded rendering with no per-tool tokens, and the next `user` record holding the markdown report (`## Context Usage` ... `### MCP Tools` table). The `api-request-blob` record that follows is a copy of the prompt context, not output. Only the `user` markdown record is parsed.
- **The parser reconciles with `/context`.** On the real output, the per-server totals (15 real-cost servers plus 4 auth-stub servers) summed to 502,132 tokens against the report's own `MCP tools (deferred)` figure of 502.1k.
- **Cost is concentrated.** On this machine the Vercel connector alone is about half of all MCP schema weight, and the other largest are Canva, Slack, the four Gmail connectors (about 30k each) and the Chrome extension. These are schema costs loaded on demand, not per-session costs.
- **Transcript directory names.** Every non-alphanumeric character in the project path becomes `-`, and Claude Code's own `~/.claude.json` can hold a differently-cased spelling of the same path, so matching is case-insensitive (27 of 195 project entries only matched that way). Paths containing `_`, spaces, `@` or `!` had no transcript directory to check against, so the rule is unverified for them.
- **Four servers showed only auth stubs** (two connectors and two plugin servers), so their real cost is unknown until they are authenticated.

## Findings from the Phase 4 real runs (2026-12-17)

- **Transcripts contain `mcp__` strings that are not calls.** A real project with ~92 MB of transcripts had 30 records containing `"mcp__`, all `attachment` or `api-request-blob` records, and no `tool_use` calls at all. Counting only `assistant` records with `tool_use` blocks gave the correct "never used" answer; a text search would have enabled servers that were never called. Subagent transcripts live in `<session>/subagents/*.jsonl` and are included.
- **Docs mentions are mostly examples.** On this repo, whose docs name servers only as examples, seven servers (Canva, Gmail, Drive, Slack, Vercel, Stripe, Cloudflare) would have been auto-enabled by a docs match. Docs mentions are therefore hints on the ask list and never enable anything.
- **Stack markers live below the project root in monorepos.** A real Cloudflare project keeps `wrangler.jsonc` in `apps/server/` and nothing at the root, so the stack scan looks three levels down.
- **Connector names are not what docs say.** The connector is `Cloudflare Developer Platform`; docs say "Cloudflare". Hints also use the technology name from the stack table.
- **Two connectors (Context7, Granola) are in the roster but not connected**, so they have no cost; they show `?K` until measured.

## Phase 5 spike: editing `~/.claude.json` directly (2026-12-18)

Run on the real file with a full backup, adding one connector to this project's `disabledMcpServers` by direct write while a session was running, then removing it the same way.

- **The file round-trips exactly.** `json.dumps(data, indent=2, ensure_ascii=False)` with **no trailing newline** reproduces the real 632 KB file byte for byte, so a key-level edit changes nothing else. The file is mode 0600 and the writer preserves it.
- **A direct edit sticks.** Claude Code rewrote the file twice in the following 75 seconds (hash changed, size did not) and the edited key survived both, so it does not overwrite the file from a stale in-memory copy, at least for this key. An idle file did not change in 15 seconds.
- **A direct edit is not applied live.** The connector's tools stayed available in the running session and no tool-removed notice appeared, whereas the `/mcp` toggle disconnects tools immediately. So a direct edit takes effect on the next session start or after a reconnect. Whether `/mcp reconnect` alone picks it up is **unverified**; the end-to-end check in Phase 6 should confirm it.
- **Key-level restore is exact.** After writing the key back, no project entry differed from the backup. Only `pluginUsage` and `promptQueueUseCount` differed, both Claude Code's own bookkeeping.
- **Consequences for `apply`:** write only the one key, atomically, and refuse if the file changed since it was read; refuse to rewrite a file whose current bytes do not round-trip through that serialisation; make `undo` revert just the names that apply changed; report that a reconnect or restart is needed, and offer the equivalent `/mcp disable|enable <name>` commands for an immediate effect in the current session.

## Findings from the Phase 5 real-file check (2026-12-18)

- The finished `apply --dry-run`, a real `apply` (disable one connector for one project) and `undo` all ran against the real `~/.claude.json`. The real file passed the byte-exact format guard; the write was verified by read-back; after `undo` the only top-level key that differed from the pre-apply backup was Claude Code's own `pluginUsage`, no project entry differed, the file mode stayed 0600 and no temporary file was left.
- The backup manifest's `sha256_before` matched the copy, the copy and its folder were 0600 and 0700, and the applied manifest was marked `undone` after the undo.
- Not yet verified: whether a reconnect (`/mcp reconnect`) or only a restart makes a direct edit take effect in a running session. The end-to-end run in Phase 6 should settle this on a fresh session.

## Phase 6 finding: when a direct edit takes effect (2026-12-18)

After the skill wrote 21 servers into this project's `disabledMcpServers` (read back and verified on disk), the running session's `/mcp` screen still listed all 21 as connected. So **opening `/mcp` does not re-read the edited file**; the edit takes effect when the next session starts. Whether `/mcp reconnect` applies it remains unknown, and nothing in the skill depends on it: `apply` reports `needs_reconnect` and offers the `/mcp disable|enable <name>` commands, which do act on the running session.

## `/mcp disable` takes one name (2026-12-18)

Run in the live session: `/mcp disable claude.ai Context7 claude.ai Granola` answered `MCP server "claude.ai Context7 claude.ai Granola" not found`. Everything after `disable` is read as a single server name, so several names cannot be given on one line, and a name containing spaces needs no quoting when it is the whole argument. The documented forms are one name or `all`. The helper therefore offers `/mcp disable all` plus one `/mcp enable <name>` per server that should stay on when that is shorter than one line per server, and never `/mcp enable all` (it would also enable opt-in built-ins such as `computer-use`).
