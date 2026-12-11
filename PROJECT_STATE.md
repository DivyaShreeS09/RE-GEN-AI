# RE:GEN AI — Current Project State

Last verified: 2026-11-28

## Objective
Industry-deployable sustainability intelligence platform
with evidence-driven agentic Waste-to-Wealth, water and
energy management.

## Branch
engineering-reconstruction

## Infrastructure
- Python 3.12.10
- Node.js 22.22.0
- npm 11.21.3
- Docker Desktop operational
- PostgreSQL 17.12, localhost port 5433
- PostgreSQL container: regen-postgres
- Dedicated test database: regen_test
- Private credentials outside repository
- Ollama 0.40.18, localhost port 11434
- Qwen3:8b, RTX 5060 Laptop GPU

## Current Waste-to-Wealth checkpoint

One authenticated request streams up to 20 inventory materials. Reviewed regional services and eligible tenant directory services are attached before optional research. Optional discovery has a shared eight-second deadline and independent terminal states. The 2 × 2 layout and Maps searches remain available. Actual operating status, acceptance and pickup require confirmation. Production is on HOLD.

## Integrated sustainability checkpoint

Uploads distinguish interval, cumulative, instantaneous and aggregate evidence. The water and energy agents share chronological baselines, data-quality checks and explicitly conditional forecasts and scenarios. The Dashboard, logical Digital Twin, Loss Map, War Room and reports render documented observations. The three inventory summary cards were removed and Waste-to-Wealth intelligence is frozen.

## Publication checkpoint

Commit and push are pending local author configuration, Git Credential Manager login and confirmation of preview-only hosting branch behavior. Application source is unchanged during release preparation. See PROGRESS.md for exact evidence.

## Analyze regression checkpoint

The demo analysis render failure from a stale projection variable is fixed. Root and results error boundaries expose retry controls. The uploaded War Room uses the shared navigation anchor. See PROGRESS.md for the Edge reproduction and correction checks.

## Final regression evidence

SQLite and PostgreSQL 17.12 each passed 259 tests with two existing warnings. PostgreSQL fixture schemas zero before and after. Frontend passed lint, 29 tests and production build. Edge verified the integrated synthetic upload and gateway flows with local qwen3:8b, JSON and A4 PDF. See PROGRESS.md for timings, limitations and acceptance evidence.

## Universal facility platform checkpoint (2026-12-06)

Configuration-driven facility engine, additive schema revision 4, versioned `/v1` hardware interface, reference gateway and isolated simulator are implemented. Isolated SQLite 324 passed and 1 PostgreSQL-only skip; frontend passed on Node 22.22.0. Live PostgreSQL verification and all physical-hardware gates remain open. See PROGRESS.md and docs/FACILITY_AND_HARDWARE_GUIDE.md.

## Verified baseline
- SQLite: 183 tests passed
- PostgreSQL: 183 tests passed
- PostgreSQL fixture schema cleanup passed
- Frontend: 21 tests passed
- Frontend lint: passed
- Frontend production build: passed
- npm audit: zero reported vulnerabilities
- npm audit --omit=dev: zero findings
- Backend Ollama inference: passed in 3.13 seconds
- Standalone Ollama native tool selection: passed
- Manual application checks: reported successful

## Known limitations
- Full independent repository audit pending
- Full agentic execution acceptance pending
- Ollama cold-start reliability needs evaluation
- Two Starlette dependency warnings remain
- CI alignment requires verification
- Real-world facility evidence remains incomplete
- Production readiness remains HOLD

## Non-negotiable constraints
- Preserve original project names
- No fabricated partners, prices or sensor readings
- PIN-code-based verified partner matching
- No unnecessary GPS or private contact collection
- Evidence-backed calculations and uncertainty
- Human approval for consequential actions
- Authorized institutional staff handle real facilities
- Automated tests must not consume cloud AI quota
- Never expose or commit credentials
- Never weaken authorization or tenant isolation
- No unauthorized deployment or external commitments

## Source of truth
- REGEN_ENGINEERING_SPEC.md
- ACCEPTANCE_AUDIT.md
- PROGRESS.md
- Actual source code and reproducible test evidence

## Next priorities
1. Audit genuine agentic planning and execution.
2. Evaluate local AI structured output reliability.
3. Review recovery mission transitions and replanning.
4. Review telemetry and localization accuracy.
5. Verify security, migrations and operational readiness.

## Operational platform checkpoint (2026-12-06)
Added on top of the facility platform: deterministic context-aware water and energy intelligence, a persistent monitoring worker (alerts, hysteresis, escalation, retryable notifications), work orders with human approval and measured verification, per-site token scoping, SSRF guard, redacted logs and metrics, schema revision 5 (additive), a Facility Operations frontend, a monitor service and limits in `compose.release.yaml`, backup/restore scripts and `docs/OPERATIONS.md`. Evidence and limitations: PROGRESS.md. Physical control remains disabled; no physical hardware has been verified.

## Release status (2026-12-08): software frozen for hardware integration

