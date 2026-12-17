# ABOUTME: Tests for the individual signals classify uses: allowlist, transcript use, stack markers, docs hints.
# ABOUTME: Each signal is tested alone against synthetic homes and projects built in tmp_path.
import pytest

from helpers import tool_call_record, user_record, write_transcript
from mcp_scope import ConfigError, docs_mentions, load_always_enabled, mcp_usage, stack_servers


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


VERCEL = {"claude.ai Vercel", "plugin:vercel:vercel"}
STRIPE = {"plugin:stripe:stripe"}
CLOUDFLARE = {"claude.ai Cloudflare Developer Platform", "plugin:cloudflare:cloudflare"}


def project_with(tmp_path, files):
    project = tmp_path / "proj"
    project.mkdir()
    for name, content in files.items():
        target = project / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)
    return project


def test_a_project_with_no_markers_has_no_stack_servers(tmp_path):
    assert stack_servers(project_with(tmp_path, {"README.md": "hello"})) == (set(), [])


def test_a_project_directory_that_does_not_exist_has_no_stack_servers(tmp_path):
    assert stack_servers(tmp_path / "missing") == (set(), [])


@pytest.mark.parametrize("marker", ["vercel.json", "vercel.ts", ".vercel/project.json"])
def test_vercel_marker_files_point_to_the_vercel_servers(tmp_path, marker):
    assert stack_servers(project_with(tmp_path, {marker: "{}"}))[0] == VERCEL


@pytest.mark.parametrize("marker", ["wrangler.toml", "wrangler.json", "wrangler.jsonc"])
def test_wrangler_config_points_to_the_cloudflare_servers(tmp_path, marker):
    assert stack_servers(project_with(tmp_path, {marker: ""}))[0] == CLOUDFLARE


@pytest.mark.parametrize(
    "package_json, expected",
    [
        ('{"dependencies": {"@vercel/functions": "^3"}}', VERCEL),
        ('{"devDependencies": {"vercel": "^50"}}', VERCEL),
        ('{"dependencies": {"stripe": "^17"}}', STRIPE),
        ('{"dependencies": {"@stripe/stripe-js": "^5"}}', STRIPE),
        ('{"devDependencies": {"wrangler": "^4"}}', CLOUDFLARE),
        ('{"devDependencies": {"@cloudflare/workers-types": "^4"}}', CLOUDFLARE),
        ('{"dependencies": {"stripe-mock": "^1", "left-pad": "^1"}}', set()),
    ],
)
def test_package_json_dependencies_point_to_servers_by_whole_package_name(tmp_path, package_json, expected):
    assert stack_servers(project_with(tmp_path, {"package.json": package_json}))[0] == expected


@pytest.mark.parametrize(
    "file_name, content, expected",
    [
        ("requirements.txt", "requests\nstripe==9.0.0\n", STRIPE),
        ("requirements-dev.txt", "Stripe>=9\n", STRIPE),
        ("pyproject.toml", '[project]\ndependencies = ["stripe>=9"]\n', STRIPE),
        ("requirements.txt", "stripe-mock==1\nmy_stripe_helper\n", set()),
    ],
)
def test_python_dependency_files_point_to_servers_by_whole_package_name(tmp_path, file_name, content, expected):
    assert stack_servers(project_with(tmp_path, {file_name: content}))[0] == expected


def test_several_technologies_in_one_project_combine(tmp_path):
    project = project_with(tmp_path, {"vercel.json": "{}", "package.json": '{"dependencies": {"stripe": "1"}}'})

    assert stack_servers(project)[0] == VERCEL | STRIPE


def test_an_unreadable_package_json_warns_but_other_markers_still_count(tmp_path):
    project = project_with(tmp_path, {"package.json": "{not json", "vercel.json": "{}"})

    servers, warnings = stack_servers(project)

    assert servers == VERCEL
    assert len(warnings) == 1
    assert warnings[0].startswith("could not read package.json for stack detection: ")
    assert str(project / "package.json") in warnings[0]


def server(name, source):
    return {"name": name, "source": source}


CONNECTOR_VERCEL = server("claude.ai Vercel", "connector")
PLUGIN_VERCEL = server("plugin:vercel:vercel", "plugin")


def test_a_server_named_in_the_readme_is_mentioned_ignoring_case(tmp_path):
    project = project_with(tmp_path, {"README.md": "We deploy on VERCEL."})

    assert docs_mentions(project, [CONNECTOR_VERCEL, PLUGIN_VERCEL]) == {"claude.ai Vercel", "plugin:vercel:vercel"}


