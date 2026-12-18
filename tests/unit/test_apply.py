# ABOUTME: Tests for apply_plan: backup, atomic key-level write of disabledMcpServers, and read-back verification.
# ABOUTME: Runs against a fake ~/.claude.json in tmp_path in the exact format Claude Code writes.
import hashlib
import json
from pathlib import Path

import pytest

import mcp_scope
from mcp_scope import ConfigError, PlanError, apply_plan

PROJECT = Path("/Users/example/Projects/demo")
NOW = "20261218T120000000000"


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


def test_disabling_a_server_adds_it_to_the_projects_disabled_list(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json, disabled=["claude.ai Example Canvas"])

    report = apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now=NOW)

    assert disabled_in_file(home) == ["claude.ai Example Canvas", "claude.ai Example Chat"]
    assert report["status"] == "applied"
    assert report["failures"] == []
    assert report["needs_reconnect"] is True
    assert report["session_commands"] == ["/mcp disable claude.ai Example Chat"]


def test_enabling_a_server_removes_it_and_keeps_the_others(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json, disabled=["claude.ai Example Canvas", "claude.ai Example Chat"])

    apply_plan(home, PROJECT, [act("claude.ai Example Chat", "enable")], now=NOW)

    assert disabled_in_file(home) == ["claude.ai Example Canvas"]


def test_only_the_projects_disabled_list_changes_in_the_file(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    before = json.loads((home / ".claude.json").read_text())

    apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now=NOW)

    after = json.loads((home / ".claude.json").read_text())
    before["projects"][str(PROJECT)]["disabledMcpServers"] = ["claude.ai Example Chat"]
    assert after == before
    assert (home / ".claude.json").read_text() == json.dumps(after, indent=2, ensure_ascii=False)


def test_the_files_permissions_are_preserved(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)

    apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now=NOW)

    assert (home / ".claude.json").stat().st_mode & 0o777 == 0o600


def test_a_full_byte_identical_backup_and_a_manifest_exist_before_the_write(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    original = (home / ".claude.json").read_bytes()

    report = apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now=NOW)

    backup = home / ".claude" / "fix-mcp-scope-backups" / NOW
    assert report["backup"] == str(backup)
    assert (backup / "claude.json").read_bytes() == original
    assert (backup / "claude.json").stat().st_mode & 0o777 == 0o600
    manifest = json.loads((backup / "manifest.json").read_text())
    assert manifest["project"] == str(PROJECT)
    assert manifest["file"] == str(home / ".claude.json")
    assert manifest["sha256_before"] == hashlib.sha256(original).hexdigest()
    assert manifest["changes"] == [{"name": "claude.ai Example Chat", "action": "disable", "was_disabled": False}]


def test_a_dry_run_reports_the_exact_key_change_and_writes_nothing(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    original = (home / ".claude.json").read_bytes()

    report = apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], dry_run=True, now=NOW)

    assert report["status"] == "dry-run"
    assert report["key_change"] == {
        "file": str(home / ".claude.json"),
        "key": f'projects["{PROJECT}"].disabledMcpServers',
        "from": [],
        "to": ["claude.ai Example Chat"],
    }
    assert report["needs_reconnect"] is False
    assert (home / ".claude.json").read_bytes() == original
    assert not (home / ".claude" / "fix-mcp-scope-backups").exists()


def test_a_plan_with_nothing_to_change_writes_and_backs_up_nothing(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json, disabled=["claude.ai Example Chat"])
    original = (home / ".claude.json").read_bytes()

    report = apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now=NOW)

    assert report["status"] == "nothing-to-do"
    assert report["noops"][0]["reason"] == "already disabled"
    assert (home / ".claude.json").read_bytes() == original
    assert not (home / ".claude" / "fix-mcp-scope-backups").exists()


def test_handoff_only_plans_write_nothing_and_report_the_commands(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)

    report = apply_plan(home, PROJECT, [act("claude.ai Example Chat", "remove")], now=NOW)

    assert report["status"] == "nothing-to-do"
    assert report["handoff"][0]["name"] == "claude.ai Example Chat"
    assert not (home / ".claude" / "fix-mcp-scope-backups").exists()


