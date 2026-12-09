"""Water and energy analysis of validated observation files (demo and uploads). Detection is core.detection."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from core.data_processor import DEFAULT_ZONE
from core.detection import BASELINE_DAYS, MIN_BASELINE_SAMPLES, OFF_HOURS_RUN, context_key, episodes, off_hours, scan

# (excess above which the level applies, level, severity score). Heuristic display bands, not a risk assessment.
SEVERITY = {True: ((1000, "critical", 10), (500, "high", 30), (200, "medium", 55), (50, "low", 75)),
            False: ((200, "critical", 10), (100, "high", 28), (50, "medium", 52), (10, "low", 72))}
RULE = ("Each hour is compared with the median of earlier hours in the same schedule, occupancy, weekday-class and hour-of-day context "
        "from the previous %d days; at least %d are required (a weekend short of them borrows the same hour of other days with the same "
        "schedule state). A rise above the larger of 4.45 median absolute deviations or 35 %% is reported once it lasts two consecutive "
        "hours, or at once at double the usual level. Daily totals are judged one by one with a 25 %% floor. Findings are advisory." % (
            BASELINE_DAYS, MIN_BASELINE_SAMPLES))


def _known(value):
    return None if value is None or pd.isna(value) else bool(value)


def zone_of(frame):
    """The IANA zone the validated observations were read in; the default only for frames that never went through a validator."""
    return frame.attrs.get("validation", {}).get("timezone") or DEFAULT_ZONE


def local_day_hours(day, tz):
    """Hours in a local calendar day of the zone: 24, or 23 and 25 where daylight saving changes."""
    zone_info, first = ZoneInfo(tz), date.fromisoformat(str(day)[:10])
    start, after = (datetime.combine(d, time(), zone_info).astimezone(timezone.utc) for d in (first, first + timedelta(days=1)))
    return round((after - start).total_seconds() / 3600)


def prepare(frame):
    """Accept the minimal date/hour shape as hourly interval observations. Pre-filled label columns are not read."""
    if "reading_type" in frame:
        return frame
    zone_name = zone_of(frame)
    frame = frame.copy()
    frame["reading_type"] = "interval"
    dates = pd.to_datetime(frame["date"], errors="coerce")
    if dates.notna().all() and frame["hour"].notna().all():
        local = dates + pd.to_timedelta(frame["hour"].astype(int), unit="h")
        frame["timestamp"] = local.dt.tz_localize(zone_name).dt.tz_convert("UTC")
    return frame


def observation_cells(frame, metric, zone, kind, tz=DEFAULT_ZONE):
    """{(meter, zone): {local period start: cell}}. Reading-estimated rows (other than rate integrations), monthly bills and
    interval rows without an hour are left out of detection; they still count in totals."""
    meters = defaultdict(dict)
    if kind == "monthly":
        return meters
    hourly = kind != "daily"
    for row, local in zip(frame.to_dict("records"), frame["timestamp"].dt.tz_convert(tz)):
        if row.get("estimated") == True and kind != "rate" or hourly and pd.isna(row["hour"]):
            continue
        start = local.to_pydatetime().replace(minute=0, second=0, microsecond=0) if hourly else local.to_pydatetime().replace(
            hour=0, minute=0, second=0, microsecond=0)
        if hourly:
            # A fixed UTC offset keeps the two hours of a daylight-saving fall-back distinct, as meter ingestion does.
            start = start.replace(tzinfo=timezone(start.utcoffset()))
        cell = meters[(row.get("device_id") or row[zone], row[zone])].setdefault(start, dict(
            total=0.0, seconds=0.0, scheduled=_known(row.get("scheduled")), occupied=_known(row.get("occupied")),
            meter_id=row.get("device_id"), date=row["date"], at=row["timestamp"], estimated=row.get("estimated") == True))
        cell["total"] += float(row[metric])
        seconds = row.get("interval_seconds")
        cell["seconds"] += 0 if seconds is None or pd.isna(seconds) else float(seconds)
    for cells in meters.values():
        for cell in cells.values():
            # A reading spanning more than an hour is compared as an hourly average, then scaled back.
            cell["span"] = cell["seconds"] / 3600 if hourly and cell["seconds"] > 3600 else 1.0
            cell["value"] = cell["total"] / cell["span"]
    return meters


def detect(meters, *, water, hourly):
    """Run the shared rule over every meter. Returns (episode findings, sustained off-hours findings, periods judged)."""
    quantity, excess_key, total_key = (("L", "estimated_waste_liters", "total_flow_liters") if water else ("kWh", "wasted_kwh", "total_kwh"))
    digits = 1 if water else 2
    place = "location" if water else "zone"
    step = timedelta(hours=1) if hourly else timedelta(days=1)
    findings, sustained, judged = [], [], 0
    for (meter, name), cells in meters.items():
        verdicts = scan(cells, lambda start, cell: context_key(cell["scheduled"], start, cell["occupied"], hourly), hourly=hourly)
        judged += len(verdicts)
        flagged = [start for start, v in verdicts.items() if v["abnormal"] and v["deviation"] > 0]
        for run in episodes(flagged, step):
            inactive = longest = 0
            for start in run:
                inactive = inactive + 1 if cells[start]["scheduled"] is False and cells[start]["occupied"] is not True else 0
                longest = max(longest, inactive)
            first = cells[run[0]]
            expected = sum(verdicts[h]["median"] * cells[h]["span"] for h in run)
            total = sum(cells[h]["total"] for h in run)
            findings.append({
                place: name, "meter_id": first["meter_id"], "date": first["date"], "timestamp": first["at"].isoformat(),
                "start": run[0].isoformat(), "end": (run[-1] + step).isoformat(),
                "anomaly_hours": [h.hour for h in run] if hourly else [],
                "duration_hours": round(sum(cells[h]["span"] for h in run), 2) if hourly else None,
                total_key: round(total, digits), "baseline_quantity": round(expected, digits), excess_key: round(total - expected, digits),
                "evidence_status": ("possible_leakage" if water else "persistent_off_hours_load") if longest >= 3 else "abnormal_consumption",
                "schedule_documented": any(cells[h]["scheduled"] is not None for h in run),
                "reference_samples": min(verdicts[h]["samples"] for h in run),
                "estimated_measurement": any(cells[h]["estimated"] for h in run),
                "basis": "Prior observations from same meter/zone, local hour, weekday class and available schedule/occupancy."})
        if hourly:
            sustained += _sustained(cells, name, meter, water, place, quantity)
    findings.sort(key=lambda f: f["timestamp"])
    return findings, sustained, judged


def _sustained(cells, name, meter, water, place, unit):
    """Replay the live off-hours rule at the end of every scheduled-closed hour, once two days of history exist."""
    ordered = sorted(cells)

    def closed(start):
        return cells[start]["scheduled"] is False

    hits = {}
    for start in ordered:
        end = start + timedelta(hours=1)
        if closed(start) and end - ordered[0] >= timedelta(hours=48):
            hit = off_hours(cells, closed, end, resource="water" if water else "energy", ordered=ordered)
            if hit and hit["hours"][-1] == start:
                hits[start] = hit
    out, group = [], []
    for start in sorted(hits):
        if group and start - group[-1] > timedelta(hours=24 - OFF_HOURS_RUN):
            out.append(group)
            group = []
        group.append(start)
    out += [group] if group else []
    return [{place: name, "meter_id": cells[g[0]]["meter_id"], "start": hits[g[0]]["hours"][0].isoformat(),
             "end": (g[-1] + timedelta(hours=1)).isoformat(), "minimum_hourly": round(min(hits[h]["minimum"] for h in g), 3),
             "prior_closed_median": hits[g[0]]["reference"], "unit": unit,
             "basis": "Last four scheduled-closed hours stayed above the earlier closed-hour level."} for g in out]


def analyze_resource_observations(frame, metric, zone, unit):
    """Totals, daily profile, forecast and baseline findings of validated observations."""
    tz = zone_of(frame)
    frame = frame.copy()
    if "timestamp" in frame:
        frame["timestamp"] = pd.to_datetime(frame["timestamp"], utc=True)
    kind = frame["reading_type"].iat[0]
    chronological = frame["timestamp"].notna().all() if "timestamp" in frame else False
    totals = frame.groupby(zone)[metric].sum()
    dates = pd.to_datetime(frame["date"], errors="coerce")
    daily = frame.groupby("date")[metric].sum().sort_index() if chronological and kind != "monthly" else pd.Series(dtype=float)
    valid_daily = chronological and kind == "daily"
    if chronological and kind in {"counter", "rate", "interval"} and "interval_seconds" in frame:
        durations = frame["interval_seconds"]
        exact_hour = durations.eq(3600).all()
        # A local day is complete when every hour of that day has a reading: 24 hours, or 23 or 25 on a daylight-saving change.
        hours_present = frame.groupby(["date", "device_id" if "device_id" in frame else zone])["timestamp"].nunique()
        valid_daily = bool(exact_hour and (hours_present.values == [local_day_hours(day, tz) for day in hours_present.index.get_level_values(0)]).all())
    if valid_daily:
        valid_daily = (not frame.get("estimated", pd.Series(False, index=frame.index)).eq(True).any()
                       and (frame.groupby("date").size() / [local_day_hours(day, tz) for day in sorted(frame["date"].unique())]).nunique() == 1)
        if "device_id" in frame:
            valid_daily = valid_daily and frame.groupby("date")["device_id"].agg(frozenset).nunique() == 1
    complete_daily = daily if valid_daily else pd.Series(dtype=float)
    comparable_history = len(complete_daily) > 1 and (
        pd.to_datetime(complete_daily.index).to_series().diff().dropna() == timedelta(days=1)).all()
    forecast = {"status": "insufficient_data", "basis": "At least 21 consecutive documented daily totals are required."}
    if len(complete_daily) >= 21 and comparable_history:
        values = complete_daily.tolist()
        boundaries = range(len(values) - 7, len(values))
        models = {
            "previous_day": lambda past: past[-1],
            "weekly_seasonal": lambda past: past[-7],
        }
        errors = {name: [abs(model(values[:i]) - values[i]) for i in boundaries] for name, model in models.items()}
        mae = {name: round(sum(rows) / len(rows), 4) for name, rows in errors.items()}
        selected = min(models, key=mae.get)
        estimate = models[selected](values)
        spread = max(errors[selected])
        forecast = {"status": "available", "unit": unit, "next_date": (dates.max() + timedelta(days=1)).date().isoformat(),
                    "model": selected, "estimate": round(estimate, 3), "range": [round(max(0, estimate - spread), 3), round(estimate + spread, 3)],
                    "validation_mae": mae, "validation_days": 7, "basis": "Rolling one-day forecasts. Range uses the maximum observed validation error."}

    water = unit == "L"
    meters = observation_cells(frame, metric, zone, kind, tz) if chronological else {}
    findings, sustained, compared = detect(meters, water=water, hourly=kind != "daily")

    profile = {"unit": unit, "measurement_type": kind, "timezone": tz,
               "records": len(frame), "daily_totals": [{"date": date, "amount": round(float(value), 3)}
                                                       for date, value in daily.tail(90).items()],
               "by_zone": [{"zone": name, "amount": round(float(value), 3)} for name, value in totals.items()],
               "average_daily": round(float(complete_daily.mean()), 3) if not complete_daily.empty else None,
               "minimum_daily": round(float(complete_daily.min()), 3) if not complete_daily.empty else None,
               "maximum_daily": round(float(complete_daily.max()), 3) if not complete_daily.empty else None,
               "daily_variability": round(float(complete_daily.std(ddof=0)), 3) if not complete_daily.empty else None,
               "contiguous_complete_daily_coverage": bool(valid_daily and (len(complete_daily) == 1 or comparable_history)),
               "recent_average_daily": round(float(complete_daily.tail(7).mean()), 3) if comparable_history and len(complete_daily) >= 14 else None,
               "previous_average_daily": round(float(complete_daily.iloc[-14:-7].mean()), 3) if comparable_history and len(complete_daily) >= 14 else None,
               "estimated_quantity": round(float(frame.loc[frame.get("estimated", pd.Series(False, index=frame.index)).eq(True), metric].sum()), 3),
               "off_hours_observed": round(float(frame.loc[frame["scheduled"].eq(False), metric].sum()), 3)
                   if "scheduled" in frame and frame["scheduled"].notna().any() else None,
               "observed_days": int(dates.nunique()),
               "median_inter_sample_seconds": round(float(frame["interval_seconds"].dropna().median()), 2)
                   if "interval_seconds" in frame and frame["interval_seconds"].notna().any() else None,
               "baseline_comparisons": compared,
               "window": [frame["timestamp"].min().isoformat(), frame["timestamp"].max().isoformat()] if chronological else None,
               "daily_basis": ("Submitted daily totals" if kind == "daily" else "Complete comparable hourly coverage")
                   if valid_daily else "Observed samples per local date. Daily coverage may be incomplete.",
               "forecast": forecast}
    if "device_id" in frame:
        profile["by_meter"] = [{"meter_id": meter, "amount": round(float(value), 3)}
                               for meter, value in frame.groupby("device_id")[metric].sum().items()]
    if metric == "usage_kwh" and kind == "rate":
        profile["peak_observed_demand_kw"] = frame.attrs.get("validation", {}).get("peak_observed_demand_kw")
    return profile, findings, sustained


def resource_result(frame, level, *, water, rate, tariff_source, uploaded):
    """The agent result for the demo and for uploads. The same observations give the same findings in both."""
    from core.guardrails import get_disclaimer, get_simulated_notice

    frame = prepare(frame)
    unit, metric, zone = ("L", "usage_liters", "location") if water else ("kWh", "usage_kwh", "zone")
    profile, findings, sustained = analyze_resource_observations(frame, metric, zone, unit)
    available = profile["baseline_comparisons"] > 0
    observed = round(float(frame[metric].sum()), 2)
    excess = round(sum(f["estimated_waste_liters" if water else "wasted_kwh"] for f in findings), 2)
    severity, score = next(((name, s) for limit, name, s in SEVERITY[water] if excess > limit),
                           ("low", SEVERITY[water][-1][2]) if findings else ("none", 95 if water else 92))
    estimate = round(excess * rate, 2) if rate is not None and available else None
    # Reference emission factors apply only to the illustrative demo; uploads need documented factors.
    co2 = None if uploaded or not available else round(excess * (0.001 if water else 0.82), 2)
    basis = ("Compared against matched prior readings. Excess is an inspection signal; avoidable consumption requires verification."
             if available else "Comparable prior meter observations are insufficient to evaluate an anomaly baseline.")
    if findings or sustained:
        recommendation = ("Have authorized facility staff verify scheduled demand and inspect the flagged meter or zone."
                          if water else "Ask qualified facilities staff to compare the flagged load with operating schedules and equipment logs.")
    elif not available:
        recommendation = "Collect comparable timestamped readings and document operating schedules before diagnosing resource loss."
    else:
        recommendation = "Continue monitoring comparable readings and document schedule changes."
    readings = frame.dropna(subset=["hour"]).groupby("hour")[metric].mean()
    validation = frame.attrs.get("validation", {})
    count = "%d episode(s) above baseline" % len(findings)
    return {
        "agent": "Water Leakage Agent" if water else "Energy Optimization Agent",
        "status": "analyzed", "is_uploaded": uploaded, "confidence": None,
        "analysis_level": level["code"], "analysis_level_label": level["label"],
        "anomaly_detection_available": available, "anomaly_detection_reason": None if available else basis,
        "anomaly_events": findings, "off_hours_signals": sustained,
        "total_anomaly_readings": sum(len(f["anomaly_hours"]) or 1 for f in findings),
        "total_wasted_liters" if water else "total_wasted_kwh": excess,
        "total_consumption_liters" if water else "total_consumption_kwh": observed,
        "estimated_cost_inr": estimate, "co2_equivalent_kg": co2,
        "tariff": {"inr_per_unit": rate, "unit": unit, "basis": tariff_source},
        "severity": severity, "severity_score": score,
        "reporting_days": int(frame.loc[frame["date"].notna() & frame["date"].ne("Unknown"), "date"].nunique()) or None,
        "recommendations": [recommendation], "hourly_chart_data": [
            {"hour": int(hour), "avg_usage" if water else "avg_kwh": round(float(value), 3)} for hour, value in readings.items()
        ],
        "reasoning_trace": [f"Step 1 — Summed {len(frame)} validated intervals or aggregates: {observed} {unit}.",
                            f"Step 2 — Baseline detection: {RULE}",
                            f"Step 3 — Judged {profile['baseline_comparisons']} periods: {count}, {excess} {unit} above baseline.",
                            f"Step 4 — {basis}"],
        "war_room_reasoning": basis + (" " + RULE if available else ""),
        "war_room_impact": f"Observed consumption: {observed} {unit}. {count}.",
        "data_notice": "Uploaded historical observations." if uploaded else get_simulated_notice(),
        "disclaimer": get_disclaimer(),
        "resource_profile": profile,
        "input_quality": {key: validation.get(key) for key in (
            "warnings", "missing_values", "duplicates_removed", "counter_resets", "counter_rollovers", "intervals_excluded")},
        "loss_assessment": {"status": "suspected_excess" if findings else "none_detected" if available else "insufficient_evidence",
                            "estimated_excess": excess if available else None, "potential_savings": None, "verified_savings": None, "unit": unit},
    }
