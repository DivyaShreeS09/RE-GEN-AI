"""Compare the shared detector with its predecessor on identical SYNTHETIC evidence. Nothing here is measured.

    python scripts/detection_benchmark.py --split dev          # used to design the rule
    python scripts/detection_benchmark.py --split validation   # used to choose between designs
    python scripts/detection_benchmark.py --split test         # run once, for the reported comparison
    python scripts/detection_benchmark.py --split stress       # more noise and weekend shifts that design never saw

The splits share this generator and differ in seed. Stress also has more noise and different weekend levels. Events are drawn here, before and
independently of any detector. An event is SIGNIFICANT when its mean extra use is at least 50 % of the normal use of
those hours and it lasts 2 hours or more, or at least 100 % of normal use. Hour level: positive means inside an event.
Alert episodes are flagged hours of one meter at most 3 hours apart, grouped identically for every detector. Delay is
from the start of an event to the end of the hour whose arrival first made the detector flag any of its hours.
These figures describe behaviour on these patterns only; they are not field accuracy.
"""
import argparse
import json
import math
import random
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

START = datetime(2026, 3, 2)           # a Monday
DAYS = 28
HOUR = timedelta(hours=1)
SPLITS = dict(dev=range(1000, 1030), validation=range(2000, 2030), test=range(3000, 3060), stress=range(4000, 4030))


def _open(first, last, days=range(7)):
    return lambda at: at.weekday() in days and first <= at.hour < last


ALWAYS = lambda at: True
WORKDAYS, SIX = range(5), range(6)


def _levels(*bands, other):
    """Use per hour from (first hour, hour after last, level) bands."""
    return lambda at, opened: next((v for a, b, v in bands if a <= at.hour < b), other)


def _by_schedule(opened_level, closed_level):
    return lambda at, opened: opened_level if opened else closed_level


# facility type -> [(meter, resource, schedule, normal use per hour)]
FACILITIES = {
    "university": [("academic-water", "water", _open(8, 18, SIX), _by_schedule(220, 12)),
                   ("hostel-water", "water", ALWAYS, _levels((6, 9, 420), (9, 18, 140), (18, 23, 330), other=40)),
                   ("lab-power", "energy", _open(8, 20, SIX), _by_schedule(18, 2.5)),
                   ("library-power", "energy", _open(8, 22), _by_schedule(9, 1.8))],
    "apartment": [("tower-water", "water", ALWAYS, _levels((5, 10, 900), (10, 17, 300), (17, 23, 650), other=90)),
                  ("pump-power", "energy", ALWAYS, _levels((5, 8, 14), (17, 20, 12), other=1.5)),
                  ("corridor-power", "energy", ALWAYS, _levels((6, 18, 1.2), other=6.5))],
    "hotel": [("rooms-water", "water", ALWAYS, _levels((6, 11, 1400), (11, 18, 500), (18, 23, 850), other=180)),
              ("kitchen-water", "water", _open(6, 23), _by_schedule(260, 8)),
              ("hvac-power", "energy", ALWAYS, _levels((9, 18, 95), (18, 23, 75), other=45)),
              ("laundry-power", "energy", _open(8, 18), _by_schedule(40, 1.5))],
    "custom": [("office-water", "water", _open(9, 18, WORKDAYS), _by_schedule(120, 4)),
               ("office-power", "energy", _open(8, 19, WORKDAYS), _by_schedule(55, 9)),
               ("server-power", "energy", ALWAYS, _levels(other=22))],
}
# anomaly type -> (resources, (hours low, high), (extra low, high) as a multiple of normal use, where it may start)
ANOMALIES = {
    "sustained flow": (("water",), (6, 36), (0.4, 4.0), "quiet"),
    "sudden change": (("water", "energy"), (1, 3), (0.6, 2.5), "busy"),
    "off-hours load": (("energy",), (4, 10), (0.5, 3.0), "quiet"),
    "raised level": (("water", "energy"), (24, 60), (0.3, 0.8), "any"),
    "small drift": (("water", "energy"), (6, 24), (0.10, 0.25), "any"),
}


def significant(extra_ratio, hours):
    return extra_ratio >= 1.0 or extra_ratio >= 0.5 and hours >= 2


