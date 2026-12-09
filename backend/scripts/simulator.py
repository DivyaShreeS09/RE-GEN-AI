"""Virtual hardware simulator for the RE:GEN AI /v1 telemetry interface.

Everything it produces is synthetic. It uses only the real, authenticated HTTP interface: an administrator
credential creates a *simulated* site and devices, each device is enrolled with its single-use code, and
telemetry is posted with the device's own credential. Simulated devices cannot join real sites, and every
stored observation is flagged `simulated`. A successful run says nothing about physical hardware.

    python scripts/simulator.py --url http://127.0.0.1:8000 --admin-token-file admin.jwt --profile hotel \
        --hours 24 --seed 7 --fault leak --fault sensor_outage
"""
import argparse
import json
import math
import random
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

NOTICE = "Synthetic telemetry. This run is not evidence of physical hardware integration."
UTC = timezone.utc
FAULTS = ("leak", "tank_overflow", "low_level", "pump_runtime", "high_power", "sensor_outage", "network_interruption", "duplicates",
          "out_of_order", "counter_reset", "calibration_failure", "malformed", "unauthorized", "temperature_excursion")


# ---------------------------------------------------------------------------- transports
class HttpTransport:
    def __init__(self, base_url, timeout=30):
        self.base_url, self.timeout = base_url.rstrip("/"), timeout

    def request(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base_url + path, data, method=method, headers={"Content-Type": "application/json", **(headers or {})})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                return response.status, json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            try:
                return error.code, json.loads(error.read() or b"{}")
            except ValueError:
                return error.code, {}


class ClientTransport:
    """Adapter for a Starlette/FastAPI TestClient so tests drive the same HTTP contract in-process."""

    def __init__(self, client):
        self.client = client

    def request(self, method, path, body=None, headers=None):
        response = self.client.request(method, path, json=body, headers=headers or {})
        try:
            return response.status_code, response.json()
        except ValueError:
            return response.status_code, {}


# ------------------------------------------------------------------------------- faults
@dataclass(frozen=True)
class Fault:
    name: str
    start: datetime
    end: datetime
    params: dict = field(default_factory=dict)
    device: str | None = None   # restrict to one device name; None applies to every device

    def active(self, moment, device=None):
        return self.start <= moment < self.end and self.device in (None, device)


def hit(faults, name, moment, device=None):
    return next((f for f in faults if f.name == name and f.active(moment, device)), None)


# -------------------------------------------------------------------------------- models
def bump(local):
    hour = local.hour + local.minute / 60
    return math.sin(math.pi * (hour - 6) / 16) if 6 <= hour < 22 else 0.0


def metric(key, quantity, kind, step, **extra):
    return dict(key=key, quantity=quantity, kind=kind, expected_interval_s=step, **extra)


class Model:
    """Physical model advanced in one-minute substeps so hysteresis and counters behave at any reporting step."""

    def __init__(self, rng, start, tz, step):
        self.rng, self.t, self.tz, self.step = rng, start, tz, step

    def advance(self, until, faults, device):
        while self.t < until:
            self.sub(self.t.astimezone(self.tz), faults, device)
            self.t += timedelta(seconds=60)

    def reset_counters(self):
        pass


