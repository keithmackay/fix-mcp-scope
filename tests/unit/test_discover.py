# ABOUTME: Tests for server discovery in mcp_scope: what servers exist and their state for one project.
# ABOUTME: Runs against synthetic fake homes (fixtures/home or tmp_path), never the real ~/.claude*.
from pathlib import Path

import pytest

from mcp_scope import ConfigError, discover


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


def test_servers_of_other_projects_are_not_reported(fixture_home):
    result = discover(home=fixture_home, project=Path("/Users/example/Projects/unlisted"))

    assert servers_of(result, "configured") == []
    assert all(not s["disabled_for_project"] for s in result["servers"])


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


def test_enabled_plugin_server_is_named_after_plugin_and_server(fixture_home):
    result = discover(home=fixture_home, project=Path("/Users/example/Projects/fresh"))

    assert servers_of(result, "plugin") == [
        {
            "name": "plugin:acme:acme",
            "source": "plugin",
            "defined_in": None,
            "plugin": "acme@example-marketplace",
            "disabled_for_project": False,
            "manageable": True,
            "live": None,
        }
    ]


def test_plugin_disabled_in_enabled_plugins_contributes_no_servers(fixture_home):
    result = discover(home=fixture_home, project=Path("/Users/example/Projects/fresh"))

    assert "plugin:unused:ghost" not in [s["name"] for s in result["servers"]]


def test_plugin_server_listed_in_disabled_mcp_servers_is_disabled_for_the_project(fixture_home):
    result = discover(home=fixture_home, project=Path("/Users/example/Projects/demo"))

    assert by_name(result, "plugin:acme:acme")["disabled_for_project"] is True


def test_server_declared_in_both_mcp_json_and_manifest_is_listed_once(fixture_home):
    result = discover(home=fixture_home, project=Path("/Users/example/Projects/fresh"))

    assert [s["name"] for s in result["servers"]].count("plugin:acme:acme") == 1


def test_plugin_installed_outside_the_claude_plugins_directory_is_read_where_it_is(tmp_path, write_json):
    home = tmp_path / "home"
    plugin_dir = tmp_path / "custom-cache" / "far"
    write_json(home / ".claude" / "settings.json", {"enabledPlugins": {"far@mkt": True}})
    write_json(plugin_dir / ".mcp.json", {"mcpServers": {"srv": {"type": "http", "url": "https://example.com"}}})
    write_json(
        home / ".claude" / "plugins" / "installed_plugins.json",
        {"version": 2, "plugins": {"far@mkt": [{"scope": "user", "installPath": str(plugin_dir)}]}},
    )

    result = discover(home=home, project=tmp_path / "proj")

    assert [s["name"] for s in servers_of(result, "plugin")] == ["plugin:far:srv"]


def test_server_declared_only_in_the_plugin_manifest_is_found(tmp_path, write_json, install_plugin):
    write_json(tmp_path / ".claude" / "settings.json", {"enabledPlugins": {"solo@mkt": True}})
    install_plugin(tmp_path, "solo@mkt", manifest_servers={"inline": {"type": "http", "url": "https://example.com"}})

    result = discover(home=tmp_path, project=tmp_path / "proj")

    assert [s["name"] for s in servers_of(result, "plugin")] == ["plugin:solo:inline"]


def test_project_scoped_install_only_applies_to_its_own_project(tmp_path, write_json, install_plugin):
    write_json(tmp_path / ".claude" / "settings.json", {"enabledPlugins": {"scoped@mkt": True}})
    install_plugin(
        tmp_path,
        "scoped@mkt",
        mcp_json={"s": {"type": "http", "url": "https://example.com"}},
        scope="project",
        project_path=tmp_path / "a",
    )

    in_a = discover(home=tmp_path, project=tmp_path / "a")
    in_b = discover(home=tmp_path, project=tmp_path / "b")

    assert [s["name"] for s in servers_of(in_a, "plugin")] == ["plugin:scoped:s"]
    assert servers_of(in_b, "plugin") == []


def test_project_install_is_used_instead_of_user_install_for_that_project(tmp_path, write_json, install_plugin):
    write_json(tmp_path / ".claude" / "settings.json", {"enabledPlugins": {"both@mkt": True}})
    install_plugin(tmp_path, "both@mkt", version="1.0.0", mcp_json={"old": {"type": "http", "url": "https://example.com"}})
    install_plugin(
        tmp_path,
        "both@mkt",
        version="2.0.0",
        mcp_json={"new": {"type": "http", "url": "https://example.com"}},
        scope="project",
        project_path=tmp_path / "proj",
    )

    in_project = discover(home=tmp_path, project=tmp_path / "proj")
    elsewhere = discover(home=tmp_path, project=tmp_path / "other")

    assert [s["name"] for s in servers_of(in_project, "plugin")] == ["plugin:both:new"]
    assert [s["name"] for s in servers_of(elsewhere, "plugin")] == ["plugin:both:old"]