def test_an_invalid_plan_stops_before_anything_is_written(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    original = (home / ".claude.json").read_bytes()

    with pytest.raises(PlanError):
        apply_plan(home, PROJECT, [act("claude.ai Nope", "disable")], now=NOW)

    assert (home / ".claude.json").read_bytes() == original
    assert not (home / ".claude" / "fix-mcp-scope-backups").exists()


def test_a_file_not_in_the_format_claude_code_writes_is_never_rewritten(tmp_path):
    (tmp_path / ".claude.json").write_text(json.dumps(claude_json()))
    original = (tmp_path / ".claude.json").read_bytes()

    with pytest.raises(ConfigError, match="not in the format Claude Code writes"):
        apply_plan(tmp_path, PROJECT, [act("claude.ai Example Chat", "disable")], now=NOW)

    assert (tmp_path / ".claude.json").read_bytes() == original
    assert not (tmp_path / ".claude" / "fix-mcp-scope-backups").exists()


def test_a_project_with_no_entry_is_refused_rather_than_created(tmp_path, write_claude_json):
    write_claude_json(tmp_path / ".claude.json", {"claudeAiMcpEverConnected": ["claude.ai Example Chat"], "projects": {}})

    with pytest.raises(ConfigError, match=f"no entry for {PROJECT}"):
        apply_plan(tmp_path, PROJECT, [act("claude.ai Example Chat", "disable")], now=NOW)


def test_the_existing_spelling_of_the_project_path_is_the_one_that_is_written(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)

    apply_plan(home, Path("/Users/Example/Projects/DEMO"), [act("claude.ai Example Chat", "disable")], now=NOW)

    data = json.loads((home / ".claude.json").read_text())
    assert list(data["projects"]) == [str(PROJECT), "/Users/example/Projects/other"]
    assert data["projects"][str(PROJECT)]["disabledMcpServers"] == ["claude.ai Example Chat"]


def test_no_temporary_files_are_left_behind(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)

    apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now=NOW)

    assert sorted(path.name for path in home.iterdir()) == [".claude", ".claude.json"]


def test_a_change_that_does_not_show_up_on_read_back_is_reported_as_failed(tmp_path, write_claude_json, monkeypatch):
    home = setup_home(tmp_path, write_claude_json)
    stale = mcp_scope.discover(home, PROJECT)
    calls = []

    def discover_returning_stale_data(home_arg, project_arg):
        calls.append(1)
        return stale

    monkeypatch.setattr(mcp_scope, "discover", discover_returning_stale_data)

    report = apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now=NOW)

    assert len(calls) == 2
    assert report["status"] == "FAILED"
    assert report["failures"] == ["claude.ai Example Chat: expected disabled but found enabled"]


def test_the_file_is_not_replaced_if_it_changed_after_it_was_read(tmp_path):
    target = tmp_path / ".claude.json"
    target.write_bytes(b"original")

    def another_writer_changes_the_file():
        target.write_bytes(b"changed by Claude Code")

    with pytest.raises(ConfigError, match="changed while it was being updated"):
        mcp_scope._replace_if_unchanged(
            target, b"original", b"ours", before_replace=another_writer_changes_the_file
        )

    assert target.read_bytes() == b"changed by Claude Code"
    assert [path.name for path in tmp_path.iterdir()] == [".claude.json"]


def test_a_missing_config_file_is_reported_not_created(tmp_path):
    with pytest.raises(ConfigError, match="file not found"):
        mcp_scope._read_claude_json(tmp_path / ".claude.json")

    assert not (tmp_path / ".claude.json").exists()


def test_disabling_a_name_that_is_already_listed_does_not_duplicate_it():
    changes = [{"name": "a", "action": "disable", "was_disabled": False}]

    assert mcp_scope._with_changes(["a", "b"], changes) == ["a", "b"]
