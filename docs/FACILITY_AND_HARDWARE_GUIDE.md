# RE:GEN AI — Facility configuration, hardware integration and deployment guide

One codebase serves universities, apartments, hotels, offices, hospitals, industrial and commercial sites, and fully custom organisations. Behaviour comes from validated, versioned site configuration, never from per-facility code. All routes below need an identity-provider token (tenant and role claims) unless stated otherwise; mutations need the `admin` role.

## 1. Deploy

1. PostgreSQL 17 for production (`DATABASE_URL`, `REGEN_ENV=production`). SQLite is for isolated tests only.
2. Apply the additive migration before starting: `python -m core.schema` (revision 7). It creates the `facility_*`, `hw_*`, `mon_*`, work-order, `rate_buckets`, `report_jobs` and `access_revocations` tables, drops one redundant index, and never alters or deletes existing data. Take a backup first; restore and re-run is safe (idempotent). An application older than the schema refuses to start (see `docs/OPERATIONS.md`, rollback).
3. Set the limits and `REGEN_TRUSTED_PROXIES` from `backend/.env.example`. Per-user, per-device, anonymous and expensive-endpoint limits are shared by all API processes through the database.
4. Rollups and retention run in the `monitor` worker every 15 minutes. Without it, run `python -m core.hardware --tenant <id>` on a schedule (or `POST /v1/maintenance/run` as a tenant-wide administrator).
5. Do not install `scripts/simulator.py` in production images. Simulated devices are refused when `REGEN_ENV=production` unless `REGEN_ALLOW_SIMULATION=1`.

## 2. Configure a facility (no code changes)

| Step | Call |
|---|---|
| Browse suggestions | `GET /v1/facility-templates` (built-in plus your own). Suggestions only: zones, equipment, schedules, KPIs, denominators. |
| Save your own template | `POST /v1/facility-templates` |
| Create site | `POST /v1/sites` with `config` (facility type, address, PIN, IANA timezone, ISO currency, preferred units, operating context, schedules, holidays, resource streams, tariffs with validity periods, alert thresholds, retention policy, modules, KPIs). `template` and `apply_template_zones` optionally seed structure. |
| Edit configuration | `POST /v1/sites/{id}/config` with `expected_version`; each save is a new immutable version (`GET .../config/versions`). |
| Build hierarchy | `POST /v1/sites/{id}/zones` (any depth, `parent_id`), `POST /v1/zones/{id}/move`, `POST /v1/sites/{id}/assets`, `POST /v1/assets/{id}/maintenance`, `GET /v1/sites/{id}/hierarchy` |

Hierarchy: Tenant → Site → Zone → Subzone (any depth, 12 levels) → Asset → Device. PostgreSQL enforces composite `(tenant, id)` foreign keys so a row can never reference another tenant's parent. Waste-to-Wealth requires a PIN; other modules do not. Tariffs are stored with source and validity and are never inferred. Thresholds use canonical units (section 4).

## 3. Provision a device

1. Administrator: `POST /v1/devices` with `site_id`, optional `zone_id`/`asset_id`, and metric definitions. The response shows a single-use enrollment code once (valid 24 h, locked after 5 wrong attempts; `POST /v1/devices/{id}/enrollment` reissues).
2. Device or installer: `POST /v1/provision` `{device_id, enrollment_code}` returns the credential `rgd_<device_id>.<secret>` once. Only a hash is stored.
3. Calibration evidence: `POST /v1/devices/{id}/calibrations` (pass/fail, reference, validity). Gain and offset are recorded for information; raw readings are never rewritten.
4. Rotate: `POST /v1/devices/{id}/rotate` (optional `grace_seconds` ≤ 3600 keeps the previous credential valid briefly). Revoke: `POST /v1/devices/{id}/revoke`.

Metric definitions, units and the full device-side rules are in section 4.

## 4. Hardware contract — version 1 (frozen for hardware integration)

