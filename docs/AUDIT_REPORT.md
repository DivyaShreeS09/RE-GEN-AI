# RE:GEN AI — audit, hardening and release acceptance report

Dates: audit 2026-12-06/07, final hardening 2026-12-07, release-candidate closure and software freeze 2026-12-07/08. Scope: the working tree on branch `engineering-reconstruction` (uncommitted). Every status below cites something that was run, or says it was not. Nothing was committed, pushed, merged or deployed. `README.md` is byte-identical (sha256 `543daa36613f4c4fc40294d03af2879e7fc97bd77c730df16506762b48ab101e`). No Gemini, Groq or other cloud inference was used.

**This report establishes software behaviour on one development machine with simulated devices. It does not establish physical meter accuracy, installation safety, client authorization or real-world savings, it is not a penetration test, and it does not certify the system for commercial use.**

## 1. Release decision

| Question | Decision | Basis |
|---|---|---|
| Software freeze | **Frozen for hardware integration.** Feature development has stopped; further changes only for defects found in commissioning or the pilot. | This report |
| Software | **CONDITIONAL GO: staging and a supervised pilot inside the envelope of section 6.4. NO-GO for unattended production.** A critical defect (H3) was found only in the closure round, by running load against the release containers for the first time, so further defects should be expected under conditions not yet exercised. | Sections 2–7 |
| Hardware integration contract (version 1) | **GO for integration work.** Checked against the frozen release stack over verified TLS (18 of 18 checks). Proven only with software senders. | Section 5.4, `docs/HARDWARE_HANDOVER.md` |
| Controlled on-site pilot | **GO, subject to the envelope (6.4) and the checklists (9, 10)**: real identity provider, TLS, scheduled backups, commissioned meters, one facility, people reviewing alerts, no equipment control. | Release-stack and recovery evidence |
| Full commercial deployment | **NO-GO.** Needs real-hardware accuracy evidence, an independent security assessment, a manual accessibility audit, privacy/legal review, high availability, an operated support process and capacity evidence beyond what is listed here. | Section 8 |

## 2. Defects found and fixed

### 2.1 First audit

| ID | Severity | Finding | Fix |
|---|---|---|---|
| F1 | High | One 120/minute per-IP limit covered every route including telemetry; behind a proxy all clients shared it | Separate limits per client, user and device |
| F2 | High | Hourly aggregation merged two hours at a daylight-saving fall-back | Hours keyed by fixed UTC offset |
| F3 | High | Intelligence at 1,000 devices saturated a single process | Single-flight stale-while-revalidate cache, several processes |
| F4 | High | With the database down every request hung for the client timeout | Pool ping, 5 s connect timeout |
| F5 | High | The release stack could not receive the token-signing certificate | Read-only mount |
| F6 | High | Frontend nginx overwrote forwarded protocol and address (found by inspection, not reproduced) | Headers forwarded from the trusted hop only |
| F7 | High | Vulnerable starlette and python-multipart pins | Upgraded |
| F8 | Medium | Readings stamped slightly ahead were hidden from the default query | Query end includes the accepted tolerance |

### 2.2 Final hardening

**Data, aggregation and calculation correctness**: partial days were counted as totals (and 20 of 24 hours counted as a full day); consumption on a boundary went to the wrong period; rollups ignored coverage; a late backlog behind the rollup watermark was lost; a conflicting resend did not invalidate rollups; child meters were added to their parent; thresholds fired on catch-up lumps after a gap; RE:GEN sub-scores could be negative; annual tree equivalents were not annualised; a tariff was hard-coded (and a currency in the UI); superseded projections appeared in reports; report dates defaulted to UTC; one tariff was applied to multi-day savings; only one waste receipt per tenant per day could be verified (HTTP 500). **All fixed.**

**Security**: webhook DNS rebinding; every private-network client was trusted as a proxy; rate limits were per process; concurrent requests could discard allowance; members restricted to some sites could see others through inbox, health and projections; cross-site references and an unvalidated measuring device were accepted; a site-scoped administrator could run tenant-wide maintenance; CSV formula injection; text longer than its database column returned HTTP 500 on PostgreSQL. **All fixed.**

