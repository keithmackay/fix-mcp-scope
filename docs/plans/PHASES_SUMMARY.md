# fix-mcp-scope: Phases Summary

Quick reference for `2026-12-15-fix-mcp-scope-plan.md` (the detailed plan). The two documents must stay in sync.

## Current Status

| Phase | Title | Status |
|-------|-------|--------|
| 1 | Spike: verify toggle mechanics | ✅ Complete |
| 2 | Discovery | ✅ Complete |
| 3 | Measurement | ✅ Complete |
| 4 | Classification | ✅ Complete |
| 5 | Apply, backup, undo | ✅ Complete |
| 6 | SKILL.md and end-to-end | ✅ Complete |
| 7 | Release | ✅ Complete |

## Goal

A Claude Code skill, `fix-mcp-scope`, that audits every MCP server (claude.ai connectors, plugin servers, configured servers) and right-sizes its scope for the current project. It disables all servers, re-enables at project scope those that obviously belong (with reason and token cost), and asks `[g]lobal, [l]ocal, [d]isable, [r]emove?` for the rest.

Output formats: `ENABLED for project (12K): <reason>`, `Globally ENABLED (3K)`, `Locally ENABLED (3K)`, `Disabled`, `Removed`.

## Phase 1: Spike, verify toggle mechanics
**Goal:** replace guesses with facts about where each source's enable/disable/scope state lives.
- Read Claude Code docs on MCP scopes and connector/plugin toggling
- Snapshot-diff `~/.claude.json` and `settings.json` around real `/mcp` toggles
- Write `docs/MECHANICS.md` (source x scope table; unsupported cells marked)
- Capture sanitized fixtures and a real `/context` sample

**Deliverables:** `docs/MECHANICS.md`, `tests/fixtures/`.

## Phase 2: Discovery
**Goal:** `mcp_scope.py discover` prints a JSON inventory of all servers.
- Scaffold tests and pytest config
- Configured servers (`~/.claude.json`, project entries, `.mcp.json`)
- Plugin servers (`enabledPlugins`, plugin `.mcp.json`)
- Connectors (per MECHANICS.md) and the Chrome extension
- Merge, dedupe, stable sort; edge cases (missing, empty, malformed files)

**Deliverables:** `discover` subcommand with tests.

## Phase 3: Measurement
**Goal:** `measure` adds token cost per server.
- Locate and read the latest `/context` output from the session transcript (project transcript-directory lookup, shared with Phase 4)
- `/context` parser (raises `ContextFormatError` on unknown format; flags needs-auth stub servers)
- Last-known-cost cache (`~/.claude/fix-mcp-scope-costs.json`) in place of a schema estimator
- Combiner: `/context` first, cache second, otherwise unknown
- Formatter (`12K`, `<1K`, `12K, measured 2026-12-10`, `(?K)`, needs auth) plus the one-line header explaining K

**Deliverables:** `latest-context` and `measure` subcommands with tests. SKILL.md must measure before disabling.

## Phase 4: Classification
**Goal:** `classify` returns `ENABLE_PROJECT(reason)`, `ASK` or `REPORT_ONLY` per server, with costs attached.
- Transcript-use signal: real `mcp__<server>__*` tool calls in the project's transcripts, with the last-used date
- Stack signal (small marker table: vercel, stripe, cloudflare)
- Always-on allowlist (`~/.claude/fix-mcp-scope.json`)
- Docs-mention signal is a **hint only** (never auto-enables); it annotates servers that go to the ask list
- Precedence: allowlist > transcript > stack; no signal -> `ASK`

**Deliverables:** `classify` subcommand (runs measure, so output carries costs) with tests.

## Phase 5: Apply, backup, undo
**Goal:** safe, verified writes of the one verified toggle; everything riskier handed off as commands.
- Spike on the real file: does a direct edit stick and apply live while a session runs? (result decides the fallback)
- Plan object (`enable` / `disable`) and `--dry-run`
- Timestamped full backup with manifest before any write
- Atomic key-level writer for the project's `disabledMcpServers`, preserving everything else; refuses if the file changed since it was read
- Read-back verification (mismatch is reported as FAILED)
- `undo` restores only the changed key to its recorded previous value (a whole-file restore would erase unrelated state Claude Code wrote since)
- Handoff commands (never executed by the helper) for configured-server removal or scope moves, plugin uninstall and connector removal

**Deliverables:** `apply` and `undo` subcommands with tests; spike result in `docs/MECHANICS.md`.