HTTPS + JSON. Certificates must be verified; redirects must not be followed. Timestamps are ISO 8601 **with an offset**. `GET /v1/interface` (no credential) returns the version, batch limit, quantities, units, statuses and flags the server enforces.

### 4.1 Versioning and compatibility

- The version is the path prefix `/v1`; provisioning returns `api_version: "1"`.
- Within version 1 the server may **add** response fields, quantities, units, flags and optional request fields. A client must ignore response fields it does not know.
- Requests are strict: an unknown field is refused with 422. Send only what is listed here.
- Removing or changing the meaning of a field needs a new path version.
- `firmware` (provisioning and heartbeat, ≤ 64 characters) is recorded for staff. The server does not accept or refuse a device by firmware version; firmware updates are outside this interface.
- The interface is **receive-only**. There is no command, actuation or configuration-push channel, and the platform does not control pumps, valves, breakers or other equipment.

### 4.2 Provisioning and authentication

| Step | Request | Notes |
|---|---|---|
| Register (administrator) | `POST /v1/devices` | Returns `id` and a single-use `enrollment_code` (24 h; locked after 5 wrong attempts) |
| Enrol (device) | `POST /v1/provision` `{"device_id": "...", "enrollment_code": "...", "firmware": "gw-1.0"}` | Returns `device_token` **once**, `api_version`, `heartbeat_interval_s`, `metrics` |
| Authenticate | header `Authorization: Bearer rgd_<device_id>.<secret>` | One credential per device; only its hash is stored |
| Rotate (administrator) | `POST /v1/devices/{id}/rotate` `{"grace_seconds": 600}` | Grace 0–3600 s; deliver the new token to the device out of band |
| Revoke (administrator) | `POST /v1/devices/{id}/revoke` `{"reason": "..."}` | Immediate |

Store the token in a file or secure element readable only by the sending service. Never log it or pass it on a command line.

### 4.3 Metrics, quantities and units

A metric is `key` (`^[a-z0-9][a-z0-9_.-]{0,63}$`), `quantity`, `kind`, and optionally `expected_interval_s` (1–86400), `counter_max`, `max_hold_s` (1–86400). Quantity `custom` needs `custom_unit` (1–16 characters, because every reading carries it), `custom_min`, `custom_max`. **Always set `expected_interval_s`**: coverage (4.6) is judged against it.

| Quantity | Canonical unit | Accepted units | Kinds |
|---|---|---|---|
| `water_volume` | L | L, mL, kL, m3, gal (US) | counter, interval |
| `water_flow` | L/min | L/min, L/s, L/h, m3/h | instant |
| `tank_level_pct` | % | % | instant |
| `tank_level` | m | m, cm, mm | instant |
| `electricity_energy`, `solar_energy` | kWh | Wh, kWh, MWh | counter, interval |
| `electricity_power`, `solar_power` | kW | W, kW, MW | instant |
| `voltage` | V | V, kV | instant |
| `current` | A | A, mA, kA | instant |
| `power_factor` | ratio | ratio (−1…1) | instant |
| `equipment_state` | state | state (0, 1, false, true) | state |
| `runtime` | s | s, min, h | counter, interval |
| `temperature` | degC | degC, degF, K | instant |
| `humidity` | %RH | %RH | instant |
| `waste_weight` | kg | g, kg, t | counter, interval, instant |
| `occupancy` | count | count | instant, counter, interval |

### 4.4 Telemetry

`POST /v1/devices/{device_id}/telemetry`

```json
{"batch_id": "gw-1a2b3c4d-9f86d081884c-1-3",
 "sent_at": "2026-12-07T10:00:05+05:30",
 "observations": [
   {"metric": "water_total", "observed_at": "2026-12-07T10:00:00+05:30", "value": 12.4, "unit": "m3", "seq": 41},
   {"metric": "tank",        "observed_at": "2026-12-07T10:00:00+05:30", "value": 63.5, "unit": "%"},
   {"metric": "pump",        "observed_at": "2026-12-07T10:00:00+05:30", "value": true, "unit": "state"}
 ]}
```