class Hydraulics(Model):
    def __init__(self, rng, start, tz, step, tank_l=5000.0, pump_lpm=60.0, peak_lpm=18.0, night_lpm=0.3, unit="L", sunday_factor=1.0):
        super().__init__(rng, start, tz, step)
        self.cap, self.pump_lpm, self.peak, self.night, self.unit, self.sunday = tank_l, pump_lpm, peak_lpm, night_lpm, unit, sunday_factor
        self.level, self.on, self.counter, self.flow = 0.6 * tank_l, False, rng.uniform(5000, 20000), 0.0
        self.pump = self

    def metrics(self):
        return [metric("tank_level", "tank_level_pct", "instant", self.step), metric("pump", "equipment_state", "state", self.step),
                metric("flow", "water_flow", "instant", self.step), metric("water", "water_volume", "counter", self.step)]

    def sub(self, local, faults, device):
        t = self.t
        factor = self.sunday if local.weekday() == 6 else 1.0
        demand = (self.night + (self.peak - self.night) * bump(local) * factor) * (1 + self.rng.gauss(0, 0.05))
        leak = hit(faults, "leak", t, device)
        draw = demand + (leak.params.get("lpm", 4.0) if leak else 0.0)
        low = hit(faults, "low_level", t, device)
        draw += low.params.get("extra_lpm", 40.0) if low else 0.0
        if low:
            self.on = False
        elif hit(faults, "tank_overflow", t, device) or hit(faults, "pump_runtime", t, device):
            self.on = True
        elif self.level < 0.3 * self.cap:
            self.on = True
        elif self.level >= 0.9 * self.cap:
            self.on = False
        inflow = self.pump_lpm if self.on else 0.0
        if hit(faults, "pump_runtime", t, device) and not hit(faults, "tank_overflow", t, device):
            inflow = min(self.pump_lpm, draw)   # bypass valve: pump runs but the tank level holds
        self.level = min(self.cap, max(0.0, self.level + inflow - draw))
        self.counter += draw
        self.flow = draw

    def reset_counters(self):
        self.counter = 0.0

    def emit(self):
        scale = 1000.0 if self.unit == "m3" else 1.0
        return [("tank_level", round(100 * self.level / self.cap, 2), "%"), ("pump", self.on, "state"),
                ("flow", round(self.flow, 3), "L/min"), ("water", round(self.counter / scale, 3), self.unit)]


class Electrical(Model):
    def __init__(self, rng, start, tz, step, hydraulics=None, base_kw=6.0, peak_kw=16.0, pump_kw=5.5):
        super().__init__(rng, start, tz, step)
        self.h, self.base, self.peak, self.pump_kw = hydraulics, base_kw, peak_kw, pump_kw
        self.energy, self.kw, self.volts, self.pf = rng.uniform(1000, 9000), 0.0, 230.0, 0.92

    def metrics(self):
        return [metric("power", "electricity_power", "instant", self.step), metric("energy", "electricity_energy", "counter", self.step),
                metric("voltage", "voltage", "instant", self.step), metric("current", "current", "instant", self.step),
                metric("power_factor", "power_factor", "instant", self.step)]

    def sub(self, local, faults, device):
        kw = self.base + (self.peak - self.base) * max(0.0, bump(local)) + (self.pump_kw if self.h and self.h.on else 0.0)
        kw = max(0.1, kw + self.rng.gauss(0, 0.3))
        surge = hit(faults, "high_power", self.t, device)
        self.kw = kw * (surge.params.get("factor", 3.0) if surge else 1.0)
        self.energy += self.kw / 60
        self.volts, self.pf = 230 + self.rng.gauss(0, 2), min(1.0, max(0.5, 0.92 + self.rng.gauss(0, 0.01)))

    def reset_counters(self):
        self.energy = 0.0

    def emit(self):
        return [("power", round(self.kw, 3), "kW"), ("energy", round(self.energy, 3), "kWh"), ("voltage", round(self.volts, 1), "V"),
                ("current", round(self.kw * 1000 / (self.volts * self.pf), 2), "A"), ("power_factor", round(self.pf, 3), "ratio")]


class Ambient(Model):
    def __init__(self, rng, start, tz, step, base_c=24.0, capacity=200):
        super().__init__(rng, start, tz, step)
        self.base, self.capacity, self.temp, self.rh, self.people = base_c, capacity, base_c, 50.0, 0

    def metrics(self):
        return [metric("temperature", "temperature", "instant", self.step), metric("humidity", "humidity", "instant", self.step),
                metric("occupancy", "occupancy", "instant", self.step)]

    def sub(self, local, faults, device):
        excursion = hit(faults, "temperature_excursion", self.t, device)
        self.temp = self.base + 2 * math.sin(math.pi * (local.hour - 8) / 12) + self.rng.gauss(0, 0.2) + (excursion.params.get("offset_c", 8.0) if excursion else 0.0)
        self.rh = min(100.0, max(0.0, 50 + self.rng.gauss(0, 2)))
        self.people = int(self.capacity * max(0.0, bump(local)) * (1 + self.rng.gauss(0, 0.05)))

    def emit(self):
        return [("temperature", round(self.temp, 2), "degC"), ("humidity", round(self.rh, 1), "%RH"), ("occupancy", max(0, self.people), "count")]


