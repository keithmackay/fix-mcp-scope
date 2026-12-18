# ABOUTME: Checks the GitHub Actions workflow follows the project's CI rules: pull requests only, cheap, no cron or matrix.
# ABOUTME: Reads the workflow as text (no YAML parser needed) and asserts on the settings that matter.
import re
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "test.yml"


def workflow_text():
    return WORKFLOW.read_text()


def test_it_runs_on_pull_requests_only():
    text = workflow_text()

    assert re.search(r"^on:\n  pull_request:", text, re.M)
    for trigger in ("push:", "schedule:", "cron:", "workflow_dispatch:"):
        assert trigger not in text, trigger


def test_doc_only_changes_do_not_start_a_run_but_requirements_changes_do():
    text = workflow_text()

    assert "paths-ignore:" in text
    assert '- "docs/**"' in text
    assert '- "*.md"' in text
    assert '- "README.txt"' in text
    assert "*.txt" not in text.replace("README.txt", "")


def test_stale_runs_are_cancelled_and_setup_is_cached():
    text = workflow_text()

    assert "cancel-in-progress: true" in text
    assert "cache: pip" in text


def test_there_is_no_matrix_and_the_token_is_read_only():
    text = workflow_text()

    assert "matrix" not in text
    assert "permissions:\n  contents: read" in text


def test_third_party_actions_are_pinned_to_commit_shas():
    uses = re.findall(r"uses: (\S+)", workflow_text())

    assert uses, "the workflow uses no actions"
    for reference in uses:
        assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", reference), reference


def test_it_installs_the_pinned_dev_requirements_and_runs_the_tests_with_coverage():
    text = workflow_text()

    assert "pip install -r requirements-dev.txt" in text
    assert "python -m pytest" in text
    assert "--cov=mcp_scope" in text


def test_the_requirements_file_the_workflow_installs_exists_and_pins_every_package():
    requirements = WORKFLOW.parents[2] / "requirements-dev.txt"

    lines = [line for line in requirements.read_text().splitlines() if line.strip()]

    assert lines, "requirements-dev.txt is empty"
    for line in lines:
        assert re.fullmatch(r"[A-Za-z0-9_.-]+==\d+(\.\d+)*", line), f"not pinned: {line}"