Response (200):

```json
{"batch_id": "gw-1a2b3c4d-9f86d081884c-1-3", "replayed": false, "server_time": "2026-12-07T04:30:05+00:00",
 "clock_drift_seconds": 0.2, "accepted": 3, "duplicate": 0, "conflict": 0, "rejected": 0,
 "results": [{"index": 0, "status": "accepted"}, {"index": 1, "status": "accepted"}, {"index": 2, "status": "accepted"}]}
```

| Field | Rule |
|---|---|
| `batch_id` | `^[A-Za-z0-9_.:-]{8,64}$`, unique per device **for the life of the device**, including after the sender's storage is replaced |
| `sent_at` | Device clock when sending; a difference over 300 s from server time flags the readings `clock_drift` |
| `observations` | 1–500; request body ≤ 256 KiB |
| `observed_at` | Not more than 2 minutes in the future; not older than the site's raw retention (default 90 days) |
| `value` | JSON number or boolean; finite; within the quantity's physical bounds |
| `unit` | One of the accepted units, 1–16 characters |
| `seq` | Optional integer 0…2^62, stored for the sender's own bookkeeping |

Per-reading `status`: `accepted`; `duplicate` (same value already stored at that time); `conflict` (different value: the original is kept and flagged `conflicting_resend`); `rejected` with `reason` `unknown_metric`, `future_timestamp`, `timestamp_too_old`, `unsupported_unit_or_value` or `out_of_range`. Never resend a `conflict` or `rejected` reading unchanged.

**Idempotency.** Freeze a batch before the first attempt and resend it unchanged. The same `batch_id` with the same observations returns the original summary with `replayed: true`; with different observations it returns 409. Independently, `(device, metric, observed_at)` is stored at most once.

**Quality flags** (stored with readings): `late`, `clock_drift`, `uncalibrated`, `calibration_expired`, `calibration_failed`, `counter_reset`, `rollover`, `conflicting_resend`, `simulated`.

### 4.5 Status codes and retry

| Code | Meaning | Sender must |
|---|---|---|
| 200 with this `batch_id` and one result per reading | Processed | Delete the batch; keep rejected/conflicting readings for staff |
| 401 | Credential refused | Stop sending, keep the backlog, alert staff |
| 409 | `batch_id` reused with different content | Set the batch aside for staff; do not retry |
| 413, 422 | Too large or malformed | Set the batch aside; do not retry the same body |
| 429 | Rate limit | Wait `Retry-After` seconds, resend the identical batch |
| 503 | Busy or storage unavailable | Wait `Retry-After` if present (else back off), resend |
| Anything else: network error, 3xx, 400 (plain HTTP in production), 403, 404, 5xx, or a 200 that does not acknowledge the batch | Not delivered | **Keep the data**, back off, alert staff if it persists |

Back off exponentially with jitter, at most 5 minutes between attempts. Header names are case-insensitive (the server sends `retry-after` in lower case).

Default limits per device and minute, shared by all API processes: 120 requests (telemetry and heartbeat together) and 6,000 readings (`REGEN_DEVICE_REQUESTS_PER_MIN`, `REGEN_DEVICE_OBSERVATIONS_PER_MIN`). Per client address: 6,000 requests/minute per API process for telemetry and heartbeat; 120/minute for requests without a valid credential (enrolment, refused tokens), so a site enrolling more than about 100 devices behind one address must pace enrolment.

### 4.6 What a timestamp means, and coverage

Aggregates are only as complete as the readings. Each kind covers time differently; `hold` is `max_hold_s`, else twice `expected_interval_s`, else 3600 s.

