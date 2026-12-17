# ABOUTME: Tests for the last-known-cost cache that remembers per-server token costs between /context runs.
# ABOUTME: Uses tmp_path as the fake home, so the real ~/.claude directory is never touched.
import json

from mcp_scope import load_cost_cache, record_costs


def real(tokens):
    return {"tokens": tokens, "needs_auth": False}


STUB = {"tokens": 396, "needs_auth": True}


def cache_file(home):
    return home / ".claude" / "fix-mcp-scope-costs.json"


def test_a_missing_cache_loads_as_empty_without_warnings(tmp_path):
    assert load_cost_cache(tmp_path) == ({}, [])


def test_recorded_costs_are_loaded_back_with_their_date(tmp_path):
    record_costs(tmp_path, {"claude.ai Canva": real(9100)}, today="2026-12-16")

    servers, warnings = load_cost_cache(tmp_path)

    assert servers == {"claude.ai Canva": {"tokens": 9100, "measured": "2026-12-16", "needs_auth": False}}
    assert warnings == []


def test_the_cache_file_carries_a_format_version(tmp_path):
    record_costs(tmp_path, {"s": real(1)}, today="2026-12-16")

    assert json.loads(cache_file(tmp_path).read_text())["version"] == 1


def test_the_cache_file_is_private_to_the_user(tmp_path):
    record_costs(tmp_path, {"s": real(1)}, today="2026-12-16")
    record_costs(tmp_path, {"s": real(2)}, today="2026-12-17")

    assert cache_file(tmp_path).stat().st_mode & 0o777 == 0o600


def test_a_newer_real_measurement_replaces_the_older_one(tmp_path):
    record_costs(tmp_path, {"s": real(1000)}, today="2026-12-01")
    record_costs(tmp_path, {"s": real(2000)}, today="2026-12-16")

    assert load_cost_cache(tmp_path)[0]["s"] == {"tokens": 2000, "measured": "2026-12-16", "needs_auth": False}


def test_servers_not_seen_this_time_keep_their_last_known_cost(tmp_path):
    record_costs(tmp_path, {"a": real(1000), "b": real(2000)}, today="2026-12-01")
    record_costs(tmp_path, {"a": real(1500)}, today="2026-12-16")

    servers = load_cost_cache(tmp_path)[0]
    assert servers["b"] == {"tokens": 2000, "measured": "2026-12-01", "needs_auth": False}
    assert servers["a"]["tokens"] == 1500


def test_an_unauthenticated_observation_does_not_overwrite_a_real_measurement(tmp_path):
    record_costs(tmp_path, {"s": real(5000)}, today="2026-12-01")
    record_costs(tmp_path, {"s": STUB}, today="2026-12-16")

    assert load_cost_cache(tmp_path)[0]["s"] == {"tokens": 5000, "measured": "2026-12-01", "needs_auth": False}


def test_an_unauthenticated_server_with_no_history_is_recorded_without_a_cost(tmp_path):
    record_costs(tmp_path, {"s": STUB}, today="2026-12-16")

    assert load_cost_cache(tmp_path)[0]["s"] == {"tokens": None, "measured": "2026-12-16", "needs_auth": True}


def test_a_real_measurement_replaces_an_earlier_unauthenticated_record(tmp_path):
    record_costs(tmp_path, {"s": STUB}, today="2026-12-01")
    record_costs(tmp_path, {"s": real(4000)}, today="2026-12-16")

    assert load_cost_cache(tmp_path)[0]["s"] == {"tokens": 4000, "measured": "2026-12-16", "needs_auth": False}


def test_a_malformed_cache_is_ignored_with_a_warning_and_replaced_on_the_next_record(tmp_path):
    cache_file(tmp_path).parent.mkdir(parents=True)
    cache_file(tmp_path).write_text("{not json")

    servers, warnings = load_cost_cache(tmp_path)
    assert servers == {}
    assert len(warnings) == 1
    assert str(cache_file(tmp_path)) in warnings[0]

    record_costs(tmp_path, {"s": real(1)}, today="2026-12-16")
    assert load_cost_cache(tmp_path) == ({"s": {"tokens": 1, "measured": "2026-12-16", "needs_auth": False}}, [])