**Reliability and operations**: transient database conflicts now answer 503; interrupted rollup maintenance resumes; report download held a SQLite lock; "Evaluate now" returned 500 on PostgreSQL; the example TLS proxy redirected the device registration and list endpoint; `GET /v1/sites` reported `config_version: null`; a long traceback was cut before the exception itself. Reference gateway: followed redirects, deleted data on any 200, read `Retry-After` case-sensitively, dead-lettered on a database conflict, could reuse batch ids, allowed clear text, and let one bad reading condemn a batch. **All fixed.**

**User interface**: the live dashboard and topology pages crashed; subzones were missing from pickers; no configuration could be saved, and a save would have erased fields; cancelling a calibration recorded a pass; completion times were shifted by the time zone; there was no logout; the waste mission workspace had no entry point; cards were not keyboard accessible; date fields had no focus ring; several low-contrast styles; misleading "live" and "simulated" labels. **All fixed.**

| ID | Severity | Finding (how confirmed) | Fix | Retest |
|---|---|---|---|---|
| H1 | High | One intelligence evaluation of a 1,000-device, 7-day site peaked at **1,222 MiB** in one process against a 1 GiB backend limit (measured peak; the kill itself was not reproduced) | Series loaded 100 at a time; limits raised | Peak 419 MiB; identical output; unit test |
| H2 | High | After an upgrade recreated the backend container, the frontend kept calling its old address: **502 on every request** | nginx resolves the backend while running | Backend moved, frontend not restarted, `/ready` 200 |

### 2.3 Release-candidate closure

| ID | Severity | Finding (how confirmed) | Fix | Retest |
|---|---|---|---|---|
| H3 | **Critical** | Under load the release backend **failed 9,677 of 18,564 telemetry batches with HTTP 500** (`can't start new thread`) and stayed unhealthy. The numeric libraries started one thread per CPU core in every API process (47 each on 24 cores) against a 256 process limit. Earlier load runs used native Windows processes and never exercised this limit. | `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1` in the image; `REGEN_API_PIDS_LIMIT` default 512 | Idle 9 threads, peak 136, limit never reached; no 500 in any later run |
| M1 | Medium | Four API processes and two workers may hold 120 database connections; PostgreSQL allowed 100 (peak seen 82) | `max_connections=200` | Confirmed on the running stack |
| M2 | Medium | One intelligence module failing made its open alerts count towards automatic clearing | A partial evaluation clears nothing | Unit test; also seen during the soak's database outage |
| M3 | Medium | A long maintenance pass showed no worker heartbeat | Heartbeat during the pass | Unit test |
| L1 | Low | A low tank raised two alerts (configured limit and built-in signal). The first fix left a race, seen twice in the soak: a reading arriving between the two reads raised the second alert again | The two are one alert with `also_detected`; severity is never lowered; the signal is now read before the limit | Unit tests, including the arriving reading (fails with the old order). **The second change came after the soak** |
| L2 | Low | Maintenance cycles, worker failures and gateway retries were silent or unreadable | Concise structured lines; repeated failures summarised with recovery | Unit tests; soak logs, 0 credential-like strings |

On upgrade, a duplicate tank alert that already exists resolves by itself after the configured number of clean evaluations.

## 3. Disposition of earlier open findings

