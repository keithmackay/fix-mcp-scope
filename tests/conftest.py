# ABOUTME: Shared pytest fixtures: a handle on the synthetic fake home and a JSON file writer.
# ABOUTME: Keeps every test pointed at fixtures or tmp_path, never the real ~/.claude*.
import json
from pathlib import Path

import pytest


@pytest.fixture
def fixture_home():
    return Path(__file__).parent / "fixtures" / "home"


@pytest.fixture
def context_sample():
    return (Path(__file__).parent / "fixtures" / "context_sample.md").read_text()


@pytest.fixture
def write_json():
    def write(path, data):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
        return path

    return write


@pytest.fixture
def write_claude_json():
    """Writes ~/.claude.json the way Claude Code does: 2-space indent, no trailing newline, mode 0600."""

    def write(path, data):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False))
        path.chmod(0o600)
        return path

    return write


@pytest.fixture
def install_plugin(write_json):
    def install(home, plugin_id, version="1.0.0", mcp_json=None, manifest_servers=None, scope="user", project_path=None):
        name, marketplace = plugin_id.split("@")
        plugin_dir = Path(home) / ".claude" / "plugins" / "cache" / marketplace / name / version
        if mcp_json is not None:
            write_json(plugin_dir / ".mcp.json", {"mcpServers": mcp_json})
        if manifest_servers is not None:
            write_json(plugin_dir / ".claude-plugin" / "plugin.json", {"name": name, "mcpServers": manifest_servers})
        record_path = Path(home) / ".claude" / "plugins" / "installed_plugins.json"
        record = json.loads(record_path.read_text()) if record_path.exists() else {"version": 2, "plugins": {}}
        install_entry = {"scope": scope, "installPath": str(plugin_dir), "version": version}
        if project_path is not None:
            install_entry["projectPath"] = str(project_path)
        record["plugins"].setdefault(plugin_id, []).append(install_entry)
        write_json(record_path, record)

    return install
