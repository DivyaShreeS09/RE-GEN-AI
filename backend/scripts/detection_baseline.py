"""FROZEN copy of the detection rule as it stood before the 2026-12-08 closure, kept only as the comparator in
scripts/detection_benchmark.py. Do not edit: the application uses core.detection."""
import statistics
from bisect import bisect_left
from collections import defaultdict, deque
from datetime import timedelta

MIN_BASELINE_SAMPLES = 4
BASELINE_DAYS = 14
OFF_HOURS_RUN = 4


def judge(value, samples):
    """Compare a value with samples from the same context using median and MAD; None when the context has too few samples."""
    if len(samples) < MIN_BASELINE_SAMPLES:
        return None
    median = statistics.median(samples)
    mad = statistics.median(abs(v - median) for v in samples)
    spread = max(3.5 * 1.4826 * mad, 0.25 * abs(median), 1e-9)
    return dict(median=median, spread=spread, samples=len(samples), deviation=value - median, abnormal=abs(value - median) > spread)


def usable(cell):
    """Measured well enough to serve as baseline evidence."""
    return cell.get("status", "complete") in ("complete", "estimated")


def context_key(scheduled_open, start, occupied=None, hourly=True):
    """Operating context a period is compared within: schedule state, weekend or weekday, hour of day, occupancy if known."""
    return (scheduled_open, start.weekday() >= 5, start.hour if hourly else None, occupied)


def scan(cells, context, lookback=timedelta(days=BASELINE_DAYS)):
    """Judge every period, in time order, against earlier usable periods of the same context within `lookback`.
    Returns {start: verdict} for the periods that had enough history to be judged."""
    history, verdicts = defaultdict(deque), {}
    for start in sorted(cells):
        cell = cells[start]
        past = history[context(start, cell)]
        while past and start - past[0][0] >= lookback:
            past.popleft()
        if not cell.get("lump"):
            verdict = judge(cell["value"], [value for _, value in past])
            if verdict is not None:
                verdicts[start] = verdict
        if usable(cell):
            past.append((start, cell["value"]))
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
