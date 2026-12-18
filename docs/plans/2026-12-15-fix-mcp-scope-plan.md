# fix-mcp-scope: Implementation Plan

## Context

Keith has many MCP servers available in Claude Code (claude.ai connectors such as Gmail x4, Slack, Vercel, Canva, Drive; plugin-provided servers for cloudflare, stripe, vercel; the Chrome extension). Every enabled server spends context tokens on its tool schemas in every session, in every project, whether or not the project uses it.

**Goal:** a Claude Code skill, `fix-mcp-scope`, that audits every MCP server and right-sizes its scope for the current project:

1. Disable every server (computed as a plan first, applied once).
2. Re-enable at **project scope** the servers that obviously belong, and say why and what they cost:
   `ENABLED for project (12K): actively used in the past` (other reasons: `tech included in stack`, `referenced in project docs`, `on always-enabled list`).
3. For the rest, ask `[g]lobal, [l]ocal, [d]isable, [r]emove?`, apply the choice, and report `Globally ENABLED (3K)`, `Locally ENABLED (3K)`, `Disabled` or `Removed`.

Once built and working, release it with `/git-release` (README.txt, version, add to the mackayi skills collection).

**Decisions made with Keith (design session):**
- Manage **all sources**: claude.ai connectors, plugin servers, `~/.claude.json` / `.mcp.json` servers.
- Token cost: parse `/context` first, fall back to a schema-size estimate marked `~`.
- Auto-enable signals: transcript use, tech in stack, mentioned in project docs, always-on allowlist.
- Safety: **plan, back up, then apply**; `--dry-run` flag; undo from backup.
- Form: `SKILL.md` + stdlib-only **Python helper**, unit-tested (TDD, pytest).

**Facts verified on this machine (2026-12-15):** `~/.claude.json` has no user-scope `mcpServers`; each project entry has `mcpServers`, `enabledMcpjsonServers`, `disabledMcpjsonServers`; `~/.claude/settings.json` has `enabledPlugins`. **Not yet verified:** where per-project connector disables are stored (Phase 1 spike).

Repo: https://github.com/keithmackay/fix-mcp-scope (public, `main`, template already copied: `CLAUDE.md`, `AGENTS.md`, `docs/TESTING_GUIDELINES.md`, `.claude/commands/{next,checkwork}.md`, `CHANGELOG.md`).

**Step 0 after approval:** copy this plan to `docs/plans/2026-12-15-fix-mcp-scope-plan.md`, create `docs/plans/PHASES_SUMMARY.md` (Current Status table, all phases 🔲 Not Started, matching this plan), commit.

## Layout

```
skills/fix-mcp-scope/
  SKILL.md               conversation flow + output format
  help.md                --help text
  scripts/mcp_scope.py   helper CLI: discover | measure | classify | apply | undo
tests/
  fixtures/              fake HOME: .claude.json, settings, plugins, JSONL transcripts, /context sample
  test_*.py
docs/plans/              this plan + PHASES_SUMMARY.md
README.md  CHANGELOG.md  LICENSE
```

Conventions for the helper: Python 3 stdlib only; every function takes explicit paths (`home`, `project_dir`) so tests use a temp HOME and never touch real config; JSON in/out between subcommands so Claude can chain them; no network.

## Principles
YAGNI, DRY, TDD (red, green, commit). Read `docs/TESTING_GUIDELINES.md` and `CLAUDE.md` before starting. One commit per task. Commit messages end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Never run tests or the helper against the real `~/.claude*`; apply only via the skill's confirmed flow.

---

## Phase 1: Spike, verify toggle mechanics
**Goal:** replace guesses with facts about where each source's enable/disable/scope state lives. Output is a doc, no product code.

1. **Read docs.** Use the `claude-code-guide` agent / `/docs` for: MCP scopes (local/project/user), `disabledMcpServers`-style settings, how claude.ai connectors are toggled per project, plugin MCP servers.
2. **Snapshot-diff experiment (read-only until Keith toggles).** Copy `~/.claude.json` and `~/.claude/settings.json` to the scratchpad; ask Keith to toggle one connector and one plugin in `/mcp` for this project; diff. Record exact keys.
3. **Write `docs/MECHANICS.md`:** table of source x {global, local, project, disable, remove} -> exact file, key and value. Mark anything unverifiable "account-level only" (the skill must then report that honestly instead of claiming a change).
4. **Capture fixtures:** sanitized copies of the real files for `tests/fixtures/`, plus a real `/context` output sample (MCP section).
5. Commit.

**Done when:** every cell of the table is verified or explicitly marked unsupported.

