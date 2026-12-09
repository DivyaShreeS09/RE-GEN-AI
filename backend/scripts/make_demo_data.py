"""Reproducible SYNTHETIC demo observations and the events injected into them. Nothing here is measured.

    python scripts/make_demo_data.py            # rewrites data/demo_*.csv and data/demo_expected_events.json

The expected events are written from the scenario list below, never from detector output. Water is hourly interval data;
electricity is a cumulative counter (a reading is labelled by the time it was taken) with a meter reset. Both have gaps.
"""
import argparse
import csv
import json
import random
from datetime import datetime, timedelta
from pathlib import Path

SEED = 20261005
START = datetime(2026, 10, 5)          # a Monday, local time (Asia/Kolkata)
DAYS = 21
DATA = Path(__file__).resolve().parent.parent / "data"


def _open(first, last, days=range(7)):
    return lambda at: at.weekday() in days and first <= at.hour < last


ALWAYS = lambda at: True
# meter: (zone, resource, scheduled-open rule, expected use per hour as a function of (time, open))
METERS = {
    "W-HOSTEL": ("Hostel Block", "water", ALWAYS, lambda at, o: 420 if 6 <= at.hour < 9 else 330 if 18 <= at.hour < 23 else 140 if 9 <= at.hour < 18 else 40),
    "W-ACAD": ("Academic Block", "water", _open(8, 18, range(6)), lambda at, o: 220 if o else 10),
    "W-CANTEEN": ("Canteen", "water", _open(7, 21), lambda at, o: 260 if 12 <= at.hour < 14 else 110 if o else 6),
    "E-LAB": ("Computer Lab", "energy", _open(8, 20, range(6)), lambda at, o: 18 if o else 2.5),
    "E-LIB": ("Library", "energy", _open(8, 22), lambda at, o: 9 if o else 1.8),
    "E-ACAD": ("Academic Block", "energy", _open(8, 18, range(6)), lambda at, o: 30 if o else 6),
}


def _at(day, hour=0):
    return START + timedelta(days=day, hours=hour)


# Injected abnormal consumption: (id, meter, kind, first hour, hour after the last, extra use per hour)
EVENTS = [
    ("water-sustained-flow", "W-ACAD", "sustained abnormal water flow", _at(15, 20), _at(17, 7), 55),
    ("water-sudden-burst", "W-HOSTEL", "sudden consumption change", _at(18, 14), _at(18, 16), 500),
    ("water-before-baseline", "W-CANTEEN", "night flow before any baseline exists", _at(1, 1), _at(1, 4), 60),
    ("water-small-drip", "W-CANTEEN", "small drip, about 20 % above normal night use", _at(11, 23), _at(12, 5), 1.2),
    ("energy-off-hours-load", "E-LAB", "unusual off-hours electricity use", _at(9, 22), _at(10, 6), 11),
    ("energy-sudden-change", "E-LIB", "sudden consumption change", _at(17, 11), _at(17, 13), 11),
    ("energy-weekend-night", "E-ACAD", "weekend night load with little weekend history", _at(12, 0), _at(12, 6), 12),
]
MISSING = {"W-ACAD": [_at(9, h) for h in range(10, 14)], "E-LAB": [_at(6, h) for h in range(9, 12)]}
RESETS = {"E-LIB": _at(8, 3)}


def generate(seed=SEED):
    """Returns ({"water": rows, "energy": rows}, expected). The same seed always gives the same files."""
    rows = {"water": [], "energy": []}
    for index, (meter, (zone, resource, is_open, level)) in enumerate(METERS.items()):
        rng = random.Random(seed * 10 + index)
        counter = 1000.0
        day_factor = 1.0
        for step in range(DAYS * 24):
            at = START + timedelta(hours=step)
            if at.hour == 0:
                day_factor = rng.gauss(1, 0.04)
            opened = is_open(at)
            use = level(at, opened) * day_factor * max(0.0, rng.gauss(1, 0.07 if opened else 0.12))
            use += sum(extra * max(0.0, rng.gauss(1, 0.05)) for _, m, _, first, end, extra in EVENTS if m == meter and first <= at < end)
            if resource == "water":
                value = "" if at in MISSING.get(meter, ()) else round(use, 1)
                rows["water"].append(dict(date=at.date().isoformat(), hour=at.hour, usage_liters=value, location=zone, meter_id=meter,
                                          scheduled="yes" if opened else "no"))
                continue
            counter = 0.0 if RESETS.get(meter) == at else counter + use
            if at not in MISSING.get(meter, ()):
                rows["energy"].append(dict(timestamp=at.isoformat() + "+05:30", cumulative_kwh=round(counter, 3), zone=zone, meter_id=meter,
                                           scheduled="yes" if opened else "no"))
    expected = dict(
        notice="SYNTHETIC. Injected events for evaluating detection; not detector input.", seed=seed, start=START.date().isoformat(), days=DAYS,
        events=[dict(id=i, meter_id=m, zone=METERS[m][0], resource=METERS[m][1], kind=k, start=a.isoformat(), end=b.isoformat(),
                     extra_per_hour=x) for i, m, k, a, b, x in EVENTS],
        not_anomalies=[dict(meter_id=m, kind="missing readings", at=[t.isoformat() for t in ts]) for m, ts in MISSING.items()]
        + [dict(meter_id=m, kind="meter reset", at=[t.isoformat()]) for m, t in RESETS.items()])
    return rows, expected


def write(folder, seed=SEED):
    rows, expected = generate(seed)
    folder = Path(folder)
    for resource, items in rows.items():
        with (folder / ("demo_%s.csv" % resource)).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(items[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(items)
    (folder / "demo_expected_events.json").write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=DATA)
    parser.add_argument("--seed", type=int, default=SEED)
    args = parser.parse_args()
    write(args.out, args.seed)
