# ABOUTME: Builders for synthetic session-transcript files and records shared by the tests.
# ABOUTME: Record shapes mirror what Claude Code writes to ~/.claude/projects/<project>/*.jsonl.
import json
import os


def user_record(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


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
