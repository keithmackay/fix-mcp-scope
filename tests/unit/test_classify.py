# ABOUTME: Tests for classify_inventory: turning signals into ENABLE_PROJECT / ASK / REPORT_ONLY per server.
# ABOUTME: Builds fake homes and projects in tmp_path; precedence is proven by removing the stronger signal.
import copy
from pathlib import Path

import pytest

from helpers import tool_call_record, write_transcript
from mcp_scope import ConfigError, classify_inventory

PROJECT_PATH = Path("/Users/example/Projects/demo")
TRANSCRIPT_DIR = "-Users-example-Projects-demo"


def server(name, source="connector", manageable=True):
    return {"name": name, "source": source, "manageable": manageable, "disabled_for_project": False}


def inventory(*servers):
    return {"project": str(PROJECT_PATH), "servers": list(servers), "warnings": ["earlier"]}


def classified(result, name):
    return next(s for s in result["servers"] if s["name"] == name)


def record_use(home, tool_name, timestamp="2026-12-10T12:00:00.000Z"):
    write_transcript(
        home / ".claude" / "projects" / TRANSCRIPT_DIR / "s.jsonl", [tool_call_record(tool_name, timestamp)]
    )


def re_encoded(path):
    return "".join(character if character.isalnum() else "-" for character in str(path))


def test_a_server_on_the_always_enabled_list_is_enabled(tmp_path, write_json):
    write_json(tmp_path / ".claude" / "fix-mcp-scope.json", {"always_enabled": ["claude.ai Slack"]})

    result = classify_inventory(inventory(server("claude.ai Slack")), tmp_path, PROJECT_PATH)

    slack = classified(result, "claude.ai Slack")
    assert (slack["decision"], slack["reason"]) == ("ENABLE_PROJECT", "on always-enabled list")


def test_a_server_used_in_past_sessions_is_enabled_and_the_last_used_date_is_shown(tmp_path):
    record_use(tmp_path, "mcp__claude_ai_Example_Mail__reply", "2026-09-14T08:00:00.000Z")

    result = classify_inventory(inventory(server("claude.ai Example Mail")), tmp_path, PROJECT_PATH)

    mail = classified(result, "claude.ai Example Mail")
    assert (mail["decision"], mail["reason"]) == ("ENABLE_PROJECT", "actively used in the past (last used 2026-09-14)")


def test_use_without_a_known_date_is_still_use(tmp_path):
    undated = tool_call_record("mcp__claude_ai_Example_Mail__reply")
    del undated["timestamp"]
    write_transcript(tmp_path / ".claude" / "projects" / TRANSCRIPT_DIR / "s.jsonl", [undated])

    result = classify_inventory(inventory(server("claude.ai Example Mail")), tmp_path, PROJECT_PATH)

    assert classified(result, "claude.ai Example Mail")["reason"] == "actively used in the past"


def test_use_of_one_server_does_not_enable_a_server_with_a_longer_name(tmp_path):
    record_use(tmp_path, "mcp__claude_ai_Example_Mail__reply")

    result = classify_inventory(
        inventory(server("claude.ai Example Mail"), server("claude.ai Example Mail 1a2b3c4d")), tmp_path, PROJECT_PATH
    )

    assert classified(result, "claude.ai Example Mail")["decision"] == "ENABLE_PROJECT"
    assert classified(result, "claude.ai Example Mail 1a2b3c4d")["decision"] == "ASK"


def test_a_server_matching_the_projects_stack_is_enabled(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "vercel.json").write_text("{}")

    result = classify_inventory(inventory(server("claude.ai Vercel")), tmp_path / "home", project)

    vercel = classified(result, "claude.ai Vercel")
    assert (vercel["decision"], vercel["reason"]) == ("ENABLE_PROJECT", "tech included in stack")


def test_allowlist_beats_transcript_use_which_beats_stack(tmp_path, write_json):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "vercel.json").write_text("{}")
    name = "claude.ai Vercel"
    transcript_dir = tmp_path / ".claude" / "projects" / re_encoded(project)
    write_transcript(transcript_dir / "s.jsonl", [tool_call_record("mcp__claude_ai_Vercel__list_projects")])
    write_json(tmp_path / ".claude" / "fix-mcp-scope.json", {"always_enabled": [name]})

    with_everything = classify_inventory(inventory(server(name)), tmp_path, project)
    (tmp_path / ".claude" / "fix-mcp-scope.json").unlink()
    without_allowlist = classify_inventory(inventory(server(name)), tmp_path, project)
    (transcript_dir / "s.jsonl").unlink()
    stack_only = classify_inventory(inventory(server(name)), tmp_path, project)

    assert classified(with_everything, name)["reason"] == "on always-enabled list"
    assert classified(without_allowlist, name)["reason"].startswith("actively used in the past")
    assert classified(stack_only, name)["reason"] == "tech included in stack"


def test_a_docs_mention_alone_adds_a_hint_but_does_not_enable(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "README.md").write_text("Examples: Slack, Gmail.")

    result = classify_inventory(inventory(server("claude.ai Slack")), tmp_path / "home", project)

    slack = classified(result, "claude.ai Slack")
    assert (slack["decision"], slack["reason"], slack["hints"]) == ("ASK", None, ["referenced in project docs"])


def test_the_docs_hint_stays_on_servers_that_are_enabled_by_another_signal(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "README.md").write_text("We use Vercel.")
    (project / "vercel.json").write_text("{}")

    result = classify_inventory(inventory(server("claude.ai Vercel")), tmp_path / "home", project)

    vercel = classified(result, "claude.ai Vercel")
    assert (vercel["decision"], vercel["hints"]) == ("ENABLE_PROJECT", ["referenced in project docs"])


def test_a_server_with_no_signal_goes_to_the_ask_list_with_no_hints(tmp_path):
    result = classify_inventory(inventory(server("claude.ai Canva")), tmp_path, PROJECT_PATH)

    canva = classified(result, "claude.ai Canva")
    assert (canva["decision"], canva["reason"], canva["hints"]) == ("ASK", None, [])


def test_a_server_this_skill_cannot_change_is_report_only_even_if_used(tmp_path):
    record_use(tmp_path, "mcp__claude-in-chrome__navigate")

    result = classify_inventory(
        inventory(server("claude-in-chrome", source="chrome", manageable=False)), tmp_path, PROJECT_PATH
    )

    chrome = classified(result, "claude-in-chrome")
    assert (chrome["decision"], chrome["reason"]) == ("REPORT_ONLY", "cannot be changed by this skill")


def test_existing_fields_and_warnings_are_kept_and_the_input_is_not_modified(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()
    (project / "package.json").write_text("{not json")
    original = inventory(server("claude.ai Canva"))
    snapshot = copy.deepcopy(original)

    result = classify_inventory(original, tmp_path / "home", project)

    assert classified(result, "claude.ai Canva")["disabled_for_project"] is False
    assert result["warnings"][0] == "earlier"
    assert result["warnings"][1].startswith("could not read package.json for stack detection")
    assert original == snapshot


def test_a_malformed_allowlist_stops_classification(tmp_path):
    config = tmp_path / ".claude" / "fix-mcp-scope.json"
    config.parent.mkdir(parents=True)
    config.write_text("{not json")

    with pytest.raises(ConfigError, match=str(config)):
        classify_inventory(inventory(server("claude.ai Canva")), tmp_path, PROJECT_PATH)