def test_every_connector_in_the_roster_is_listed_with_unknown_live_status(fixture_home):
    result = discover(home=fixture_home, project=Path("/Users/example/Projects/fresh"))

    assert servers_of(result, "connector") == [
        {
            "name": name,
            "source": "connector",
            "defined_in": None,
            "plugin": None,
            "disabled_for_project": False,
            "manageable": True,
            "live": None,
        }
        for name in ("claude.ai Example Canvas", "claude.ai Example Chat", "claude.ai Example Mail")
    ]


def test_connector_listed_in_disabled_mcp_servers_is_disabled_for_the_project(fixture_home):
    result = discover(home=fixture_home, project=Path("/Users/example/Projects/demo"))

    assert by_name(result, "claude.ai Example Canvas")["disabled_for_project"] is True
    assert by_name(result, "claude.ai Example Mail")["disabled_for_project"] is False


def test_chrome_extension_is_listed_as_report_only_when_installed(tmp_path, write_json):
    write_json(tmp_path / ".claude.json", {"cachedChromeExtensionInstalled": True})

    result = discover(home=tmp_path, project=tmp_path / "proj")

    assert servers_of(result, "chrome") == [
        {
            "name": "claude-in-chrome",
            "source": "chrome",
            "defined_in": None,
            "plugin": None,
            "disabled_for_project": False,
            "manageable": False,
            "live": None,
        }
    ]


def test_chrome_extension_listed_in_disabled_mcp_servers_is_disabled_for_the_project(tmp_path, write_json):
    project = tmp_path / "proj"
    write_json(
        tmp_path / ".claude.json",
        {
            "cachedChromeExtensionInstalled": True,
            "projects": {str(project): {"disabledMcpServers": ["claude-in-chrome"]}},
        },
    )

    result = discover(home=tmp_path, project=project)

    assert by_name(result, "claude-in-chrome")["disabled_for_project"] is True


def test_chrome_extension_is_not_listed_when_not_installed(tmp_path, write_json):
    write_json(tmp_path / ".claude.json", {"cachedChromeExtensionInstalled": False})

    result = discover(home=tmp_path, project=tmp_path / "proj")

    assert servers_of(result, "chrome") == []


def test_servers_are_ordered_by_source_then_name(tmp_path, write_json, install_plugin):
    write_json(
        tmp_path / ".claude.json",
        {
            "mcpServers": {"zeta": {"type": "stdio", "command": "z"}, "alpha": {"type": "stdio", "command": "a"}},
            "claudeAiMcpEverConnected": ["claude.ai Zed", "claude.ai Abe"],
            "cachedChromeExtensionInstalled": True,
        },
    )
    write_json(tmp_path / ".claude" / "settings.json", {"enabledPlugins": {"p@mkt": True}})
    install_plugin(tmp_path, "p@mkt", mcp_json={"srv": {"type": "http", "url": "https://example.com"}})

    result = discover(home=tmp_path, project=tmp_path / "proj")

    assert [s["name"] for s in result["servers"]] == [
        "alpha",
        "zeta",
        "plugin:p:srv",
        "claude.ai Abe",
        "claude.ai Zed",
        "claude-in-chrome",
    ]


def test_name_used_by_two_sources_is_reported_once_with_a_warning(tmp_path, write_json, install_plugin):
    project = tmp_path / "proj"
    write_json(project / ".mcp.json", {"mcpServers": {"plugin:p:srv": {"type": "http", "url": "https://example.com"}}})
    write_json(tmp_path / ".claude" / "settings.json", {"enabledPlugins": {"p@mkt": True}})
    install_plugin(tmp_path, "p@mkt", mcp_json={"srv": {"type": "http", "url": "https://example.com"}})

    result = discover(home=tmp_path, project=project)

    assert [(s["name"], s["source"]) for s in result["servers"]] == [("plugin:p:srv", "configured")]
    assert result["warnings"] == ["plugin:p:srv is used by both configured and plugin servers; keeping configured"]


CORE_CONFIG_FILES = [
    (".claude.json", "home"),
    (".claude/settings.json", "home"),
    (".claude/plugins/installed_plugins.json", "home"),
    (".mcp.json", "project"),
    (".claude/settings.json", "project"),
    (".claude/settings.local.json", "project"),
]


@pytest.mark.parametrize("relative_path, base", CORE_CONFIG_FILES)
def test_malformed_core_config_file_stops_discovery_and_names_the_file(tmp_path, relative_path, base):
    project = tmp_path / "proj"
    broken = (tmp_path if base == "home" else project) / relative_path
    broken.parent.mkdir(parents=True, exist_ok=True)
    broken.write_text("{not json")

    with pytest.raises(ConfigError, match=str(broken)):
        discover(home=tmp_path, project=project)


