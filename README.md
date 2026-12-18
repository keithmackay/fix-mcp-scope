# fix-mcp-scope

A Claude Code skill that audits every MCP server for the project you are in, shows what each one costs, keeps the ones the project actually uses and disables the rest.

## Description

Every MCP server you have connected (claude.ai connectors, plugin-provided servers, servers you configured yourself) adds its tool schemas to what Claude can load, in every project, whether or not the project uses it. The cost is concentrated: on the author's machine one connector alone carried about half of roughly 500K tokens of schemas.

`/fix-mcp-scope` works out, for the current project, which servers belong and which do not:

- **Keeps** servers the project has really called before, whose technology the project uses (Vercel, Stripe, Cloudflare), or that you have put on an always-enabled list, and tells you why.
- **Lists** everything else in one numbered table with its cost, and by default disables all of it. You name any exceptions.
- **Changes one thing:** this project's `disabledMcpServers` list in `~/.claude.json`, after a full backup, with a dry run first, a read-back check afterwards and an `--undo`.

`K` in the output means thousands of schema tokens that load on demand when a server is used. A session carries only tool names until then, so it is the weight a server can add, not a guaranteed per-session cost.

## Installation

Requires Claude Code and Python 3.9 or newer on your `PATH` (standard library only, nothing to install). The test suite passes on Python 3.9, 3.12 and 3.15. Developed and tested on macOS.

### From the mackayi marketplace (recommended)

Run these inside a Claude Code session:

```
/plugin marketplace add keithmackay/mackayi
/plugin install fix-mcp-scope@mackayi
```

### From a clone

```
git clone https://github.com/keithmackay/fix-mcp-scope.git
ln -s "$PWD/fix-mcp-scope/skills/fix-mcp-scope" ~/.claude/skills/fix-mcp-scope
```

Start a new Claude Code session so the skill is discovered.

## Usage

```
/fix-mcp-scope             run the audit for the current project
/fix-mcp-scope --dry-run   run it, show what would change, write nothing
/fix-mcp-scope --undo      revert the most recent change (or --undo <timestamp>)
/fix-mcp-scope --help      show the skill's help
/fix-mcp-scope --version   show the installed version
```

A run goes like this:

1. **Restart warning.** The change takes effect only when a new session starts, so you are asked to save any work you want to resume before continuing.
2. **`/context`.** You run it (Claude cannot). It only lists servers that are currently enabled, so it happens before anything is disabled.
3. **The audit.** Servers to keep, each with its reason; servers that cannot be changed here (the Chrome extension); and one numbered table of the rest with cost and hints.
4. **One question.** Disable all of them, disable all except some you name, or change nothing.
5. **Dry run, then confirmation.** The exact change is shown before anything is written.
6. **Apply.** Backup, atomic write, read-back check, then a one-line-per-server summary and a reminder to restart.

## How it decides

| Signal | Effect |
|--------|--------|
| On your always-enabled list (`~/.claude/fix-mcp-scope.json`) | Kept: `on always-enabled list` |
| A real MCP tool call in the project's past transcripts | Kept: `actively used in the past (last used 2026-09-14)` |
| A stack marker or dependency (`vercel.json`, `stripe`, `wrangler.toml`, ...) up to three directories down | Kept: `tech included in stack` |
| The server is named in `CLAUDE.md`, `README.md` or `docs/plans/*.md` | Only a hint on the question; it never keeps a server, because docs often use servers as examples |
| Nothing | Offered for disabling |

Only real tool calls count as use. Tool names that merely appear in text, prompts or `/context` listings do not.

## What it changes

Only `projects["<your project>"].disabledMcpServers` in `~/.claude.json`, and only for connectors and plugin servers. Before the first write it:

- copies `~/.claude.json` byte for byte into `~/.claude/fix-mcp-scope-backups/<timestamp>/` (owner-only permissions) with a manifest;
- refuses to touch a file that does not re-serialise exactly as Claude Code writes it, or that changed between being read and being replaced;
- reads the result back and reports `FAILED`, never success, if it differs.

`--undo` reverts only the servers that apply changed, so anything Claude Code or you changed since is kept.

Removing a server, uninstalling a plugin and toggling a configured server are given to you as exact commands. They are run only if you approve that exact command, and the helper never copies or deletes a server definition (which can hold credentials).

It also keeps `~/.claude/fix-mcp-scope-costs.json`, the last-known token cost per server, so a server that is not loaded right now still shows a (dated) cost.

## Limitations

- **Per project, next session.** A direct edit does not reach the running session; opening `/mcp` does not pick it up either. Restart Claude Code in the project.
- **Connectors have no global or local scope** in Claude Code, only this per-project switch, and they can only be disconnected in your claude.ai settings. Configured servers are not moved between scopes.
- **It reads formats Claude Code does not document:** the per-project `disabledMcpServers` list in `~/.claude.json` and the `/context` table in session transcripts (observed on Claude Code 2.1.x). If either changes, the helper stops with an error or falls back to cached costs with a warning rather than guessing.
- **Servers that need authentication** show only their sign-in tools, so their cost shows as `needs auth` or `?K` until they are authenticated.
- **Project paths** containing `_`, spaces, `@` or `!` have an unverified transcript-directory encoding.
- **Claude Code only.** It depends on `~/.claude.json` and Claude Code's own session files.

## Development

```
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q --cov=mcp_scope --cov-branch
```

The helper is `skills/fix-mcp-scope/scripts/mcp_scope.py` (`--help` lists its commands and exit statuses); `docs/HELPER.md` is its reference and `docs/MECHANICS.md` records how Claude Code stores and toggles MCP servers. Tests run against synthetic fake homes and never touch real configuration. `README.txt` is generated from this file (`python3 tools/make_readme_txt.py`) and a test fails if it is stale.

## Security

See [SECURITY.md](SECURITY.md) for how to report a vulnerability.

## License

MIT. See [LICENSE](LICENSE).
