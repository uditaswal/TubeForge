"""Keep test runs from writing into the real data/logs directory."""

import os
import tempfile
import pytest

os.environ.setdefault("TUBEFORGE_LOG_DIR", tempfile.mkdtemp(prefix="tubeforge-test-logs-"))
os.environ.setdefault("TUBEFORGE_LOG_HEARTBEAT_SECONDS", "0")


@pytest.fixture(autouse=True)
def _isolated_image_library(tmp_path_factory, monkeypatch):
    """No test may write into the operator's real image library (data/library/images)."""
    if "TUBEFORGE_IMAGE_LIBRARY" not in os.environ:
        monkeypatch.setenv("TUBEFORGE_IMAGE_LIBRARY", str(tmp_path_factory.mktemp("image-library")))
