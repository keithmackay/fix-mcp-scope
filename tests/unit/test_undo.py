# ABOUTME: Tests for undo_apply: reverting only the names a previous apply changed, from its recorded manifest.
# ABOUTME: Each test applies for real in a fake home first, then undoes, checking the file between.
import json

import pytest

import mcp_scope
from helpers import PROJECT, act, disabled_in_file, setup_home
from mcp_scope import UndoError, apply_plan, undo_apply

BACKUPS = ".claude/fix-mcp-scope-backups"


def test_undoing_a_disable_restores_the_file_exactly(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json, disabled=["claude.ai Example Canvas"])
    original = (home / ".claude.json").read_bytes()
    apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now="20261218T100000")

    report = undo_apply(home, PROJECT, now="20261218T110000")

    assert (home / ".claude.json").read_bytes() == original
    assert report["status"] == "undone"
    assert report["failures"] == []
    assert report["needs_reconnect"] is True
    assert report["session_commands"] == ["/mcp enable claude.ai Example Chat"]


def test_undoing_an_enable_puts_the_name_back(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json, disabled=["claude.ai Example Canvas", "claude.ai Example Chat"])
    apply_plan(home, PROJECT, [act("claude.ai Example Chat", "enable")], now="20261218T100000")

    report = undo_apply(home, PROJECT, now="20261218T110000")

    assert disabled_in_file(home) == ["claude.ai Example Canvas", "claude.ai Example Chat"]
    assert report["session_commands"] == ["/mcp disable claude.ai Example Chat"]


def test_undo_leaves_changes_made_since_the_apply_alone(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now="20261218T100000")
    data = json.loads((home / ".claude.json").read_text())
    data["numStartups"] = 99
    data["projects"][str(PROJECT)]["disabledMcpServers"].append("claude.ai Example Canvas")
    write_claude_json(home / ".claude.json", data)

    undo_apply(home, PROJECT, now="20261218T110000")

    after = json.loads((home / ".claude.json").read_text())
    assert after["numStartups"] == 99
    assert after["projects"][str(PROJECT)]["disabledMcpServers"] == ["claude.ai Example Canvas"]


def test_undo_reverts_the_latest_apply_and_the_next_undo_reverts_the_one_before(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now="20261218T100000")
    apply_plan(home, PROJECT, [act("claude.ai Example Mail", "disable")], now="20261218T101000")

    undo_apply(home, PROJECT, now="20261218T110000")
    assert disabled_in_file(home) == ["claude.ai Example Chat"]

    undo_apply(home, PROJECT, now="20261218T111000")
    assert disabled_in_file(home) == []


def test_an_apply_that_has_been_undone_is_marked_and_not_picked_again(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now="20261218T100000")
    undo_apply(home, PROJECT, now="20261218T110000")

    manifest = json.loads((home / BACKUPS / "20261218T100000" / "manifest.json").read_text())
    assert manifest["undone"] == "20261218T110000"
    with pytest.raises(UndoError, match="no apply backup found"):
        undo_apply(home, PROJECT, now="20261218T120000")


def test_a_named_backup_can_be_undone_even_if_it_is_not_the_latest(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now="20261218T100000")
    apply_plan(home, PROJECT, [act("claude.ai Example Mail", "disable")], now="20261218T101000")

    undo_apply(home, PROJECT, backup="20261218T100000", now="20261218T110000")

    assert disabled_in_file(home) == ["claude.ai Example Mail"]


def test_undo_takes_its_own_backup_which_is_never_chosen_as_an_apply_to_undo(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now="20261218T100000")
    before_undo = (home / ".claude.json").read_bytes()

    undo_apply(home, PROJECT, now="20261218T110000")

    undo_backup = home / BACKUPS / "20261218T110000"
    assert (undo_backup / "claude.json").read_bytes() == before_undo
    assert json.loads((undo_backup / "manifest.json").read_text())["kind"] == "undo"
    with pytest.raises(UndoError, match="no apply backup found"):
        undo_apply(home, PROJECT, now="20261218T120000")


def test_nothing_to_undo_is_an_error(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)

    with pytest.raises(UndoError, match="no apply backup found"):
        undo_apply(home, PROJECT)


def test_backups_for_other_projects_and_spike_copies_are_ignored(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now="20261218T100000")
    other = home / BACKUPS / "20261218T105000"
    other.mkdir()
    (other / "manifest.json").write_text(json.dumps({"kind": "apply", "project": "/somewhere/else", "changes": []}))
    (home / BACKUPS / "spike-20261218T109000").mkdir()

    undo_apply(home, PROJECT, now="20261218T110000")

    assert disabled_in_file(home) == []


def test_a_named_backup_for_another_project_or_that_does_not_exist_is_refused(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    other = home / BACKUPS / "20261218T105000"
    other.mkdir(parents=True)
    (other / "manifest.json").write_text(json.dumps({"kind": "apply", "project": "/somewhere/else", "changes": []}))

    with pytest.raises(UndoError, match="belongs to /somewhere/else"):
        undo_apply(home, PROJECT, backup="20261218T105000")
    with pytest.raises(UndoError, match="no backup named nope"):
        undo_apply(home, PROJECT, backup="nope")


def test_membership_failures_name_anything_not_in_the_expected_state():
    reverse = [
        {"name": "a", "action": "disable", "was_disabled": False},
        {"name": "b", "action": "enable", "was_disabled": True},
    ]

    assert mcp_scope._membership_failures(["a"], reverse) == []
    assert mcp_scope._membership_failures([], reverse) == ["a: expected disabled but found enabled"]
    assert mcp_scope._membership_failures(["a", "b"], reverse) == ["b: expected enabled but found disabled"]


def test_undo_for_a_project_whose_entry_has_gone_is_refused(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now="20261218T100000")
    data = json.loads((home / ".claude.json").read_text())
    del data["projects"][str(PROJECT)]
    write_claude_json(home / ".claude.json", data)

    with pytest.raises(mcp_scope.ConfigError, match=f"no entry for {PROJECT}"):
        undo_apply(home, PROJECT, now="20261218T110000")


def test_an_undo_that_fails_verification_is_reported_and_the_apply_stays_undoable(tmp_path, write_claude_json, monkeypatch):
    home = setup_home(tmp_path, write_claude_json)
    apply_plan(home, PROJECT, [act("claude.ai Example Chat", "disable")], now="20261218T100000")
    monkeypatch.setattr(mcp_scope, "_membership_failures", lambda disabled, reverse: ["forced failure"])

    report = undo_apply(home, PROJECT, now="20261218T110000")

    assert report["status"] == "FAILED"
    assert report["failures"] == ["forced failure"]
    manifest = json.loads((home / BACKUPS / "20261218T100000" / "manifest.json").read_text())
    assert "undone" not in manifest