class Solar(Model):
    def __init__(self, rng, start, tz, step, peak_kw=12.0):
        super().__init__(rng, start, tz, step)
        self.peak, self.kw, self.energy = peak_kw, 0.0, rng.uniform(100, 900)

    def metrics(self):
        return [metric("solar_power", "solar_power", "instant", self.step), metric("solar_energy", "solar_energy", "counter", self.step)]

    def sub(self, local, faults, device):
        sun = max(0.0, math.sin(math.pi * (local.hour + local.minute / 60 - 6) / 12)) if 6 <= local.hour < 18 else 0.0
        self.kw = max(0.0, self.peak * sun * (1 + self.rng.gauss(0, 0.05)))
        self.energy += self.kw / 60

    def reset_counters(self):
        self.energy = 0.0

    def emit(self):
        return [("solar_power", round(self.kw, 3), "kW"), ("solar_energy", round(self.energy, 3), "kWh")]


class WasteBin(Model):
    def __init__(self, rng, start, tz, step, kg_per_hour=4.0):
        super().__init__(rng, start, tz, step)
        self.rate, self.kg = kg_per_hour, rng.uniform(0, 500)

    def metrics(self):
        return [metric("waste_weight", "waste_weight", "counter", self.step)]

    def sub(self, local, faults, device):
        self.kg += self.rate / 60 * max(0.1, bump(local)) * (1 + self.rng.gauss(0, 0.1))

    def reset_counters(self):
        self.kg = 0.0

    def emit(self):
        return [("waste_weight", round(self.kg, 3), "kg")]


class Probe(Model):
    """A custom, explicitly bounded measurement (for example brine conductivity)."""

    def __init__(self, rng, start, tz, step, key="brine_conductivity", unit="uS/cm", low=0.0, high=60000.0, base=48000.0):
        super().__init__(rng, start, tz, step)
        self.key, self.unit, self.low, self.high, self.base, self.value = key, unit, low, high, base, base

    def metrics(self):
        return [metric(self.key, "custom", "instant", self.step, custom_unit=self.unit, custom_min=self.low, custom_max=self.high)]

    def sub(self, local, faults, device):
        self.value = min(self.high, max(self.low, self.base + self.rng.gauss(0, 150)))

    def emit(self):
        return [(self.key, round(self.value, 1), self.unit)]


# ------------------------------------------------------------------------------- profiles
def _config(facility_type, pin, timezone_name, thresholds, modules, **extra):
    base = dict(facility_type=facility_type, timezone=timezone_name, currency="INR", pin=pin, thresholds=thresholds, modules=modules,
                schedules=[dict(name="Active hours", days=["mon", "tue", "wed", "thu", "fri", "sat", "sun"], start="06:00", end="22:00")],
                operating_context=dict(label="Synthetic demonstration profile"))
    base.update(extra)
    return base


def _thresholds(limit_kwh=30):
    return [dict(id="tank-overflow", quantity="tank_level_pct", comparator=">=", value=95, severity="critical"),
            dict(id="tank-low", quantity="tank_level_pct", comparator="<=", value=10, severity="warning"),
            dict(id="pump-runtime", quantity="equipment_state", statistic="hourly_on_seconds", comparator=">", value=2700),
            dict(id="abnormal-energy", quantity="electricity_energy", statistic="hourly_delta", comparator=">", value=limit_kwh),
            dict(id="night-flow", quantity="water_volume", statistic="min_hourly_delta", comparator=">", value=120, window_hours=3, outside_schedule=True)]


