# ABOUTME: Tests for the individual signals classify uses: allowlist, transcript use, stack markers, docs hints.
# ABOUTME: Each signal is tested alone against synthetic homes and projects built in tmp_path.
import json

import pytest

from mcp_scope import ConfigError, load_always_enabled


def test_a_missing_allowlist_file_means_no_servers_are_always_enabled(tmp_path):
    assert load_always_enabled(tmp_path) == set()


def test_always_enabled_names_are_read_from_the_config_file(tmp_path, write_json):
    write_json(tmp_path / ".claude" / "fix-mcp-scope.json", {"always_enabled": ["claude.ai Slack", "playwright"]})

    assert load_always_enabled(tmp_path) == {"claude.ai Slack", "playwright"}


def test_a_config_file_without_the_key_means_none_are_always_enabled(tmp_path, write_json):
    write_json(tmp_path / ".claude" / "fix-mcp-scope.json", {"something_else": True})

    assert load_always_enabled(tmp_path) == set()


def test_a_malformed_allowlist_file_stops_with_its_path(tmp_path):
    config = tmp_path / ".claude" / "fix-mcp-scope.json"
    config.parent.mkdir(parents=True)
    config.write_text("{not json")

    with pytest.raises(ConfigError, match=str(config)):
        load_always_enabled(tmp_path)


@pytest.mark.parametrize("value", ["claude.ai Slack", {"a": 1}, [1, 2], None])
def test_an_allowlist_that_is_not_a_list_of_names_stops_with_its_path(tmp_path, write_json, value):
    config = write_json(tmp_path / ".claude" / "fix-mcp-scope.json", {"always_enabled": value})

    with pytest.raises(ConfigError, match=f"{config}.*always_enabled"):
        load_always_enabled(tmp_path)
