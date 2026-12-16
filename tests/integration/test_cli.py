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
