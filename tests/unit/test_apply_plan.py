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


def disable_all(*names):
    return [act(name, "disable") for name in names]


def test_disabling_everything_but_chrome_is_two_lines_instead_of_one_per_server():
    chrome = server("claude-in-chrome", source="chrome", manageable=False)
    servers = [server("claude.ai A"), server("claude.ai B"), server("claude.ai C"), chrome]

    plan = plan_changes(inventory(*servers), disable_all("claude.ai A", "claude.ai B", "claude.ai C"))

    assert plan["session_commands_compact"] == ["/mcp disable all", "/mcp enable claude-in-chrome"]
    assert len(plan["session_commands"]) == 3


def test_a_single_change_has_no_compact_form():
    plan = plan_changes(inventory(server("claude.ai A"), server("claude.ai B")), disable_all("claude.ai A"))

    assert plan["session_commands_compact"] == []


def test_the_compact_form_is_only_used_when_strictly_shorter():
    three = [server("claude.ai A"), server("claude.ai B"), server("claude.ai C")]
    four = three + [server("claude.ai D")]

    tie = plan_changes(inventory(*three), disable_all("claude.ai A", "claude.ai B"))
    shorter = plan_changes(inventory(*four), disable_all("claude.ai A", "claude.ai B", "claude.ai C"))

    assert tie["session_commands_compact"] == []
    assert shorter["session_commands_compact"] == ["/mcp disable all", "/mcp enable claude.ai D"]


def test_servers_that_stay_disabled_are_not_re_enabled_by_the_compact_form():
    servers = [server("claude.ai A"), server("claude.ai B"), server("claude.ai C", disabled=True), server("claude.ai D")]

    plan = plan_changes(inventory(*servers), disable_all("claude.ai A", "claude.ai B", "claude.ai D"))

    assert plan["session_commands_compact"] == ["/mcp disable all"]


def test_every_server_that_ends_up_enabled_is_re_enabled_by_name_in_inventory_order():
    servers = [
        server("claude.ai A"),
        server("claude.ai B"),
        server("claude.ai C"),
        server("claude.ai D"),
        server("claude.ai E"),
        server("playwright", source="configured", defined_in="local"),
        server("claude.ai F", disabled=True),
    ]

    plan = plan_changes(inventory(*servers), disable_all("claude.ai A", "claude.ai B", "claude.ai C", "claude.ai D"))

    assert plan["session_commands_compact"] == ["/mcp disable all", "/mcp enable claude.ai E", "/mcp enable playwright"]


def test_an_enable_that_turns_a_server_back_on_counts_as_staying_enabled():
    servers = [server("claude.ai A", disabled=True), server("claude.ai B"), server("claude.ai C"), server("claude.ai D")]
    actions = [act("claude.ai A", "enable"), act("claude.ai B", "disable"), act("claude.ai C", "disable"), act("claude.ai D", "disable")]

    plan = plan_changes(inventory(*servers), actions)

    assert plan["session_commands_compact"] == ["/mcp disable all", "/mcp enable claude.ai A"]
