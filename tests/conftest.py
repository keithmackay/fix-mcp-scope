# ABOUTME: Shared pytest fixtures: a handle on the synthetic fake home and a JSON file writer.
# ABOUTME: Keeps every test pointed at fixtures or tmp_path, never the real ~/.claude*.
import json
from pathlib import Path

import pytest


@pytest.fixture
def fixture_home():
    return Path(__file__).parent / "fixtures" / "home"


@pytest.fixture
def write_json():
    def write(path, data):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data))
        return path

    return write
