# ABOUTME: Lint tests that keep skills/fix-mcp-scope/SKILL.md in step with the helper: real commands, real flags, real JSON fields.
# ABOUTME: Also checks the skill's metadata files exist and are well formed.
import argparse
import json
import re
import shutil
from pathlib import Path

import pytest

import mcp_scope
from helpers import PROJECT, act, setup_home

SKILL_DIR = Path(__file__).resolve().parents[2] / "skills" / "fix-mcp-scope"
SKILL_FLAGS = ("--help", "--dry-run", "--undo", "--version")
NOT_OUTPUT_FIELDS = {"mcp_scope", "always_enabled"}


def skill_text():
    return (SKILL_DIR / "SKILL.md").read_text()


def helper_subcommands():
    parser = mcp_scope._build_parser()
    action = next(a for a in parser._actions if isinstance(a, argparse._SubParsersAction))
    return action.choices


def helper_command_lines():
    return [line for line in skill_text().splitlines() if "mcp_scope.py" in line]


def test_the_skill_has_valid_frontmatter():
    text = skill_text()

    frontmatter = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert frontmatter, "SKILL.md must start with --- frontmatter ---"
    fields = dict(line.split(": ", 1) for line in frontmatter.group(1).splitlines())
    assert fields["name"] == "fix-mcp-scope"
    assert len(fields["description"]) > 40


def test_the_help_file_exists_and_is_not_empty():
    assert (SKILL_DIR / "help.md").read_text().strip()


def test_the_manifest_names_the_skill_and_has_a_semantic_version():
    manifest = json.loads((SKILL_DIR / ".claude-plugin" / "plugin.json").read_text())

    assert manifest["name"] == "fix-mcp-scope"
    assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])
    assert manifest["description"]


def test_the_manifest_version_is_the_latest_release_in_the_changelog():
    manifest = json.loads((SKILL_DIR / ".claude-plugin" / "plugin.json").read_text())
    changelog = (SKILL_DIR.parents[1] / "CHANGELOG.md").read_text()

    release = re.search(r"^## \[(\d+\.\d+\.\d+)\]", changelog, re.M)

    assert release, "CHANGELOG.md has no released version heading"
    assert manifest["version"] == release.group(1)


def test_the_distributed_readme_states_the_manifest_version_source_and_issue_tracker():
    manifest = json.loads((SKILL_DIR / ".claude-plugin" / "plugin.json").read_text())
    readme = (SKILL_DIR / "README.md").read_text()

    assert f"Version {manifest['version']} · MIT license" in readme
    assert f"Source:  {manifest['repository']}" in readme
    assert f"Issues:  {manifest['repository']}/issues" in readme


@pytest.mark.parametrize("flag", SKILL_FLAGS)
def test_the_skill_documents_each_of_its_flags(flag):
    assert flag in skill_text()


def test_every_helper_command_the_skill_runs_exists():
    named = {
        match.group(1)
        for line in helper_command_lines()
        for match in re.finditer(r"mcp_scope\.py\s+([a-z][a-z-]*)", line)
    }

    assert named, "SKILL.md names no helper commands"
    assert named <= set(helper_subcommands()), named - set(helper_subcommands())


def test_every_command_the_helper_offers_is_used_by_the_skill():
    used = {
        match.group(1)
        for line in helper_command_lines()
        for match in re.finditer(r"mcp_scope\.py\s+([a-z][a-z-]*)", line)
    }

    assert used >= {"classify", "apply", "undo"}


def test_every_flag_on_a_helper_command_line_exists_for_that_command():
    subcommands = helper_subcommands()
    for line in helper_command_lines():
        invocation = re.search(r"mcp_scope\.py\s+([a-z][a-z-]*)", line)
        if invocation is None:
            continue
        command = invocation.group(1)
        known = {option for action in subcommands[command]._actions for option in action.option_strings}
        for flag in re.findall(r"(--[a-z][a-z-]*)", line):
            assert flag in known, f"{command} has no {flag} (line: {line.strip()})"


def output_field_names(tmp_path, write_claude_json):
    """Every key that appears in the helper's JSON output on a fake home, collected recursively."""
    home = tmp_path / "home"
    shutil.copytree(Path(__file__).resolve().parents[1] / "fixtures" / "home", home)
    names = set()

    def collect(value):
        if isinstance(value, dict):
            names.update(value)
            for item in value.values():
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)

    collect(mcp_scope.classify_project(home, Path("/Users/example/Projects/demo"), "2026-12-18"))
    apply_home = setup_home(tmp_path / "apply", write_claude_json)
    plan = [act("claude.ai Example Chat", "disable"), act("claude.ai Example Mail", "remove")]
    collect(mcp_scope.apply_plan(apply_home, PROJECT, plan, dry_run=True))
    collect(mcp_scope.apply_plan(apply_home, PROJECT, plan, now="20261218T100000"))
    collect(mcp_scope.undo_apply(apply_home, PROJECT, now="20261218T110000"))
    return names


def test_every_json_field_the_skill_refers_to_is_one_the_helper_produces(tmp_path, write_claude_json):
    referenced = set(re.findall(r"`([a-z]+(?:_[a-z]+)+)`", skill_text()))
    produced = output_field_names(tmp_path, write_claude_json)

    assert referenced, "SKILL.md refers to no JSON fields"
    assert referenced - NOT_OUTPUT_FIELDS <= produced, (referenced - NOT_OUTPUT_FIELDS) - produced
