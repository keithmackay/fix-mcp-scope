# ABOUTME: Tests for server discovery in mcp_scope: what servers exist and their state for one project.
# ABOUTME: Runs against synthetic fake homes (fixtures/home or tmp_path), never the real ~/.claude*.
from mcp_scope import discover


def test_empty_home_gives_empty_inventory(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()

    result = discover(home=tmp_path, project=project)

    assert result == {"project": str(project), "servers": [], "warnings": []}
