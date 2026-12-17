# ABOUTME: Tests for the individual signals classify uses: allowlist, transcript use, stack markers, docs hints.
# ABOUTME: Each signal is tested alone against synthetic homes and projects built in tmp_path.
import pytest

from helpers import tool_call_record, user_record, write_transcript
from mcp_scope import ConfigError, load_always_enabled, mcp_usage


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


def test_a_real_tool_call_records_the_servers_last_used_date(tmp_path):
    write_transcript(
        tmp_path / "s.jsonl", [tool_call_record("mcp__claude_ai_Example_Mail__create_draft", "2026-12-10T08:30:00.000Z")]
    )

    assert mcp_usage(tmp_path) == {"claude_ai_Example_Mail": "2026-12-10"}


def test_the_latest_call_date_wins_whatever_the_order(tmp_path):
    write_transcript(
        tmp_path / "s.jsonl",
        [
            tool_call_record("mcp__s__a", "2026-12-10T00:00:00.000Z"),
            tool_call_record("mcp__s__b", "2026-11-01T00:00:00.000Z"),
        ],
    )
    write_transcript(tmp_path / "t.jsonl", [tool_call_record("mcp__s__a", "2026-12-15T00:00:00.000Z")])

    assert mcp_usage(tmp_path) == {"s": "2026-12-15"}


def test_servers_whose_names_share_a_prefix_are_counted_separately(tmp_path):
    write_transcript(
        tmp_path / "s.jsonl",
        [
            tool_call_record("mcp__claude_ai_Example_Mail__reply", "2026-12-01T00:00:00.000Z"),
            tool_call_record("mcp__claude_ai_Example_Mail_1a2b3c4d__reply", "2026-12-02T00:00:00.000Z"),
        ],
    )

    assert mcp_usage(tmp_path) == {
        "claude_ai_Example_Mail": "2026-12-01",
        "claude_ai_Example_Mail_1a2b3c4d": "2026-12-02",
    }


def test_tool_names_that_only_appear_in_text_are_not_calls(tmp_path):
    listing = {
        "type": "assistant",
        "timestamp": "2026-12-10T00:00:00.000Z",
        "message": {"role": "assistant", "content": [{"type": "text", "text": "tools: mcp__s__a, mcp__s__b"}]},
    }
    blob = {
        "type": "api-request-blob",
        "message": {"role": "user", "content": [{"type": "tool_use", "name": "mcp__s__a"}]},
    }
    write_transcript(tmp_path / "s.jsonl", [listing, blob, user_record("please run mcp__s__a")])

    assert mcp_usage(tmp_path) == {}


def test_calls_to_tools_that_are_not_mcp_tools_are_ignored(tmp_path):
    write_transcript(tmp_path / "s.jsonl", [tool_call_record("Bash"), tool_call_record("Read")])

    assert mcp_usage(tmp_path) == {}


def test_calls_made_by_subagents_in_nested_transcripts_count(tmp_path):
    write_transcript(
        tmp_path / "session" / "subagents" / "agent-1.jsonl",
        [tool_call_record("mcp__claude_ai_Example_Chat__send", "2026-12-12T00:00:00.000Z")],
    )

    assert mcp_usage(tmp_path) == {"claude_ai_Example_Chat": "2026-12-12"}


def test_unparseable_lines_are_skipped(tmp_path):
    write_transcript(
        tmp_path / "s.jsonl",
        [tool_call_record("mcp__s__a", "2026-12-10T00:00:00.000Z")],
        extra_lines=['{"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "mcp__s__tru'],
    )

    assert mcp_usage(tmp_path) == {"s": "2026-12-10"}


def test_a_call_without_a_timestamp_still_counts_as_use_with_an_unknown_date(tmp_path):
    record = tool_call_record("mcp__s__a")
    del record["timestamp"]
    write_transcript(tmp_path / "s.jsonl", [record])

    assert mcp_usage(tmp_path) == {"s": None}


def test_a_dated_call_beats_an_undated_one_for_the_same_server(tmp_path):
    undated = tool_call_record("mcp__s__a")
    del undated["timestamp"]
    write_transcript(tmp_path / "s.jsonl", [undated, tool_call_record("mcp__s__b", "2026-12-10T00:00:00.000Z")])

    assert mcp_usage(tmp_path) == {"s": "2026-12-10"}


def test_no_transcript_directory_means_no_usage():
    assert mcp_usage(None) == {}


def test_parallel_tool_calls_in_one_record_each_count(tmp_path):
    record = tool_call_record("mcp__a__x", "2026-12-10T00:00:00.000Z")
    record["message"]["content"].append({"type": "tool_use", "id": "t2", "name": "mcp__b__y", "input": {}})
    write_transcript(tmp_path / "s.jsonl", [record])

    assert mcp_usage(tmp_path) == {"a": "2026-12-10", "b": "2026-12-10"}


def test_an_assistant_record_with_plain_text_content_is_not_a_call(tmp_path):
    record = {"type": "assistant", "message": {"role": "assistant", "content": 'mentions "mcp__a__x" in prose'}}
    write_transcript(tmp_path / "s.jsonl", [record])

    assert mcp_usage(tmp_path) == {}


def test_an_mcp_call_beside_a_built_in_tool_call_in_one_record_is_found(tmp_path):
    record = tool_call_record("Bash", "2026-12-10T00:00:00.000Z")
    record["message"]["content"].append({"type": "tool_use", "id": "t2", "name": "mcp__a__x", "input": {}})
    write_transcript(tmp_path / "s.jsonl", [record])

    assert mcp_usage(tmp_path) == {"a": "2026-12-10"}
