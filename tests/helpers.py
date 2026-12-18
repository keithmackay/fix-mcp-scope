# ABOUTME: Builders for synthetic session-transcript files and records shared by the tests.
# ABOUTME: Record shapes mirror what Claude Code writes to ~/.claude/projects/<project>/*.jsonl.
import json
import os
from pathlib import Path


def user_record(text, timestamp=None):
    record = {"type": "user", "message": {"role": "user", "content": text}}
    if timestamp is not None:
        record["timestamp"] = timestamp
    return record


def tool_call_record(name, timestamp="2026-12-10T12:00:00.000Z"):
    return {
        "type": "assistant",
        "timestamp": timestamp,
        "message": {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": name, "input": {}}]},
    }


def write_transcript(path, records, mtime=None, extra_lines=()):
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(record) for record in records] + list(extra_lines)
    path.write_text("\n".join(lines) + "\n")
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


PROJECT = Path("/Users/example/Projects/demo")


def claude_json(disabled=None, **extra):
    entry = {"allowedTools": [], "mcpServers": {}, "hasTrustDialogAccepted": True, "disabledMcpServers": disabled or []}
    return {
        "numStartups": 7,
        "claudeAiMcpEverConnected": ["claude.ai Example Mail", "claude.ai Example Chat", "claude.ai Example Canvas"],
        "projects": {str(PROJECT): entry, "/Users/example/Projects/other": {"disabledMcpServers": ["keep me"]}},
        **extra,
    }


def setup_home(tmp_path, write_claude_json, **kwargs):
    write_claude_json(tmp_path / ".claude.json", claude_json(**kwargs))
    return tmp_path


def disabled_in_file(home, project=PROJECT):
    return json.loads((home / ".claude.json").read_text())["projects"][str(project)]["disabledMcpServers"]


def act(name, action):
    return {"name": name, "action": action}
