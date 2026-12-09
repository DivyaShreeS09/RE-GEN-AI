"""Continuous monitoring worker: evaluates due sites, delivers notifications, refreshes rollups and reports its heartbeat.

Independent of dashboard requests and of every AI provider. `--check` exits 0 only when a recent heartbeat exists (container health check).
"""
import argparse
import logging
import os
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path
from threading import Event

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import observability
from core.monitoring import cycle
from core.schema import require_schema

TICK_SECONDS = int(os.getenv("REGEN_MONITOR_TICK_S", "15"))


def check(max_age=120):
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session
    from core.database import engine
    from core.hardware import as_utc
    from core.monitoring import MonWorker
    with Session(engine) as db:
        beat = db.scalar(select(func.max(MonWorker.last_beat)).where(MonWorker.id == os.getenv("REGEN_WORKER_ID", "monitor-1")))
    return beat is not None and (datetime.now(timezone.utc) - as_utc(beat)).total_seconds() < max_age


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if not os.getenv("DATABASE_URL"):
        raise RuntimeError("The monitoring worker requires the shared application database.")
    observability.configure_logging()
    require_schema()
    if args.check:
        sys.exit(0 if check() else 1)
    worker = os.getenv("REGEN_WORKER_ID", "monitor-1")
    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    log = logging.getLogger("regen.monitor")
    log.info("monitor worker %s started", worker)
    streak = observability.Streak(log, "monitoring cycle")
    while not stop.is_set():
        try:
            summary = cycle(worker)
            streak.succeeded()
            if summary["sites"] or summary["deliveries"] != dict(delivered=0, retry=0, dead=0):
                log.info("cycle %s", summary)
        except Exception as error:
            streak.failed(error)
        if args.once:
            break
        stop.wait(TICK_SECONDS)
    log.info("monitor worker %s stopped", worker)


if __name__ == "__main__":
    main()
