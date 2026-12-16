# ABOUTME: Tests for server discovery in mcp_scope: what servers exist and their state for one project.
# ABOUTME: Runs against synthetic fake homes (fixtures/home or tmp_path), never the real ~/.claude*.
from pathlib import Path

from mcp_scope import discover


def test_empty_home_gives_empty_inventory(tmp_path):
    project = tmp_path / "proj"
    project.mkdir()

    result = discover(home=tmp_path, project=project)

    assert result == {"project": str(project), "servers": [], "warnings": []}


def servers_of(result, source):
    return [s for s in result["servers"] if s["source"] == source]


def by_name(result, name):
    return next(s for s in result["servers"] if s["name"] == name)


def test_local_scope_server_is_found_in_the_project_entry(fixture_home):
    result = discover(home=fixture_home, project=Path("/Users/example/Projects/demo"))

    assert servers_of(result, "configured") == [
        {
            "name": "playwright",
            "source": "configured",
            "defined_in": "local",
            "plugin": None,
            "disabled_for_project": False,
            "manageable": True,
            "live": None,
        }
    ]


def test_project_entry_is_matched_ignoring_path_case(fixture_home):
    result = discover(home=fixture_home, project=Path("/Users/Example/Projects/DEMO"))

    assert [s["name"] for s in servers_of(result, "configured")] == ["playwright"]


def test_user_scope_server_comes_from_top_level_mcp_servers(tmp_path, write_json):
    write_json(tmp_path / ".claude.json", {"mcpServers": {"notes": {"type": "stdio", "command": "notes-mcp"}}})

    result = discover(home=tmp_path, project=tmp_path / "proj")

    assert by_name(result, "notes")["defined_in"] == "user"


def test_project_scope_server_comes_from_mcp_json_in_the_project(tmp_path, write_json):
    project = tmp_path / "proj"
    write_json(project / ".mcp.json", {"mcpServers": {"shared": {"type": "http", "url": "https://example.com/mcp"}}})

    result = discover(home=tmp_path, project=project)

    assert by_name(result, "shared")["defined_in"] == "project"


def test_server_listed_in_disabled_mcp_servers_is_disabled_for_the_project(tmp_path, write_json):
    project = tmp_path / "proj"
    write_json(
        tmp_path / ".claude.json",
        {
            "projects": {
                str(project): {
                    "mcpServers": {"playwright": {"type": "stdio", "command": "npx"}},
                    "disabledMcpServers": ["playwright"],
                }
            }
        },
    )

    result = discover(home=tmp_path, project=project)

    assert by_name(result, "playwright")["disabled_for_project"] is True


def test_mcp_json_server_listed_in_disabled_mcpjson_servers_is_disabled(tmp_path, write_json):
    project = tmp_path / "proj"
    write_json(project / ".mcp.json", {"mcpServers": {"shared": {"type": "http", "url": "https://example.com/mcp"}}})
    write_json(project / ".claude" / "settings.local.json", {"disabledMcpjsonServers": ["shared"]})

    result = discover(home=tmp_path, project=project)

    assert by_name(result, "shared")["disabled_for_project"] is True


def test_server_defined_in_two_scopes_is_reported_once_at_the_highest_scope(tmp_path, write_json):
    project = tmp_path / "proj"
    write_json(
        tmp_path / ".claude.json",
        {
            "mcpServers": {"dup": {"type": "stdio", "command": "user-dup"}},
            "projects": {str(project): {"mcpServers": {"dup": {"type": "stdio", "command": "local-dup"}}}},
        },
    )

    result = discover(home=tmp_path, project=project)

    assert [s["defined_in"] for s in result["servers"] if s["name"] == "dup"] == ["local"]
    assert result["warnings"] == ["dup is defined in local and user scope; local takes precedence"]
