# Security

## Reporting a vulnerability

Please report suspected vulnerabilities privately, using GitHub's **Report a vulnerability** button on the repository's Security tab (https://github.com/keithmackay/fix-mcp-scope/security/advisories/new). Please do not open a public issue with details.

## What this tool touches

`fix-mcp-scope` edits a configuration file, so its blast radius is worth stating:

- It reads `~/.claude.json`, Claude Code's settings and plugin records, and the project's session transcripts, and never sends any of it anywhere: the helper makes no network calls.
- It writes only the current project's `disabledMcpServers` list in `~/.claude.json`, after a full backup, and refuses to rewrite a file it cannot reproduce byte for byte or that changed while it was working.
- Backups, their manifests and the cost cache (`~/.claude/fix-mcp-scope-backups/`, `~/.claude/fix-mcp-scope-costs.json`) are created with owner-only permissions. A backup is a full copy of `~/.claude.json`, so treat the backup folder as sensitive.
- It never copies or deletes an MCP server definition, which can hold tokens. Removing a server or uninstalling a plugin is handed to you as a command and run only with your approval.

Issues in any of these areas, or anywhere the helper could write outside the files above, are in scope.
