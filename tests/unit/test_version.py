# ABOUTME: Tests for the helper's version text, which comes from the skill's own plugin manifest.
# ABOUTME: Covers a readable manifest, a missing one and a malformed one (all via tmp_path).
import json

import mcp_scope


def test_the_version_text_names_the_skill_and_the_manifest_version(tmp_path):
    manifest = tmp_path / "plugin.json"
    manifest.write_text(json.dumps({"name": "fix-mcp-scope", "version": "2.3.4"}))

    assert mcp_scope._version_text(manifest) == "fix-mcp-scope v2.3.4"


def test_a_missing_manifest_gives_an_unknown_version(tmp_path):
    assert mcp_scope._version_text(tmp_path / "absent.json") == "fix-mcp-scope (version unknown)"


def test_a_malformed_or_versionless_manifest_gives_an_unknown_version(tmp_path):
    malformed = tmp_path / "malformed.json"
    malformed.write_text("{not json")
    versionless = tmp_path / "versionless.json"
    versionless.write_text(json.dumps({"name": "fix-mcp-scope"}))

    assert mcp_scope._version_text(malformed) == "fix-mcp-scope (version unknown)"
    assert mcp_scope._version_text(versionless) == "fix-mcp-scope (version unknown)"
