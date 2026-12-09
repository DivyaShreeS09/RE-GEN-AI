"""The one baseline rule behind every water and energy analysis: demo files, uploaded files and facility meters.

Input is a mapping {local period start: cell}. A cell has `value`, and optionally `status` (see `usable`) and `lump`
(consumption accumulated across an unmeasured gap, which is never judged). Labels supplied with the data are not inputs.
"""
import statistics
from bisect import bisect_left
from collections import defaultdict, deque
from datetime import timedelta

MIN_BASELINE_SAMPLES = 4
BASELINE_DAYS = 14
OFF_HOURS_RUN = 4
# Hourly data. Chosen on synthetic development and validation data (scripts/detection_benchmark.py), not on field data.
HOURLY_SPREAD = (3.0, 0.35)  # (scaled MADs, smallest relative increase) of the threshold; daily totals use DAILY_SPREAD
DAILY_SPREAD = (3.5, 0.25)
CONFIRM_HOURS = 2            # consecutive high hours before an increase is reported ...
IMMEDIATE = 1.0              # ... unless an hour is at least this much above usual (1.0: double), which is reported at once
RELEASE = 0.5                # a reported run continues while above this fraction of the threshold


def judge(value, samples, k, floor):
    """Compare a value with samples from the same context using median and MAD; None when the context has too few samples."""
    if len(samples) < MIN_BASELINE_SAMPLES:
        return None
    median = statistics.median(samples)
    mad = statistics.median(abs(v - median) for v in samples)
    spread = max(k * 1.4826 * mad, floor * abs(median), 1e-9)
    return dict(median=median, spread=spread, samples=len(samples), deviation=value - median, abnormal=abs(value - median) > spread)


def usable(cell):
    """Measured well enough to serve as baseline evidence."""
    return cell.get("status", "complete") in ("complete", "estimated")


def context_key(scheduled_open, start, occupied=None, hourly=True):
    """Operating context a period is compared within: schedule state, weekend or weekday, hour of day, occupancy if known."""
    return (scheduled_open, start.weekday() >= 5, start.hour if hourly else None, occupied)


def scan(cells, context, lookback=timedelta(days=BASELINE_DAYS), *, hourly=True):
    """Judge every period, in time order, against earlier usable periods of the same context within `lookback`.
    Returns {start: verdict} for the periods that had enough history to be judged.

    Hourly data: a context with too few samples of its own (typically a weekend) borrows the same hour of every day with
    the same schedule and occupancy state; an increase is `abnormal` once confirmed (CONFIRM_HOURS, IMMEDIATE, RELEASE),
    and `confirmed_at` is the hour whose arrival confirmed it. Daily totals are judged one by one, with a 25 % floor."""
    history, broad, verdicts = defaultdict(deque), defaultdict(deque), {}
    pending, running, previous = [], False, None
    for start in sorted(cells):
        cell = cells[start]
        key = context(start, cell)                       # (schedule state, weekend, hour, occupancy): see context_key
        past, wide = history[key], broad[(key[0], key[2], key[3])]
        for samples in (past, wide):
            while samples and start - samples[0][0] >= lookback:
                samples.popleft()
        if previous is None or start - previous > timedelta(hours=1):
            pending, running = [], False                 # a gap ends any run: unmeasured time confirms nothing
        previous = start
        verdict = None
        if not cell.get("lump"):
            source = wide if hourly and len(past) < MIN_BASELINE_SAMPLES else past
            verdict = judge(cell["value"], [value for _, value in source], *(HOURLY_SPREAD if hourly else DAILY_SPREAD))
        if verdict is not None:
            verdicts[start] = verdict
        if verdict is None:
            pending, running = [], False
        elif hourly and verdict["deviation"] > (RELEASE * verdict["spread"] if running else verdict["spread"]):
            pending.append(start)
            large = verdict["median"] > 0 and verdict["deviation"] >= IMMEDIATE * verdict["median"]
            running = running or large or len(pending) >= CONFIRM_HOURS
            for hour in pending:
                verdicts[hour]["abnormal"] = running
                if running:
                    verdicts[hour].setdefault("confirmed_at", start)
            if running:
                pending = []
        else:
            pending, running = [], False
        if usable(cell):
            past.append((start, cell["value"]))
            wide.append((start, cell["value"]))
    return verdicts


def off_hours(cells, closed, end, *, resource, lookback=timedelta(days=BASELINE_DAYS), ordered=None):
    """Sustained use while scheduled closed, as seen at time `end`: the last four closed hours of the preceding day.

    Water: every one of them has flow, and the lowest exceeds the closed-hour median of earlier days by more than 25 %
    (or there is no earlier reference yet). Energy: the lowest exceeds 1.5 times that median, which is required.
    `closed(start)` says whether an hour was scheduled closed. Returns None when the condition does not hold."""
    ordered = ordered or sorted(cells)
    cutoff = end - timedelta(hours=24)
    first, boundary, last = (bisect_left(ordered, moment) for moment in (end - lookback, cutoff, end))
    recent = [h for h in ordered[boundary:last] if not cells[h].get("lump") and closed(h)]
    if len(recent) < OFF_HOURS_RUN:
        return None
    hours = recent[-OFF_HOURS_RUN:]
    values = [cells[h]["value"] for h in hours]
    prior = [cells[h]["value"] for h in ordered[first:boundary] if usable(cells[h]) and closed(h)]
    reference = statistics.median(prior) if len(prior) >= MIN_BASELINE_SAMPLES else None
    if resource == "water":
        if min(values) <= 0 or reference is not None and min(values) <= max(1.25 * reference, reference + 1e-9):
            return None
    elif reference is None or min(values) <= 1.5 * reference + 1e-9:
        return None
    return dict(hours=hours, minimum=min(values), total=sum(values), reference=reference)


def episodes(starts, step=timedelta(hours=1)):
    """Group period starts into runs of consecutive periods."""
    runs = []
    for start in sorted(starts):
        if runs and start - runs[-1][-1] <= step:
            runs[-1].append(start)
        else:
            runs.append([start])
    return runs
