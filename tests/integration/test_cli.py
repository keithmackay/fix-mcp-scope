# ABOUTME: End-to-end tests that run mcp_scope.py as a subprocess, the way the skill invokes it.
# ABOUTME: Uses fake homes only; HOME is pointed at tmp_path so the real ~/.claude* is never read.
import json
import os
import subprocess
import sys
from pathlib import Path

import mcp_scope
from helpers import PROJECT, act, disabled_in_file, setup_home, tool_call_record, user_record, write_transcript
from mcp_scope import discover

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "fix-mcp-scope" / "scripts" / "mcp_scope.py"


def run_cli(*args, cwd=None, home=None):
    env = {"PATH": "/usr/bin:/bin"}
    if home:
        env["HOME"] = str(home)
    env.update({key: value for key, value in os.environ.items() if key.startswith(("COVERAGE", "COV_CORE"))})
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, cwd=cwd, env=env
    )


def test_discover_prints_the_inventory_as_json(fixture_home):
    project = Path("/Users/example/Projects/demo")

    completed = run_cli("discover", "--home", str(fixture_home), "--project", str(project))

    assert completed.returncode == 0
    assert completed.stderr == ""
    assert json.loads(completed.stdout) == discover(home=fixture_home, project=project)


def test_discover_defaults_to_the_current_directory_and_the_home_environment(tmp_path, write_json):
    project = tmp_path / "proj"
    project.mkdir()
    write_json(tmp_path / ".claude.json", {"mcpServers": {"notes": {"type": "stdio", "command": "notes-mcp"}}})

    completed = run_cli("discover", cwd=project, home=tmp_path)

    inventory = json.loads(completed.stdout)
    assert inventory["project"] == str(project.resolve())
    assert [s["name"] for s in inventory["servers"]] == ["notes"]


def test_discover_exits_with_status_2_and_names_the_file_when_config_is_malformed(tmp_path):
    (tmp_path / ".claude.json").write_text("{not json")

    completed = run_cli("discover", "--home", str(tmp_path), "--project", str(tmp_path / "proj"))

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert completed.stderr.startswith("error: ")
    assert str(tmp_path / ".claude.json") in completed.stderr


def write_context_transcript(home, project_dir_name, text):
    transcript = home / ".claude" / "projects" / project_dir_name / "session.jsonl"
    transcript.parent.mkdir(parents=True)
    transcript.write_text(json.dumps({"type": "user", "message": {"role": "user", "content": text}}) + "\n")


def test_latest_context_prints_the_most_recent_output_for_the_project(tmp_path, context_sample):
    write_context_transcript(tmp_path, "-Users-example-Projects-demo", context_sample)

    completed = run_cli("latest-context", "--home", str(tmp_path), "--project", "/Users/example/Projects/demo")

    assert completed.returncode == 0
    assert completed.stderr == ""
    assert completed.stdout == context_sample


def test_latest_context_exits_with_status_3_and_says_to_run_context_when_none_exists(tmp_path):
    completed = run_cli("latest-context", "--home", str(tmp_path), "--project", "/Users/example/Projects/demo")

    assert completed.returncode == 3
    assert completed.stdout == ""
    assert completed.stderr.startswith("error: ")
    assert "run /context" in completed.stderr


def measure_home(tmp_path, write_json):
    write_json(tmp_path / ".claude.json", {"claudeAiMcpEverConnected": ["claude.ai Example Mail"]})
    return tmp_path


def measured_names(output):
    return {server["name"]: server for server in json.loads(output)["servers"]}


def test_measure_reads_context_from_the_transcript_and_records_costs(tmp_path, write_json, context_sample):
    home = measure_home(tmp_path, write_json)
    write_context_transcript(home, "-Users-example-Projects-demo", context_sample)

    completed = run_cli(
        "measure", "--home", str(home), "--project", "/Users/example/Projects/demo", "--today", "2026-12-16"
    )

    assert completed.returncode == 0
    result = json.loads(completed.stdout)
    assert result["context"] == "transcript"
    assert measured_names(completed.stdout)["claude.ai Example Mail"]["display"] == "5K"
    assert (home / ".claude" / "fix-mcp-scope-costs.json").exists()