def meter_data(rng, resource, is_open, level, noisy):
    """(cells, events, scheduled) for one meter. Missing hours are absent; a gap in a counter leaves a lump after it."""
    sigma_open = rng.uniform(0.04, 0.16) * (1.6 if noisy else 1)
    sigma_closed = rng.uniform(0.08, 0.22) * (1.6 if noisy else 1)
    sigma_day = rng.uniform(0.02, 0.10) * (1.5 if noisy else 1)
    hours = [START + HOUR * i for i in range(DAYS * 24)]
    weekend = rng.uniform(0.8, 1.35) if noisy else 1.0        # stress only: weekends differ although the schedule does not
    normal = {at: level(at, is_open(at)) * (weekend if at.weekday() >= 5 else 1.0) for at in hours}
    floor, ceiling = min(normal.values()), max(normal.values())
    events = []
    names = [n for n, spec in ANOMALIES.items() if resource in spec[0]]
    for _ in range(rng.choice((0, 1, 1, 2, 2, 3))):
        kind = rng.choice(names)
        _, duration, extra, where = ANOMALIES[kind]
        length, ratio = rng.randint(*duration), rng.uniform(*extra)
        for _attempt in range(200):
            first = hours[rng.randrange(9 * 24, DAYS * 24 - length)]
            quiet = not is_open(first) or normal[first] <= floor + 0.25 * (ceiling - floor)
            if where == "quiet" and not quiet or where == "busy" and quiet and floor != ceiling:
                continue
            span = [first + HOUR * i for i in range(length)]
            if any(set(span) & set(e["hours"]) or abs((first - e["hours"][0]).total_seconds()) < 36 * 3600 for e in events):
                continue
            events.append(dict(kind=kind, hours=span, ratio=ratio, significant=significant(ratio, length)))
            break
    extra_at = {at: e["ratio"] * normal[at] for e in events for at in e["hours"]}
    cells, day = {}, 1.0
    for at in hours:
        if at.hour == 0:
            day = math.exp(rng.gauss(0, sigma_day))
        use = normal[at] * day * math.exp(rng.gauss(0, sigma_open if is_open(at) else sigma_closed))
        if rng.random() < 0.003:                      # an ordinary one-off: a delivery, a cleaning round
            use *= rng.uniform(1.3, 1.9)
        use += extra_at.get(at, 0.0) * math.exp(rng.gauss(0, 0.08))
        cells[at] = dict(value=use, status="complete", lump=False)
    for _ in range(rng.randint(0, 3)):                # communication gaps and counter resets
        first = rng.randrange(0, DAYS * 24 - 12)
        length = rng.randint(1, 6)
        for at in hours[first:first + length]:
            cells.pop(at, None)
        after = hours[first + length]
        if after in cells and resource == "energy":
            cells[after] = dict(cells[after], status="partial", lump=True)
    return cells, events, {at: is_open(at) for at in hours}


def dataset(seeds, noisy=False):
    for seed in seeds:
        for f, (facility, meters) in enumerate(FACILITIES.items()):
            for m, (meter, resource, is_open, level) in enumerate(meters):
                rng = random.Random("%d/%d/%d" % (seed, f, m))
                cells, events, scheduled = meter_data(rng, resource, is_open, level, noisy)
                yield dict(facility=facility, meter=meter, resource=resource, cells=cells, events=events, scheduled=scheduled)


def flags(rules, series):
    """{flagged hour: hour whose arrival first flagged it} from the baseline rule and the sustained off-hours rule."""
    cells, scheduled, water = series["cells"], series["scheduled"], series["resource"] == "water"
    context = lambda at, cell: rules.context_key(scheduled[at], at)
    verdicts = rules.scan(cells, context)
    found = {at: v.get("confirmed_at", at) for at, v in verdicts.items() if v["abnormal"] and v["deviation"] > 0}
    ordered = sorted(cells)
    closed = lambda at: not scheduled[at]
    for at in ordered:
        if not closed(at) or at + HOUR - ordered[0] < timedelta(hours=48):
            continue
        hit = rules.off_hours(cells, closed, at + HOUR, resource="water" if water else "energy", ordered=ordered)
        if hit and hit["hours"][-1] == at:
            for hour in hit["hours"]:
                found[hour] = min(found.get(hour, at), at)
    return found


