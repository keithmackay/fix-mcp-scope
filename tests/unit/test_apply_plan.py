# ABOUTME: Tests for plan_changes: validating a plan against the inventory and splitting it into writes and handoffs.
# ABOUTME: Pure logic over inventory dicts; no files are read or written here.
import pytest

from mcp_scope import PlanError, plan_changes


def server(name, source="connector", disabled=False, manageable=True, defined_in=None, plugin=None):
    return {
        "name": name,
        "source": source,
        "defined_in": defined_in,
        "plugin": plugin,
        "disabled_for_project": disabled,
        "manageable": manageable,
    }


def inventory(*servers):
    return {"project": "/p", "servers": list(servers), "warnings": []}


def act(name, action):
    return {"name": name, "action": action}


def test_disabling_an_enabled_connector_is_a_change_with_its_session_command():
    plan = plan_changes(inventory(server("claude.ai Canva")), [act("claude.ai Canva", "disable")])

    assert plan["changes"] == [{"name": "claude.ai Canva", "action": "disable", "was_disabled": False}]
    assert plan["session_commands"] == ["/mcp disable claude.ai Canva"]
    assert plan["noops"] == [] and plan["handoff"] == []


def test_enabling_a_disabled_plugin_server_is_a_change():
    plan = plan_changes(
        inventory(server("plugin:acme:acme", source="plugin", disabled=True, plugin="acme@mkt")),
        [act("plugin:acme:acme", "enable")],
    )

    assert plan["changes"] == [{"name": "plugin:acme:acme", "action": "enable", "was_disabled": True}]
    assert plan["session_commands"] == ["/mcp enable plugin:acme:acme"]


@pytest.mark.parametrize("disabled, action", [(True, "disable"), (False, "enable")])
def test_a_server_already_in_the_requested_state_is_a_noop(disabled, action):
    plan = plan_changes(inventory(server("claude.ai Canva", disabled=disabled)), [act("claude.ai Canva", action)])

    assert plan["changes"] == []
    assert plan["noops"] == [{"name": "claude.ai Canva", "action": action, "reason": f"already {action}d"}]
    assert plan["session_commands"] == []


def test_every_problem_in_a_plan_is_reported_together():
    with pytest.raises(PlanError) as raised:
        plan_changes(inventory(server("claude.ai Canva")), [act("claude.ai Nope", "disable"), act("claude.ai Canva", "frobnicate")])

    message = str(raised.value)
    assert "claude.ai Nope" in message and "not a known server" in message
    assert "frobnicate" in message and "unknown action" in message


def test_two_actions_for_one_server_are_refused():
    with pytest.raises(PlanError, match="more than one action"):
        plan_changes(inventory(server("claude.ai Canva")), [act("claude.ai Canva", "disable"), act("claude.ai Canva", "disable")])


def test_a_server_this_skill_cannot_change_is_refused():
    chrome = server("claude-in-chrome", source="chrome", manageable=False)

    with pytest.raises(PlanError, match="claude-in-chrome.*cannot be changed"):
        plan_changes(inventory(chrome), [act("claude-in-chrome", "disable")])


@pytest.mark.parametrize("action", ["enable", "disable"])
def test_toggling_a_configured_server_is_handed_off_not_written(action):
    playwright = server("playwright", source="configured", defined_in="local")

    plan = plan_changes(inventory(playwright), [act("playwright", action)])

    assert plan["changes"] == []
    assert plan["handoff"] == [
        {
            "name": "playwright",
            "action": action,
            "commands": [f"/mcp {action} playwright"],
            "note": "configured servers are not toggled by this helper; run the command in the session",
        }
    ]


@pytest.mark.parametrize("scope", ["local", "project", "user"])
def test_removing_a_configured_server_is_a_claude_mcp_remove_command(scope):
    plan = plan_changes(inventory(server("notes", source="configured", defined_in=scope)), [act("notes", "remove")])

    assert plan["changes"] == []
    assert plan["handoff"][0]["commands"] == [f"claude mcp remove --scope {scope} notes"]


def test_removing_a_plugin_server_is_a_plugin_uninstall_with_a_warning():
    plugin = server("plugin:acme:acme", source="plugin", plugin="acme@mkt")

    plan = plan_changes(inventory(plugin), [act("plugin:acme:acme", "remove")])

    assert plan["handoff"][0]["commands"] == ["claude plugin uninstall acme@mkt"]
    assert "whole plugin" in plan["handoff"][0]["note"]


def test_removing_a_connector_has_no_command_only_where_to_do_it():
    plan = plan_changes(inventory(server("claude.ai Canva")), [act("claude.ai Canva", "remove")])

    assert plan["handoff"][0]["commands"] == []
    assert "claude.ai" in plan["handoff"][0]["note"]