def test_core_config_file_that_is_not_a_json_object_stops_discovery(tmp_path):
    (tmp_path / ".claude.json").write_text("[]")

    with pytest.raises(ConfigError, match="expected a JSON object"):
        discover(home=tmp_path, project=tmp_path / "proj")


def test_empty_config_file_is_treated_as_having_no_content(tmp_path):
    (tmp_path / ".claude.json").write_text("")

    result = discover(home=tmp_path, project=tmp_path / "proj")

    assert result["servers"] == []


@pytest.mark.parametrize("broken_file", [".mcp.json", ".claude-plugin/plugin.json"])
def test_malformed_plugin_file_skips_only_that_plugin_with_a_warning(
    tmp_path, write_json, install_plugin, broken_file
):
    write_json(tmp_path / ".claude" / "settings.json", {"enabledPlugins": {"good@mkt": True, "bad@mkt": True}})
    install_plugin(tmp_path, "good@mkt", mcp_json={"srv": {"type": "http", "url": "https://example.com"}})
    install_plugin(tmp_path, "bad@mkt", mcp_json={}, manifest_servers={})
    broken = tmp_path / ".claude" / "plugins" / "cache" / "mkt" / "bad" / "1.0.0" / broken_file
    broken.write_text("{not json")

    result = discover(home=tmp_path, project=tmp_path / "proj")

    assert [s["name"] for s in servers_of(result, "plugin")] == ["plugin:good:srv"]
    assert len(result["warnings"]) == 1
    assert "plugin bad@mkt" in result["warnings"][0]
    assert str(broken) in result["warnings"][0]


def test_manifest_pointing_at_the_default_mcp_json_lists_its_servers_once_without_warning(
    tmp_path, write_json, install_plugin
):
    write_json(tmp_path / ".claude" / "settings.json", {"enabledPlugins": {"ptr@mkt": True}})
    install_plugin(
        tmp_path, "ptr@mkt", mcp_json={"srv": {"type": "http", "url": "https://example.com"}}, manifest_servers="./.mcp.json"
    )

    result = discover(home=tmp_path, project=tmp_path / "proj")

    assert [s["name"] for s in servers_of(result, "plugin")] == ["plugin:ptr:srv"]
    assert result["warnings"] == []


def test_manifest_pointing_at_another_file_lists_the_servers_in_that_file(tmp_path, write_json, install_plugin):
    write_json(tmp_path / ".claude" / "settings.json", {"enabledPlugins": {"ptr@mkt": True}})
    install_plugin(tmp_path, "ptr@mkt", manifest_servers="./config/servers.json")
    plugin_dir = tmp_path / ".claude" / "plugins" / "cache" / "mkt" / "ptr" / "1.0.0"
    write_json(
        plugin_dir / "config" / "servers.json", {"mcpServers": {"extra": {"type": "http", "url": "https://example.com"}}}
    )

    result = discover(home=tmp_path, project=tmp_path / "proj")

    assert [s["name"] for s in servers_of(result, "plugin")] == ["plugin:ptr:extra"]
    assert result["warnings"] == []


def test_manifest_pointing_at_a_missing_file_warns_but_keeps_the_other_servers(tmp_path, write_json, install_plugin):
    write_json(tmp_path / ".claude" / "settings.json", {"enabledPlugins": {"ptr@mkt": True}})
    install_plugin(
        tmp_path, "ptr@mkt", mcp_json={"srv": {"type": "http", "url": "https://example.com"}}, manifest_servers="./nope.json"
    )

    result = discover(home=tmp_path, project=tmp_path / "proj")

    assert [s["name"] for s in servers_of(result, "plugin")] == ["plugin:ptr:srv"]
    assert result["warnings"] == [
        "plugin ptr@mkt points mcpServers at ./nope.json, which does not exist; servers declared there are not listed"
    ]


def test_manifest_servers_in_an_unrecognised_form_are_reported_as_unreadable(tmp_path, write_json, install_plugin):
    write_json(tmp_path / ".claude" / "settings.json", {"enabledPlugins": {"ptr@mkt": True}})
    install_plugin(tmp_path, "ptr@mkt", manifest_servers=["./servers.json"])

    result = discover(home=tmp_path, project=tmp_path / "proj")

    assert servers_of(result, "plugin") == []
    assert result["warnings"] == [
        "plugin ptr@mkt declares mcpServers in a form discover does not read; servers declared there are not listed"
    ]


def test_project_settings_override_user_settings_for_plugin_enablement(tmp_path, write_json, install_plugin):
    project = tmp_path / "proj"
    write_json(tmp_path / ".claude" / "settings.json", {"enabledPlugins": {"p@mkt": True}})
    write_json(project / ".claude" / "settings.local.json", {"enabledPlugins": {"p@mkt": False}})
    install_plugin(tmp_path, "p@mkt", mcp_json={"srv": {"type": "http", "url": "https://example.com"}})

    result = discover(home=tmp_path, project=project)

    assert servers_of(result, "plugin") == []
