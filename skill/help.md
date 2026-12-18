# fix-mcp-scope

Audits every MCP server for the current project, shows what each costs, keeps the ones the project uses and disables the rest.

## Usage

```
/fix-mcp-scope             run the audit for the current project
/fix-mcp-scope --dry-run   run it, show what would change, write nothing
/fix-mcp-scope --undo      revert the most recent change (or --undo <timestamp>)
/fix-mcp-scope --help      show this help
/fix-mcp-scope --version   show the installed version
```

## What a run does

1. It warns you that a restart is needed afterwards and asks you to save any work you want to resume.
2. You run `/context` (Claude cannot run it itself). It only lists servers that are enabled, so this happens before anything is disabled.
3. The skill finds every server (claude.ai connectors, plugin servers, configured servers) and measures what each costs.
4. Servers the project clearly uses stay enabled, with the reason: it called them in past sessions, its stack needs them (Vercel, Stripe, Cloudflare), or they are on your always-on list.
5. The rest are listed in one numbered table. By default they are all disabled for this project; you name any exceptions.
6. It shows the exact change, asks you to confirm, backs up `~/.claude.json`, writes, and checks the result.

## What it changes

Only this project's `disabledMcpServers` list in `~/.claude.json`, and only for connectors and plugin servers. Removing a server, uninstalling a plugin, or changing a configured server is given to you as a command; it is run only if you approve that exact command.

The change is saved at once but takes effect only when a new session starts. The session you run it in keeps its current servers (opening `/mcp` does not apply it), so restart Claude Code in the project afterwards (for example `claude --continue` to pick the conversation up again). Save any work you want to resume before you start.

## Files it uses

- `~/.claude.json`: read, and written as described above
- `~/.claude/fix-mcp-scope-backups/<timestamp>/`: a full backup before every write, and a manifest that `--undo` uses
- `~/.claude/fix-mcp-scope-costs.json`: last-known token cost per server
- `~/.claude/fix-mcp-scope.json` (optional): `{"always_enabled": ["claude.ai Slack", "playwright"]}`, servers that should always stay enabled

## Reading the numbers

`K` is thousands of schema tokens that load on demand when a server is used. A session carries only tool names until then, so this is the weight a server can add, not a guaranteed per-session cost. `?K` means unknown; `needs auth` means only the sign-in tools are visible until the server is authenticated.
