# RE:GEN AI — hardware integration handover

For the people connecting real meters and sensors. Software frozen 2026-12-08 on branch `engineering-reconstruction` (not committed or deployed). **Hardware contract version 1.** Everything so far was proven with software senders and simulated data only.

## Start here

| Need | Where |
|---|---|
| The contract: fields, units, status codes, retries, timestamps | **Appendix below** (complete; copied unchanged from `docs/FACILITY_AND_HARDWARE_GUIDE.md` section 4) |
| What the server enforces, machine-readable | `GET /v1/interface` (no credential) |
| Facility setup and device registration | same guide, sections 2 and 3 |
| A working sender to copy or wrap | `backend/scripts/reference_gateway.py` (Python standard library only) |
| Starting and running the server | `docs/AUDIT_REPORT.md` section 11, `docs/OPERATIONS.md` |
| Limits and open defects | `docs/AUDIT_REPORT.md` sections 6.4 and 7 |

## Rules a sender must follow

- HTTPS with certificate verification; never follow redirects.
- Write each reading to durable storage before sending; delete it only when the server acknowledges that batch id.
- Freeze a batch and resend it unchanged. Honour `Retry-After` on 429 and 503; back off with jitter, at most 5 minutes.
- On 401 stop, keep the backlog and alert staff. Never log the credential or put it on a command line.
- Timestamps carry an offset; keep the clock synchronised.
- The interface only receives. Nothing in the platform controls equipment, and nothing should be wired to.

## First device

1. An administrator registers it (`POST /v1/devices`) and receives a single-use enrollment code.
2. The installer exchanges the code (`POST /v1/provision`) and stores the returned token in a file only the sending service can read.
3. Record calibration evidence (`POST /v1/devices/{id}/calibrations`).
4. Send:

```
python scripts/reference_gateway.py --db buffer.db --url https://<host>/api \
    --device <device_id> --token-file token.txt --read-jsonl readings.jsonl
```

One line of `readings.jsonl`: `{"metric": "water_total", "observed_at": "2026-12-07T10:00:00+05:30", "value": 12.4, "unit": "m3"}`

The gateway logs delivery failures, recovery, refused credentials and readings it set aside, without values or credentials. Sensor drivers, scheduling, time synchronisation and file permissions are yours.

## Keep the pilot inside what was tested

- Up to 17 uploads per second in total, 12 readings each (for example 200 devices every 15 s).
- Preferably 200 devices or fewer per site.
- Server: 4 API processes (`REGEN_API_WORKERS=4`; the default is 2). Measure again on the pilot host first.
- Default per-device limits: 120 requests and 6,000 readings a minute. Enrolling more than about 100 devices from one address must be paced.

## Commissioning gates (none is satisfied by software tests)

Complete the checklist in `docs/AUDIT_REPORT.md` section 9. In short: calibrated meters with a witnessed comparison against the stored values; a real network cut and power cycle with no gap or duplicate; credential rotation and revocation on the physical device; certificates from a real authority; installation safety signed off by the facility's authorized person.

## Frozen configuration (as tested)

| Item | Value |
|---|---|
| Stack | `compose.release.yaml`: PostgreSQL 17, API, monitor, mission worker, nginx frontend; schema revision 7 |
| API processes | `REGEN_API_WORKERS=4` (the image default is 2: set it) |
| Database pool | `REGEN_DB_POOL_SIZE=10`, `REGEN_DB_MAX_OVERFLOW=10`; PostgreSQL `max_connections=200` |
| Threads | `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1` (in the image); `REGEN_API_PIDS_LIMIT=512` |
| Memory limits | backend 2 GiB as tested (use `REGEN_API_MEM_LIMIT=3g` for large sites: **not itself tested**); PostgreSQL 1 GiB; monitor 1 GiB; mission worker 768 MiB |
| Pilot capacity | up to **17 uploads/s** of 12 readings (3 of 3 runs, P95 109-132 ms); 100 dashboard users; preferably 200 devices or fewer per site |
| Not dependable | 33/s met the 500 ms P95 target in 3 of 4 runs, 66/s in 5 of 10 |
| Tested on | one 24-thread laptop, Docker Desktop with 8 GB, simulated devices; **re-measure on the pilot host** |

