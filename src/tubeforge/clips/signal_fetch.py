"""Run optional YouTube signal extraction with a deadline and process cleanup."""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile


def run_json(command: list[str], timeout: float) -> dict:
    # yt-dlp may start JavaScript helpers. Kill its whole group before returning
    # admission to the worker; a timed-out thread would continue using resources.
    with tempfile.TemporaryFile() as output:
        process = subprocess.Popen(command, stdout=output, stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            process.wait(timeout=timeout)
            if process.returncode:
                raise RuntimeError("optional engagement lookup failed")
            output.seek(0)
            raw = output.read(8_000_001)
            if len(raw) > 8_000_000:
                raise ValueError("engagement result exceeds its safety limit")
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise ValueError("engagement result must be an object")
            return result
        finally:
            # Also remove descendants if the parent exited before its helpers.
            with contextlib.suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def fetch(url: str, cache_dir: Path, *, timeout: float, cookies_file: str | None = None) -> dict:
    return run_json([sys.executable, "-m", __name__, url, str(cache_dir), cookies_file or ""], timeout)


def main() -> None:
    from .config import get_config, set_config_override
    from .signals import fetch_youtube_signals

    url, cache_dir, cookies = sys.argv[1:]
    if cookies:
        config = get_config()
        config.youtube_cookies_file = cookies
        set_config_override(config)
    # Keep downloader diagnostics out of the JSON response.
    with contextlib.redirect_stdout(sys.stderr):
        result = fetch_youtube_signals(url, cache_dir=Path(cache_dir))
    json.dump(result, sys.stdout)


if __name__ == "__main__":
    main()
