# fix-mcp-scope

A Claude Code skill that audits every MCP server (claude.ai connectors, plugin servers, configured servers) for the project you are in, shows what each one costs, keeps the ones the project uses and disables the rest. Run it as `/fix-mcp-scope` when MCP servers are bloating context or a project should load only the servers it needs; `--dry-run`, `--undo`, `--help` and `--version` are supported.

It changes one thing, this project's `disabledMcpServers` list in `~/.claude.json`, after a full backup, with a dry run first and a read-back check afterwards. The change takes effect when a new session starts, so the skill warns you about the restart before it does anything. Run `/fix-mcp-scope --help` for details, or see the repository README.

```
Version 1.0.0 · MIT license
Source:  https://github.com/keithmackay/fix-mcp-scope
Author:  Keith MacKay (https://github.com/keithmackay)
Update:  git -C ~/.claude/skills/fix-mcp-scope pull   (or reinstall via the mackayi marketplace)
Issues:  https://github.com/keithmackay/fix-mcp-scope/issues
```