PROFILES = {
    "university": dict(
        site="Demo campus (simulated)", config=_config("university", "600025", "Asia/Kolkata", _thresholds(), ["water", "energy", "hardware", "benchmarking"],
                                                     schedules=[dict(name="Academic hours", days=["mon", "tue", "wed", "thu", "fri", "sat"], start="06:00", end="22:00")]),
        zones=[("Main academic block", "building", [("Block floor", "floor", [])]), ("Hostel block", "building", [])],
        devices=[("Academic pumping station", 0, [(Hydraulics, dict(peak_lpm=18.0, sunday_factor=0.3)), (Electrical, dict(peak_kw=16.0)), (Solar, {})]),
                 ("Hostel environment", 1, [(Ambient, dict(capacity=400)), (WasteBin, {})])]),
    "apartment": dict(
        site="Demo residential community (simulated)", config=_config("apartment", "560001", "Asia/Kolkata", _thresholds(), ["water", "energy", "hardware", "waste_to_wealth"]),
        zones=[("Tower A", "building", [("Pump room", "room", [])]), ("Common area", "area", [])],
        devices=[("Tower pumping", 0, [(Hydraulics, dict(tank_l=8000.0, peak_lpm=25.0)), (Electrical, dict(base_kw=4.0, peak_kw=12.0))]),
                 ("Common area meters", 1, [(Ambient, dict(capacity=120)), (WasteBin, dict(kg_per_hour=6.0))])]),
    "hotel": dict(
        site="Demo hotel (simulated)", config=_config("hotel", "403001", "Asia/Kolkata", _thresholds(40), ["water", "energy", "hardware", "benchmarking"]),
        zones=[("Guest wing", "building", [("Plant room", "room", [])]), ("Laundry", "area", [])],
        devices=[("Hotel water and power", 0, [(Hydraulics, dict(tank_l=10000.0, peak_lpm=30.0, unit="m3")), (Electrical, dict(base_kw=8.0, peak_kw=18.0)), (Solar, dict(peak_kw=8.0))]),
                 ("Guest wing environment", 0, [(Ambient, dict(capacity=180, base_c=23.0)), (WasteBin, dict(kg_per_hour=9.0))])]),
    "custom": dict(
        site="Demo cold-storage plant (simulated)", config=_config(
            "custom", None, "Asia/Kolkata",
            [dict(id="cold-room-warm", quantity="temperature", comparator=">", value=8, severity="critical"),
             dict(id="brine-conductivity", quantity="custom:brine_conductivity", comparator="<", value=40000, severity="warning"),
             dict(id="abnormal-energy", quantity="electricity_energy", statistic="hourly_delta", comparator=">", value=30)],
            ["water", "energy", "hardware"], schedules=[dict(name="Shifts", days=["mon", "tue", "wed", "thu", "fri", "sat"], start="06:00", end="22:00")]),
        zones=[("Cold room", "room", [("Compressor deck", "area", [])])],
        devices=[("Cold room monitor", 0, [(Ambient, dict(base_c=3.0, capacity=0)), (Probe, {})]),
                 ("Compressor power", 0, [(Electrical, dict(base_kw=7.0, peak_kw=14.0, pump_kw=0.0)), (WasteBin, dict(kg_per_hour=2.0))])]),
}


# ------------------------------------------------------------------------------ simulator
@dataclass
class SimDevice:
    id: str
    token: str
    name: str
    models: list
    outbox: list = field(default_factory=list)
    sent: list = field(default_factory=list)
    batch_no: int = 0
    stats: dict = field(default_factory=lambda: dict(accepted=0, duplicate=0, conflict=0, rejected=0, replayed_batches=0, http_errors=0, batches=0))


@dataclass
class SimSite:
    id: str
    profile: str
    timezone: str
    devices: list