| Earlier finding | Disposition |
|---|---|
| Telemetry P95 637 ms at 66 batches/s | **Open.** The later 62 ms figure was measured on native Windows processes, not the release containers. On the containers 66 batches/s is not reliably inside 500 ms (section 6) |
| Backend memory step at the end of the first soak | **Explained: no leak** (section 5.5) |
| Duplicate low-tank alerts; silent monitor and gateway | **Fixed** (L1, L2) |
| Index `ix_hw_rollups_tenant` never used | **Withdrawn**: 601 index scans in a later run |
| Intelligence and reports recomputed from raw rows | **Fixed** (rollups used). Large sites are still slow when cold: **open** |
| Daily totals accepted 20 of 24 hours | **Fixed**: complete needs 98 % coverage |
| Rate limits per process | **Fixed**: shared through the database; per-process flood guards and a fallback when the store is down remain by design |
| Webhook DNS rebinding | **Fixed**: the checked address is the one connected to. Egress filtering is still advisable |
| `config_version: null` in the site list | **Fixed** |
| Stored flag of the following reading not recomputed after a late insert | **Open, accepted**: only the stored annotation can be stale; totals come from the values (test) |
| UI never run in a browser | **Fixed for headless Edge** (section 5.3). Other browsers and a manual accessibility audit: **open** |
| RE:GEN Score not audited | **Checked**: arithmetic and 0–100 bounds hand-calculated. The weighting is a product heuristic and is **not validated** |
| Waste valuation and market pricing not re-derived | **Checked**: mass conversion, ranges, costs, rounding, service quotes and inventory totals hand-calculated; no defect found |
| Water balance and tank arithmetic not re-derived | **Checked** for water balance (hand-calculated); tank behaviour covered by existing tests only |
| No real SMTP server or webhook receiver tried | **Checked** against local receivers with verified TLS and STARTTLS. Real third-party receivers: **open** |
| No soak longer than 5 minutes | **Done**: 45 minutes (section 5.2). Longer runs: **open** |
| Gateway tests used an in-process transport | **Checked** over real TLS with API and database outages and proxy rate limiting. A physical network cut: **open** |
| No high availability; no in-app user management; legacy demonstration pages and demo endpoints | **Open** |
| No third-party penetration test; inputs not fuzzed | **Open** |
| npm 11.21.3 required | **Open**: 11.20.0 was used, with Node 22.22.0 |
| F6 pre-fix failure not reproduced | Unchanged |

## 4. Calculation checks

Hand-calculated expectations, not produced by calling the formula under test: `test_audit_calculations.py` (daylight saving, half-hour zones, counter reset and rollover, tariff validity, money labelling) and `test_coverage_and_derivations.py` (coverage and completeness, unit conversion, intensity, RE:GEN Score, impact figures, water balance, late backlog, savings by dated tariff, waste valuation). Legacy demonstration pages that run on demo or upload data were not re-derived.

## 5. Executed evidence

Machine: Intel Core i7-14650HX (16 cores, 24 threads), 15.6 GB RAM, Windows 11 laptop on mains power; Docker Desktop VM 8 GB. Python 3.12, PostgreSQL 17, Node 22.22.0, npm 11.20.0. All data synthetic. Five containers of another project ran, mostly idle, during the closure measurements.

The scripts and raw results under `.regen-verification/` exist only on this machine: the folder is git-ignored, so copy it separately if the evidence must travel with the code. Logs of the soak, benchmarks, memory probes and final test runs are in `.regen-verification/freeze_20261208/`; the hardware contract check printed its 18 results to the console and kept no file.

### 5.1 Final regression and checks (frozen code)

| Run | Result |
|---|---|
| Backend, SQLite (`REGEN_TEST_POSTGRES=0`) | **505 passed, 2 skipped** (PostgreSQL-only tests) |
| Backend, PostgreSQL (`REGEN_TEST_POSTGRES=1`, private scratch cluster) | **507 passed**, 0 fixture schemas left |
| Frontend `test` / `lint` / `build` | 52 passed in 7 files / exit 0 (warnings only) / built |
| Dependency audit (`npm audit`, `pip-audit`) | no known vulnerabilities in the hardening round; dependencies unchanged since; not rerun |
| Migration (hardening round) | revision 5 → 6 on 361,301 observations in 1.4 s, rows preserved; failed PostgreSQL upgrade rolls back (test) |
| Interrupted maintenance (hardening round) | stopped at 672 of 1,000 devices; resumed; sums matched raw data |
| `git diff --check`, README hash | clean, unchanged; pattern-based secret scan of modified and new files: only a deliberately fake value in a redaction test |

### 5.2 Release stack, 45-minute soak

Release images in production mode behind the TLS example proxy with a test CA (verification on), 4 API processes, 200 simulated devices using the reference gateway every 15 s, 10 dashboard users, and every few minutes an analysis, report and report job on a second site with 1,000 devices and 2,016,000 readings. Interruptions: monitor killed 120 s, API killed 60 s, database stopped 60 s, proxy limited to 3 device requests/s for 120 s, monitor killed 30 s. Script: `.regen-verification/soak_rc_20261207.py`. It ran before the second change of L1; no other application code changed afterwards.

