# ABOUTME: Tests for parsing the MCP tools table out of /context output into per-server token totals.
# ABOUTME: Expected totals are hand-added from tests/fixtures/context_sample.md.
import pytest

from mcp_scope import ContextFormatError, parse_context


def test_tokens_and_tool_counts_are_totalled_per_server(context_sample):
    parsed = parse_context(context_sample)

    assert parsed["claude_ai_Example_Mail"]["tokens"] == 2000 + 3300 + 145
    assert parsed["claude_ai_Example_Mail"]["tools"] == 3
    assert parsed["claude_ai_Example_Canvas"] == {"tokens": 2000 + 7100, "tools": 2, "needs_auth": False}
    assert parsed["playwright"] == {"tokens": 94 + 721, "tools": 2, "needs_auth": False}


def test_servers_whose_names_share_a_prefix_are_kept_apart(context_sample):
    parsed = parse_context(context_sample)

    assert parsed["claude_ai_Example_Mail"]["tools"] == 3
    assert parsed["claude_ai_Example_Mail_1a2b3c4d"] == {"tokens": 2000 + 153, "tools": 2, "needs_auth": False}


def test_a_server_exposing_only_the_authentication_stubs_needs_auth(context_sample):
    parsed = parse_context(context_sample)

    assert parsed["claude_ai_Example_Search"] == {"tokens": 171 + 225, "tools": 2, "needs_auth": True}
    assert parsed["plugin_acme_acme"]["needs_auth"] is True


def test_a_server_with_real_tools_beside_the_stubs_does_not_need_auth():
    text = "\n".join(
        [
            "## Context Usage",
            "### MCP Tools",
            "| Tool | Server | Tokens |",
            "|------|--------|--------|",
            "| mcp__s__authenticate | s | 100 |",
            "| mcp__s__do_work | s | 200 |",
        ]
    )

    assert parse_context(text)["s"]["needs_auth"] is False


def test_only_the_mcp_tools_section_is_read(context_sample):
    parsed = parse_context(context_sample)

    assert "Plugin" not in parsed
    assert set(parsed) == {
        "claude_ai_Example_Mail",
        "claude_ai_Example_Mail_1a2b3c4d",
        "claude_ai_Example_Chat",
        "claude_ai_Example_Canvas",
        "claude_ai_Example_Search",
        "plugin_acme_acme",
        "playwright",
    }


def test_output_without_an_mcp_tools_section_is_a_format_error():
    with pytest.raises(ContextFormatError, match="MCP Tools"):
        parse_context("## Context Usage\n\nnothing about mcp")


def test_an_unexpected_table_header_is_a_format_error():
    text = "### MCP Tools\n\n| Tool | Tokens | Server |\n|---|---|---|\n| mcp__s__t | 5 | s |\n"

    with pytest.raises(ContextFormatError, match="header"):
        parse_context(text)


def test_an_unreadable_token_count_is_a_format_error_naming_the_value():
    text = "### MCP Tools\n\n| Tool | Server | Tokens |\n|---|---|---|\n| mcp__s__t | s | lots |\n"

    with pytest.raises(ContextFormatError, match="lots"):
        parse_context(text)


def test_a_row_with_the_wrong_number_of_cells_is_a_format_error():
    text = "### MCP Tools\n\n| Tool | Server | Tokens |\n|---|---|---|\n| mcp__s__t | s |\n"

    with pytest.raises(ContextFormatError, match="row"):
        parse_context(text)