class Simulator:
    def __init__(self, transport, admin_headers, seed=1):
        self.transport, self.admin, self.seed = transport, admin_headers, seed

    def _admin(self, method, path, body=None):
        status, data = self.transport.request(method, path, body, self.admin)
        if status >= 300:
            raise RuntimeError("Administrator request failed (%s %s): %s" % (method, path, status))
        return data

    def provision(self, profile, suffix=""):
        spec = PROFILES[profile]
        site = self._admin("POST", "/v1/sites", dict(name=spec["site"] + suffix, data_origin="simulated", config=spec["config"]))["id"]
        zone_ids = []

        def build(nodes, parent):
            for name, kind, children in nodes:
                made = self._admin("POST", "/v1/sites/%s/zones" % site, dict(name=name, kind=kind, parent_id=parent))["id"]
                zone_ids.append(made)
                build(children, made)
        build(spec["zones"], None)
        return site, spec, zone_ids

    def _models(self, profile, index, specs, begin, tz, step):
        rng, built = random.Random("%s:%s:%s" % (self.seed, profile, index)), []
        for cls, kwargs in specs:
            extra = {"hydraulics": next((m for m in built if isinstance(m, Hydraulics)), None)} if cls is Electrical else {}
            built.append(cls(rng, begin, tz, step, **kwargs, **extra))
        return built

    def reset(self, sim, begin, step_s=300):
        """Rebuild each device's seeded models so the same window can be replayed against the same devices."""
        tz = ZoneInfo(sim.timezone)
        for index, device in enumerate(sim.devices):
            device.models = self._models(sim.profile, index, PROFILES[sim.profile]["devices"][index][2], begin, tz, step_s)
            device.outbox, device.sent, device.batch_no = [], [], 0
            device.stats = dict.fromkeys(device.stats, 0)

    def start(self, profile, begin, step_s=300, suffix=""):
        site, spec, zone_ids = self.provision(profile, suffix)
        tz = ZoneInfo(spec["config"]["timezone"])
        devices = []
        for index, (name, zone, models) in enumerate(spec["devices"]):
            built = self._models(profile, index, models, begin, tz, step_s)
            created = self._admin("POST", "/v1/devices", dict(name=name, site_id=site, zone_id=zone_ids[zone], simulated=True,
                                                              heartbeat_interval_s=step_s, metrics=[m for model in built for m in model.metrics()]))
            status, enrolled = self.transport.request("POST", "/v1/provision", dict(device_id=created["id"], enrollment_code=created["enrollment_code"], firmware="simulator-1"))
            if status != 200:
                raise RuntimeError("Enrollment failed.")
            devices.append(SimDevice(created["id"], enrolled["device_token"], name, built))
        return SimSite(site, profile, spec["config"]["timezone"], devices)

    def run(self, sim, begin, end, step_s=300, faults=(), flush_s=3600):
        """Advance simulated time, buffering readings and delivering them like an edge gateway would."""
        faults = list(faults)
        for device in sim.devices:
            self._admin("POST", "/v1/devices/%s/calibrations" % device.id, dict(
                performed_at=(begin - timedelta(days=1)).isoformat(), valid_until=(end + timedelta(days=365)).isoformat(), status="pass",
                reference="SIMULATED-CALIBRATION", standard="synthetic"))
        probes, started, calibrated = [], set(), set()
        t, next_flush = begin, begin + timedelta(seconds=flush_s)
        while t < end:
            t += timedelta(seconds=step_s)
            for device in sim.devices:
                while device.models[0].t < t:     # advance every model one minute at a time so pump and load stay coupled
                    for model in device.models:
                        model.advance(model.t + timedelta(seconds=60), faults, device.name)
                for fault in faults:
                    if fault.active(t, device.name) and (fault.name, device.id, fault.start) not in started:
                        started.add((fault.name, device.id, fault.start))
                        if fault.name == "counter_reset":
                            for model in device.models:
                                model.reset_counters()
                        elif fault.name == "calibration_failure":
                            self._admin("POST", "/v1/devices/%s/calibrations" % device.id, dict(
                                performed_at=t.isoformat(), valid_until=(t + timedelta(days=365)).isoformat(), status="fail",
                                reference="SIMULATED-FAILED-CHECK", standard="synthetic"))
                        elif fault.name in ("malformed", "unauthorized"):
                            probes.append(self._probe(fault.name, device))
                if hit(faults, "sensor_outage", t, device.name):
                    continue
                for model in device.models:
                    for key, value, unit in model.emit():
                        device.outbox.append(dict(metric=key, observed_at=t.isoformat(), value=value, unit=unit))
                if hit(faults, "duplicates", t, device.name) and device.sent:
                    device.outbox.extend(random.Random("%s:%s" % (self.seed, t)).sample(device.sent, min(5, len(device.sent))))
            if t >= next_flush:
                self._flush(sim, t, faults)
                next_flush += timedelta(seconds=flush_s)
        self._flush(sim, end, faults)
        return dict(notice=NOTICE, physical_integration_verified=False, site_id=sim.id, profile=sim.profile, seed=self.seed,
                    window=[begin.isoformat(), end.isoformat()], faults=[f.name for f in faults], probes=probes,
                    undelivered={d.name: len(d.outbox) for d in sim.devices if d.outbox}, devices={d.name: dict(d.stats, id=d.id) for d in sim.devices})

    def _flush(self, sim, now, faults):
        for device in sim.devices:
            if hit(faults, "network_interruption", now, device.name) or not device.outbox:
                continue
            queue, device.outbox = device.outbox, []
            parts = [queue]
            if hit(faults, "out_of_order", now, device.name) and len(queue) > 1:
                half = len(queue) // 2
                parts = [queue[half:], queue[:half]]   # newest readings first: the older half arrives late
            for part in parts:
                for i in range(0, len(part), 500):
                    self._send(device, part[i:i + 500])

    def _send(self, device, chunk):
        device.batch_no += 1
        status, body = self.transport.request("POST", "/v1/devices/%s/telemetry" % device.id, dict(
            batch_id="sim-%s-%s-%d" % (self.seed, device.id[:8], device.batch_no), sent_at=datetime.now(UTC).isoformat(), observations=chunk),
            {"Authorization": "Bearer " + device.token})
        device.stats["batches"] += 1
        if status != 200:
            device.stats["http_errors"] += 1
            device.outbox = chunk + device.outbox   # keep for retry
            return
        device.stats["replayed_batches"] += bool(body.get("replayed"))
        for key in ("accepted", "duplicate", "conflict", "rejected"):
            device.stats[key] += body.get(key, 0)
        device.sent = (device.sent + chunk)[-200:]

    def _probe(self, kind, device):
        path = "/v1/devices/%s/telemetry" % device.id
        if kind == "unauthorized":
            status, _ = self.transport.request("POST", path, dict(batch_id="probe-unauthorized", sent_at=datetime.now(UTC).isoformat(),
                                                                  observations=[dict(metric="x", observed_at=datetime.now(UTC).isoformat(), value=1, unit="L")]),
                                               {"Authorization": "Bearer rgd_%s.wrong" % device.id})
            return dict(kind=kind, device=device.name, expected=401, actual=status)
        status, _ = self.transport.request("POST", path, dict(batch_id="probe-malformed", observations="not-a-list"), {"Authorization": "Bearer " + device.token})
        return dict(kind=kind, device=device.name, expected=422, actual=status)