@pytest.mark.parametrize("doc", ["CLAUDE.md", "docs/plans/phase-1.md"])
def test_claude_md_and_plan_documents_are_read_too(tmp_path, doc):
    project = project_with(tmp_path, {doc: "Uses Vercel."})

    assert docs_mentions(project, [CONNECTOR_VERCEL]) == {"claude.ai Vercel"}


def test_other_documents_are_not_read(tmp_path):
    project = project_with(tmp_path, {"docs/notes.md": "Uses Vercel.", "NOTES.md": "Uses Vercel."})

    assert docs_mentions(project, [CONNECTOR_VERCEL]) == set()


def test_a_mention_must_be_a_whole_word(tmp_path):
    project = project_with(tmp_path, {"README.md": "Slackware is a Linux distribution."})

    assert docs_mentions(project, [server("claude.ai Slack", "connector")]) == set()


def test_a_hyphenated_compound_still_counts_as_a_mention(tmp_path):
    project = project_with(tmp_path, {"README.md": "A Vercel-hosted site."})

    assert docs_mentions(project, [CONNECTOR_VERCEL]) == {"claude.ai Vercel"}


def test_multi_word_and_hyphenated_names_are_matched_whole(tmp_path):
    project = project_with(tmp_path, {"README.md": "Files live in google drive. Use claude-in-chrome here."})
    servers = [
        server("claude.ai Google Drive", "connector"),
        server("claude.ai Google Docs", "connector"),
        server("claude-in-chrome", "chrome"),
    ]

    assert docs_mentions(project, servers) == {"claude.ai Google Drive", "claude-in-chrome"}


def test_a_configured_server_is_found_by_its_plain_name(tmp_path):
    project = project_with(tmp_path, {"README.md": "Tests run through playwright."})

    assert docs_mentions(project, [server("playwright", "configured")]) == {"playwright"}


def test_a_project_without_docs_has_no_mentions(tmp_path):
    assert docs_mentions(tmp_path / "missing", [CONNECTOR_VERCEL]) == set()


def test_a_marker_file_in_a_monorepo_package_is_found(tmp_path):
    project = project_with(tmp_path, {"apps/server/wrangler.jsonc": "{}", "package.json": '{"name": "root"}'})

    assert stack_servers(project)[0] == CLOUDFLARE


def test_a_nested_marker_directory_is_found(tmp_path):
    project = project_with(tmp_path, {"apps/web/.vercel/project.json": "{}"})

    assert stack_servers(project)[0] == VERCEL


def test_dependencies_in_a_nested_package_json_are_found(tmp_path):
    project = project_with(tmp_path, {"package.json": "{}", "packages/web/package.json": '{"dependencies": {"stripe": "1"}}'})

    assert stack_servers(project)[0] == STRIPE


def test_dependencies_in_a_nested_python_requirements_file_are_found(tmp_path):
    project = project_with(tmp_path, {"services/api/requirements.txt": "stripe==9\n"})

    assert stack_servers(project)[0] == STRIPE


@pytest.mark.parametrize(
    "marker",
    [
        "node_modules/some-package/wrangler.toml",
        ".git/hooks/wrangler.toml",
        ".venv/lib/wrangler.toml",
        ".worktrees/branch/wrangler.toml",
        "dist/wrangler.toml",
    ],
)
def test_vendored_and_generated_directories_are_not_searched(tmp_path, marker):
    assert stack_servers(project_with(tmp_path, {marker: ""}))[0] == set()


def test_markers_up_to_three_directories_deep_count_but_deeper_ones_do_not(tmp_path):
    assert stack_servers(project_with(tmp_path, {"a/b/c/wrangler.toml": ""}))[0] == CLOUDFLARE
    deeper = tmp_path / "other"
    deeper.mkdir()
    assert stack_servers(project_with(deeper, {"a/b/c/d/wrangler.toml": ""}))[0] == set()


def test_an_unreadable_nested_package_json_warns_with_its_path(tmp_path):
    project = project_with(tmp_path, {"apps/web/package.json": "{not json", "vercel.json": "{}"})

    servers, warnings = stack_servers(project)

    assert servers == VERCEL
    assert len(warnings) == 1
    assert str(project / "apps" / "web" / "package.json") in warnings[0]


def test_a_connector_is_hinted_by_the_technology_it_belongs_to_not_only_its_full_name(tmp_path):
    project = project_with(tmp_path, {"README.md": "Deployed on Cloudflare Workers."})
    connector = server("claude.ai Cloudflare Developer Platform", "connector")

    assert docs_mentions(project, [connector]) == {"claude.ai Cloudflare Developer Platform"}


def test_a_technology_name_does_not_hint_unrelated_servers(tmp_path):
    project = project_with(tmp_path, {"README.md": "Deployed on Cloudflare Workers."})

    assert docs_mentions(project, [server("claude.ai Canva", "connector")]) == set()
