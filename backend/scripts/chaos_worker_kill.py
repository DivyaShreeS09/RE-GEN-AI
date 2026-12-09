"""Monitoring-worker kill drill (real processes, real database).

1. A worker starts a cycle and is killed with SIGKILL-equivalent mid-evaluation.
2. The abandoned run's lease is moved into the past (the 5 minutes a real outage would take), then two workers start at once.
3. Verifies: every (site, window) has exactly one run, none stays 'running', and no alert is duplicated.

    DATABASE_URL=postgresql://... python scripts/chaos_worker_kill.py --kill-after 4
"""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from sqlalchemy import create_engine, text

HERE = Path(__file__).resolve().parent


def worker(name):
    env = dict(os.environ, REGEN_WORKER_ID=name, REGEN_AI_PROVIDER="offline")
    return subprocess.Popen([sys.executable, str(HERE / "monitor_worker.py"), "--once"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kill-after", type=float, default=4.0)
    a = ap.parse_args()
    url = os.environ["DATABASE_URL"].replace("postgresql://", "postgresql+psycopg://", 1)
    db = create_engine(url)

    def q(sql):
        with db.connect() as c:
            return c.execute(text(sql)).fetchall()
    print("runs before:", dict(q("select status, count(*) from mon_runs group by status")))
    first = worker("drill-a")
    time.sleep(a.kill_after)
    first.kill()
    first.wait()
    print("worker A killed after %.1fs (exit code %s)" % (a.kill_after, first.returncode))
    print("runs after kill:", dict(q("select status, count(*) from mon_runs group by status")))
    abandoned = q("select count(*) from mon_runs where status='running' and worker='drill-a'")[0][0]
    with db.begin() as c:
        c.execute(text("update mon_runs set lease_until = now() - interval '1 minute' where status='running' and worker='drill-a'"))
    print("abandoned 'running' runs whose lease was expired:", abandoned)
    start = time.time()
    b, c_ = worker("drill-b"), worker("drill-c")
    b.wait(timeout=600)
    c_.wait(timeout=600)
    print("two concurrent workers finished in %.1fs (exit %s / %s)" % (time.time() - start, b.returncode, c_.returncode))
    print("runs after recovery:", dict(q("select status, count(*) from mon_runs group by status")))
    print("duplicate (site, window) rows:", q("select count(*) from (select site_id, \"window\" from mon_runs group by 1,2 having count(*) > 1) d")[0][0])
    print("runs processed by each worker:", dict(q("select worker, count(*) from mon_runs group by worker")))
    print("alerts with duplicate dedup keys:", q("select count(*) from (select site_id, dedup_key from mon_alerts where status != 'resolved' group by 1,2 having count(*) > 1) d")[0][0])


main()