## Phase 2: Discovery
**Goal:** `mcp_scope.py discover --home H --project P` prints a JSON inventory.

Each entry: `{name, source: connector|plugin|configured|chrome, scope_state: {global, project, local}, enabled, plugin: <name|null>}`.

Tasks (each: write failing test, implement, pass, commit):
1. Scaffold `tests/` + pytest config + CI-free local run (`python3 -m pytest -q`).
2. Configured servers: `~/.claude.json` top-level `mcpServers`, per-project `mcpServers`, `.mcp.json`.
3. Plugin servers: `enabledPlugins` + each plugin's `.mcp.json` under `~/.claude/plugins/`.
4. Connectors: per MECHANICS.md (cached connector roster key or list).
5. Chrome extension entry.
6. Merge and dedupe; stable sort; test with the full real-shaped fixture.

Edge cases to test: missing files, empty JSON, malformed JSON (error with file path, not a traceback), a server name present in two sources.

## Phase 3: Measurement
**Goal:** `measure` adds `tokens`, `tokens_source: context|cache|null`, `measured` (date) and `needs_auth` to each inventory entry.

**Decisions (Keith, 2026-12-16):**
- Servers `/context` does not show (disabled, needs-auth, stale) have no schemas for an estimator to count, so the planned schema estimator is replaced by a **last-known-cost cache**.
- The skill gets `/context` by asking Keith to run it, then reading the latest output from the project's session transcript (paste as the fallback if the transcript route fails).
- Keep the `(12K)` format; the table header says once that K means schema tokens loaded on demand.

Tasks (each: failing test, implement, pass, commit):
1. **Transcript lookup:** `project_transcript_dir(home, project)` maps a project to `~/.claude/projects/<encoded>/` (encoding rule verified against real directory names); `latest-context --home H --project P` prints the newest `/context` output found in that directory's JSONL files, or exits non-zero with a message if none. Spike first: confirm how the transcript stores `/context` output (markdown table vs ANSI) before building the parser around it.
2. **`/context` parser:** pure function over text, tested on `tests/fixtures/context_sample.md`; returns per-server token totals, tool counts and a `needs_auth` flag (only `authenticate` / `complete_authentication` tools); unknown format -> `ContextFormatError`. Server names are matched by normalising display names with `re.sub(r"[^A-Za-z0-9_-]", "_", name)`; never match by prefix.
3. **Cost cache:** read/write `~/.claude/fix-mcp-scope-costs.json` (`{"version": 1, "servers": {name: {"tokens", "measured", "needs_auth"}}}`); a stub-only observation never overwrites a real measurement; date is injected for tests.
4. **Combiner / `measure`:** takes a `discover` inventory plus a `/context` text; `/context` value first, cache second, otherwise `tokens: null`; updates the cache from the `/context` text.
5. **Formatter:** `12400 -> "12K"`, `<500 -> "<1K"`, cache hits `"12K, measured 2026-12-10"`, unknown `"?K"`, needs-auth shown as such.

Skill rule: SKILL.md must run measurement **before** any disable, because `/context` only shows enabled servers.

## Phase 4: Classification
**Goal:** `classify` assigns each server `ENABLE_PROJECT(reason)`, `ASK` or `REPORT_ONLY`, and attaches `hints`. It runs `measure` (and so `discover`) internally, so its output is the full table the skill needs.

**Decisions (Keith, 2026-12-17):**
- A docs mention is a **hint only**. It never auto-enables: this repo's own docs name Vercel, Stripe, Cloudflare, Canva, Slack, Gmail and Drive as examples, and auto-enabling on those would turn on ~300K tokens of servers for a project that uses none of them. A mention shows up as the hint `referenced in project docs` on servers that go to the ask list.
- Transcript use counts **ever**, and the reason carries the last-used date: `actively used in the past (last used 2026-09-14)`.

Signals (each independently tested):
1. **Allowlist:** `~/.claude/fix-mcp-scope.json` `{"always_enabled": ["claude.ai Slack", ...]}` (exact display names); absent file = empty list; malformed file or wrong shape stops with the file path. Reason `on always-enabled list`.
2. **Transcript use:** stream the project's `*.jsonl` transcripts and count only real tool calls (assistant records whose content has a `tool_use` block named `mcp__<server>__<tool>`), not tool names that appear in listings or `/context` dumps. Server names are matched whole after normalising display names; tolerate bad lines. Reason `actively used in the past (last used YYYY-MM-DD)`.
3. **Stack:** a small data table mapping marker files and dependency names to server display names (vercel: `vercel.json`, `.vercel`, `@vercel/*`; stripe: `stripe` dependency; cloudflare: `wrangler.*`, `@cloudflare/*`). Reason `tech included in stack`.
4. **Docs hint:** word-boundary, case-insensitive match of a server's search terms in project `CLAUDE.md`, `README.md`, `docs/plans/*.md`. Adds the hint `referenced in project docs`.
5. **Precedence:** allowlist > transcript > stack (first match supplies the reason). No match -> `ASK`. Servers with `manageable: false` (the Chrome extension) -> `REPORT_ONLY`.

