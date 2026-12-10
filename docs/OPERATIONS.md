# RE:GEN AI operations guide

Scope: running the platform in a pilot or production-like environment. Nothing here is evidence that a deployment has been done; see ACCEPTANCE_AUDIT.md for what has actually been verified.

## 1. Services

| Service | Image / command | Purpose |
|---|---|---|
| `backend` | `backend/Dockerfile`, uvicorn | FastAPI under `/v1` plus `/health`, `/ready`, `/metrics` |
| `migrate` | same image | runs `python -m core.config_check` then the schema upgrade, then exits |
| `monitor` | same image, `scripts/monitor_worker.py` | continuous monitoring worker (no dashboard, no LLM needed) |
| `worker` | same image, `scripts/mission_worker.py` | recovery mission worker |
| `postgres` | PostgreSQL 17 | system of record |
| `frontend` | `frontend/` nginx | the web application, proxying `/api` to `backend`; published on `127.0.0.1:8080` |

`compose.release.yaml` sets `mem_limit`, `pids_limit`, read-only root filesystems with tmpfs, and health checks. Services bind to localhost; put the reverse proxy in front.

## 2. Environment validation

`python -m core.config_check` fails closed (non-zero exit, messages never include secret values) unless: `REGEN_ENV=production`; `DATABASE_URL` is PostgreSQL; `REGEN_AUTH_ISSUER` is HTTPS with an audience and an existing `REGEN_AUTH_CERT_FILE`; `ALLOWED_ORIGINS` lists explicit HTTPS origins; `REGEN_DEV_IDENTITY` is unset; the AI provider and numeric limits are valid; a configured `REGEN_METRICS_TOKEN` has at least 24 characters; and email notifications have `REGEN_EMAIL_ALLOWED_DOMAINS`. It only warns (does not fail) when `REGEN_ALLOW_SIMULATION=1`, when `REGEN_WEBHOOK_ALLOWED_HOSTS` is empty, or when `REGEN_WEBHOOK_SIGNING_KEY` is empty (payloads would then be unsigned; set it in production). `migrate` runs it first, so a bad configuration never reaches the schema. See `backend/.env.example` for every variable.

## 3. TLS and reverse proxy

`ops/nginx-tls.conf.example` terminates TLS 1.2+/1.3, redirects HTTP, forwards `X-Forwarded-*`, limits body size and exposes `/metrics` only to an internal address. Certificates are issued by your own CA or ACME client; none are generated or shipped. The API refuses non-HTTPS requests outside local development (`/health`, `/ready` and the token-gated `/metrics` GET requests are exempt).

**Trusted proxies.** `X-Forwarded-For` and `X-Forwarded-Proto` are believed only from the addresses in `REGEN_TRUSTED_PROXIES` (default: loopback only). Private networks are **not** trusted by default: any host on them could otherwise choose its client address or claim HTTPS. Because the frontend port is published on the host's loopback, any process on the host itself also arrives through the gateway and can state these headers; treat the host as trusted. The example proxy throttles only telemetry and heartbeat at the device rate; do not declare a proxied `location` as `/api/v1/devices/`, which makes nginx redirect the device registration and list endpoint. `compose.release.yaml` fixes its network (`172.30.77.0/24`), trusts only the frontend container (`.10`) and the bridge gateway (`.1`, through which a TLS proxy on the host arrives), and its nginx forwards the incoming headers only from the gateway or loopback. If your proxy reaches the stack another way, set the variable and `frontend/nginx.conf` to that exact address, or every request is refused as "HTTPS required".

## 4. Continuous monitoring worker

