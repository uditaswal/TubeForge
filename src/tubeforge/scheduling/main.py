"""Dedicated scheduler entrypoint; no render/provider work happens here."""
from __future__ import annotations

import logging
import signal
import time
import uuid

from tubeforge.core.config import load_settings
from tubeforge.core.runtime import create_runtime
from tubeforge.db.busy import is_database_busy
from tubeforge.scheduling.service import SchedulerService


def main() -> None:
    from tubeforge.core.tempdir import ensure_tempdir
    ensure_tempdir()
    settings = load_settings(); runtime = create_runtime(settings)
    scheduler = SchedulerService(runtime.schedules, runtime.topics, scheduler_id=f"scheduler-{uuid.uuid4().hex}", reservation_seconds=settings.scheduler.topic_reservation_seconds, codex_config=settings.pipeline.codex)
    stopping = False
    def stop(_: int, __: object) -> None:
        nonlocal stopping; stopping = True
    signal.signal(signal.SIGINT, stop); signal.signal(signal.SIGTERM, stop)
    try:
        while not stopping:
            try:
                results = scheduler.tick()
            except Exception as error:
                if not is_database_busy(error):
                    raise
                logging.warning("database is busy; the scheduler will retry")
                results = []
            for result in results: logging.info("scheduler run: %s", result)
            time.sleep(settings.scheduler.poll_seconds)
    finally:
        runtime.database.dispose()


if __name__ == "__main__":
    from tubeforge.core.app_logging import configure_logging

    configure_logging("scheduler")
    try:
        main()
    except Exception:
        logging.getLogger("tubeforge.scheduler").exception("service_crashed", extra={"event": "service_crashed"})
        raise
