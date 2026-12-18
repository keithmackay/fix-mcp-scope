---
name: fix-mcp-scope
description: Use when MCP servers are bloating context or a project should load only the MCP servers it needs. Audits every MCP server (claude.ai connectors, plugin servers, configured servers) for the current project, shows each one's token cost, keeps the ones the project uses, and disables the rest.
---

# fix-mcp-scope

## Overview

Every enabled MCP server adds its tool schemas to what Claude can load, in every project, whether or not the project uses it. This skill audits all of them for the **current project** (the current directory), keeps the ones the project actually uses, and disables the rest. It changes one thing: this project's `disabledMcpServers` list in `~/.claude.json`, through a tested helper that backs up first, verifies the result and can undo it.

The helper is a Python 3 script (3.9 or newer, standard library only) at `scripts/mcp_scope.py` in this skill's base directory (shown at the top of this skill as "Base directory for this skill"). Run it as `python3 <base directory>/scripts/mcp_scope.py <command>`.

A change written this way persists but does not alter the running session: it takes effect when the next session starts. Opening `/mcp` does not pick it up (verified); whether a reconnect does is not known. The `/mcp disable <name>` commands the helper lists apply the same change to the running session immediately.

## Flags

### `--help`

Do not run the workflow. Read and display the contents of `help.md` (in this skill's folder) verbatim, then stop.

### `--version`

Do not run the workflow. Read `version` from `.claude-plugin/plugin.json` in this skill's folder and print `fix-mcp-scope v<version>`. Then, best effort and silently on any failure: if `gh` is installed and authenticated, run `gh api repos/keithmackay/fix-mcp-scope/releases/latest -q .tag_name`, strip a leading `v`, and append `Status: up to date`, `Status: newer version available (v<latest>)` or `Status: ahead of latest release (development checkout)`. If the call fails for any reason (a non-zero exit, such as a 404 when there are no releases), discard everything it printed and print nothing further. Then stop.

### `--dry-run`

Run the whole workflow up to and including the dry-run of the change, show what would be written, and stop. Write nothing and ask no confirmation question.

### `--undo [timestamp]`

Do not run the workflow. Run `python3 <base directory>/scripts/mcp_scope.py undo` (add `--backup <timestamp>` if one was given). Report each restored server as `<name> — restored to enabled` or `<name> — restored to disabled`, the backup path, and (because `needs_reconnect` is true) that it takes effect when the next session starts, with the `session_commands` for an immediate effect in this one. A status of `FAILED` is reported plainly with its `failures`. If the helper exits with status 4, say there is nothing to undo. Then stop.

## Rules

- Never edit `~/.claude.json`, any settings file or any plugin file yourself. Every change goes through the helper.
- Never disable or change anything before the measurement step has finished: `/context` only lists servers that are enabled.
- Never run a handoff command (`claude mcp remove ...`, `claude plugin uninstall ...`, `/mcp ...`) without the user's explicit approval of that exact command. Uninstalling a plugin also removes its skills and agents.
- Never say a server was `Removed` or `Disabled` when it was only handed off as a command. Say what is still to be run.
- If a helper command exits non-zero, show its error (stderr) and stop; do not retry with different arguments. Exit status 2: a config or input file is unreadable or in an unexpected format. 3: no `/context` output was found. 4: invalid plan or nothing to undo. 5: the change was written but verification disagreed (report it plainly, give the backup path, point to `--undo`).
- Report costs exactly as the helper's `display` field gives them. `?K` stays `?K`; never estimate.

## Instructions

### 1. Check the environment

Run `python3 --version`. If it is missing or older than 3.9, say so and stop.

### 2. Ask for a fresh `/context`

Tell the user: "Please run `/context` now and tell me when it's done. It only lists servers that are currently enabled, so I need it before I disable anything." Then stop and wait for their reply. Do not continue until they confirm.

### 3. Classify

Run `python3 <base directory>/scripts/mcp_scope.py classify` from the project directory.

- Show any `warnings` verbatim.
- If `context` is `none`, say no `/context` output was found and ask whether to continue using last-known costs; if not, stop.
- Compare `context_recorded` with the current UTC time (`date -u`). If it is `null` or more than 10 minutes old, say the reading found is from that time (or has no time) and ask the user to run `/context` again before you continue.

### 4. Show the audit

Print one line first: `K = schema tokens, loaded on demand when a server is used; a session carries only tool names until then.`

Then three groups, from the `classify` output:

**Keeping enabled for this project** — each server whose `decision` is `ENABLE_PROJECT`, one line each:
`<name> — ENABLED for project (<display>): <reason>`

**Cannot be changed here** — each `REPORT_ONLY` server: `<name> (<display>): <reason>`.

**Not needed by this project** — each `ASK` server in a numbered table, largest cost first, with its `display` cost, its name and its `hints`. Mark servers whose cost is `needs auth` as "real cost unknown until authenticated". Under the table give the number of servers and the combined cost of those with a known cost, e.g. "21 servers, about 590K of schema weight".

### 5. Ask once about the unneeded servers

Use one AskUserQuestion: "Disable these N servers for this project?" with the options "Disable all N (Recommended)", "Disable all except some" and "Change nothing". If they choose "except some", ask which numbers should stay enabled (they may also name servers to remove). Treat "remove" requests as handoffs (step 8), never as writes.

Do not ask server-by-server questions.

### 6. Build the plan

Write a JSON file, `{"actions": [{"name": "...", "action": "..."}]}`, to a temporary file (the scratchpad directory if you have one). Actions:

- `enable`: every server the audit keeps (`ENABLE_PROJECT`, or `ASK` servers the user kept) whose `disabled_for_project` is true.
- `disable`: every `ASK` server the user chose to disable.
- `remove`: servers the user asked to remove.
- Never include `REPORT_ONLY` servers.

### 7. Dry-run, then confirm

Run `python3 <base directory>/scripts/mcp_scope.py apply --plan <plan file> --dry-run`. Show the number of servers that will change and the `key_change` target; list any `handoff` entries and any `noops`. With `--dry-run`, stop here. Otherwise ask for confirmation with AskUserQuestion ("Apply this change to ~/.claude.json?"). If they decline, stop.

### 8. Apply

Run `python3 <base directory>/scripts/mcp_scope.py apply --plan <plan file>`.

- `applied`: continue to the summary.
- `nothing-to-do`: say so; there is nothing to save.
- `FAILED`: say so plainly, list `failures`, give the `backup` path and say `/fix-mcp-scope --undo` reverts it.

For each `handoff` entry, show its `commands` and `note`, and ask whether to run it now. Run a command only after the user approves that command.

### 9. Summarise

One line per server, name first:

- `<name> — ENABLED for project (<display>): <reason>` for servers kept by the audit; `... : kept at your request` for `ASK` servers the user kept
- `<name> — Disabled (<display>)`
- `<name> — not removed yet: run <command>` for a handoff not yet run; `<name> — Removed` only after an approved command succeeded

Then: the combined schema weight disabled; the `backup` path; and, because `needs_reconnect` is true, that the change is saved and takes effect when the next session starts, and that this running session keeps its current servers. To apply it to this session immediately, offer `session_commands_compact` when it is not empty: it is shorter, `/mcp disable all` followed by one `/mcp enable <name>` for each server that should stay on. Otherwise offer `session_commands`, one line per server. Each `/mcp` command takes one server name or `all`, never several names (verified: extra names are read as part of the first), and you cannot run slash commands: the user types them. Mention that `/fix-mcp-scope --undo` reverts the change.