def test_measure_can_read_pasted_context_from_a_file(tmp_path, write_json, context_sample):
    home = measure_home(tmp_path, write_json)
    pasted = tmp_path / "pasted.txt"
    pasted.write_text(context_sample)

    completed = run_cli(
        "measure",
        "--home", str(home),
        "--project", "/Users/example/Projects/demo",
        "--context-file", str(pasted),
        "--today", "2026-12-16",
    )

    assert json.loads(completed.stdout)["context"] == "file"
    assert measured_names(completed.stdout)["claude.ai Example Mail"]["display"] == "5K"


def test_measure_without_any_context_output_warns_and_uses_last_known_costs(tmp_path, write_json):
    home = measure_home(tmp_path, write_json)

    completed = run_cli(
        "measure", "--home", str(home), "--project", "/Users/example/Projects/demo", "--today", "2026-12-16"
    )

    assert completed.returncode == 0
    result = json.loads(completed.stdout)
    assert result["context"] == "none"
    assert any("no /context output available" in warning for warning in result["warnings"])
    assert measured_names(completed.stdout)["claude.ai Example Mail"]["display"] == "?K"
    assert not (home / ".claude" / "fix-mcp-scope-costs.json").exists()


def test_measure_exits_with_status_2_when_the_context_file_cannot_be_read(tmp_path, write_json):
    home = measure_home(tmp_path, write_json)
    missing = tmp_path / "missing.txt"

    completed = run_cli(
        "measure", "--home", str(home), "--project", "/Users/example/Projects/demo", "--context-file", str(missing)
    )

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert str(missing) in completed.stderr


def test_classify_gives_each_server_a_decision_a_reason_and_a_cost(tmp_path, write_json, context_sample):
    write_json(
        tmp_path / ".claude.json",
        {"claudeAiMcpEverConnected": ["claude.ai Example Mail", "claude.ai Example Chat"]},
    )
    write_transcript(
        tmp_path / ".claude" / "projects" / "-Users-example-Projects-demo" / "session.jsonl",
        [tool_call_record("mcp__claude_ai_Example_Mail__reply", "2026-12-10T09:00:00.000Z"), user_record(context_sample)],
    )

    completed = run_cli(
        "classify", "--home", str(tmp_path), "--project", "/Users/example/Projects/demo", "--today", "2026-12-16"
    )

    assert completed.returncode == 0
    result = json.loads(completed.stdout)
    servers = {server["name"]: server for server in result["servers"]}
    assert result["context"] == "transcript"
    assert servers["claude.ai Example Mail"]["decision"] == "ENABLE_PROJECT"
    assert servers["claude.ai Example Mail"]["reason"] == "actively used in the past (last used 2026-12-10)"
    assert servers["claude.ai Example Mail"]["display"] == "5K"
    assert servers["claude.ai Example Chat"]["decision"] == "ASK"
    assert servers["claude.ai Example Chat"]["display"] == "5K"


def test_classify_exits_with_status_2_and_names_a_malformed_allowlist(tmp_path):
    allowlist = tmp_path / ".claude" / "fix-mcp-scope.json"
    allowlist.parent.mkdir(parents=True)
    allowlist.write_text("{not json")

    completed = run_cli("classify", "--home", str(tmp_path), "--project", "/Users/example/Projects/demo")

    assert completed.returncode == 2
    assert completed.stdout == ""
    assert str(allowlist) in completed.stderr


def write_plan(tmp_path, *actions):
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"actions": list(actions)}))
    return plan