| Kind | `observed_at` marks | Time it evidences |
|---|---|---|
| `counter` (cumulative total) | the moment the total was read | the span back to the previous reading, if no longer than `hold`; a longer gap's consumption is kept but marked as a catch-up estimate |
| `interval` (amount per period) | the **end** of the period | the period preceding the timestamp |
| `instant` (sample) | the moment of sampling | the time following it, up to the next sample or one expected interval |
| `state` (on/off) | the moment the state was seen or changed | the time following it, up to `hold` |

So consumption stamped exactly on a boundary belongs to the period that **ends** there. A period is `complete` at ≥ 98 % coverage; `estimated` when covered but affected by a rollover, clock drift, a conflicting resend or a catch-up after a gap; `partial` below 98 % or containing a counter reset; `unavailable` with no data. Missing time is never filled in or treated as zero, and only complete days are used for verified savings.

Counters: a decrease is a reset (the new value is counted since the reset) unless `counter_max` is set and the previous reading was near it, which is a rollover. Aggregation uses 15-minute buckets that fold exactly into local hours, days and months in every IANA zone, daylight-saving days included. Raw readings are removed only after the site's `raw_retention_days`, and only where a stored rollup already covers them.

### 4.7 Heartbeat, health and offline buffering

`POST /v1/devices/{id}/heartbeat` `{"sent_at": "2026-12-07T10:00:00+05:30", "firmware": "gw-1.0", "uptime_s": 86400, "backlog": 0}` → `{"server_time": "...", "clock_drift_seconds": 0.1, "clock_ok": true}`. Send every `heartbeat_interval_s` (default 300). A device is `online` while seen within 2 intervals, `stale` within 5, then `offline`; a metric is `stale` after twice its expected interval.

An edge sender must write each reading to durable storage **before** sending, keep it until acknowledged, send oldest first, and keep its clock synchronised (NTP). Size the buffer for the longest outage the site must survive; readings older than the raw retention are refused. Calibration evidence is recorded separately by an administrator (`POST /v1/devices/{id}/calibrations`: `performed_at`, `valid_until`, `status`, `reference`, optional `metric`, `standard`, `gain`, `offset`); raw readings are never rewritten with it.

### 4.8 Reading data back (staff credential)

`GET /v1/devices/{id}/observations?metric=&start=&end=&limit=&cursor=` (keyset pagination), `GET .../aggregates?metric=&resolution=hour|day|month&start=&end=` (site time zone; each bucket has `status` and `coverage`), `GET .../export.csv`, `GET /v1/sites/{id}/analysis[?as_of=]`. Findings are evidence for staff review, not confirmed faults or savings.

## 5. Reference gateway, simulator and what each proves

- `backend/scripts/reference_gateway.py` (standard library only) implements 4.4, 4.5 and 4.7: durable SQLite queue, validation before queueing so one bad reading cannot condemn a batch, frozen idempotent batches whose ids carry a per-buffer identifier, `Retry-After`, back-off with jitter, pause on a refused credential, dead-letter table, HTTPS only (plain HTTP to the same machine excepted), no redirects. It deletes a reading only on an acknowledgement of its batch.

  ```
  python scripts/reference_gateway.py --db buffer.db --url https://regen.example.org/api \
      --device <device_id> --token-file token.txt --read-jsonl readings.jsonl
  ```

  One line of `readings.jsonl`: `{"metric": "water_total", "observed_at": "2026-12-07T10:00:00+05:30", "value": 12.4, "unit": "m3"}`. It sends what it is given and exits; scheduling, sensor drivers (Modbus, pulse counting and so on), NTP and file permissions belong to the integrator.
- `backend/scripts/simulator.py` creates a **simulated** site (university, apartment, hotel or custom profile), enrols simulated devices and posts through the real interface with reproducible seeds and faults. Simulated rows are flagged and cannot enter real sites.

| Level | What it shows | Status |
|---|---|---|
| Simulator verification (`tests/test_simulator.py`) | Platform behaviour for invented readings and injected faults | Executed in software |
| Software integration verification (`tests/test_gateway.py`) | The reference gateway against the real ingestion code: outage, reboot, lost reply, revocation, rotation, 429, rejections, redirects and portal pages, transient database conflict | Executed in software |
| Physical hardware commissioning (section 7) | Real sensors, wiring, networks, calibration and accuracy | **Not done** |