def alert_episodes(hours, gap=3):
    runs = []
    for at in sorted(hours):
        if runs and at - runs[-1][-1] <= HOUR * (gap + 1):
            runs[-1].append(at)
        else:
            runs.append([at])
    return runs


class Tally(defaultdict):
    def __init__(self):
        super().__init__(float)

    def report(self):
        t = self
        ratio = lambda a, b: round(a / b, 3) if b else None
        f1 = lambda p, r: round(2 * p * r / (p + r), 3) if p and r else (0.0 if p is not None and r is not None else None)
        hp, hr = ratio(t["hit_hours"], t["flagged_hours"]), ratio(t["hit_hours"], t["event_hours"])
        ep, er = ratio(t["true_episodes"], t["episodes"]), ratio(t["found"], t["events"])
        return dict(hour=dict(precision=hp, recall=hr, f1=f1(hp, hr)), event=dict(precision=ep, recall=er, f1=f1(ep, er)),
                    events=int(t["events"]), events_found=int(t["found"]), alert_episodes=int(t["episodes"]),
                    false_episodes=int(t["episodes"] - t["true_episodes"]),
                    false_episodes_per_device_day=ratio(t["episodes"] - t["true_episodes"], t["device_days"]),
                    significant_events=int(t["significant"]), significant_missed=int(t["significant"] - t["significant_found"]),
                    median_delay_hours=_median(t.get("delays", [])))


def _median(values):
    ordered = sorted(values)
    return None if not ordered else (ordered[(len(ordered) - 1) // 2] + ordered[len(ordered) // 2]) / 2


def evaluate(rules, split):
    total, by_facility, by_resource, by_kind = Tally(), defaultdict(Tally), defaultdict(Tally), defaultdict(Tally)
    for series in dataset(SPLITS[split], noisy=split == "stress"):
        found = flags(rules, series)
        truth = {at for e in series["events"] for at in e["hours"] if at in series["cells"]}
        runs = alert_episodes(found)
        groups = (total, by_facility[series["facility"]], by_resource[series["resource"]])
        for tally in groups:
            tally["device_days"] += DAYS
            tally["flagged_hours"] += len(found)
            tally["hit_hours"] += len(truth & set(found))
            tally["event_hours"] += len(truth)
            tally["episodes"] += len(runs)
            tally["true_episodes"] += sum(bool(set(run) & truth) for run in runs)
        for event in series["events"]:
            seen = [found[at] for at in event["hours"] if at in found]
            kind = by_kind[event["kind"]]
            for tally in (*groups, kind):
                tally["events"] += 1
                tally["significant"] += event["significant"]
                if seen:
                    tally["found"] += 1
                    tally["significant_found"] += event["significant"]
                    tally.setdefault("delays", []).append((min(seen) + HOUR - event["hours"][0]).total_seconds() / 3600)
            kind["event_hours"] += sum(at in series["cells"] for at in event["hours"])
            kind["hit_hours"] += len(seen)
    kinds = {name: dict(events=int(t["events"]), found=int(t["found"]), significant=int(t["significant"]),
                        significant_missed=int(t["significant"] - t["significant_found"]),
                        hour_recall=round(t["hit_hours"] / t["event_hours"], 3) if t["event_hours"] else None,
                        median_delay_hours=_median(t.get("delays", []))) for name, t in sorted(by_kind.items())}
    return dict(overall=total.report(), by_resource={k: v.report() for k, v in sorted(by_resource.items())},
                by_facility={k: v.report() for k, v in sorted(by_facility.items())}, by_anomaly_type=kinds)


if __name__ == "__main__":
    from core import detection
    from scripts import detection_baseline

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--split", choices=SPLITS, default="dev")
    args = parser.parse_args()
    print(json.dumps(dict(split=args.split, seeds=[SPLITS[args.split].start, SPLITS[args.split].stop - 1],
                          previous=evaluate(detection_baseline, args.split), current=evaluate(detection, args.split)), indent=1))
