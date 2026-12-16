# Test fixtures

Everything here is synthetic. The repo is public, so no file may be copied or derived verbatim from a real `~/.claude.json`, `settings.json`, transcript or `/context` output (emails, ids, paths, server names).

- `home/` is a fake `$HOME`. Tests point the helper at it (and at a temp copy when writing); they never touch the real `~/.claude*`.
- Project paths use `/Users/example/Projects/...`; servers use made-up names (`claude.ai Example Mail`, `plugin:acme:acme`).
- The shapes match what Claude Code writes (see `docs/MECHANICS.md`): `demo` has servers in `disabledMcpServers`, `fresh` has no such key, `reenabled` has it as an empty list (what `/mcp` leaves behind after enabling).
