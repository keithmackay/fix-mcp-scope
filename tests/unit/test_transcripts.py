# ABOUTME: Tests for finding a project's session transcripts and the latest /context output inside them.
# ABOUTME: Transcript records mirror the structure Claude Code writes; all data is synthetic.
from pathlib import Path

import pytest

from helpers import user_record, write_transcript
from mcp_scope import ContextNotFound, latest_context_output, latest_context_record, project_transcript_dir


def ansi_record():
    return {
        "type": "system",
        "subtype": "local_command",
        "content": "<local-command-stdout> \x1b[1mContext Usage\x1b[22m\n\x1b[38;2;136;136;136m⛁ </local-command-stdout>",
        "commandRun": {"command": "context", "args": ""},
    }


def blob_record(text):
    return {"type": "api-request-blob", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}


def test_transcript_dir_is_the_project_path_with_non_alphanumerics_replaced_by_dashes(tmp_path):
    expected = tmp_path / ".claude" / "projects" / "-Users-jane-doe-Projects-my-app"
    expected.mkdir(parents=True)

    found = project_transcript_dir(home=tmp_path, project=Path("/Users/jane.doe/Projects/my-app"))

    assert found == expected


def test_transcript_dir_is_matched_ignoring_case(tmp_path):
    expected = tmp_path / ".claude" / "projects" / "-Users-Jane-Doe-Projects-my-app"
    expected.mkdir(parents=True)

    found = project_transcript_dir(home=tmp_path, project=Path("/Users/jane.doe/Projects/my-app"))

    assert found == expected


def test_transcript_dir_ignores_other_projects_and_stray_files(tmp_path):
    projects = tmp_path / ".claude" / "projects"
    (projects / "-Users-jane-doe-Projects-other").mkdir(parents=True)
    (projects / "stray.txt").write_text("not a directory")
    expected = projects / "-Users-jane-doe-Projects-my-app"
    expected.mkdir()

    found = project_transcript_dir(home=tmp_path, project=Path("/Users/jane.doe/Projects/my-app"))

    assert found == expected


def test_transcript_dir_is_none_when_the_project_has_no_transcripts(tmp_path):
    (tmp_path / ".claude" / "projects").mkdir(parents=True)

    assert project_transcript_dir(home=tmp_path, project=Path("/Users/jane.doe/Projects/other")) is None


def test_transcript_dir_is_none_when_there_is_no_projects_directory(tmp_path):
    assert project_transcript_dir(home=tmp_path, project=Path("/Users/jane.doe/Projects/other")) is None


def test_latest_output_is_the_markdown_record_not_the_ansi_or_blob_copies(tmp_path, context_sample):
    write_transcript(
        tmp_path / "s.jsonl",
        [ansi_record(), user_record(context_sample), blob_record(context_sample)],
    )

    assert latest_context_output(tmp_path) == context_sample


def test_latest_output_is_the_newest_one_in_a_file(tmp_path, context_sample):
    older = context_sample.replace("| 2k |", "| 9k |", 1)
    write_transcript(tmp_path / "s.jsonl", [user_record(older), user_record("hello"), user_record(context_sample)])

    assert latest_context_output(tmp_path) == context_sample


def test_latest_output_comes_from_the_newest_transcript_file_that_has_one(tmp_path, context_sample):
    older = context_sample.replace("| 2k |", "| 9k |", 1)
    write_transcript(tmp_path / "old.jsonl", [user_record(older)], mtime=1_000_000)
    write_transcript(tmp_path / "new.jsonl", [user_record("no context here")], mtime=2_000_000)

    assert latest_context_output(tmp_path) == older


def test_latest_output_prefers_the_newer_file_when_both_have_one(tmp_path, context_sample):
    older = context_sample.replace("| 2k |", "| 9k |", 1)
    write_transcript(tmp_path / "old.jsonl", [user_record(older)], mtime=1_000_000)
    write_transcript(tmp_path / "new.jsonl", [user_record(context_sample)], mtime=2_000_000)

    assert latest_context_output(tmp_path) == context_sample


def test_a_prompt_that_only_mentions_the_heading_is_not_context_output(tmp_path):
    write_transcript(tmp_path / "s.jsonl", [user_record("please explain the ## Context Usage heading")])

    with pytest.raises(ContextNotFound):
        latest_context_output(tmp_path)


def test_a_heading_without_an_mcp_tools_table_is_not_context_output(tmp_path):
    write_transcript(tmp_path / "s.jsonl", [user_record("## Context Usage\n\nnothing else")])

    with pytest.raises(ContextNotFound):
        latest_context_output(tmp_path)


def test_unparseable_lines_in_a_transcript_are_skipped(tmp_path, context_sample):
    write_transcript(
        tmp_path / "s.jsonl",
        [user_record(context_sample)],
        extra_lines=['{"type": "user", "message": {"content": "## Context Usage truncat'],
    )

    assert latest_context_output(tmp_path) == context_sample


def test_no_transcripts_means_context_not_found(tmp_path):
    with pytest.raises(ContextNotFound):
        latest_context_output(tmp_path)


def test_the_latest_record_carries_the_time_it_was_recorded(tmp_path, context_sample):
    older = context_sample.replace("| 2k |", "| 9k |", 1)
    write_transcript(
        tmp_path / "s.jsonl",
        [user_record(older, "2026-12-18T09:00:00.000Z"), user_record(context_sample, "2026-12-18T13:04:11.123Z")],
    )

    assert latest_context_record(tmp_path) == (context_sample, "2026-12-18T13:04:11.123Z")


def test_a_record_without_a_timestamp_has_no_recorded_time(tmp_path, context_sample):
    write_transcript(tmp_path / "s.jsonl", [user_record(context_sample)])

    assert latest_context_record(tmp_path) == (context_sample, None)