| Measure | Result |
|---|---|
| Telemetry integrity | 36,190 readings per metric produced and stored; 0 missing, 0 unexpected, 0 dead-lettered; gateway backlog 0 at the end |
| Retries | 1,527 telemetry uploads answered 429 and 766 answered 502/503/504; all their data arrived on retry |
| Alerts and notifications | 0 duplicate alert keys, 0 duplicate notification rows; 20 of 20 low tanks detected; **2 extra low-tank alerts** (L1) |
| Monitoring | no failed run, no pending notification; **one run cut off by the database outage stays marked "running"** (the next evaluation ran normally) |
| Large site | 9 of 9 analyses, reports and report jobs succeeded; cold analysis 16–27 s, report 22–53 s, job 20–40 s; maintenance passes up to 32 s |
| Recovery | API ready 6.3 s after its restart, 1.6 s after the database's; a restarted monitor completed its first evaluation about 1 s after starting |
| Memory | backend 950 MiB at the start, 1,616 MiB at its highest, 1,596 MiB through drain and 5 idle minutes (API processes 251, 449, 539, 586 MiB) against a 2 GiB limit; monitor up to 330 MiB; worker about 115 MiB |
| Database connections | 29–43 |
| Logs | 0 credential-like strings; no API traceback; monitor and mission worker logged their first failure of the database outage, then summaries and recovery |
| Restarts, out-of-memory kills | none beyond the scripted kills |

### 5.3 Browser acceptance (frozen code)

`.regen-verification/browser_release_20261207.py`, headless Edge, real API and workers, PostgreSQL: **43 of 43 steps passed** for university, apartment, hotel and a custom facility: sign-in, onboarding, assets and device enrollment, virtual telemetry, calibration, dashboard, topology, alerts, work orders, waste recovery, reports and downloads, configuration change, site switching, mobile layout, keyboard use and logout. Limits: one browser; contrast checks skip text over images; keyboard checks are a sample, not an audit.

### 5.4 Other drills

| Drill | Result |
|---|---|
| Hardware contract (`.regen-verification/contract_20261207.py`), frozen release stack | **18/18**: published quantities and flags equal the guide; enrollment single use; gateway command line delivers over verified TLS, refuses clear text and an unverified server; replay, 409, per-reading reasons, 422; heartbeat; isolation; rotation; revocation. Plain HTTP through the frontend 400; `/api/metrics` through the TLS proxy 404 |
| Monitor worker killed while delivering a webhook (hardening round) | not lost; sent again after the lease expired with the same id (**at-least-once**) |
| Database outage, worker kill, disaster recovery (first audit) | 503 in about 5 s, recovery 1.3 s, batch stored once; live database destroyed and restored with the same observation count |
| Backup and restore at revision 6 (hardening round) | scratch restore equal to the live database (39 tables, 72,368 observations) |

### 5.5 Memory investigation

Conclusion: **no leak was found; the growth is memory the C allocator keeps for reuse, and it levels off.** Probe: `.regen-verification/memory_20261207.py`.

- 100 identical rounds of the small-site request mix in one process (4,100 requests): resident memory 328 → about 360 MiB by round 20, then flat (peak 364). Live Python objects constant at 278,791; allocator memory in use constant at 75 MiB; free-but-held 35 → 67 MiB; `malloc_trim` returned it (339 MiB).
- Traced Python allocations constant (4.1 MiB) over 30 rounds; database connections checked out 0 between rounds; caches bounded.
- 12 rounds including the large site: resident memory moved between 270 and 408 MiB (peak 504), live objects stable.
- Under concurrent load and large-site work (soak) individual processes reached 586 MiB and did not give it back when idle. The soak is too short and too irregular to prove that this high-water mark cannot rise further: **size for it and watch it** (section 6.4).

### 5.6 Rollup storage, retention and archival