## 6. Tests

```
cd backend
python -m pytest tests -q -p no:cacheprovider                       # SQLite, offline
REGEN_TEST_POSTGRES=1 REGEN_TEST_POSTGRES_DSN=<private> python -m pytest tests -q -p no:cacheprovider
cd ../frontend && npm ci && npm run lint && npm run test && npm run build
```

## 7. Hardware acceptance gates (not satisfied by any software test)

Real meters or sensors with calibration certificates; a witnessed comparison between a reference reading and the stored value; an unplugged-network drill through the reference gateway; credential rotation and revocation on a physical device; authorised staging backup and restore; hosted HTTPS, proxy limits and certificate rotation.

## 8. After the hardware reports: monitoring, work orders and reports

- **Monitoring** runs in the separate `monitor` service (`scripts/monitor_worker.py`), independent of the dashboard and of every AI provider. Per site: `GET/POST /v1/monitoring/sites/{id}`; alerts: `/v1/monitoring/alerts` (acknowledge, assign, resolve); notifications and channels (in-app always, webhook/email for a tenant-wide administrator); worker health: `GET /v1/monitoring/health`.
- **Maintenance**: `POST /v1/work-orders` from an alert, then investigate, assign, request approval, approve (administrator), start, complete, verify (measured before/after comparison) and close. Projected, avoided, waste-revenue and verified savings are separate totals; physical equipment control stays disabled (`GET /v1/control-policy`).
- **Reports**: `GET /v1/sites/{id}/report?start=&end=` returns a period report with completeness, alerts, work orders and recorded outcomes. For long periods, `POST /v1/sites/{id}/report-jobs` queues the same report for the monitor worker; poll `GET /v1/report-jobs/{id}` and download `.../result` (kept 30 days). Simulated sites carry a SIMULATED banner.
- **Scoped access**: the identity provider must state `app_metadata.regen_sites`: a list of site ids, or `"*"` for organization-wide access. A token without it is refused. See `docs/OPERATIONS.md` section 5.
- Capacity and limits measured so far, and the proxy headers the stack depends on, are in `docs/OPERATIONS.md` section 10.

## 9. Facility analysis views and the shared detection rule

All views are read-only except investigations, require the same sign-in and site scope as the rest of `/v1`, and say what is missing instead of substituting a value.

| View | Endpoint | Needs | Without it |
|---|---|---|---|
| Resource Loss Map | `GET /v1/sites/{id}/loss-map` | Zones; water or electricity meters placed in them | Zone shown as not monitored or insufficient evidence; unplaced meters listed separately |
| Agent War Room | `GET`/`POST /v1/sites/{id}/investigations`; steps, approval and verification on `/analysis-missions` | Current signals | Records that evidence is insufficient or that no signal is raised |
| Action plan | `GET /v1/sites/{id}/action-plan` | Current signals | No recommendation |
| RE:GEN Score | `GET /v1/sites/{id}/score` | At least 7 days of hours judged against a baseline for each enabled resource (about two weeks of history) | No score; each unavailable component explains why |
| Impact projections | `GET /v1/sites/{id}/projections?reduction_pct=` | The same 7 judged days; a dated tariff for money; a sourced emission factor for CO2e; your own reduction assumption for the estimate | That figure is omitted |
| Benchmarking | `GET /v1/sites/{id}/benchmark?days=` | A documented denominator for intensity; a matching published reference and occupancy for comparison | Stated as unavailable |
| Waste-to-Wealth | `GET /v1/sites/{id}/waste-recovery-view` | Collection records | Stated as unavailable; revenue counts receipts only |

**Emission factors** are optional entries in the site configuration (`emission_factors`): `resource` (`water` or `electricity`), `unit`, `kg_co2e_per_unit`, `valid_from`, `source`. No factor ships as a default.

