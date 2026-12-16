# ABOUTME: End-to-end tests that run mcp_scope.py as a subprocess, the way the skill invokes it.
# ABOUTME: Uses fake homes only; HOME is pointed at tmp_path so the real ~/.claude* is never read.
import json
import subprocess
import sys
from pathlib import Path

from mcp_scope import discover

SCRIPT = Path(__file__).resolve().parents[2] / "skill" / "scripts" / "mcp_scope.py"


def run_cli(*args, cwd=None, home=None):
    env = {"PATH": "/usr/bin:/bin", "HOME": str(home)} if home else {"PATH": "/usr/bin:/bin"}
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
