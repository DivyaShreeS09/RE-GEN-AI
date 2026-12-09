"""Execute only investigations delegated by authenticated facility staff."""
import logging
import os
import signal
import sys
from pathlib import Path
from threading import Event

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import observability
from core.execution_queue import next_job
from core.recovery import execute_investigation
from core.schema import require_schema


def main():
    if not os.getenv("DATABASE_URL"):
        raise RuntimeError("Worker requires an explicit shared application database.")
    observability.configure_logging()
    require_schema()
    log = logging.getLogger("regen.mission")
    streak = observability.Streak(log, "investigation worker")
    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    log.warning("investigation worker started")
    while not stop.is_set():
        try:
            job = next_job()
            streak.succeeded()
            if job:
                execute_investigation(*job)
                continue
        except Exception as error:
            streak.failed(error)            # committed checkpoints are retained
        stop.wait(2)


if __name__ == "__main__":
    main()