Measured on 2.09 million readings: observations about 280 bytes a row with indexes, rollups about 368 bytes. Data arriving every 15 minutes gets almost one rollup per reading; 15-second data compresses about 60 times. Estimate for 1,000 devices × 3 metrics every 15 minutes: about 7 GB raw per 90 days and 116 GB of rollups over the default 1,095 days. Raw readings are deleted only after `raw_retention_days` (default 90) and only where a rollup covers them (test). **There is no built-in archive: after retention the raw evidence is gone.** Keep backups or exports, or lengthen retention, if raw evidence must be kept. The storage format was not changed.

## 6. Performance (release containers)

Workload: 1,000 simulated devices, 12 observations a batch, 100 dashboard identities reading about 50 requests/s, monitor running unless noted, load generator on the same machine, no TLS in the load runs. Release configuration: 4 API processes, pool 10 + 10 each, `max_connections=200`. "Instrumented" runs used the test-only timing wrapper in `.regen-verification/latency/`; "release" runs used the unmodified images. Each run of the closure round started from an empty database.

### 6.1 Release configuration, all runs

| Offered | Run | Path | Achieved/s | Telemetry P50 / P95 / P99 / max ms | Errors |
|---|---|---|---|---|---|
| 17/s | release, 150 s | Windows → published port | 16.7 | 38 / 132 / 204 / 299 | 0 |
| 17/s | release, 150 s | same | 16.8 | 38 / 113 / 212 / 443 | 0 |
| 17/s | release, 300 s | same | 16.7 | 40 / 109 / 210 / 565 | 0 |
| 33/s | release, 150 s | same | 33.3 | 30 / 108 / 234 / 728 | 0 |
| 33/s | release, 150 s | same | 33.4 | 33 / 106 / 217 / 445 | 0 |
| 33/s | release, 150 s | same | 33.3 | 48 / 182 / 465 / 836 | 0 |
| 33/s | first closure session, 180 s, database already loaded | same | **28.6** | 118 / **2,640** / 12,201 / 15,306 | 2 × 503 |
| 66/s | release, 150 s | same | 66.5 | 34 / 148 / 284 / 532 | 0 |
| 66/s | release, 150 s | same | 66.4 | 44 / 216 / 390 / 828 | 0 |
| 66/s | release, 150 s | same | 65.4 | 53 / **708** / 988 / 1,489 | 0 |
| 66/s | release, 300 s | same | 64.4 | 54 / **959** / 1,184 / 1,795 | 0 |
| 66/s | first closure session, 300 s | same | **53.0** | 692 / **1,682** / 2,996 / 6,755 | 0 |
| 66/s | instrumented, 150 s | same | 66.4 | 35 / 132 / 375 / 681 | 0 |
| 66/s | instrumented, 150 s | container → proxy | 66.2 | 64 / 314 / 556 / 1,254 | 0 |
| 66/s | instrumented, 150 s | container → proxy | 66.4 | 48 / 220 / 372 / 738 | 0 |
| 66/s | instrumented, monitor off | container → proxy | 66.1 | 66 / **620** / 870 / 1,171 | 0 |
| 66/s | instrumented, 150 s | container → backend directly | 65.2 | 95 / **920** / 1,357 / 1,925 | 0 |

In every run the observations accepted equalled the observations stored, with 0 duplicates, 0 deadlocks and 0 mismatches in a 100-device sample (largest run: 215,706). Dashboard requests: worst class P95 51–123 ms at 17–33/s in the fresh-database runs; up to 1.5–4.7 s in the first session. **Telemetry P95 < 500 ms was met in 3 of 3 runs at 17/s, 3 of 4 at 33/s and 5 of 10 at 66/s.**

### 6.2 Configuration comparison (66/s through the proxy, instrumented, one run each)

| Configuration | Achieved/s | P50 / P95 / P99 / max ms | Observation |
|---|---|---|---|
| 4 processes, pool 10+10 (baseline) | see 6.1 | see 6.1 | no pool waiting (P95 0 ms) |
| 2 processes, pool 10+10 | 45.7 | 985 / 1,622 / 1,857 / 2,971 | both processes saturated; **cannot carry the load** |
| 4 processes, pool 5+5 | 61.9 | 627 / 1,224 / 1,684 / 3,786 | pool waits P95 500 ms |
| 8 processes, pool 5+5 | 66.3 | 72 / 380 / 953 / 4,458 | no gain over 4; pool waits; backend memory 1.66 GiB against 0.86–0.93 GiB |