Output adds per server: `decision`, `reason` (null unless `ENABLE_PROJECT` / `REPORT_ONLY`), `hints`.

Reuses: `project_transcript_dir`, `_normalize_server_name`, `measure_project` from Phases 2 and 3.

## Phase 5: Apply, backup, undo
**Goal:** safe writes of the one verified toggle, per-project `disabledMcpServers` in `~/.claude.json`.

**Decisions (Keith, 2026-12-18):**
- The helper writes **only** `projects[<project>].disabledMcpServers`. Configured-server removal or scope moves, plugin uninstall and connector removal are **handed off** as exact commands (`claude mcp remove -s <scope> <name>`, `claude plugin uninstall <id>`, a claude.ai link) that the skill runs or prints; the helper never copies or deletes a server definition (they can hold tokens).
- A spike on the real `~/.claude.json` (backed up first) decides whether a direct edit sticks while a session runs and whether it applies live. If it does not stick, the fallback is generating `/mcp disable|enable` commands for Keith to run.

**Planned change to the original design:** `undo` restores only the changed key to its recorded previous value, not the whole file. `~/.claude.json` is rewritten constantly by Claude Code (counters, other projects), so restoring a whole backup would erase unrelated state. The full backup copy is still taken as a safety net and can be restored by hand.

Tasks (each: failing test, implement, pass, commit):
1. **Spike (real file, backed up):** round-trip identity of the JSON writer; does an edit to this project's `disabledMcpServers` stick, apply live, and leave the file valid. Record in `docs/MECHANICS.md`.
2. **Plan and dry-run:** `apply --plan plan.json` where plan = list of `{name, action: enable|disable}` plus handoff-only actions; `--dry-run` prints exact key changes and writes nothing. Refuses names not in the inventory and servers with `manageable: false`.
3. **Backup:** before any write, copy each file to be touched into `~/.claude/fix-mcp-scope-backups/<timestamp>/` with a manifest (paths, sha256, and the previous value of each changed key). Backup is complete and byte-identical before the first write.
4. **Writer:** atomic (temp file + rename), preserves unrelated keys and formatting, refuses if the file's content changed between read and write (optimistic concurrency), never writes outside the manifest.
5. **Read-back verification:** re-run `discover` and compare with intent; any mismatch is reported as FAILED.
6. **Undo:** `undo [--backup <ts>]` restores the recorded previous value of the changed key, verified by read-back.
7. **Handoff commands:** for non-toggle actions, output the exact commands and the reason; never execute them.

## Phase 6: SKILL.md and end-to-end
**Goal:** the conversational skill, tested end to end.

**Decisions (Keith, 2026-12-18):**
- **Servers with no signal ("ASK")** default to **disable**. The skill prints one numbered table (cost, hints, last use) and asks one question: all of these are disabled for this project except the ones named. Keith replies with numbers or `none`. No per-server question rounds.
- **`/context`:** the skill always asks Keith to run `/context` first and waits, because `/context` only lists enabled servers and nothing may be disabled before measuring.
- **Restart, not live commands (Keith, 2026-12-18):** a direct edit takes effect only in a new session and `/mcp` takes one server name or `all` (verified), so the skill does not offer `/mcp` commands for the running session. Its **first step** warns that a restart is needed afterwards and asks the user to save any work they want to resume; it ends by telling the user to restart (for example `claude --continue`). `--dry-run` skips the warning (nothing is written); `--undo` gives it too.
- **Cleanup (Keith, 2026-12-18):** the helper no longer produces `session_commands`, `session_commands_compact` or `needs_reconnect` (the skill tells the user to restart instead). Before an undo the skill warns, in undo wording, that the user must end the session and start a new one to see the change undone.
- **Scope choices for configured servers:** because the helper writes only the verified toggle (Phase 5), `[g]lobal` / `[l]ocal` scope moves for configured servers are not offered; configured servers get keep, disable (handed off as `/mcp disable`) or remove (handed off as `claude mcp remove`).