def test_apply_with_dry_run_reports_the_change_and_leaves_the_file_alone(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    original = (home / ".claude.json").read_bytes()
    plan = write_plan(tmp_path, act("claude.ai Example Chat", "disable"))

    completed = run_cli("apply", "--home", str(home), "--project", str(PROJECT), "--plan", str(plan), "--dry-run")

    assert completed.returncode == 0
    report = json.loads(completed.stdout)
    assert report["status"] == "dry-run"
    assert report["key_change"]["to"] == ["claude.ai Example Chat"]
    assert (home / ".claude.json").read_bytes() == original


def test_apply_then_undo_restores_the_file_byte_for_byte(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    original = (home / ".claude.json").read_bytes()
    plan = write_plan(tmp_path, act("claude.ai Example Chat", "disable"))

    applied = run_cli("apply", "--home", str(home), "--project", str(PROJECT), "--plan", str(plan))
    assert applied.returncode == 0
    assert json.loads(applied.stdout)["status"] == "applied"
    assert disabled_in_file(home) == ["claude.ai Example Chat"]

    undone = run_cli("undo", "--home", str(home), "--project", str(PROJECT))

    assert undone.returncode == 0
    assert json.loads(undone.stdout)["status"] == "undone"
    assert (home / ".claude.json").read_bytes() == original


def test_apply_with_an_invalid_plan_exits_with_status_4_and_changes_nothing(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    original = (home / ".claude.json").read_bytes()
    plan = write_plan(tmp_path, act("claude.ai Nope", "disable"))

    completed = run_cli("apply", "--home", str(home), "--project", str(PROJECT), "--plan", str(plan))

    assert completed.returncode == 4
    assert completed.stdout == ""
    assert "claude.ai Nope is not a known server" in completed.stderr
    assert (home / ".claude.json").read_bytes() == original


def test_apply_with_a_plan_of_the_wrong_shape_exits_with_status_4(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    plan = tmp_path / "plan.json"
    plan.write_text(json.dumps({"actions": [{"name": "x"}]}))

    completed = run_cli("apply", "--home", str(home), "--project", str(PROJECT), "--plan", str(plan))

    assert completed.returncode == 4
    assert str(plan) in completed.stderr


def test_apply_with_a_missing_plan_file_exits_with_status_2(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)
    missing = tmp_path / "missing.json"

    completed = run_cli("apply", "--home", str(home), "--project", str(PROJECT), "--plan", str(missing))

    assert completed.returncode == 2
    assert str(missing) in completed.stderr


def test_undo_with_nothing_to_undo_exits_with_status_4(tmp_path, write_claude_json):
    home = setup_home(tmp_path, write_claude_json)

    completed = run_cli("undo", "--home", str(home), "--project", str(PROJECT))

    assert completed.returncode == 4
    assert "no apply backup found" in completed.stderr


def test_a_failed_verification_exits_with_status_5_but_still_prints_the_report(tmp_path, capsys, monkeypatch):
    report = {"status": "FAILED", "failures": ["x: expected disabled but found enabled"]}
    monkeypatch.setattr(mcp_scope, "apply_plan", lambda *args, **kwargs: report)
    plan = write_plan(tmp_path, act("x", "disable"))

    status = mcp_scope.main(["apply", "--home", str(tmp_path), "--project", str(PROJECT), "--plan", str(plan)])

    assert status == 5
    assert json.loads(capsys.readouterr().out) == report


def test_measure_reports_when_the_context_it_used_was_recorded(tmp_path, write_json, context_sample):
    home = measure_home(tmp_path, write_json)
    write_transcript(
        home / ".claude" / "projects" / "-Users-example-Projects-demo" / "s.jsonl",
        [user_record(context_sample, "2026-12-18T13:04:11.123Z")],
    )

    completed = run_cli("measure", "--home", str(home), "--project", "/Users/example/Projects/demo")

    assert json.loads(completed.stdout)["context_recorded"] == "2026-12-18T13:04:11.123Z"


def test_measure_has_no_recorded_time_for_pasted_or_missing_context(tmp_path, write_json, context_sample):
    home = measure_home(tmp_path, write_json)
    pasted = tmp_path / "pasted.txt"
    pasted.write_text(context_sample)

    from_file = run_cli(
        "measure", "--home", str(home), "--project", "/Users/example/Projects/demo", "--context-file", str(pasted)
    )
    from_nothing = run_cli("measure", "--home", str(home), "--project", "/Users/example/Projects/demo")

    assert json.loads(from_file.stdout)["context_recorded"] is None
    assert json.loads(from_nothing.stdout)["context_recorded"] is None


def test_version_prints_the_name_and_the_version_in_the_skill_manifest():
    manifest = json.loads((SCRIPT.parent.parent / ".claude-plugin" / "plugin.json").read_text())

    completed = run_cli("--version")

    assert completed.returncode == 0
    assert completed.stdout == f"fix-mcp-scope v{manifest['version']}\n"
    assert completed.stderr == ""


def test_help_lists_the_commands_examples_and_every_exit_status():
    completed = run_cli("--help")

    assert completed.returncode == 0
    for command in ("discover", "latest-context", "measure", "classify", "apply", "undo"):
        assert command in completed.stdout
    assert "examples:" in completed.stdout
    assert "mcp_scope.py apply --plan plan.json --dry-run" in completed.stdout
    for status in ("0  ", "2  ", "3  ", "4  ", "5  "):
        assert f"\n  {status}" in completed.stdout
