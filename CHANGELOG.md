# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

## [1.0.0] - 2026-12-18

### Added

- The `/fix-mcp-scope` skill, with `--help`, `--dry-run`, `--undo` and `--version`. It audits every MCP server (claude.ai connectors, plugin servers, configured servers) for the current project, shows what each costs, keeps the ones the project uses and disables the rest.
- A restart warning as the first step, and a closing reminder: a change takes effect only when a new session starts.
- A dependency-free Python helper (`scripts/mcp_scope.py`) with `discover`, `latest-context`, `measure`, `classify`, `apply` and `undo`, plus `--help` (examples and exit statuses) and `--version`.
- Token costs read from `/context` in the session transcript, with a last-known-cost cache for servers that are not currently loaded, shown as `12K` or `12K, measured 2026-12-10`, with `?K` and `needs auth` where unknown.
- Classification by an always-enabled list, real MCP tool calls in the project's transcripts (with the last-used date), and stack markers (Vercel, Stripe, Cloudflare). A docs mention is only a hint.
- `apply` writes one thing: the project's `disabledMcpServers` list in `~/.claude.json`, after a full backup, atomically, refusing a file it cannot rewrite byte for byte or that changed since it was read, and verifying by reading back. `--dry-run` shows the exact change first.
- `undo` reverts only the servers an apply changed, from a recorded manifest.
- Removing a server, uninstalling a plugin and toggling a configured server are handed off as exact commands and are never run without your approval of that command.

### Security

- Backups, their manifests and the cost cache are written with owner-only permissions.
- The helper makes no network calls and never copies or deletes a server definition (which can hold credentials).