def last_local(hour, minute, tz_name, now=None):
    """Most recent past instant whose wall-clock time in the zone is hour:minute (for reproducible windows)."""
    zone = ZoneInfo(tz_name)
    now = (now or datetime.now(UTC)).astimezone(zone)
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return (candidate if candidate <= now else candidate - timedelta(days=1)).astimezone(UTC)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", required=True)
    parser.add_argument("--admin-token-file", required=True, help="File holding an administrator bearer token for the target tenant.")
    parser.add_argument("--profile", choices=sorted(PROFILES), required=True)
    parser.add_argument("--hours", type=int, default=24)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--step", type=int, default=300)
    parser.add_argument("--fault", action="append", default=[], choices=FAULTS, help="Fault covering the final quarter of the window.")
    args = parser.parse_args()
    with open(args.admin_token_file, encoding="utf-8") as handle:
        admin = {"Authorization": "Bearer " + handle.read().strip()}
    end = datetime.now(UTC).replace(second=0, microsecond=0)
    begin = end - timedelta(hours=args.hours)
    window = timedelta(hours=args.hours) / 4
    faults = [Fault(name, end - window, end) for name in args.fault]
    simulator = Simulator(HttpTransport(args.url), admin, args.seed)
    sim = simulator.start(args.profile, begin, args.step, suffix=" " + end.strftime("%Y%m%d%H%M"))
    print(json.dumps(simulator.run(sim, begin, end, args.step, faults), indent=1))


if __name__ == "__main__":
    main()
