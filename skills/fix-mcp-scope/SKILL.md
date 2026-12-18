---
name: fix-mcp-scope
description: Use when MCP servers are bloating context or a project should load only the MCP servers it needs. Audits every MCP server (claude.ai connectors, plugin servers, configured servers) for the current project, shows each one's token cost, keeps the ones the project uses, and disables the rest.
---

# fix-mcp-scope

## Overview

Every enabled MCP server adds its tool schemas to what Claude can load, in every project, whether or not the project uses it. This skill audits all of them for the **current project** (the current directory), keeps the ones the project actually uses, and disables the rest. It changes one thing: this project's `disabledMcpServers` list in `~/.claude.json`, through a tested helper that backs up first, verifies the result and can undo it.

The helper is a Python 3 script (3.9 or newer, standard library only) at `scripts/mcp_scope.py` in this skill's base directory (shown at the top of this skill as "Base directory for this skill"). Run it as `python3 <base directory>/scripts/mcp_scope.py <command>`.

A change written this way persists but does not alter the running session: it takes effect only when a new session starts, and opening `/mcp` does not pick it up (verified). So the skill warns about the restart first, before doing anything, and ends by telling the user to restart.

## Flags

### `--help`

Do not run the workflow. Read and display the contents of `help.md` (in this skill's folder) verbatim, then stop.

### `--version`

Do not run the workflow. Read `version` from `.claude-plugin/plugin.json` in this skill's folder and print `fix-mcp-scope v<version>`. Then, best effort and silently on any failure: if `gh` is installed and authenticated, run `gh api repos/keithmackay/fix-mcp-scope/releases/latest -q .tag_name`, strip a leading `v`, and append `Status: up to date`, `Status: newer version available (v<latest>)` or `Status: ahead of latest release (development checkout)`. If the call fails for any reason (a non-zero exit, such as a 404 when there are no releases), discard everything it printed and print nothing further. Then stop.

### `--dry-run`

Run the workflow from step 2 (skip the restart warning in step 1: nothing is written) up to and including the dry-run of the change, show what would be written, and stop. Write nothing and ask no confirmation question.

### `--undo [timestamp]`

Do not run the workflow. Do step 1 (the restart warning, in its undo wording) first. Then run `python3 <base directory>/scripts/mcp_scope.py undo` (add `--backup <timestamp>` if one was given). Report each restored server as `<name> — restored to enabled` or `<name> — restored to disabled`, the backup path, and tell the user they must end this session and start a new one to see the change undone. A status of `FAILED` is reported plainly with its `failures`. If the helper exits with status 4, say there is nothing to undo. Then stop.

## Rules

- Never edit `~/.claude.json`, any settings file or any plugin file yourself. Every change goes through the helper.
- Never disable or change anything before the measurement step has finished: `/context` only lists servers that are enabled.
- Never run a handoff command (`claude mcp remove ...`, `claude plugin uninstall ...`) without the user's explicit approval of that exact command. Uninstalling a plugin also removes its skills and agents. `/mcp ...` commands are slash commands: show them for the user to type, you cannot run them.
- Never say a server was `Removed` or `Disabled` when it was only handed off as a command. Say what is still to be run.
- If a helper command exits non-zero, show its error (stderr) and stop; do not retry with different arguments. Exit status 2: a config or input file is unreadable or in an unexpected format. 3: no `/context` output was found. 4: invalid plan or nothing to undo. 5: the change was written but verification disagreed (report it plainly, give the backup path, point to `--undo`).
- Report costs exactly as the helper's `display` field gives them. `?K` stays `?K`; never estimate.

## Instructions

### 1. Warn about the restart, first

Before anything else, tell the user: "This skill changes which MCP servers load for this project. The change takes effect only when you start a new session; this session keeps its current servers, so you will need to restart Claude Code afterwards. If there is work in this conversation you want to pick up again, save it now (for example with a handoff, or a note of where you are) so you can resume after the restart."

For `--undo`, say this instead: "Undoing re-enables the servers this skill disabled for this project. You will not see the change until you end this session and start a new one, so save any work you want to pick up again before you continue."

Then ask with AskUserQuestion whether to continue ("Continue" or "Not now, I'll save my work first"). If they are not ready, stop.

### 2. Check the environment

Run `python3 --version`. If it is missing or older than 3.9, say so and stop.

### 3. Ask for a fresh `/context`

Tell the user: "Please run `/context` now and tell me when it's done. It only lists servers that are currently enabled, so I need it before I disable anything." Then stop and wait for their reply. Do not continue until they confirm.

### 4. Classify

Run `python3 <base directory>/scripts/mcp_scope.py classify` from the project directory.

- Show any `warnings` verbatim.
- If `context` is `none`, say no `/context` output was found and ask whether to continue using last-known costs; if not, stop.
- Compare `context_recorded` with the current UTC time (`date -u`). If it is `null` or more than 10 minutes old, say the reading found is from that time (or has no time) and ask the user to run `/context` again before you continue.

### 5. Show the audit

Print one line first: `K = schema tokens, loaded on demand when a server is used; a session carries only tool names until then.`

Then three groups, from the `classify` output:

**Keeping enabled for this project** — each server whose `decision` is `ENABLE_PROJECT`, one line each:
`<name> — ENABLED for project (<display>): <reason>`

**Cannot be changed here** — each `REPORT_ONLY` server: `<name> (<display>): <reason>`.

**Not needed by this project** — each `ASK` server in a numbered table, largest cost first, with its `display` cost, its name and its `hints`. Mark servers whose cost is `needs auth` as "real cost unknown until authenticated". Under the table give the number of servers and the combined cost of those with a known cost, e.g. "21 servers, about 590K of schema weight".

### 6. Ask once about the unneeded servers

Use one AskUserQuestion: "Disable these N servers for this project?" with the options "Disable all N (Recommended)", "Disable all except some" and "Change nothing". If they choose "except some", ask which numbers should stay enabled (they may also name servers to remove). Treat "remove" requests as handoffs (step 9), never as writes.

Do not ask server-by-server questions.

### 7. Build the plan

Write a JSON file, `{"actions": [{"name": "...", "action": "..."}]}`, to a temporary file (the scratchpad directory if you have one). Actions:

- `enable`: every server the audit keeps (`ENABLE_PROJECT`, or `ASK` servers the user kept) whose `disabled_for_project` is true.
- `disable`: every `ASK` server the user chose to disable.
- `remove`: servers the user asked to remove.
- Never include `REPORT_ONLY` servers.

### 8. Dry-run, then confirm

Run `python3 <base directory>/scripts/mcp_scope.py apply --plan <plan file> --dry-run`. Show the number of servers that will change and the `key_change` target; list any `handoff` entries and any `noops`. With `--dry-run`, stop here. Otherwise ask for confirmation with AskUserQuestion ("Apply this change to ~/.claude.json?"). If they decline, stop.

### 9. Apply

Run `python3 <base directory>/scripts/mcp_scope.py apply --plan <plan file>`.

- `applied`: continue to the summary.
- `nothing-to-do`: say so; there is nothing to save.
- `FAILED`: say so plainly, list `failures`, give the `backup` path and say `/fix-mcp-scope --undo` reverts it.

For each `handoff` entry, show its `commands` and `note`. Ask whether to run each `claude ...` command now and run it only after the user approves that command; `/mcp ...` commands are for the user to type.

### 10. Summarise and ask for a restart

One line per server, name first:

- `<name> — ENABLED for project (<display>): <reason>` for servers kept by the audit; `... : kept at your request` for `ASK` servers the user kept
- `<name> — Disabled (<display>)`
- `<name> — not removed yet: run <command>` for a handoff not yet run; `<name> — Removed` only after an approved command succeeded

Then: the combined schema weight disabled, and the `backup` path. Finish by telling the user plainly: the change is saved but this session still has its old servers, so restart Claude Code in this project (for example `claude --continue` to pick this conversation up again) for it to take effect, and `/fix-mcp-scope --undo` reverts it.
