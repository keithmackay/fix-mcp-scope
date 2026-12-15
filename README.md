# fix-mcp-scope

## Description

A Claude Code skill that audits every MCP server configured in Claude and right-sizes its scope for the current project, so unused servers stop spending context tokens.

The skill walks through each MCP server listed in Claude and:

1. **Disables** it.
2. **Re-enables it at project scope** for the current project when that is clearly appropriate, and reports why, with its token cost:
   `ENABLED for project (NK): <reason>`
   Typical reasons are "actively used in the past" (the server's tools appear in the project's JSONL transcripts) or "tech included in stack" (for example Vercel, Stripe or Google Drive in a project that uses them).
3. **Asks when the choice isn't obvious**: `[g]lobal, [l]ocal, [d]isable, [r]emove?` It then applies the choice and reports one of:
   - `Globally ENABLED (NK)`
   - `Locally ENABLED (NK)`
   - `Disabled`
   - `Removed`

Once built, the skill will be released with `/git-release` (README.txt, version, and added to the mackayi skills collection).

## Installation

_Placeholder: to be written once the skill is built._

## Usage

_Placeholder: to be written once the skill is built._

## License

_Placeholder: to be decided at release time._
