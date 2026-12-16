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
skill/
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
**Goal:** `classify` assigns each server `ENABLE_PROJECT(reason)` or `ASK`.

Signals (each independently tested, each returns a reason string):
1. **Transcript use:** scan `~/.claude/projects/<encoded-project-path>/*.jsonl` for tool names `mcp__<server>__*`; stream line by line (files are large); tolerate bad lines. Reason `actively used in the past`.
2. **Stack:** map markers to servers (`vercel.json`/`.vercel/` -> vercel, `stripe` in deps -> stripe, `wrangler.*` -> cloudflare, etc.). Mapping is a small data table in the script, not logic. Reason `tech included in stack`.
3. **Docs mention:** word-boundary match of server/tech names in project `CLAUDE.md`, `README.md`, `docs/plans/*.md`. Reason `referenced in project docs`.
4. **Allowlist:** `~/.claude/fix-mcp-scope.json` `{"always_enabled": [...]}`; absent file = empty list. Reason `on always-enabled list`.
5. Precedence: allowlist > transcript > stack > docs (first match supplies the printed reason). No signal -> `ASK`.

Encoded project path: verify the encoding rule (`/` -> `-`) against a real directory under `~/.claude/projects/` in a test fixture.

## Phase 5: Apply, backup, undo
**Goal:** safe writes.

1. **Plan object:** `apply --plan plan.json` where plan = list of `{name, action: enable_project|enable_local|enable_global|disable|remove}`. `--dry-run` prints the exact file/key changes and writes nothing.
2. **Backup:** before any write, copy every file to be touched into `~/.claude/fix-mcp-scope-backups/<timestamp>/` with a manifest. Test: backup exists and is byte-identical before first write.
3. **Writers** (one per source, per MECHANICS.md), atomic (write temp + rename), preserving unrelated keys and JSON formatting style. Test: unrelated keys survive.
4. **Read-back verification:** after writing, re-run `discover` and compare to intent; any mismatch is reported as FAILED, not success.
5. **Undo:** `undo [--backup <ts>]` restores from manifest. Test: apply then undo gives byte-identical files.
6. **Guardrails:** refuse `remove` on a plugin server unless `--confirm-plugin-uninstall`; refuse to write outside manifest files (test).

Safety note: `~/.claude.json` is also written by Claude Code itself; apply should warn if Claude may be running and re-read just before writing to avoid clobbering concurrent changes.

## Phase 6: SKILL.md and end-to-end
**Goal:** the conversational skill.

1. **SKILL.md** (frontmatter `name: fix-mcp-scope`, trigger description): Flow = discover -> measure -> classify -> print table -> ask for each `ASK` only the choices that exist for that kind of server, per `docs/MECHANICS.md` (configured servers: `[g]lobal, [l]ocal, [d]isable, [r]emove`; connectors and plugin servers: `[e]nable here, [d]isable here, [r]emove`) (batch via AskUserQuestion, up to 4 per call) -> write plan -> confirm -> apply -> print summary lines in Keith's exact formats -> remind that a new session/`/mcp` reload is needed for changes to take effect.
2. **Flags:** `--help` (shows `help.md`), `--dry-run`, `--undo`, `--version`.
3. **Install locally** to `~/.claude/skills/fix-mcp-scope` (symlink to `skill/`) for manual testing.
4. **Dry-run on this machine** against a real project that uses Vercel/Stripe; compare the table against Keith's expectations.
5. **Live apply on this project** (fix-mcp-scope itself), verify via `/mcp`, then run `undo` and verify restored.
6. Fix defects found; commit.

**Done when:** a full run, an undo, and a re-run all behave, and Keith signs off on the output wording.

## Phase 7: Release
1. Look up what "mackayi skills" is (Keith's skills collection repo or plugin marketplace); ask Keith if it can't be found. Add the skill there following that collection's conventions.
2. Fill README.md (Installation, Usage, License) and create `README.txt` as requested.
3. Add version (`0.1.0`) in a manifest consistent with the other bootstrap-style skills, update `CHANGELOG.md`.
4. Run `/git-release` (MIT license, README/.gitignore verification, branch protection requiring PRs, tagged GitHub release). After this, all changes go through PRs.
5. Any CI added: `pull_request` only, `paths-ignore` docs, dependency caching, `concurrency` with `cancel-in-progress`, no cron or matrix.

## Verification (end-to-end)
- `python3 -m pytest -q` passes from a clean checkout.
- `/fix-mcp-scope --dry-run` in a project prints one line per server in the specified formats and changes nothing (`git diff` of backups dir / config mtime unchanged).
- Full run, then `/mcp` shows only the intended servers; `/context` MCP total drops.
- `/fix-mcp-scope --undo` restores config byte-for-byte.

## Next Steps (beyond launch)
- Report estimated tokens saved vs. before, per run. [Claude's idea]
- Remember per-server answers for `ASK` servers across projects (a learned allowlist). [Claude's idea]
- Run across all projects under `~/Projects` in one pass. [Claude's idea]
- Package as a Claude Code plugin/marketplace entry in the mackayi collection. [Keith's idea]
- Periodic re-audit reminder when new servers appear. [Claude's idea]