**Selected: 4 processes, pool 10+10**, the only configuration measured repeatedly. The others are single runs and serve as contrast, not as a ranking. The image default is 2 processes: **set `REGEN_API_WORKERS=4`.**

### 6.3 Where the time goes

| Measured | Finding |
|---|---|
| Connection pool wait | P95 0 ms with the selected configuration |
| Worker-thread queue | P95 at most 21 ms |
| PostgreSQL | no statement over 500 ms; inserts average 0.3 ms; no lock waits or deadlocks; row lock P95 at most 40 ms |
| Commit | P95 23–83 ms, P99 up to 605 ms, highest 1,011 ms; idle `fdatasync` 0.8 ms |
| CPU throttling, memory limits | 0 throttling events, 0 limit or out-of-memory events |
| Disk and memory pressure | I/O stalls 1.1–2.3 % of the time; no memory stalls |
| Proxy | adds 2 ms at P95 |
| Garbage collection, rate limiter | per request at most a few ms; full collections pause a whole process about 100 ms now and then; no lock contention; the shared limiter's write costs a commit |
| Monitoring on or off | no separable effect: the run without it was slower than two with it |
| **API process CPU** | **Slow runs: one or more processes at about one full core for most of the run**, so every database round trip (18 statements and several pings per upload) waits for the interpreter. Connections are spread unevenly: one process took up to 45 % of uploads, another 0.4–9 % |
| **CPU speed** | The same upload cost 15–51 ms of thread CPU in different runs; an idle fixed loop took 64–143 ms; the host's processor performance counter ranged from 97 to 212 % |
| Large-site analysis | runs inside request-serving processes (up to 8.5 s per computation here) and coincides with part of the slow requests |

Interpretation: the tail is consistent with **saturation of single Python processes, aggravated by uneven distribution and by large swings in available CPU speed on this laptop.** It is not explained by the pool, locks, throttling, memory or the proxy. The correlation with CPU speed is evidence, not proof. The **multi-second stalls and the 1.7 s and 2.6 s P95 of the first session did not recur**, so their cause is **not established**. No architectural change was made on speculation.

### 6.4 Operating envelope for the first supervised pilot

| Item | Value |
|---|---|
| API | `REGEN_API_WORKERS=4`, pool 10+10, PostgreSQL `max_connections=200` |
| Telemetry | **up to 17 batches/s** of 12 readings (for example 1,000 devices once a minute, or 200 every 15 s) |
| Dashboard | up to 100 users at the tested pace |
| Site size | prefer 200 devices or fewer; a 1,000-device site with history takes 16–27 s to analyse and 22–53 s to report when cold |
| Memory | host 8 GB or more; `REGEN_API_MEM_LIMIT=3g` if large sites are used (1.6 GiB observed under a 2 GiB limit; **3 GiB itself was not tested**); PostgreSQL and monitor 1 GiB |
| CPU | tested on a 24-thread laptop only; use server-class cores and re-measure on the pilot host before enrolling devices |
| Watch | telemetry P95 and 429/503 rates, backend memory, monitor heartbeat, disk |

33 batches/s is headroom that usually held, not a commitment. 66 batches/s is **not** supported. Not covered: months of history, a different host, TLS under load, runs longer than 5 minutes at a measured rate (the 45-minute soak ran about 13 batches/s without recording latency).

Large site, 7 days of history, cold, one process (hardening round): intelligence 12.5–14.9 s, report 22 s, peak memory 419 MiB.

## 7. Remaining defects and limitations

| # | Severity | Item |
|---|---|---|
| 1 | Medium | Telemetry latency target not dependable above about 17–33 batches/s on this machine; cause of the first session's stalls not established |
| 2 | Medium | Cold analysis and reports on a large site take tens of seconds and compete with telemetry in the same processes |
| 3 | Medium | API processes grow to about 590 MiB with large sites and keep it; four of them can approach the 2 GiB default |
| 4 | Medium | Rollup storage is large for 15-minute data, and there is no built-in archive |
| 5 | Low | A monitoring run interrupted by a database outage stays marked "running" |
| 6 | Low | A silent tank raises both the stale-sensor finding and "tank level unavailable" |
| 7 | Low | The stored late-reading flag can be stale (section 3) |
| 8 | Design | Notifications are at-least-once; receivers must deduplicate |
| 9 | Platform | On Windows, `uvicorn --workers` can stall; use the Linux containers |