**One detection rule** (`core/detection.py`) serves the demo files, uploads and facility meters. An hour is compared with the median of earlier hours in the same operating context (schedule state, weekday or weekend, hour of day), needing at least 4 samples within 14 days; a weekend short of them borrows the same hour of other days with the same schedule state. An increase counts when it exceeds the larger of 4.45 median absolute deviations or 35 %, and is reported once it lasts two consecutive hours, or at once at double the usual level; a reported run continues while above half that threshold. Missing hours break a run. Data supplied as daily totals is judged day by day with a 25 % floor. A separate check looks for sustained use while scheduled closed. Label or anomaly columns supplied in a file are never read.

Equivalent readings can still give different findings, for these reasons:

- A facility has its own schedule, history, calibration and operating context; an upload has only what is in the file.
- The facility look-back is the requested window (default 14 days).
- **Uploads read local days and hours in a time zone you choose.** The upload form offers any IANA zone, defaults to the selected facility's configured zone, and otherwise shows `Asia/Kolkata` as an editable default. Timestamps that carry a UTC offset keep it; clock times without one are read in the chosen zone, and a daylight-saving transition that makes one ambiguous or non-existent is refused with a request to include the offset. Days are 23, 24 or 25 hours long where the zone says so, as in meter ingestion. Pick the facility's own zone to compare an upload with its meters.
- **A reading stamped exactly on a boundary is read differently.** A meter follows hardware API v1: the reading is the consumption of the interval that ends at the stamp. An uploaded hourly row is read as the hour that starts at its stamp, as most utility exports label them. For hourly readings stamped on the hour, the one reading at each local midnight therefore lands in the previous day for a meter and in the new day for an upload (hand-calculated in `test_upload_timezone.py`); stamps inside the hour, such as 00:30, agree. Compare a file with its meter over whole days with that single reading in mind.
- **Counter resets follow the same rule in both paths.** After a reset (the reading falls by less than half the counter's rollover limit, or no limit is set) only the reading since the reset is counted, as a flagged lower bound; nothing is estimated for the time before it, and it is compared with no hour. A fall that is close to the rollover limit is a rollover and counts the distance through the limit. An increase across a gap or a blank reading is counted by both and compared with no hour. This is the frozen hardware API v1 rule; excluding the reading after a reset altogether would be stricter, but it needs a v1 text change.
- An upload excludes rows the file itself marks as estimated; counter files leave the schedule flag unknown at transition hours.
- The facility treats partly measured hours and readings accumulated across a gap differently from complete hours.
- The off-hours water check can flag with no earlier reference on a live meter, while a file replay starts after 48 hours.

**Findings are advisory.** Measured on synthetic data only (`scripts/detection_benchmark.py`), on 60 seeds not used to design or choose the rule, compared with the previous rule on identical readings:

| Held-out synthetic test | Previous | Current |
|---|---|---|
| False alert episodes per meter per day | 0.224 | 0.021 |
| Event precision / recall / F1 | 0.19 / 0.78 / 0.31 | 0.68 / 0.76 / 0.72 |
| Hour precision / recall / F1 | 0.63 / 0.49 / 0.55 | 0.92 / 0.66 / 0.77 |
| Significant events missed (of 798) | 132 | 14 |
| Median detection delay | 1 h | 1 h |

- **Small drifts are mostly not reported.** An increase of 10–25 % was found 53 times in 320 (previously 184). A slow or small leak needs a meter balance, a night-flow reading by staff or the off-hours check.
- **Noisy meters still produce mostly false alerts.** With more noise and shifted weekend levels, which the design never saw, false alerts fell from 0.355 to 0.151 per meter per day but only 26 % of alert episodes touched a real event.
- A significant event is one at least 100 % above normal, or at least 50 % above for 2 hours or more.
- No field validation has been done. Treat every finding as a request to inspect.
