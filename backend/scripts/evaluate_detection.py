"""Score the shared detector against independently defined events. Run from backend/:

    python scripts/evaluate_detection.py [--seeds 50]

Hour level: an hour is positive if it lies inside an injected event. Event level: an event counts as found if at least one
of its hours is flagged; a false alarm is a flagged episode touching no event. Synthetic data only: these figures say how
the rule behaves on these patterns, not how accurate it would be in a real building.
"""
import argparse
import csv
import io
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from core.anomaly_detection import analyze_resource_observations, prepare  # noqa: E402
from core.data_processor import validate_energy_df, validate_water_df  # noqa: E402
from scripts.make_demo_data import SEED, generate  # noqa: E402

CHECKS = {"water": (validate_water_df, "usage_liters", "location", "L"), "energy": (validate_energy_df, "usage_kwh", "zone", "kWh")}


def _frame(rows):
    text = io.StringIO()
    writer = csv.DictWriter(text, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return pd.read_csv(io.StringIO(text.getvalue()), dtype=str)


def flagged_hours(rows, resource):
    """{(meter, local hour)} flagged by the detector, and the flagged episodes as sets of those keys."""
    validate, metric, zone, unit = CHECKS[resource]
    frame, info = validate(_frame(rows))
    assert info["valid"], info["errors"]
    _, findings, _ = analyze_resource_observations(prepare(frame), metric, zone, unit)
    runs = []
    for finding in findings:
        start = datetime.fromisoformat(finding["start"]).replace(tzinfo=None)
        end = datetime.fromisoformat(finding["end"]).replace(tzinfo=None)
        runs.append({(finding["meter_id"], start + timedelta(hours=i)) for i in range(int((end - start).total_seconds() // 3600))})
    return set().union(*runs) if runs else set(), runs


def evaluate(seed=SEED):
    rows, expected = generate(seed)
    report = {}
    for resource in ("water", "energy"):
        found, runs = flagged_hours(rows[resource], resource)
        events = [e for e in expected["events"] if e["resource"] == resource]
        truth = {}
        for e in events:
            at, end = datetime.fromisoformat(e["start"]), datetime.fromisoformat(e["end"])
            while at < end:
                truth[(e["meter_id"], at)] = e["id"]
                at += timedelta(hours=1)
        hit = found & set(truth)
        detected = sorted({truth[k] for k in hit})
        false_runs = [r for r in runs if not r & set(truth)]
        report[resource] = dict(
            hours_true_positive=len(hit), hours_false_positive=len(found - set(truth)), hours_missed=len(set(truth) - found),
            events=len(events), events_found=len(detected), found=detected, missed=[e["id"] for e in events if e["id"] not in detected],
            false_alarm_episodes=len(false_runs), episodes=len(runs),
            per_event={e["id"]: "%d of %d hours" % (sum(truth[k] == e["id"] for k in hit), sum(v == e["id"] for v in truth.values())) for e in events})
    return report


def ratios(true, false, missed):
    return dict(precision=round(true / (true + false), 3) if true + false else None,
                recall=round(true / (true + missed), 3) if true + missed else None)


def summarise(reports):
    out = {}
    for resource in ("water", "energy"):
        total = {key: sum(r[resource][key] for r in reports) for key in
                 ("hours_true_positive", "hours_false_positive", "hours_missed", "events", "events_found", "false_alarm_episodes", "episodes")}
        out[resource] = dict(
            total, hour_level=ratios(total["hours_true_positive"], total["hours_false_positive"], total["hours_missed"]),
            event_level=ratios(total["events_found"], total["false_alarm_episodes"], total["events"] - total["events_found"]))
    return out


def labelled_fixtures():
    """The earlier labelled sample week, with its labels withheld from the detector."""
    folder = Path(__file__).resolve().parent.parent / "tests" / "fixtures"
    out = {}
    for resource in ("water", "energy"):
        raw = pd.read_csv(folder / ("labelled_%s_week.csv" % resource), dtype=str)
        validate, metric, zone, unit = CHECKS[resource]
        frame, info = validate(raw)
        profile, findings, _ = analyze_resource_observations(prepare(frame), metric, zone, unit)
        out[resource] = dict(labelled_hours=int((raw["anomaly"].str.lower() == "true").sum()), periods_judged=profile["baseline_comparisons"],
                             episodes_found=len(findings))
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=50)
    args = parser.parse_args()
    print(json.dumps(dict(
        committed_demo_files=dict(seed=SEED, results=evaluate(), summary=summarise([evaluate()])),
        other_seeds=dict(count=args.seeds, summary=summarise([evaluate(seed) for seed in range(1, args.seeds + 1)])),
        earlier_labelled_week=labelled_fixtures()), indent=2))
