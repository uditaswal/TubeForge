"""Keep test runs from writing into the real data/logs directory."""

import os
import socket
import tempfile
import pytest

os.environ.setdefault("TUBEFORGE_LOG_DIR", tempfile.mkdtemp(prefix="tubeforge-test-logs-"))
os.environ.setdefault("TUBEFORGE_LOG_HEARTBEAT_SECONDS", "0")


@pytest.fixture(autouse=True)
def _isolated_image_library(tmp_path_factory, monkeypatch):
    """No test may write into the operator's real image library (data/library/images)."""
    if "TUBEFORGE_IMAGE_LIBRARY" not in os.environ:
        monkeypatch.setenv("TUBEFORGE_IMAGE_LIBRARY", str(tmp_path_factory.mktemp("image-library")))


_PUBLISHING_TESTS = ("publish", "youtube", "instagram", "deliver", "account", "crosspost", "schedul", "oauth")


@pytest.fixture(autouse=True)
def _no_real_publishing_hosts(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """A publishing test that reaches a real host is a failure, not a slow pass."""
    if not any(word in request.node.fspath.basename for word in _PUBLISHING_TESTS):
        return
    connect = socket.socket.connect

    def guarded(self: socket.socket, address: object) -> object:
        host = address[0] if isinstance(address, tuple) else None
        if host is not None and host not in {"127.0.0.1", "::1", "localhost"}:
            pytest.fail(f"test tried to contact a real host: {host}")
        return connect(self, address)

    def resolve(host: object, *args: object, **kwargs: object) -> object:
        if host not in {None, "127.0.0.1", "::1", "localhost"}:
            pytest.fail(f"test tried to contact a real host: {host}")
        return lookup(host, *args, **kwargs)

    lookup = socket.getaddrinfo
    monkeypatch.setattr(socket.socket, "connect", guarded)
    monkeypatch.setattr(socket, "getaddrinfo", resolve)