- Start: `python scripts/monitor_worker.py` (loop), `--once` (a single cycle), `--check` (exit 0 only if this worker's heartbeat is recent).
- Each cycle creates missing schedules, evaluates due sites, delivers due notifications, builds queued background reports, refreshes rollups and applies retention every 15 minutes, then writes a heartbeat.
- Jobs are idempotent: a unique (site, window) run record means a restart or a second worker cannot evaluate the same window twice; an expired lease is retaken.
- Check health: `GET /v1/monitoring/health` (heartbeat age, overdue and failing sites, undelivered external notifications). Alert on a stale heartbeat.
- Core monitoring has no AI dependency. With every AI provider down, detection, alerts, notifications and reports continue.

### Notifications
In-app notifications are always written first. Webhook and email channels are created by a tenant-wide administrator.
- Webhooks must be public HTTPS URLs on port 443; the target is validated when created and again at send time (private, loopback, link-local, metadata and other non-public addresses, including IPv6 forms that embed them, are refused). The worker resolves the name once, checks every answer and connects to that checked address with the original host name for `Host`, SNI and certificate verification, so a changed DNS answer cannot redirect the connection. Redirects are not followed and a non-2xx answer is a failure. Payloads are HMAC-signed with a per-channel key derived from `REGEN_WEBHOOK_SIGNING_KEY`.
- Email recipients must be in `REGEN_EMAIL_ALLOWED_DOMAINS`.
- Failures retry with backoff 30 s × 2^(n-1), at most 5 attempts, then the delivery is marked dead and remains visible.
- Delivery is at-least-once: a worker stopped after the receiver accepted a message but before recording it sends it again after the lease expires, with the same payload, so receivers should deduplicate on the alert id and kind. Egress filtering of internal ranges on the worker's network remains sensible defence in depth.

## 5. Scoped access

Roles are `viewer` (read-only), `staff`, `admin`. Every token must state which facilities it may use in `app_metadata.regen_sites`:

- a list of site ids: only those sites;
- the string `"*"`: organization-wide access. It is never inferred;
- absent or an empty list: every request is refused with 403. Anything else is rejected with 401.

**Upgrading:** before 2026-12-09 a token without the claim had organization-wide access. Add `"*"` for the members who need it before deploying, or they are locked out.

| Record | Who can read or change it |
| --- | --- |
| Anything belonging to a site (zones, assets, devices, measurements, alerts, work orders, reports, investigations, collections, site recovery missions) | Members of that site; other sites get 404 |
| Uploaded analyses and recovery or analysis missions without a site | The member who created them, and organization-wide members |
| The same kinds of record saved before creators were recorded | Organization-wide members only |
| Legacy `/devices` meters and their work orders, partner review, material guidance, facility templates, notification channels, collectives, creating sites | Organization-wide members (administrator where the action requires one) |
| Verified partner directory and postal reference data | Any member with access to at least one site |

**Background jobs and revoked access.** Identity comes from the identity provider's token, which carries role and sites until it expires, so the server keeps its own record of withdrawn access (`access_revocations`, schema revision 7). An organization administrator adds one with `POST /v1/access-revocations` (`subject`, optional `site_id`, `reason`), lists them with `GET /v1/access-revocations` and ends one with `POST /v1/access-revocations/{id}/lift`. Every user-initiated job asks that record again: an investigation before its first step and at each checkpoint, before the step is committed; a background report before it is built and again before its result is stored. A revoked member's job is stopped with an auditable record: the job becomes `cancelled` (reports: `refused`), the mission gets an "Access control: refused" event and is cancelled, and `job_refused_revoked` or `report_refused_revoked` is written to the access audit for the member. New requests are refused with 403 while a revocation is in force; jobs queued before a revocation stay stopped even after it is lifted. If the record cannot be read, the job does not run (an investigation is retried, a report fails) rather than proceeding. System monitoring (schedules, runs, alerts, notifications) has no initiating member and is not affected.

Limits: the record stops background work, not a member's interactive session, which ends when their token expires. (With `REGEN_MEMBERSHIP_SOURCE=database`, an organization membership withdrawn with `python -m core.onboarding revoke --subject <id>` also stops interactive access within a few seconds, and the next token the identity provider issues carries no organization.) Keep tokens short-lived and withdraw the member in the identity provider as well. A revocation covers the member as a whole (the organization, or one site); it does not model role changes. A step already computing finishes its calculation before the next check, but its result is not committed. Apply the revision 7 migration (`python -m core.schema`) before deploying this version.

## 6. Metrics and logs

- Logs are single-line JSON with request id and redaction of tokens, credentials and secrets.
- Worker lines to watch: `maintenance pass: tenants= failed= rollups_written= raw_deleted= rollups_deleted= seconds=`; `monitoring cycle` or `investigation worker` `failed`, then `still failing (... consecutive failures)` at the 2nd, 4th, 8th..., then `recovered`; `report job <id> failed on attempt`.
- Reference gateway lines: `delivery failed (<cause>)`, `delivery recovered`, `credential rejected`, `batch refused`, readings moved to `dead_letter`. No credential or reading value is logged.
- `/metrics` (Prometheus text) needs the bearer token set in `REGEN_METRICS_TOKEN`; without a configured token it is disabled.
- Responses under `/v1` carry `Cache-Control: no-store` and standard security headers.

## 7. Backup and restore

- `ops/backup.sh` writes a custom-format `pg_dump` with a checksum into the backup directory.
- `ops/restore.sh` restores into a scratch database, validates the schema revision and table counts, and only then reports success. It never overwrites the live database.
- Status: both scripts were executed against a throwaway release stack (backup, checksum, scratch restore with validation, and a full destroy-and-restore of the live database; section 12). They have **not** been run against a production database or production-sized data; perform and time a drill on your own infrastructure before relying on them.

## 8. Rollback

1. Stop `monitor`, `worker` and `backend`.
2. Restore the pre-upgrade backup into a scratch database with `ops/restore.sh` and validate it.
3. An older application **refuses to start** against a newer schema revision (this release is revision 7; the last committed release is revision 3). Redeploy the previous image tag **together with the restored pre-upgrade database**; data recorded after the upgrade is not in it, so export what must be kept first. Revision 6 added two tables and dropped one redundant index; revision 7 only adds the `access_revocations` table.
4. Start `backend`, then `monitor` and `worker`; confirm `/ready` and `/v1/monitoring/health`.

## 9. Security summary

Tenant isolation is enforced by composite `(tenant, id)` keys and tenant-scoped queries; device credentials are hashed, rotatable and revocable; uploads, query parameters and rate limits are bounded; outbound requests pass the network guard; untrusted text (files, device metadata, research results) is sanitised and handed to AI only as data with schema-validated, number-checked output and a deterministic fallback; cloud AI needs both a site policy and a per-request consent header. Physical equipment control is disabled and reported as such at `/v1/control-policy`.

## 10. Scaling, limits and measured capacity

Measured on the release containers on one development laptop (Docker Desktop, load generator on the same machine): 1,000 simulated devices, 12 readings a batch, 100 dashboard identities, 4 API processes, monitor running. Full tables and the latency investigation: `AUDIT_REPORT.md` section 6.

| Offered | Runs with telemetry P95 under 500 ms | P95 range |
|---|---|---|
| 17 batches/s | 3 of 3 | 109-132 ms |
| 33 batches/s | 3 of 4 | 106 ms - 2.6 s |
| 66 batches/s | 5 of 10 | 132 ms - 1.7 s |

Every run stored exactly what it accepted. **Pilot envelope: up to 17 batches/s.** The image default of 2 API processes could not carry 66 batches/s; set `REGEN_API_WORKERS=4`. More processes (8) did not help, and a pool smaller than 10+10 per process made requests wait. An earlier figure of 62 ms P95 at 66 batches/s was measured on native Windows processes and does not describe these containers.

Latency rises when a single API process saturates one CPU core (connections spread unevenly across processes) and when the host's CPU speed drops. Re-measure on the pilot host with `backend/scripts/loadtest.py`. **On Windows run one API process per port, never `--workers`.** The Linux release containers are the supported deployment.

**Large sites with long history are slow on a cold request.** With 1,000 devices and 7 days of 15-minute history, analysis took 16-27 s and a report 22-53 s during the soak. Cached dashboard answers are served meanwhile; use background report jobs for long periods.

**Storage.** About 280 bytes per stored reading and 368 per 15-minute rollup, indexes included. 1,000 devices x 3 metrics every 15 minutes is about 7 GB raw per 90 days and 116 GB of rollups over 1,095 days. Raw readings are removed after `raw_retention_days` (default 90), only where rollups cover them, and **there is no built-in archive**: back up or export first, or lengthen retention, if raw evidence must be kept.

- Memory (measured): an API process uses about 250 MiB after start, 360 MiB under a repeated small-site mix and up to 590 MiB after large-site work, which it keeps for reuse (no leak found). The monitor peaks near 420 MiB, PostgreSQL stayed under 700 MiB. `compose.release.yaml` allows the backend `REGEN_API_MEM_LIMIT` (set in the shell that runs compose, not in `backend.env`; default 2 GiB). With 4 processes and large sites set 3 GiB (1.6 GiB was observed under 2 GiB; 3 GiB itself was not tested).
- Threads: the image fixes `OPENBLAS_NUM_THREADS` and `OMP_NUM_THREADS` to 1 and `REGEN_API_PIDS_LIMIT` is 512. Do not remove these: without them the backend ran out of threads under load and answered 500.
- `REGEN_API_WORKERS` (default 2) sets the uvicorn processes per container. `REGEN_DB_POOL_SIZE` / `REGEN_DB_MAX_OVERFLOW` (10 / 10 per process) must fit inside PostgreSQL `max_connections` (200 in `compose.release.yaml`; `workers x (pool + overflow)`, plus the two workers).
- Shared limits, counted in the database across all processes, per minute: `REGEN_USER_REQUESTS_PER_MIN` 600, `REGEN_EXPENSIVE_PER_MIN` 60 (intelligence, reports, exports, explanations), `REGEN_ANON_REQUESTS_PER_MIN` 120 per client address (no or invalid credential, including provisioning), `REGEN_DEVICE_REQUESTS_PER_MIN` 120 and `REGEN_DEVICE_OBSERVATIONS_PER_MIN` 6000 per device. A process leases a twentieth of an allowance at a time, so limits can be slightly stricter than stated, never looser. If the store is unavailable each process limits on its own.
- Per-process flood guards per client address: `REGEN_RATE_LIMIT` (1200/minute) and `REGEN_DEVICE_IP_RATE_LIMIT` (6000/minute, telemetry and heartbeat).
- Provisioning many devices from one address is therefore paced at about 120 a minute; honour `Retry-After`.
- Client addresses come from `X-Forwarded-For`, read from the right, and only from a trusted proxy (section 3).
- Live dashboard intelligence (no `as_of`) is cached `REGEN_INTEL_CACHE_TTL_S` seconds (30; 0 disables). An evaluation that took a second or more stays fresh ten times as long as it took, at most five minutes. An answer up to three lifetimes old is served while one background refresh runs; every payload carries its own `as_of`. Authorization is checked before any cached result is returned.
- History reads are bounded: observations paginate by cursor (at most 5,000 a page), device lists at most 500, intelligence windows at most 90 days.
- Signing certificate: place the identity provider's public certificate at `$REGEN_RELEASE_DIR/auth-cert.pem`; compose mounts it read-only at `/run/regen/auth-cert.pem` (set `REGEN_AUTH_CERT_FILE` to that path).

## 11. Outage, restart and soak behaviour

The pool pings connections before use, recycles them after 30 minutes and connects with a 5 s timeout. In a drill (database stopped and restarted under load) the API answered 503 within about 5 s instead of hanging, served requests again about 1.3 s after PostgreSQL returned without a restart, and a re-sent telemetry batch was stored exactly once. A worker killed mid-evaluation left one run whose lease expired; other workers retook it and no window was evaluated twice. A worker killed while delivering a webhook sent it again after the lease, with the same id. Drills: `backend/scripts/chaos_db_outage.py`, `backend/scripts/chaos_worker_kill.py`.

A 45-minute soak of the release candidate (200 simulated devices every 15 s behind TLS, periodic analysis and reports of a 1,000-device site) killed the monitor twice, the API once, the database once and rate-limited the devices for two minutes: every reading arrived, no alert or notification was duplicated, and the API was ready within 7 s of a restart. Backend memory rose from 950 MiB to 1.6 GiB with large-site work and stayed there. One monitoring run cut off by the database outage stays marked "running"; judge liveness by the heartbeat.

**Upgrades.** `docker compose -f compose.release.yaml build` then `up -d`. The frontend looks the backend up while running, so it need not be restarted when the backend container is replaced. Requests fail while the backend starts; this is not a zero-downtime upgrade.

## 12. Disaster recovery drill (executed on a throwaway stack)

1. `REGEN_RELEASE_DIR=... ops/backup.sh ./backups` (writes a checksummed custom-format dump).
2. `ops/restore.sh backups/<file>.dump` restores into a scratch database and validates it.
3. To recover the live database: `docker compose -f compose.release.yaml stop frontend backend worker monitor`; in the postgres container `dropdb --force` and `createdb` the application database; `pg_restore -d <db> --no-owner --exit-on-error < dump`; `docker compose ... up -d`. In the drill (schema revision 5) the stack was healthy again about 25 s later with the same observation count. At revision 6, steps 1 and 2 were repeated and the scratch restore matched the live counts; step 3 was not.

A failed schema upgrade is atomic on PostgreSQL (tested): the database stays at its old revision and the upgrade can be retried.

## 13. What is not proven

Behaviour with real meters, a physical network cut, certificates from a real CA, real third-party email and webhook receivers, a real identity provider, a restore on production infrastructure, high availability, runs longer than 45 minutes, a dependable latency target above the envelope in section 10, and anything on the pilot's own host has not been demonstrated. Email and webhook delivery were exercised only against local receivers. Simulated sites are labelled SIMULATED everywhere and are never evidence of physical integration. See `AUDIT_REPORT.md` sections 7 and 8.