Tasks (each: failing test first where there is code):
1. **Helper:** `measure` / `classify` report `context_recorded` (the timestamp of the `/context` record used, `null` for a file or none), so the skill can warn when it is old.
2. **Skill files under `skills/fix-mcp-scope/`:** `SKILL.md` (frontmatter `name`, `description`; flags; flow below), `help.md`, `.claude-plugin/plugin.json` (name, version, description) as the `--version` source.
3. **Skill lint test:** SKILL.md and help.md exist, SKILL.md frontmatter is valid, and every `mcp_scope.py <subcommand>` and `--flag` the skill text names is real (parsed from the helper's own argparse), so the skill cannot drift from the helper.
4. **Flow:** ask for `/context` and wait -> `classify` -> check `context_recorded` age and warnings -> print the auto-enabled lines in Keith's format (`ENABLED for project (12K): reason`), report-only lines, and the numbered ASK table -> one exceptions question -> build the plan (enable what should be on and is off, disable the rest) -> `apply --dry-run` and confirm -> `apply` -> summary lines (`ENABLED for project`, `Disabled`, and, for handed-off removals, the command still to run, never `Removed`) -> say a restart or reconnect is needed and offer the `/mcp` session commands -> point to `--undo`. The skill never edits `~/.claude.json` itself and never runs a handoff command without Keith's explicit approval of that command.
5. **Install** the symlink and check the skill is discovered.
6. **End to end:** `--dry-run` on a real Cloudflare project; live apply on this project then `--undo`; fresh-session check of when a direct edit takes effect.
7. Fix defects found; Keith signs off on the wording.

## Phase 7: Release
**Goal:** publish a tagged release that installs from the mackayi marketplace.

**Decisions (Keith, 2026-12-18):**
- **Layout:** move `skill/` to `skills/fix-mcp-scope/`. `/git-release` detects a skill by a `SKILL.md` at the root or under `skills/*/`, and a marketplace install finds `skills/<name>/`. The local symlink is repointed; behaviour is unchanged.
- **Version `1.0.0`** (the other skills are v1.x).
- **`README.txt`** is a plain-text copy of `README.md`, generated from it and covered by a test so the two cannot drift.
- **CI:** one small workflow, tests on pull requests only (repo is public, so minutes are free).
- **Claude Code only:** no Codex/Gemini ports (the skill depends on `~/.claude.json` and `AskUserQuestion`).
- **Catalog:** `mackayi` is a marketplace catalog (`.claude-plugin/marketplace.json` plus a README grouped by category); `/git-release --marketplace` adds the entry and README line and pushes that repo. Category: "Monitoring & Optimization".

Tasks (each: failing test first where there is code):
1. **Layout move:** tests that locate the script or skill folder expect `skills/fix-mcp-scope/`; `git mv`; update `pytest.ini`, docs and the symlink.
2. **Helper `--version` / `--help`:** `--version` prints the name and the manifest version; `--help` gains examples and the exit-code table.
3. **Version and changelog:** manifest `1.0.0`; `CHANGELOG.md` `## [1.0.0]`; a test that the two agree.
4. **Docs:** root `README.md` (what it is, install, usage, safety, development, license), `skills/fix-mcp-scope/README.md` (the distributed block `/git-release` requires), `README.txt` (generated, with a freshness test), `SECURITY.md`.
5. **CI:** `.github/workflows/test.yml`: `pull_request` only, `paths-ignore` docs, pip cache, `concurrency` with `cancel-in-progress`, no cron, no matrix.
6. **Release:** `/git-release` (confirming each outward-facing step), then `/git-release --marketplace`.

## Verification (end-to-end)
- `python3 -m pytest -q` passes from a clean checkout.
- `/fix-mcp-scope --dry-run` in a project prints one line per server in the specified formats and changes nothing (`git diff` of backups dir / config mtime unchanged).
- Full run, then `/mcp` shows only the intended servers; `/context` MCP total drops.
- `/fix-mcp-scope --undo` restores config byte-for-byte.

## Next Steps (beyond launch)
- A command to prune old backups in `~/.claude/fix-mcp-scope-backups/` (each is a full copy of `~/.claude.json`, ~630 KB, kept forever today). [Claude's idea]
- Report estimated tokens saved vs. before, per run. [Claude's idea]
- Remember per-server answers for `ASK` servers across projects (a learned allowlist). [Claude's idea]
- Run across all projects under `~/Projects` in one pass. [Claude's idea]
- Package as a Claude Code plugin/marketplace entry in the mackayi collection. [Keith's idea]
- Periodic re-audit reminder when new servers appear. [Claude's idea]
