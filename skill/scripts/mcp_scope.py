# ABOUTME: Helper for the fix-mcp-scope skill: finds MCP servers and their per-project state.
# ABOUTME: Stdlib only; every function takes explicit home/project paths so tests never touch real config.


def discover(home, project):
    return {"project": str(project), "servers": [], "warnings": []}