Verdicts: software - conditional go (staging and a supervised pilot inside the tested envelope, not unattended production); hardware contract version 1 - go for integration, proven only with software senders; commercial deployment - no-go. Pilot envelope: up to 17 telemetry batches/s with `REGEN_API_WORKERS=4`; latency above that is not dependable on the measured machine. Schema revision 6. The work is uncommitted on `engineering-reconstruction`. No further feature development; next: physical hardware commissioning (`docs/HARDWARE_HANDOVER.md`), real identity provider and certificates, re-measurement on the pilot host, independent security assessment. Details: `docs/AUDIT_REPORT.md`.

## Product UI/UX refinement (2026-12-08)

The public landing page, sign-in, facility onboarding, settings and navigation were refined after the owner rejected the previous onboarding screens. The software freeze otherwise stands: no API, schema, calculation, authorization or hardware contract version 1 change. Details, evidence and limits: `PROGRESS.md`.

## Product parity, Digital Twin and security audit (2026-12-08)

Facility Operations, demo and upload analysis share one schematic 3D Digital Twin. Hardware contract version 1 unchanged. Open owner decision: the demo shows exceptions pre-labelled in its sample file that neither the upload nor the facility engine detects. Facility Operations has no War Room, Loss Map, RE:GEN Score or impact projection. Matrix, findings and readiness: `ACCEPTANCE_AUDIT.md`. Uncommitted.

## Product parity and evidence integrity (2026-12-08)

This supersedes the open items of the previous entry. Demo exceptions are now detected by the same baseline rule as uploads and facility meters; supplied anomaly labels are never read. Facility Operations has a War Room, Resource Loss Map, RE:GEN Score, impact projections, benchmarking, Waste-to-Wealth evidence and an action plan. Schema revision 6 unchanged; hardware contract version 1 unchanged (18/18 on the rebuilt stack). Uncommitted on `engineering-reconstruction`.

Readiness: demonstration ready; supervised pilot conditional; commercial production not ready. Detection false-alarm rates are high and unvalidated in the field. Matrix and blockers: `ACCEPTANCE_AUDIT.md`.

## Authorization and detection quality closure (2026-12-09)

Site access is now explicit: tokens need `app_metadata.regen_sites` (site ids or `"*"`); accounts without it are refused, so configure the identity provider before deploying. Detection raises far fewer false alerts on held-out synthetic data but misses most small increases; findings are advisory.

Readiness: demonstration ready; supervised pilot conditional; commercial production not ready. Results and open findings: `ACCEPTANCE_AUDIT.md`.

## Final software freeze corrections (2026-12-09)

Queued user-initiated jobs are re-authorized by the server before they run and before results are stored, using a new revocation record (schema revision 7; apply `python -m core.schema` before deploying; administrators use `/v1/access-revocations`). System monitoring is unaffected. Limit: interactive access still ends only when the token expires. Uploads read a chosen IANA time zone (default the facility's, else Asia/Kolkata, shown and editable). Counter resets follow the same rule for meters and uploads (v1). The unsupported impact figures were replaced by qualitative statements and secondary recovery buttons are visible. Detector, hardware API v1, README and vision section unchanged.

Software is frozen; next phase is physical hardware integration. Readiness: demonstration ready; supervised pilot conditional; commercial production not ready. Results and open findings: `ACCEPTANCE_AUDIT.md`.

## Organization onboarding (2026-12-10)
Schema **revision 8** (`organizations`, `org_members`, `platform_settings`) is applied to the hosted Supabase database and the matching code is deployed (commit 8379244). The database is the authority for membership; a Supabase custom access token hook (`backend/scripts/supabase_onboarding_hook.sql`) writes it into tokens. No service-role key is used. `POST /v1/organizations` creates an organization, its first administrator and an audit row in one transaction (verified email, one per account, cap `REGEN_MAX_ORGANIZATIONS`, default 25). Facility Operations signs in with **Google** through Supabase Auth (scopes `email profile` only; commit 687f3d2); the emailed link remains for existing members, so no SMTP provider or domain is needed. On 2026-12-10 the access token hook was enabled, sign-ups were enabled (email confirmation on, anonymous sign-ins off), `REGEN_MEMBERSHIP_SOURCE=database`, `REGEN_SELF_SERVE_ORGS=1` and `REGEN_MAX_ORGANIZATIONS=25` were set on Render, and registration is **open**. Live checks passed: hook, isolation, enforcement/revocation and the create flow including the kill switch (see `PROGRESS.md`). Live results (2026-12-10/11): the owner's Google sign-in linked to the existing account (same user, `email` and `google` identities, organization and admin membership unchanged); an external Google account created an organization and a facility and received an administrator membership scoped to its own tenant; the Google consent screen is In production (branding verification pending, so Google may show an unverified-app notice). **Test and sample data kept on purpose:** the organization `REGEN TEST` (`org-4829c99c4b2271c2`) and its Google account are disposable test data for future testing, and the facility `Centralia` under the owner's organization is a sample facility for demonstration, not an authorized client deployment. Registration stays open. The software is frozen again; see `PROGRESS.md` for limits and the hardware requirements. The original owner account holds a database membership under its existing tenant. The three public workflows are unchanged and anonymous.