## Phase 6: SKILL.md and end-to-end
**Goal:** the conversational skill, tested end to end.
- Helper addition: report when the `/context` it used was recorded (`context_recorded`), so a stale reading is never used silently
- Write `SKILL.md`, `help.md` and `.claude-plugin/plugin.json` (flags: `--help`, `--dry-run`, `--undo`, `--version`) under `skills/fix-mcp-scope/`
- A test that keeps SKILL.md honest (every helper command and flag it names really exists)
- Install locally as a symlink `~/.claude/skills/fix-mcp-scope -> skills/fix-mcp-scope/` (like `obstagger`)
- Dry run on a real Cloudflare project; live apply on this project, then undo
- Settle on a fresh session whether a direct edit applies after `/mcp reconnect` or only on restart

**Decision (2026-12-18):** the skill warns about the restart as its first step and ends by telling the user to restart; it does not offer `/mcp` commands for the running session.

**Status (2026-12-18):** skill written, linted and installed; the full flow (`--version`, classify, audit, one question, dry-run, confirm, apply with read-back) was run for real on this project and applied 21 disables. **Signed off:** output wording (Keith, 2026-12-18). **Verified in a fresh session (2026-12-18):** the 21 disabled servers did not load at startup, and `/fix-mcp-scope --undo` (restart warning, confirmation, helper undo) restored all 21 with status `undone`. **Also verified:** a second full run in a session started after the undo behaved the same (and filled costs from the cache for servers that session had not loaded); a dry run in a real Cloudflare project kept both Cloudflare servers as `tech included in stack` and left the other 19 as `ASK` (the Cloudflare plugin server shows `?K` there because it needs authentication and never connects). Nothing is open.

**Deliverables:** working skill; Keith signs off on output wording.

## Phase 7: Release
**Goal:** publish a tagged release that installs from the mackayi marketplace.
- Move the skill to `skills/fix-mcp-scope/` (the layout `/git-release` and marketplace installs expect); repoint the local symlink
- Helper: `--version` (from the manifest) and `--help` with examples and exit codes, as `/git-release` checks shipped CLIs
- Version `1.0.0` in the skill manifest and the root `CHANGELOG.md` (a test keeps them equal)
- Root `README.md`, a distributed `skills/fix-mcp-scope/README.md`, `README.txt` (plain-text copy of `README.md`, generated and tested so it cannot drift), `SECURITY.md`
- One small CI workflow: tests on pull requests only
- Run `/git-release` (MIT, branch protection, tagged release), then `/git-release --marketplace` to list it in mackayi under "Monitoring & Optimization"

**Released (2026-12-18):** `v1.0.0` is a GitHub release (tag on the commit that adds the MIT license), the repo has its description and topics (`claude-code-skill`, `claude-skills`, `agent-skills`), `main` is protected (pull request with 1 approving review, stale reviews dismissed, force-push and deletion blocked, admin bypass on, no required checks), and the skill is listed as the 19th plugin in the `mackayi` marketplace (README: Monitoring & Optimization). 268 tests pass on Python 3.9, 3.12 and 3.15. **Not yet exercised:** the CI workflow has not run on GitHub (this change is docs-only, so it is skipped), and a marketplace install has not been tried end to end.

**Deliverables:** tagged GitHub release; skill listed in the mackayi marketplace.

## Technology Stack

- Skill: `SKILL.md` (Claude Code skill format)
- Helper: Python 3, stdlib only, single script `skills/fix-mcp-scope/scripts/mcp_scope.py`
- Tests: pytest with fixture HOME directories (never real config)
- Release: `gh`, `/git-release`

## Key Principles

- **YAGNI:** only what the flow needs; no connecting out to servers, no GUI.
- **DRY:** one inventory feeds measure, classify and apply; one marker table for stack detection.
- **TDD:** failing test, minimal code, pass, commit. One commit per task.
- Never touch real `~/.claude*` in tests; report only what read-back verification confirms.

## Success Criteria

- `python3 -m pytest -q` passes from a clean checkout.
- `--dry-run` prints one line per server in the specified formats and changes nothing.
- A full run lowers the `/context` MCP total and `/mcp` shows only intended servers.
- `--undo` restores config byte-for-byte.
- Released with tag, README.txt and collection entry.

## Post-launch Maintenance

- Re-verify `docs/MECHANICS.md` and the `/context` parser after each Claude Code release; they depend on internal formats.
- Keep the stack marker table current as new MCP-backed services appear.
- After `/git-release`, all changes go through pull requests; batch commits before pushing to limit Actions minutes.
- Update `CHANGELOG.md` and the version with each change.