## 8. External and hardware blockers

Not obtainable by software tests here: physical meters and sensors with calibration certificates and a witnessed comparison; a real network cut and power cycle on a gateway; credential rotation on a physical device; a real identity provider; certificates from your CA, hosted HTTPS and certificate rotation; real email and webhook receivers; backup, restore and capacity on production infrastructure; independent penetration test; manual accessibility audit; privacy and legal review; high availability and a support rota.

## 9. Hardware commissioning checklist

- [ ] Meter/sensor model, range and accuracy class recorded; calibration certificate recorded (`POST /v1/devices/{id}/calibrations`) and still valid.
- [ ] Quantity, unit, `kind`, `counter_max`, expected interval and parent meter set for every metric; custom quantities have explicit bounds.
- [ ] Witnessed comparison of a reference reading with the stored value for each meter.
- [ ] Device clock source verified; reported drift small and stable.
- [ ] Enrollment code used once; credential stored only on the device; rotation and revocation exercised on it.
- [ ] Network-unplug and power-cycle drill: backlog buffered and replayed with no duplicates or gaps.
- [ ] Tank geometry checked against a manual dip; low and overflow thresholds set.
- [ ] Heartbeat alert fires when the device stops.
- [ ] Installation safety and access signed off by the facility's authorized person.
- [ ] Site marked real (not simulated); no actuation connected.

## 10. Production deployment checklist

- [ ] Identity provider issues RS256 tokens with `app_metadata.tenant_id`, `regen_role` and `regen_sites` (site ids, or `"*"` for organization-wide access; required since 2026-12-09, `docs/OPERATIONS.md` section 5); its public certificate is at `$REGEN_RELEASE_DIR/auth-cert.pem`.
- [ ] `postgres.env` and `backend.env` created privately (`backend/.env.example`); `migrate` runs the configuration check.
- [ ] `REGEN_ALLOW_SIMULATION` unset; metrics token and webhook signing key set; webhook and email allow-lists set.
- [ ] TLS proxy from `ops/nginx-tls.conf.example` in front of `127.0.0.1:8080`; `/api/metrics` not public.
- [ ] Pilot settings of section 6.4 applied, and the load test repeated on the pilot host.
- [ ] Backups scheduled, copied off the host, restore rehearsed; raw-data retention or export decided (5.6).
- [ ] Alerts on a stale monitor heartbeat, `/ready`, database availability, container memory and telemetry latency.
- [ ] Rollback plan reviewed (OPERATIONS.md section 8).

## 11. Startup commands

```bash
export REGEN_RELEASE_DIR=/secure/regen-release      # postgres.env, backend.env, auth-cert.pem; REGEN_API_WORKERS=4 in backend.env
export REGEN_API_MEM_LIMIT=3g                       # with large sites (section 6.4)
export VITE_OIDC_CLIENT_ID=<id> VITE_OIDC_AUTHORIZE_URL=<url> VITE_OIDC_TOKEN_URL=<url>   # browser sign-in, build time
docker compose -f compose.release.yaml config -q
docker compose -f compose.release.yaml build
docker compose -f compose.release.yaml up -d        # config check and schema first, then backend, workers, frontend
docker compose -f compose.release.yaml ps           # backend and monitor (healthy)
curl -fsS http://127.0.0.1:8080/api/ready           # {"status":"ready"}; everything else only through TLS
ops/backup.sh ./backups                             # checksummed dump
ops/restore.sh ./backups/<file>.dump                # restores into a scratch database and validates
```

Tests: `cd backend && python -m pytest tests -q -p no:cacheprovider` with `REGEN_TEST_POSTGRES=0`, or `=1` and `REGEN_TEST_POSTGRES_DSN` supplied privately; `cd frontend && npm ci && npm run lint && npm run test && npm run build`. Operations, recovery and limits: `docs/OPERATIONS.md`. Hardware work starts at `docs/HARDWARE_HANDOVER.md`.