## Known defects at freeze

| Severity | Item |
|---|---|
| Medium | Latency not dependable above the pilot capacity; cause of some earlier multi-second stalls not established |
| Medium | A 1,000-device site takes 16-53 s to analyse or report when not cached |
| Medium | API processes reach about 590 MiB after large-site work and keep it |
| Medium | Rollup storage is large; raw readings are deleted after retention and there is no built-in archive |
| Low | A monitoring run cut off by a database outage stays marked "running" |
| Low | A silent tank raises both a stale-sensor finding and "tank level unavailable" |
| Low | A stored "late" flag on a reading can be out of date (totals are unaffected) |
| By design | Notifications are at-least-once: receivers must deduplicate |

The last low-tank alert change was made after the 45-minute soak; it is covered by tests only.

## External blockers

Calibrated physical meters with a witnessed comparison; a real network cut and power cycle; credential rotation on a physical device; a real identity provider; certificates from a real authority and their rotation; real email and webhook receivers; backup, restore and load testing on the pilot host; independent penetration test; manual accessibility audit; privacy and legal review; high availability and a support rota.

## Local startup (Windows PowerShell)

**Synthetic demo on one PC** (local only, temporary database that is discarded, no cloud AI). Executed at freeze. The monitoring worker is not started: use "Evaluate now" in the UI.

Window 1, API:

```powershell
cd C:\Users\shree\Downloads\RE-GEN-AI\backend
$env:REGEN_ENV="development"; $env:REGEN_DEV_IDENTITY="1"; $env:REGEN_DEMO_ROLE="admin"
$env:GEMINI_API_KEY=""; $env:GROQ_API_KEY=""; $env:SLACK_WEBHOOK_URL=""
.\.venv\Scripts\python.exe scripts\local_demo.py
```

Window 2, interface, then open http://127.0.0.1:15173 :

```powershell
cd C:\Users\shree\Downloads\RE-GEN-AI\frontend
$env:VITE_LOCAL_IDENTITY="1"
& "$HOME\dev-tools\node-v22.22.0-win-x64\node.exe" node_modules\vite\bin\vite.js --host 127.0.0.1 --port 15173 --strictPort
```

**Release stack** (production mode: needs a real identity provider and, for devices, a TLS proxy). Create privately, outside the repository, a folder holding:

- `postgres.env`: `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB`
- `backend.env`: `REGEN_ENV=production`, `DATABASE_URL` (PostgreSQL, host `postgres`), `REGEN_AUTH_ISSUER`, `REGEN_AUTH_AUDIENCE`, `REGEN_AUTH_CERT_FILE=/run/regen/auth-cert.pem`, `ALLOWED_ORIGINS` (https), `REGEN_API_WORKERS=4`; see `backend\.env.example`
- `auth-cert.pem`: the identity provider's public signing certificate

```powershell
cd C:\Users\shree\Downloads\RE-GEN-AI
$env:REGEN_RELEASE_DIR="C:\secure\regen-release"
$env:REGEN_API_MEM_LIMIT="3g"
$env:VITE_OIDC_CLIENT_ID="<client id>"; $env:VITE_OIDC_AUTHORIZE_URL="<authorize url>"; $env:VITE_OIDC_TOKEN_URL="<token url>"
$env:VITE_OIDC_LOGOUT_URL="<logout url>"    # optional: without it, sign-out clears this browser only
docker compose -f compose.release.yaml config -q
docker compose -f compose.release.yaml build
docker compose -f compose.release.yaml up -d
docker compose -f compose.release.yaml ps
curl.exe -fsS http://127.0.0.1:8080/api/ready
```

Stop with `docker compose -f compose.release.yaml down` (without `-v`, which would delete the database). TLS: `ops\nginx-tls.conf.example`. Backup and restore scripts in `ops\` are shell scripts: run them from Git Bash.

## Reporting a problem

Send the device id, batch id, HTTP status, the response's `X-Request-ID`, the gateway log lines and the time with offset. Do not send the token.

---

# Appendix: the complete version 1 contract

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
