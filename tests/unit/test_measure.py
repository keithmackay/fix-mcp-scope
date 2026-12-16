# ABOUTME: Tests for attaching token costs to a discovered inventory and formatting them for display.
# ABOUTME: Costs come from /context output first, then the last-known-cost cache; tmp_path is the fake home.
import copy

import pytest

from mcp_scope import format_token_count, load_cost_cache, measure_inventory, record_costs

TODAY = "2026-12-16"


def inventory(*names):
    return {
        "project": "/p",
        "servers": [{"name": name, "source": "connector", "disabled_for_project": False} for name in names],
        "warnings": ["from discover"],
    }


def measured(result, name):
    return next(server for server in result["servers"] if server["name"] == name)


@pytest.mark.parametrize(
    "tokens, expected",
    [(0, "<1K"), (499, "<1K"), (500, "1K"), (1499, "1K"), (1500, "2K"), (12400, "12K"), (12500, "13K"), (502100, "502K")],
)
def test_token_counts_are_shown_in_rounded_thousands(tokens, expected):
    assert format_token_count(tokens) == expected


def test_a_server_found_in_context_gets_its_total_from_context(tmp_path, context_sample):
    result = measure_inventory(inventory("claude.ai Example Mail"), tmp_path, TODAY, context_sample)

    assert measured(result, "claude.ai Example Mail") == {
        "name": "claude.ai Example Mail",
        "source": "connector",
        "disabled_for_project": False,
        "tokens": 5445,
        "tokens_source": "context",
        "measured": TODAY,
        "needs_auth": False,
        "display": "5K",
    }


def test_names_are_matched_whole_so_a_prefix_never_borrows_a_neighbours_cost(tmp_path, context_sample):
    result = measure_inventory(
        inventory("claude.ai Example Mail", "claude.ai Example Mail 1a2b3c4d"), tmp_path, TODAY, context_sample
    )

    assert measured(result, "claude.ai Example Mail 1a2b3c4d")["tokens"] == 2153


def test_plugin_and_plain_server_names_match_their_context_names(tmp_path, context_sample):
    result = measure_inventory(inventory("playwright", "claude-in-chrome"), tmp_path, TODAY, context_sample)

    assert measured(result, "playwright")["tokens"] == 815
    assert measured(result, "claude-in-chrome")["tokens"] is None


def test_a_server_missing_from_context_uses_its_cached_cost_with_the_date(tmp_path, context_sample):
    record_costs(tmp_path, {"claude.ai Other": {"tokens": 9100, "needs_auth": False}}, today="2026-12-01")

    result = measure_inventory(inventory("claude.ai Other"), tmp_path, TODAY, context_sample)

    other = measured(result, "claude.ai Other")
    assert (other["tokens"], other["tokens_source"], other["measured"]) == (9100, "cache", "2026-12-01")
    assert other["display"] == "9K, measured 2026-12-01"


def test_a_server_with_no_context_entry_and_no_cache_has_an_unknown_cost(tmp_path, context_sample):
    result = measure_inventory(inventory("claude.ai Unknown"), tmp_path, TODAY, context_sample)

    unknown = measured(result, "claude.ai Unknown")
    assert (unknown["tokens"], unknown["tokens_source"], unknown["measured"]) == (None, None, None)
    assert unknown["display"] == "?K"


def test_a_server_showing_only_authentication_stubs_is_flagged_not_costed(tmp_path, context_sample):
    result = measure_inventory(inventory("plugin:acme:acme"), tmp_path, TODAY, context_sample)

    acme = measured(result, "plugin:acme:acme")
    assert (acme["tokens"], acme["needs_auth"], acme["display"]) == (None, True, "needs auth")


def test_a_server_needing_auth_keeps_its_earlier_real_cost_and_the_cache_is_not_overwritten(tmp_path, context_sample):
    record_costs(tmp_path, {"plugin:acme:acme": {"tokens": 5000, "needs_auth": False}}, today="2026-12-01")

    result = measure_inventory(inventory("plugin:acme:acme"), tmp_path, TODAY, context_sample)

    acme = measured(result, "plugin:acme:acme")
    assert (acme["tokens"], acme["tokens_source"], acme["needs_auth"]) == (5000, "cache", True)
    assert acme["display"] == "5K, measured 2026-12-01, needs auth"
    assert load_cost_cache(tmp_path)[0]["plugin:acme:acme"]["tokens"] == 5000


def test_measuring_records_what_context_showed_in_the_cache(tmp_path, context_sample):
    measure_inventory(inventory("claude.ai Example Mail", "plugin:acme:acme"), tmp_path, TODAY, context_sample)

    servers = load_cost_cache(tmp_path)[0]
    assert servers["claude.ai Example Mail"] == {"tokens": 5445, "measured": TODAY, "needs_auth": False}
    assert servers["plugin:acme:acme"] == {"tokens": None, "measured": TODAY, "needs_auth": True}


def test_without_context_output_costs_come_from_the_cache_alone(tmp_path):
    record_costs(tmp_path, {"claude.ai Other": {"tokens": 9100, "needs_auth": False}}, today="2026-12-01")

    result = measure_inventory(inventory("claude.ai Other"), tmp_path, TODAY, context_text=None)

    assert measured(result, "claude.ai Other")["display"] == "9K, measured 2026-12-01"
    assert result["warnings"] == ["from discover"]


def test_unreadable_context_output_falls_back_to_the_cache_with_a_warning(tmp_path):
    record_costs(tmp_path, {"claude.ai Other": {"tokens": 9100, "needs_auth": False}}, today="2026-12-01")

    result = measure_inventory(inventory("claude.ai Other"), tmp_path, TODAY, context_text="## Context Usage\n")

    assert measured(result, "claude.ai Other")["tokens_source"] == "cache"
    assert len(result["warnings"]) == 2
    assert result["warnings"][1].startswith("could not read /context output: ")
    assert load_cost_cache(tmp_path)[0]["claude.ai Other"]["measured"] == "2026-12-01"


def test_a_malformed_cost_cache_is_reported_as_a_warning(tmp_path, context_sample):
    cache = tmp_path / ".claude" / "fix-mcp-scope-costs.json"
    cache.parent.mkdir(parents=True)
    cache.write_text("{not json")

    result = measure_inventory(inventory("claude.ai Example Mail"), tmp_path, TODAY, context_sample)

    assert any(warning.startswith("ignoring cost cache: ") for warning in result["warnings"])


def test_the_input_inventory_is_not_modified(tmp_path, context_sample):
    original = inventory("claude.ai Example Mail")
    snapshot = copy.deepcopy(original)

    measure_inventory(original, tmp_path, TODAY, context_sample)

    assert original == snapshot
