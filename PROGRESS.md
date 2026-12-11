# RE:GEN AI reconstruction

Local branch `engineering-reconstruction`, November 26, 2026. Existing user edits to `frontend/package-lock.json`, the authoritative root specification and the original `backend/regen_runs.db` were preserved. Implementation is local and uncommitted.

## November 28 GitHub release checkpoint

- Branch `engineering-reconstruction`, HEAD `55162c5ca6f4aa73b181f97abbbd13e55527b513`. Remote origin is `https://github.com/DivyaShreeS09/RE-GEN-AI.git`. Remote main matches HEAD; the reconstruction branch has not been published. There are no pre-existing unpushed commits.
- Publication is BLOCKED. Git author name/email are unset. Git Credential Manager is configured, but `git -c credential.interactive=never push --dry-run origin HEAD:refs/heads/engineering-reconstruction` failed because no usable HTTPS credential was available. The connected GitHub app authenticated as the repository owner and confirmed push permission, but it does not supply local Git credentials. No commit or real push was attempted.
- GitHub reports an existing Vercel deployment on main for project `frontend`, and repository homepage `https://frontend-two-rho-85.vercel.app`. Hosting production-branch settings could not be inspected through available integrations. Confirm that reconstruction branch pushes create previews only before publication. No staging backend or hosted database was verified. No deployment was created.
- Repository hygiene reviewed 153 tracked and eligible untracked paths and 107 changed/new release files. Pattern checks found no provider tokens, private-key blocks, embedded credential URLs or nonempty literal secret assignments. No eligible environment secrets, local databases, private infrastructure, virtual environments, node_modules or files over 10 MB were found. This is a bounded pattern review, not a guarantee of secret absence. The index was empty before release preparation.
- Current frontend lint, 29 tests and production build passed under Node 22.22.0/npm 11.21.3. Python source compilation and Git whitespace validation passed. Application source remained unchanged in this phase. Reused the prior same-source SQLite/PostgreSQL 259-test results and successful Edge regression evidence documented below. Production HOLD continues.
- Resume by configuring repository-local author identity and logging into Git Credential Manager. Then confirm preview-only branch behavior, stage reviewed paths, inspect the staged diff and scan, create the authorized commit without attribution trailers, push without force, and compare local HEAD with the remote branch hash.

## November 28 Analyze blank-screen regression

- Reproduced in Edge using the isolated local application. Demo Analyze returned HTTP 200 from both the action plan and War Room endpoints. App populated the resource state, then the demo branch of `ImpactProjection.jsx` threw `ReferenceError: isUploadMode is not defined`, leaving the entire document body empty. No failing API request or backend traceback was observed in that reproduction. The frontend regression test independently failed at line 107 before the fix.
- Removed the stale demo-only reference. Added retryable root and results error boundaries plus a results loading state in `main.jsx`, `App.jsx` and `AnalysisErrorBoundary.jsx`. `App.jsx` also handles missing mission-event arrays and aligns the uploaded War Room anchor with navigation. `HeroSection.jsx` and `CommandCenterDashboard.jsx` avoid rendering absent post-action targets as zero.
- Final Edge checks used the isolated demo with deterministic fixtures. Demo returned HTTP 200 with 20,279 L, 4,690.9 kWh and a report. The independent manual inventory request returned HTTP 200 with one material and three pathways. Water-only returned 1,320 L, energy-only 264 kWh, combined both totals, and the limited water upload 20 L. Each upload kept unavailable post-action scores null and displayed Dashboard, Digital Twin, Loss Map, War Room and Action Plan. JSON, printable Report HTML and authenticated audit PDF were exercised for every upload case. No browser runtime errors, failed requests or backend tracebacks were observed in the successful checks.
- Offline regression: SQLite 259 passed in 7.33 s. PostgreSQL 17.12 259 passed in 9.01 s, with zero fixture schemas before and after. Both reported two existing Starlette warnings. Frontend lint, 29 tests and production build passed. The new tests cover the reproduced exception, recoverable render failure and single-resource projections.

## November 28 integrated sustainability verification

| Phase | Implementation and evidence |
|---|---|
| A Waste-to-Wealth freeze | `WasteAnalyzer.jsx` retains Materials reviewed and Recovery pathways. Three summary cards were removed. Existing service cards, Maps searches and API contracts were covered by frontend and backend regressions. |
| B Measurement foundations | `data_processor.py` normalizes explicit counters, rates and daily or monthly totals. Tests cover meter resets, documented rollover, unit conversion, irregular and out-of-order observations, missing values, duplicate and conflicting timestamps, mixed resource rows and ambiguous columns. `telemetry.py` retains authenticated tenant-scoped passive ingestion and tags new readings as validated. |
| C–D Water and energy | `anomaly_detection.py`, `water_agent.py` and `energy_agent.py` use chronological per-meter comparisons, reported schedule and occupancy context, matched observations, documented tariffs and a daily forecast validated against the prior-day baseline. The forecast range is based on validation errors. Integrated tests verify possible leakage and persistent off-hours load as investigation signals. |
| E Coordinated decisions | `main.py`, `decision_agent.py` and `recovery.py` expose actual milestones, validated Ollama rationale and a joint review where documented zones and dates overlap. Joint evidence creates investigation dependencies. Existing approval, cancellation, queues and fencing remain covered by regression. |
| F–G Views and reports | `App.jsx`, `CommandCenterDashboard.jsx`, `DigitalTwinCampus.jsx`, `MeterZones.jsx`, resource panels, `ResourceLossHeatmap.jsx`, `ImpactProjection.jsx`, `UploadCenter.jsx`, `ActionPlan.jsx`, `impact_agent.py`, `report_agent.py` and `audit.py` share historical observations, source scope and proposed outcomes. A logical map replaces invented uploaded campus zones. Tariffs and resource denominators can be entered in the upload flow. Scenario percentages are explicit user assumptions. Gross recovery and estimated tariff exposure remain separate. Historical post-action scores and avoided emissions stay null through storage and export when supporting evidence is unavailable. |

**Final automated verification.** SQLite 259 passed (9.63 s), PostgreSQL 17.12 259 passed (11.34 s), two existing Starlette warnings each. PostgreSQL fixture schemas 0 before and after. Command: `backend/.venv/Scripts/python.exe -m pytest backend/tests -q -p no:cacheprovider --tb=line`, with `REGEN_TEST_POSTGRES=0` or `1` and the private local DSN. Node 22.22.0/npm 11.21.3 ran `npm run lint`, `npm run test` (25 passed) and `npm run build`. No cloud inference.

**Integrated Edge verification.** From the actual upload UI, submitted 120 water and 120 electricity observations for a synthetic North Annex. Dashboard showed 1,320 L and 264 kWh, the logical Twin and Loss Map showed the documented zone, War Room used persisted events, and Action Plan/report included the shared investigation. The first water analysis stage was 46 ms, both deterministic resources 93 ms, Ollama-backed decision stage 687 ms, saved analysis 843 ms, the upload API 870 ms, and browser results 1.47 s after launch. Ollama provenance reported qwen3:8b and one validated selection. No browser JavaScript errors were observed during the monitored flow. JSON export dispatch took 1.7 ms and included both resources and one shared-zone finding. Edge generated a five-page A4 PDF in 0.95 s. All five pages were rasterized and visually checked for clipping, overlap and blank pages in the fixture report. The synthetic gateway returned HTTP 201 for registration and 200 for ingestion of out-of-order kL/L readings, yielding a current 50 L interval. The authenticated PDF audit export was exercised in regression.

**Remaining acceptance.** Actual campus installation, sensor accuracy/calibration, physical topology, acceptable provider configuration, approved tariff and emissions data, verified inspection and financial outcomes, security and backup/restore acceptance remain facility release gates. Baselines lack a holiday calendar without structured input. Forecasting is limited to short-horizon forecasts with comparable daily history. Billing demand charges, time-of-use models, broader intervention feasibility calculations and a full pilot remain pending. Production remains on HOLD.

## November 28 targeted service discovery

| Task | Verified result |
|---|---|
| WTW-D01 Services | `main.py` and `recovery_discovery.py` attach reviewed references and eligible tenant directory services before optional research. Published regional coverage is checked against postal districts. Original and interpreted labels support reviewed evidence; reviewed listings retain source and unconfirmed acceptance. Public organizations and verified service IDs are deduplicated. Maps query code is unchanged. |
| WTW-D02 Latency | `public_discovery.py`, `market_evidence.py`, `search_research.py` and `main.py` share an eight-second window, short HTTP timeouts, bounded indexed search, caching and request deduplication. Routine search uses no Ollama inference and the inventory route makes no Overpass calls. Snapshot timings include semantic analysis, optional providers and filtering. `WasteAnalyzer.jsx` adds client receipt timings. |
| WTW-D03 Status | `RecoveryPathwayGrid.jsx` shows reviewed regional evidence and distinguishes pending, found, no compatible evidence, provider unavailable and deadline. Stream tests confirm reviewed leads before external work and terminal status before a delayed semantic batch. |
| WTW-D04 Regression | `python -m pytest backend/tests -q -p no:cacheprovider --tb=line` passed 253 tests with SQLite (9.30 s) and PostgreSQL 17.12 (10.43 s), two existing Starlette warnings each. PostgreSQL fixture schemas were 0 before and after. Node 22.22.0/npm 11.21.3 ran `npm run lint`, `npm run test` (24 passed), and `npm run build`. |

With five inputs and identical two-second empty provider fixtures, indexed search fell from 14.172 s (10 calls) to 6.000 s (5 calls). The authenticated API replay took 7.031 s end-to-end, emitted its first usable snapshot at 0.844 s and recorded 16 ms of service filtering. These controlled measurements do not quantify live provider latency. A separate loopback Edge smoke rendered the first pathways at 1.505 s and received terminal research at 1.635 s with external providers disabled. The semantic batch returned at 28.482 s (26.969 s in the backend semantic stage) and did not publish an AI-enhanced marker. Reviewed lead and Maps link rendering were observed.

The authenticated API returned three reviewed public organizations for waste paper cartons at 600042 (Scrap Trove, Loopy, Disposcrap), two for books at 600082 (Recyclemart, Annai Book Centre), two for mobiles at 600082 (Cashify Perambur, Earth Sense Recycle), and one for cotton offcuts at 132103 (Respun). Banana stems at 600042 returned no compatible documented leads. The synthetic tenant had zero verified partners. These results establish catalogue display and provenance. Current operating status, lot acceptance, pickup and pricing remain unconfirmed. Production HOLD continues.

## November 28 Waste-to-Wealth integration

- Manual inventories stream validated guidance, then each bounded semantic batch and researched evidence. Uploaded inventories use the same semantic interpreter and pathway planner. The original description is retained, unconfirmed composition cannot establish a procurement grade, and undersized lots require documented acceptance for direct industrial symbiosis.
- Pathway cards retain the grid, show quote inputs and applicable unit rates, and separate verified partner counts from public leads. Research pending is visible. Targeted Maps links supplement retrieved candidates. Shared ranking deduplicates compatible leads and preserves verified and unconfirmed sections.
- Final SQLite and PostgreSQL 17.12 each passed 248 tests, with two dependency warnings each. PostgreSQL fixture count was zero before and after. Frontend passed 23 tests, lint and build. Final model smoke ran Qwen3:8b in a fresh local process. One three-item batch took 17.83 s. Branded cans retained unknown composition and returned three routes, textbooks returned four and a mixed unfamiliar press liner returned professional assessment. An earlier six-item smoke took 29.64 s for batch one and 47.02 s for both batches. No current browser latency measurement was made.
- No new live market prices, pickup commitments or authorized partners were verified in this revision. Optional Places requires explicit operator activation and a private authorized key. Provider coverage and real facility evidence remain incomplete. Production stays on HOLD.

## November 27 inventory continuation

| Task | Implementation and evidence |
|---|---|
| WTW-01 Inventory execution | `backend/main.py` and `frontend/src/api.js` stream one request for up to 20 materials. `WasteAnalyzer.jsx` preserves partial results on cancellation, rejects stale updates and refreshes PIN evidence without new inference. Seven targeted backend tests and one UI cancellation test. |
| WTW-02 Valuation and discovery | `waste_intelligence.py`, `market_evidence.py`, `market_valuation.py` and discovery modules evaluate reviewed catalogue or approved HTTPS feed entries and scoped directory terms. Condition and dimensional compatibility are enforced. Nearby leads require published material relevance. Live market and public service evidence remain pending authorized sources. |
| WTW-03 Display and downstream | Existing pathway grid shows gross/net evidence and source details. `App.jsx`, `AgentWarRoom.jsx` and `ActionPlan.jsx` use actual execution events and one proposed action per material. The original upload path remains covered by regression. |
| WTW-04 Verification | `REGEN_TEST_POSTGRES=0` and `backend/.venv/Scripts/python.exe -m pytest backend/tests -q --tb=line -p no:cacheprovider` yielded 230 passed in 5.58 s and two existing Starlette deprecations. Node 22.22.0/npm 11.21.3 yielded 23 frontend tests, clean lint and a successful production build. Python compilation, Git whitespace and Compose configuration with empty fixture env files passed. |
| WTW-05 Release evidence | A designated Qwen3:8b Ollama smoke returned two pathways for an unfamiliar material in 16.30 s with one attempt. A separate three-material smoke returned deterministic initial guidance below the timer’s 1 ms resolution, then three validated Ollama responses in 11.36 s, 9.58 s and 9.17 s (30.11 s total). Those timings measure backend functions outside browser or network overhead. Automated suites used offline fixtures. PostgreSQL 17.12 is operator-reported for the configured instance. The operator ran an earlier private regression and no output counts were received for that run. PostgreSQL verification of this expanded tree remains pending. |

Inventory analysis is request-scoped. Persistent approval, capacity reservation, receipts and verified outcomes continue through the existing recovery mission workflow. Evidence research runs after initial results. An authenticated loopback API run delivered acknowledgement in 0.187 s, the first result in 0.203 s and all 20 in 0.234 s with offline fixtures. Full browser-to-provider performance and authorized field outcomes remain pending. Production stays on HOLD.

## Critical inventory acceptance follow-up

Exact inventory at PIN 600082 returned 4 mobile, 4 clothing, 4 book and 2 mixed-paper pathways over authenticated loopback. First usable Ollama result took 16.125 seconds. The final Edge run rendered all four counts and the paper estimate, with 9.820 seconds to the first usable Ollama response. The preceding browser run rendered successfully but Windows held the fixture database open during cleanup. The final run exited successfully after using unpooled SQLite connections in the isolated development identity workflow. Mixed paper showed INR 20–30 gross using a published Chennai benchmark. Eligible donations showed INR 0. Public leads are linked and acceptance remains unconfirmed. Live OpenStreetMap runtime lookup was disabled in this acceptance environment. See `backend/data/recovery_references.json` for inspected sources and conditions.

## Market and locality continuation

Earlier locality and price cards primarily used reviewed bundled references. The runtime now retrieves a dated public ISS buying rate and supports a configured structured research service for other materials. Market and geographic research run alongside the AI pass. A later stream update applies evidence without repeating inference. Public leads are filtered by material, documented PIN, condition and quantity. On-screen labels distinguish live research, cached research, reviewed references and verified quotations.

Final Edge acceptance tested the five requested materials across 638701 and 132103. First useful local AI result was 10.195 seconds. Pathway counts were 4, 2, 3, 4 and 3 in submission order. The coconut shell card rendered INR 300 gross from the public INR 20/kg rate, with no net estimate or accepted offer. The second PIN showed cached regional pricing and excluded the ISS locality lead. A reviewed Panipat textile lead was subsequently checked through the focused API regression. No compatible prices were established for the other four lots. OpenStreetMap remained disabled in this run. Broader live coverage requires an approved research endpoint or additional compatible sources. See the activation instructions in README.md.

## General-purpose indexed research

`backend/core/search_research.py` now queries Mwmbl anonymously and supports optional private SearXNG, Brave and Tavily. Ollama proposes a bounded search intent and can extract cited organization candidates. Deterministic checks govern accepted findings. Result URLs are citations only. The general search budget is three materials per inventory, with the existing reviewed catalogue and specialist paths preserved. Search findings enter the later stream updates. No original pathway inference is repeated.

Final Edge smoke with reclaimed jute webbing and e-waste used PINs 560062 and 641001. First useful Ollama guidance appeared in 9.36 seconds and the first general-research update arrived in 14.79 seconds. Mwmbl returned seven indexed hits. The e-waste card rendered Binbag as a regional research lead with local coverage and acceptance unconfirmed. No compatible indexed prices were found. Direct adapter verification showed fresh retrieval at both PINs and cached evidence on a return to 560062. The Edge dashboard showed execution events and JSON report export contained one proposed priority per material with insufficient financial evidence.

56 focused SQLite tests passed with two existing Starlette warnings. The 23 frontend tests, lint, production build and Git whitespace validation passed. No Gemini or Groq calls. PostgreSQL DSN absent from the agent process, so current-tree PostgreSQL remains pending. OpenStreetMap was disabled during verification. The available no-key Mwmbl index has sparse coverage. SearXNG, Brave and Tavily were implemented against their documented protocols and still need live provider verification. Activation and endpoint conditions are in README.md. Production remains on HOLD.

## Final market and regression acceptance

- Multi-source research combines reviewed references, the ISS specialist source, Kabadify's published rate JSON and either Mwmbl or the explicitly selected optional adapters. General search allows at most six attempts, deduplicates queries and source URLs, caches hits across compatible PIN changes and uses bounded local planning/extraction. Fixture verification covered alternate material-specific queries and a configured second provider. No SearXNG instance or paid service was started.
- Edge acceptance used reclaimed jute webbing, e-waste and 20 kg of used books at PINs 560078 and 641001. First useful Ollama guidance appeared in 17.638 seconds. The first research snapshot arrived in 34.753 seconds. Mwmbl returned 11 distinct indexed hits through six queries, and five queries reused cache on refresh. Binbag rendered as a research-only e-waste lead. Kabadify's live INR 8/kg rate rendered as INR 160 indicative gross for accepted book scrap, with the publisher's listed Bengaluru coverage. The rate disappeared after changing to 641001. No compatible amounts were established for jute or e-waste. No verified recovery offer or net proceeds were recorded.
- Corrected the Decision Engine and dashboard so indicative material recovery does not count as utility savings. The actual Edge dashboard and War Room rendered, and JSON export contained one proposed pathway per material with the correct financial evidence status. Joint multipart water and energy CSV regression exercised the bundled synthetic datasets as uploaded inputs. Meter investigation, industrial symbiosis, collective recovery and approval regressions passed on both databases. Facility data and physical outcomes were outside this run.
- `backend/.venv/Scripts/python.exe -m pytest backend/tests -q -p no:cacheprovider --tb=line` passed on SQLite (246, 9.46 s) and on PostgreSQL 17.12 (246, 10.50 s). Both emitted two existing Starlette warnings. PostgreSQL used the authorized local test database and an isolated fixture schema. The schema count was zero before and after. Node 22.22.0 and npm 11.21.3 passed lint, 23 frontend tests and the production build. Git whitespace and Python compilation passed. Gemini and Groq calls were zero.
- Live geographic lookup remains opt-in with an authorized organizational contact or approved endpoints. Broader Indian pricing and acceptance coverage need more compatible publisher feeds or configured providers. Production remains on HOLD pending operational acceptance, production identity and hosting authorization.

## Active reconstruction after acceptance audit

| Task | Current evidence |
|---|---|
| REC-01 Material understanding | Same-mission, tenant-scoped clarification, exact-mass split inventories, professional review, reference-backed reclassification and UI continuation implemented. |
| REC-02 Recovery and identity | Conditional collective search, changed-offer replanning, reviewed business contact consent and withdrawal, evidence and cost breakdowns implemented. |
| REC-03 AI and meters | Schema-validated provider chain, optional production Groq, normalized meter units with raw evidence, equipment context and tariff source implemented. |
| REC-04 Verification | Initial 175 SQLite tests passed. Offline clean Node 22.22.0 install, 21 UI tests, lint and build passed. Nine notebook cells executed with sockets blocked. Repeat PostgreSQL run exposed shared fixture state; isolated schemas added before rerun. |

### PostgreSQL fixture provenance

The operator did not install PostgreSQL, Docker or Supabase. Before the environment clarification, this reconstruction fetched the npm binary archive `@embedded-postgres/windows-x64@17.12.0-beta.19` with `npm pack`, unpacked it under the workspace-only `.regen-verification/pg`, and verified `postgres.exe --version` returned **PostgreSQL 17.12**. The npm package version suffix belongs to the packaging. No Windows service or system package was installed.

The packaged `initdb.exe` created `.regen-verification/cluster` using SCRAM authentication and fixture-only credentials. `pg_ctl.exe` launched the cluster on **127.0.0.1:55483**; a loopback psycopg connection created the disposable test database. Before collection, backend/tests/conftest.py supplied its fixed loopback test URL. The corrected harness created a unique schema per run and dropped that schema on teardown. No existing application database was involved.

Recorded command: set `$env:REGEN_TEST_POSTGRES='1'`, then run `backend/.venv/Scripts/python.exe -m pytest backend/tests -q -p no:cacheprovider --tb=line`. The isolated-schema run exited 0 with **175 passed, two warnings in 5.39 s**. A later 177-case run returned **176 passed and one failed** (photo content type); the focused photo test subsequently passed. The final tree has **pending PostgreSQL verification**. Earlier historical claims of 157 passes describe a different snapshot; its exact portable binary version was not independently established here.

Following the environment clarification, the workspace fixture was stopped with `pg_ctl.exe -D .regen-verification/cluster -m fast -w stop`. Output confirmed **server stopped**. Local and CI verification use isolated SQLite. PostgreSQL remains an opt-in compatibility target. No new infrastructure is required for day-to-day development.

## Historical independent acceptance audit

**Release decision: hold.** [ACCEPTANCE_AUDIT.md](ACCEPTANCE_AUDIT.md) supersedes the earlier phase PASS labels below for acceptance decisions. It contains 58 requirement rows, 47 application routes, test references, observed failures and manual validation steps.

| Task | Audit result | Changed files and evidence |
|---|---|---|
| AUD-01 Traceability | Complete | Compared the specification and prior log with current handlers, models, frontend callers, CI and fixtures. Added ACCEPTANCE_AUDIT.md and this update. |
| AUD-02 Recovery and telemetry | Confirmed fixes | backend/core/recovery.py and telemetry.py. Replicated stale quote, revoked offer on retry, preview/commit timestamp mismatch and malformed CSV/XLSX 500s. Corrected them and checked that approval requires a current previously proposed service. Fixed pre-reservation decline (originally 409) and verified cross-tenant denial. |
| AUD-03 AI and UI accuracy | Confirmed fixes | backend/core/ai_client.py, backend/tests/test_ai_client.py, frontend/src/components/SustainabilityAchievements.jsx, InterventionSimulator.jsx and RecoveryMission.jsx. Corrected local-provider availability, mislabeled test, unsupported live awards and empty-input financial scenarios. |
| AUD-04 Verification | Pass locally | Added backend/tests/test_acceptance_audit.py and expanded frontend/src/tests/SustainabilityAchievements.test.jsx and RecoveryMission.test.jsx. Initial baseline 157 backend / 17 UI. Four of six first probes failed, then two additional file cases returned 500. Final isolated SQLite 169 passed (5.73 s, two library warnings), Vitest 20 passed, lint/build passed, 1.10 MB chunk warning. Current frontend used installed Node 26.13.1. Commands and exact observations in audit. |
| AUD-05 Engineering acceptance | Partial | Two-tool planning allowlist, manual-only unknown classification, incomplete option economics, unused publication consent, limited equipment-state evidence and incomplete retention/access audit. Next: resolve matrix gaps by priority. No field verification or broader rewrite in this audit. |
| AUD-06 Staging and pilot | Blocked | Authorized facility identity, reviewed PIN/partner inputs, current factor provenance, calibrated hardware, independent receipts and authorized restore drill outstanding. Current-tree PostgreSQL, clean Node 22 install and hosted CI unverified in this phase. |

## Historical reconstruction record

| Task | Status | Delivered and verified |
|---|---|---|
| P0-01 baseline | PASS | Original Python 3.12.10 suite passed 133 tests. Original frontend passed 16 tests, Oxlint and Vite build. The first network guard also blocked the Windows asyncio loopback socket pair (25 failures). Corrected the guard and established the baseline before changing application behavior. |
| P0-02 analysis and ingestion | PASS for covered regressions | Unified single and batch waste analysis, exact aliases, mass-weighted scores, nullable valuations and no kg conversion of per-piece or per-litre rates. Manual quantities retain the entered reporting period without generating hourly readings. ROI exposes duration, reference tariffs and capex. Fuel combustion is separated from avoided emissions. CSV/XLSX/JSON parsers enforce limits and column mapping. |
| P0-03 private facility API | PASS in isolated fixtures | Issuer-signed JWT, tenant and role checks, legacy-row isolation, separate private evidence and minimal public passports, redacted errors, bounded uploads, private photo re-encoding, restrictive CORS, rate limits, production HTTPS and PostgreSQL guards, access auditing and retention command. Redacted source-pattern scan found zero matches in the checked formats. |
| P0-04 offline AI | PASS | Lazy Gemini requires explicit production configuration and consent. Optional loopback Ollama, tenant/model/schema-scoped cache, bounded attempts and deterministic fallback. Fresh-interpreter fixture with a synthetic key verified no generative SDK import or connection on startup. Mock-provider tests covered response validation, failure and cache isolation. |
| P1-01 mission workflow | PASS in fixtures | Tenant-owned persistent checkpoints, goal-based read tools, evidence validation, bounded replanning, skipped domains, partial findings, staff approval, cancellation and inspection verification. UI reads stored mission events. Upload analysis returns its completed result synchronously. |
| P1-02 material and partner recovery | PASS in fixtures | PIN-only matching, current manually reviewed service coverage, source-backed clarification, internal relay requests, consented collective aggregation, industrial demand, atomic reservation, rejection and actual accepted weight/cost/revenue fields. Separate private handover and processing evidence. QR passport exposes only minimal handover information. |
| P1-03 meters and work orders | PASS in fixtures | Device credentials, zone hierarchy, JSON HTTP ingestion, mapped file preview/import and manual adapter. Duplicates, resets, gaps, stale/calibration flags, synchronized parent/child balance, power integration and work-order verification exercised with synthetic meter readings. |
| P2-01 local deployment preparation | PASS locally | Locked dependencies, Node 22 build, idempotent additive migration, legacy ownership protection, clean Windows install, PostgreSQL suite, offline notebook and operating instructions. CI configured for SQLite and PostgreSQL. |
| P2-02 pilot and production | BLOCKED | No approved facility identity integration, independently reviewed production PIN dataset, partner confirmation, real calibrated hardware, or production backup/restore authorization. External validation of inherited emissions factors is outstanding. |

## Tests executed

| Environment and command | Result |
|---|---|
| Clean Python 3.12.10, `python -m pytest backend/tests -q -p no:cacheprovider --tb=line` | 157 passed on isolated SQLite, 5.91 s in the final run. |
| Same command with `REGEN_TEST_POSTGRES=1` against disposable loopback PostgreSQL | 157 passed, 5.18 s. An earlier run had one Windows temporary-directory setup error. Retried with a workspace-local pytest directory. |
| Clean pinned Python install, `pip check` | No broken requirements. Both backend suites emitted two dependency deprecation warnings. |
| Clean frontend copy, `npm ci --offline`, Node 22.22.0, `npm run lint`, `npm run test`, `npm run build` | Clean install and lint passed, 17 tests passed, build passed. Vite reported a 1.10 MB main JavaScript bundle (318 kB gzip). |
| Executed every notebook code cell with outbound sockets prohibited | All 9 code cells ran successfully using the shared backend agents and synthetic campus data. |
| `git diff --check` | Passed. |

## Changed files

- Backend API and services: `main.py`, `agents/{benchmark,decision,energy,impact,regen_score,report,waste,water}_agent.py`, `core/{ai_client,anomaly_detection,audit,auth,data_processor,database,guardrails,recovery,schema,scoring,telemetry}.py`, `.env.example`, `requirements.txt`.
- Backend verification: `tests/conftest.py`, `test_ai_client.py`, `test_api.py`, `test_audit.py`, `test_device_control.py`, `test_domain_correctness.py`, `test_missions.py`, `test_persistence.py`, `test_regen_score_agent.py`.
- Frontend: `src/App.jsx`, `src/api.js`, `src/components/{ActionPlan,CommandCenterDashboard,ImpactProjection,MeterZones,MissionSummary,RecoveryMission,UploadCenter,WasteAnalyzer}.jsx`, `src/tests/{RecoveryMission.test.jsx,api_exports.test.js}`, `.nvmrc`, `vercel.json`.
- Root: `.github/workflows/ci.yml`, `.gitignore`, `README.md`, `PROGRESS.md`, `regen_ai_capstone_demo.ipynb`, `vercel.json`.

## Remaining external acceptance

An authorized facility operator needs to configure the hosted identity provider and tenant claims, import reviewed locality evidence, verify partners and obtain independent handover evidence. Qualified staff must supply and calibrate real meters and confirm any maintenance outcomes. Before release, validate factor sources and dates, set facility retention, exercise hosted HTTPS, proxy limits, certificate rotation, backups and restore in authorized staging. No cloud AI calls, partner outreach, hardware actuation, push or deployment occurred.

## Universal facility platform (2026-12-06)

Scope: configuration-driven facility model, versioned hardware interface, reference gateway and virtual simulator on the existing React/FastAPI/PostgreSQL architecture. No push, merge, deployment, paid service or cloud AI call occurred. README.md hash unchanged (543daa36...).

| Task | Status | Evidence |
|---|---|---|
| UF-01 Facility engine | PASS in fixtures | `core/facility.py`, `data/facility_templates.json`. Eight suggestion-only templates (no operational data), editable custom templates, Tenant -> Site -> Zone (depth 12) -> Asset -> Device, validated versioned site configuration (type, address, PIN, IANA timezone, ISO currency, units, context, schedules, holidays, streams, validity-period tariffs, thresholds, retention policy, modules, KPIs), optimistic version control, maintenance records. A custom plant was configured through the API only (test). |
| UF-02 Schema | PASS on SQLite; PostgreSQL BLOCKED | Additive revision 4 (`core/schema.py`): `facility_*`, `hw_*` tables, composite `(tenant, id)` foreign keys, check constraints, range/tenant indexes. Revision 1-3 databases upgrade with data intact (tests). PostgreSQL DDL compiles (offline test); live PostgreSQL run not executed, see blockers. |
| UF-03 Hardware interface | PASS in fixtures | `core/hardware.py`, `core/units.py`. Single-use enrollment, hashed rotatable/revocable credentials, heartbeat and health, calibration records, 17 quantities plus bounded custom metrics, counter/interval/instant/state kinds, unit normalisation, batched idempotent ingestion, batch replay protection, duplicate/conflict/late handling, clock-drift and future/old timestamp checks, counter reset and rollover, per-device rate limits, keyset pagination, CSV export, 15-minute rollups folding to hour/day/month in site timezone, retention. Legacy `/devices/{id}/observations` now analyses a 30-day indexed window (up to 50,000 rows); `limit` only bounds the returned tail. |
| UF-04 Gateway | PASS in fixtures | `scripts/reference_gateway.py`: durable SQLite buffer, frozen batches, backoff, Retry-After, reboot recovery, lost-reply replay, paused-on-401, dead letters. |
| UF-05 Simulator | PASS in fixtures | `scripts/simulator.py`: university, apartment, hotel and custom profiles; leak, tank overflow/low level, pump runtime, abnormal power, outage, network interruption, duplicates, late data, counter reset, calibration failure, malformed and unauthorised requests; seeded and replayable; simulated sites/devices isolated and flagged. Not evidence of physical hardware. |
| UF-06 Guide | Done | `docs/FACILITY_AND_HARDWARE_GUIDE.md` (deployment, configuration, hardware contract, acceptance gates). |

### Tests executed

| Command | Result |
|---|---|
| `backend\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider` (baseline before changes) | 259 passed, 8.4 s |
| Same, final, isolated SQLite | 324 passed, 1 skipped (PostgreSQL-only composite foreign key test), 3 library warnings, 53.6 s |
| Frontend with Node 22.22.0 (`.regen-verification/node`): `npm run lint`, vitest, vite build | lint clean, 29 passed, build passed |
| Frontend with installed Node 26.13.1 | 4 RecoveryMission tests fail (`localStorage.clear` undefined, Node 26 global conflicts with jsdom). Environmental and unrelated to this change; Node 22.22.0 passes. |
| `git diff --check` | no whitespace errors (only CRLF notices) |

### Limitations and unresolved
- PostgreSQL suite not run: `REGEN_TEST_POSTGRES_DSN` was not available to this session. Run it before release; the composite-key test and all new tests are designed to run unchanged.
- Rate limits are per process. Facility unit preferences and tariffs are stored and validated but not yet applied to telemetry cost calculations (no financial figure is invented). Existing upload analysis and demo data remain campus-flavoured; `org_type` is free text and the new engine does not yet drive the legacy upload pipeline. No frontend screen for facility setup was added; the API is complete.
- Hardware gates unchanged: calibrated physical meters, witnessed reference comparison, network-unplug drill on a real device, physical credential rotation, authorised staging restore, hosted HTTPS and proxy limits.


## Operational platform continuation (2026-12-06)
Scope: context-aware intelligence, continuous monitoring, work orders and verified outcomes, universal frontend, agent safety, security and privacy, production infrastructure, end-to-end scenarios.

### Delivered
| Area | Evidence in the repository |
|---|---|
| Intelligence (Phase 1) | `core/intelligence.py`: deterministic context baselines (median/MAD per scheduled/weekend/hour), water balance, tank, pump, solar, tariff-aware money (insufficient_data without a dated tariff), comparable-day forecasts with backtest. `tests/test_intelligence.py` |
| Monitoring (Phase 2) | `core/monitoring.py`, `scripts/monitor_worker.py`: persistent alerts, dedup, hysteresis, cooldown, escalation, acknowledge/assign/resolve, idempotent runs, heartbeat, in-app then webhook/email notifications with retry and dead state. `tests/test_monitoring.py` |
| Work orders and outcomes (Phase 3) | `core/workorders.py`: lifecycle with human approval and measured before/after verification; projected benefit, avoided cost, waste revenue, expense and verified saving kept separate; control policy reports physical control disabled. `tests/test_workorders.py` |
| Frontend (Phase 4) | `frontend/src/components/ops/` (onboarding wizard, site selector, live dashboard, topology, alerts, work orders, assets and devices, waste recovery, reports, settings), `opsApi.js`; demo banner on the legacy campus results. `src/tests/ops.test.jsx` |
| Agent safety (Phase 5) | `core/agent_safety.py`: untrusted-text sanitising, schema-validated explanations, number-checking, deterministic fallback, consent gate. `tests/test_agent_safety.py` |
| Security (Phase 6) | `Member` site scope (`regen_sites` claim), `core/netguard.py` SSRF guard, redacted JSON logs, security headers, token-gated `/metrics`. `tests/test_security_scope.py` |
| Infrastructure (Phase 7) | schema revision 5 (additive), `core/config_check.py`, `compose.release.yaml` monitor service and limits, `ops/backup.sh`, `ops/restore.sh`, `ops/nginx-tls.conf.example`, `docs/OPERATIONS.md` |
| End to end (Phase 8) | `tests/test_end_to_end.py`: university leak, apartment tank overflow, hotel pump runtime, custom high power; each creates the facility by configuration, registers a virtual device, ingests, detects, reviews a work order and builds a report |

### Commands executed and results
| Command | Result |
|---|---|
| `backend\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider` (SQLite, final) | 371 passed, 1 skipped (PostgreSQL-only composite foreign key test), 3 warnings, 136.8 s |
| Same with `REGEN_TEST_POSTGRES=1` against a private PostgreSQL 17.12 scratch cluster (port 5433) | 372 passed, 3 warnings, 184.8 s; fixture schemas remaining: 0 |
| Frontend, Node 22.22.0: `npm run lint` | 0 errors; only react-refresh warnings for files that export helpers next to components |
| `npm run test` (vitest) | 40 passed in 6 files (29 existing, 11 new) |
| `npm run build` | passed |
| `npm audit --omit=dev` | 0 vulnerabilities |
| `docker compose -f compose.release.yaml config -q` (scratch env files) | valid |
| `bash -n ops/backup.sh ops/restore.sh` | syntax valid |
| README.md sha256 | unchanged (543daa36...b101e) |

### Defects found and fixed during this work
Per-device rate limit tripping bulk test ingestion (fixture raises the limit); duplicate-name and PIN requirements in tests; timezone-naive/aware mismatch in bulk updates; schedule `next_run_at` default drifting after `now`; reports omitting work orders created after the period; frontend `api.js` missing the `http`, `isSignedIn` and `sessionClaims` exports (caught by the production build); a revision expectation in an older persistence test.

### Limitations and unresolved
- No physical hardware, real SMTP/webhook receiver, real TLS certificate or production restore was exercised; none of that is claimed. Simulated sites are labelled SIMULATED.
- `ops/backup.sh` and `ops/restore.sh` were syntax-checked only.
- Not browser-smoke-tested; the UI is covered by lint, build and vitest only.
- The legacy Digital Twin, Heatmaps, War Room, Action Plan, RE:GEN Score and Impact pages still run on demo or uploaded data and are now explicitly labelled as a demonstration; facility-driven equivalents live under Facility Operations. They were not rewritten.
- Agent/mission architecture was audited and given validated, bounded explanation paths; it was not rewritten.
- Webhook guard has a DNS-rebinding window between check and connect (see docs/OPERATIONS.md).
- `pip-audit` is not installed in this environment; the Python dependency audit was not run.
- Per-process rate limits remain.

## Independent audit and corrective pass (2026-12-06/07)

Full report: `docs/AUDIT_REPORT.md` (findings, acceptance matrix, measured performance, release decision, checklists, commands). This section supersedes the earlier limitation lines about syntax-only backup scripts and the missing dependency audit.

**Final regression (after the last code change).** SQLite: `REGEN_TEST_POSTGRES=0 backend\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider` -> 397 passed, 2 skipped (both PostgreSQL-only tests), 181.8 s. PostgreSQL 17.12 (private scratch cluster, port 5433, `REGEN_TEST_POSTGRES=1`) -> 399 passed, 240.6 s, fixture schemas remaining 0. Frontend (Node 22.22.0, npm 11.20.0 - not the 11.21.3 the instructions name): lint 0 errors, vitest 40 passed, build passed, `npm audit --omit=dev` 0 vulnerabilities. `pip-audit -r backend/requirements.txt`: no known vulnerabilities after the pin upgrade. README.md sha256 unchanged.

| Finding fixed | Evidence |
|---|---|
| F1 global per-IP limit (120/min, incl. telemetry, shared bucket behind the proxy) | measured 120 x 200 / 80 x 429 before; `core/ratelimit.py`; 300/min per real client, spoof-resistant; `tests/test_ratelimit.py` |
| F2 hourly buckets merged two hours at DST fall-back | reproduced 24 buckets/double value; fixed; `tests/test_audit_calculations.py` |
| F3 live intelligence 2.7-3.6 s / 940 KB at 1,000 devices saturated one process | profile (7,010 statements); single-flight stale-while-revalidate cache, `REGEN_API_WORKERS`; load runs B and C |
| F4 requests hung >=15 s while the database was down | `scripts/chaos_db_outage.py`; pool_pre_ping + 5 s connect timeout; 503 in ~5 s, recovery 1.3 s |
| F5 release compose could not provide the signing certificate | cert bind mount; real stack started in production mode |
| F6 frontend nginx overwrote X-Forwarded-Proto/For (HTTPS-required check, client address) | inspection; fixed; real stack: plain HTTP 400, proxy header 200 |
| F7 starlette 0.37.2 and python-multipart 0.0.22 vulnerable | pins to fastapi 0.165.2, starlette 1.10.0, python-multipart 0.0.34; suite and release stack re-run |
| F8 default observation query hid readings accepted up to 2 min ahead | intermittent failure investigated; default end = now + tolerance; new test |

Executed drills: release stack built and run in production mode (twice, before and after the dependency upgrade); `ops/backup.sh` and `ops/restore.sh` executed; live database destroyed and restored (1,257 observations before and after); failed PostgreSQL migration rolls back atomically (test); worker kill with real processes (0 duplicate windows); 1,000-device load runs (P95 < 500 ms for all dashboard classes and for telemetry at ~33 batches/s; telemetry P95 637 ms at ~66 batches/s; 218,196 observations over 300 s, 0 errors, integrity sample 0 mismatches).

Remaining (see AUDIT_REPORT.md section 7): ingest capacity limit between 33 and 66 batches/s on 4 workers, intelligence/report recompute from raw rows, daily totals accept 20 of 24 hours, per-process limits, DNS rebinding, UI never run in a browser, legacy demo pages, no high availability, F6 pre-fix failure not reproduced.

## Final hardening (2026-12-07) - checkpoint 1: performance

PostgreSQL 17.12, 4 API processes, 1,000 devices, 100 dashboard identities, same machine for load generator, API and database; no monitoring worker running during the load.

| Run | Telemetry rate | Telemetry P50 / P95 / P99 ms | site_intelligence P95 ms | Errors | Integrity sample (100 devices) |
|---|---|---|---|---|---|
| Previous B (120 s) | ~33 batches/s | 56.7 / 291.6 / 597.6 | 466.1 | 1 transport | 0 mismatches |
| Hardened B (120 s) | 33.3 batches/s | 20.6 / 83.4 / 300.5 | 62.8 | 0 | 0 mismatches |
| Previous C (300 s) | 65.9 batches/s | P95 637.5, P99 969.9 (target missed) | 330.6 | 0 | 0 mismatches |
| Hardened C (300 s) | 66.5 batches/s | 22.4 / 62.3 / 126.4 | 32.9 | 1 transport in 19,960 | 0 mismatches |

Run C: 220,176 observations accepted, 0 deadlocks, no traceback in the API log. Every route showed a maximum of 3.6-4.6 s (cause not determined). The resource sampler did not write its file for run C, so no CPU/memory figures for it. Nothing above 66.5 batches/s was tested.

## Final hardening - checkpoint 2: browser acceptance

`.regen-verification/browser_release_20261207.py` (headless Edge over CDP, real API, monitoring and mission workers, PostgreSQL database, synthetic data): all four facility types. Defects it found, all fixed and retested: live dashboard crashed (missing import); topology crashed on any site with zones and subzones were missing from pickers; "Evaluate now" returned 500 on PostgreSQL (39 characters into a 32-character column); no configuration could be saved from the UI (required comment not sent) and a save would have erased template, units, holidays, streams, KPIs and threshold zones; only one waste receipt per tenant per day could be verified (500); concurrent requests discarded rate-limit allowance; Waste-to-Wealth mission workspace had no entry point; date fields had no keyboard focus ring; four low-contrast text styles; React null-input warnings; "[object Object]" stream hint; heatmap legend inverted; footer claimed simulated data on real-source facilities. Lint now rejects undefined names; SQLite tests now enforce column lengths.

## Final hardening - checkpoint 3: acceptance (2026-12-07)

**Final regression.** `cd backend; REGEN_TEST_POSTGRES=0 .venv/Scripts/python.exe -m pytest tests -q -p no:cacheprovider` -> 492 passed, 2 skipped. Same with `REGEN_TEST_POSTGRES=1` (private scratch cluster) -> 494 passed, 0 fixture schemas left. Frontend (Node 22.22.0, npm 11.20.0): `npm test` 52 passed, `npm run lint` exit 0, `npm run build` ok, `npm audit` 0. Browser acceptance 43/43. Hardware contract 18/18. README sha256 unchanged.

**Soak** (`.regen-verification/soak_20261207.py`, 45 min, release stack over TLS, 200 devices, four scripted interruptions): 36,180 of 36,180 readings per metric, 0 duplicate alerts, 0 server errors in steady phases; backend 759-783 MiB, 912 MiB at the end (cause not determined).

**Found and fixed after the soak:** one large-site evaluation peaked at 1,222 MiB against a 1 GiB backend limit (now 419 MiB; limits raised); the frontend returned 502 after a backend upgrade; `GET /v1/sites` showed `config_version: null`; long tracebacks lost the exception line. The soak and load runs were not repeated after these fixes.

**Decision:** conditional go for staging and a supervised pilot; no-go for unattended or commercial production. Disposition of every earlier finding, remaining defects and blockers: `docs/AUDIT_REPORT.md`. Nothing committed, pushed or deployed.

## Release-candidate closure, latency investigation and software freeze (2026-12-07/08)

**Fixed.** Critical: the release backend ran out of threads under load (9,677 of 18,564 batches failed with 500). Also database connection headroom, alerts clearing after a partial evaluation, heartbeat during maintenance, duplicate low-tank alerts (including a race found by the soak), and silent worker and gateway failures.

**Measured.** Memory: no leak (allocator retention that levels off; up to 590 MiB per API process with a 1,000-device site). 45-minute soak: 36,190 of 36,190 readings per metric. Latency: telemetry P95 < 500 ms in 3 of 3 runs at 17 batches/s, 3 of 4 at 33, 5 of 10 at 66, always with accepted = stored. Tail consistent with single API processes saturating a core, uneven connection spread and swinging CPU speed; the first session's multi-second stalls did not recur and their cause is not established. No architectural change.

**Frozen configuration.** 4 API processes, pool 10+10, `max_connections=200`; pilot envelope up to 17 batches/s. Final checks: `REGEN_TEST_POSTGRES=0 python -m pytest tests -q -p no:cacheprovider` -> 505 passed, 2 skipped; `REGEN_TEST_POSTGRES=1` (private scratch cluster on 127.0.0.1:5433/regen_test) -> 507 passed, 0 fixture schemas left; frontend (Node 22.22.0, npm 11.20.0, not the required 11.21.3) 52 tests passed, lint exit 0 with warnings, build ok; browser acceptance 43/43; hardware contract 18/18; README sha256 unchanged.

Evidence and limits: `docs/AUDIT_REPORT.md`; handover: `docs/HARDWARE_HANDOVER.md`. Nothing committed, pushed or deployed.

## Product UI/UX refinement (2026-12-08)

Frontend work, plus one template data fix. No API, database schema, calculation, authorization or hardware contract version 1 change; no new dependency.

**Changed.**
- Landing: "Why This Matters" through "Built for India. Scalable to the World." moved from the analysis results to the public landing page (both component files byte-unchanged); both "Explore the Vision" buttons scroll to it; hero wording is no longer campus-only.
- Sign-in and account: branded sign-in screen, labelled local demonstration entry (development server only), account menu in place of the tenant identifier, expired-session, signed-out and error states.
- Facility Operations: welcome and empty states, five-step onboarding with a visual hierarchy editor, grouped settings with readable labels, one fixed navigation order, mobile layout.
- Template fix: the university template suggested "Standard operating hours" twice; the second entry (every day 00:00-23:59) cancelled out-of-hours detection and was removed (`test_templates_suggest_each_schedule_once`).

**Verified.**
- Frontend (Node 22.22.0, run through `node` directly): `vitest run` 61 passed in 8 files; `oxlint` exit 0 with warnings; `vite build` succeeded.
- Production build with `VITE_LOCAL_IDENTITY=1` forced: no output file contains the dev-session path, header or screen text.
- `.regen-verification/browser_ux_20261208.py` (headless Edge, 100% zoom, PostgreSQL): 50 of 50; no overflow, contrast or unnamed-control findings; console errors only from requests the script provokes (422 work-order verification without after-data, 401, 500).
- Backend full regression: SQLite `python -m pytest tests -q -p no:cacheprovider` 506 passed, 2 skipped; PostgreSQL 17.12 (`REGEN_TEST_POSTGRES=1`, private DSN) 508 passed, 0 fixture schemas left.

**Limitations.** Sign-in was tested against a stand-in identity provider, not a real one. `frontend/Dockerfile` and `compose.release.yaml` pass no `VITE_OIDC_LOGOUT_URL`, so a release build's sign-out does not end the provider session. Existing university facilities keep their two saved schedules. Of the monitoring modules only water and energy change backend behaviour. The landing links "Digital Twin", "War Room" and "Reports" still point to sections that exist only after an analysis. One `vitest` run failed to load all test files with no tests executed; it did not recur and the cause is unknown. No independent accessibility audit.

Nothing committed, pushed or deployed.

## Product parity, Digital Twin, security and code audit (2026-12-08)

**Changed.** Shared schematic 3D Digital Twin for demo, uploaded and facility data (`docs/DIGITAL_TWIN.md`); optional zone placement endpoint `POST /v1/zones/{zone_id}/layout` (administrator, presentation only); removed fabricated demo values; fixed one medium and two low security findings, unscreened model text, and the code-quality items listed in `ACCEPTANCE_AUDIT.md`. No database schema or calculation formula change; no new dependency. API comparison before and after: 133 to 134 operations, only the layout endpoint added, no existing operation or schema changed.

**Verified (final code).**
- `python -m pytest tests -q -p no:cacheprovider`: SQLite 529 passed, 2 skipped; PostgreSQL 17.12 (`REGEN_TEST_POSTGRES=1`, private DSN) 531 passed, 0 fixture schemas left.
- Node 22.22.0, run through `node` directly: `vitest run` 74 passed in 9 files; `oxlint` exit 0 with 18 warnings; `vite build` succeeded.
- `.regen-verification/browser_parity_20261208.py` (headless Edge, PostgreSQL, synthetic data): 54 of 54 across university, apartment, hotel and custom facilities, demo, manual Waste-to-Wealth, upload, adversarial names, roles, mobile and production sign-in. Console errors only from deliberate refusals. The earlier failed runs are kept as `run1.log` to `run4.log`.

**Not done.** Performance, load and soak tests were not repeated: ingestion and calculation paths are unchanged apart from a limit on failed legacy authentication. The running-release hardware contract script was not rerun; compatibility rests on the API comparison and the hardware and gateway tests. Sign-in used a stand-in provider. No live AI inference.

Nothing committed, pushed or deployed.

## Product parity and evidence integrity (2026-12-08)

### Changed
- One detection rule (`core/detection.py`) for demo, upload and facility; IsolationForest and scikit-learn removed; label columns are never detector inputs. The labelled week moved to `backend/tests/fixtures/`; new synthetic demo files from `scripts/make_demo_data.py` (seeded, 21 days).
- Facility views in `core/insights.py` with persistent, human-approved investigations; optional sourced emission factors in the site configuration.
- Model replies for facility explanations are structured and checked against site, signal, quantity, unit and permitted action; all displayed text comes from validated data.
- Release: `VITE_OIDC_LOGOUT_URL` reaches the build; register-device banner clears; module choices and public wording corrected; lint warnings cleared.
- Found by browser testing and fixed: one finding listed once per abnormal hour (risking duplicate work orders); findings not naming their meter; an opened recovery mission not naming its material; the recovery page calling facility records simulated.

### Verification actually run (2026-12-08)
| Check | Result |
|---|---|
| Backend, SQLite | 549 passed, 2 skipped |
| Backend, PostgreSQL 17.12 (disposable loopback cluster) | 551 passed, no fixture schema left |
| Frontend (Node 22.22.0, run through `node`) | 83 of 83 tests, lint clean, build succeeded |
| Browser, headless Edge: university, apartment, hotel, custom | 62 of 62 on the fourth run; the text logs of all four runs are kept, screenshots only from the last |
| Hardware contract on the rebuilt release stack | 18 of 18 |
| Secret scan, 75 commits and 226 release text files | One placeholder-like URL in `backend/.env.example` history; no other hit |

After the last browser run, one null guard in `RecoveryMission.jsx` and one test expectation changed; frontend tests, lint and build were rerun, the browser run was not.

Commands: `python -m pytest` in `backend/` (PostgreSQL with `REGEN_TEST_POSTGRES=1`); `vitest run`, `oxlint`, `vite build` in `frontend/`; `scripts/evaluate_detection.py --seeds 50`; `.regen-verification/browser_integrity_20261208.py`, `integrity_seed_20261208.py`, `integrity_perf_20261208.py`, `contract_20261207.py`. Raw output: `.regen-verification/integrity_20261208/` (not in Git). Reruns of the test suites and the contract check overwrote their own earlier logs; evidence folders from previous passes were not touched.

### Performance (one machine, sequential requests; latency only, not capacity)
| Path | 200 devices | 1,000 devices, 14 days (4,032,000 readings) |
|---|---|---|
| Cold facility analysis | 0.7 s | 44-51 s (18.9 s over 7 days; earlier record 16-27 s) |
| Loss map, score, projections, action plan, waste view, from cache | under 0.2 s median | under 0.2 s median |
| Benchmarking (not cached) | 0.08 s | 13 s |
| Open an investigation | not measured | 27 s |
| Upload analysis, validate + detect | 3,024 rows: 0.7 s | 108,000 rows: 22 s |

The release test certificate had expired; a new 7-day local test CA was issued (verification stayed on, expired files kept). Docker Desktop was started for these runs. The test stack was stopped without removing volumes.

## Authorization and detection quality closure (2026-12-09)

Detail, results and open findings: `ACCEPTANCE_AUDIT.md`. No schema migration. Hardware API version 1 unchanged. Nothing committed, pushed or deployed.

### Changed
- Explicit facility grant (`regen_sites`) required in every token; organization-level routes enforce site membership, creator ownership or organization-wide access.
- Shared detector: wider threshold, confirmation, hysteresis, gap handling, weekend borrowing. Development, validation, test and stress benchmark added.
- Uploads count a counter's increase across gaps.
- Investigations labelled rule-based or AI-assisted; recovery inputs visible; return button to Facility Operations; one unsupported vision figure replaced.
- Benchmark responses cached after authorization.
- Found by browser testing and fixed: site recovery missions listed as investigations crashed the War Room.

### Verification actually run (2026-12-09)
| Check | Result |
|---|---|
| Backend, SQLite | 581 passed, 2 skipped |
| Backend, PostgreSQL 17.12 (disposable loopback cluster) | 583 passed, no fixture schema left |
| Frontend (Node 22.22.0, run through `node`; npm not invoked) | 85 of 85 tests, lint clean, build succeeded |
| Browser, headless Edge, four facility types and restricted accounts | 66 of 66 on the second complete run; the first complete run was 56 of 62 and exposed the War Room crash |
| Hardware contract on the rebuilt release stack | 18 of 18; no error, traceback or 5xx in service logs |
| Local Ollama, two calls | Both validated |

Commands: `python -m pytest` in `backend/` (PostgreSQL with `REGEN_TEST_POSTGRES=1`); `vitest run`, `oxlint`, `vite build` in `frontend/`; `scripts/detection_benchmark.py`; `.regen-verification/browser_closure_20261209.py`; `.regen-verification/closure_stack_20261209.py contract` and `perf`. Raw output: `.regen-verification/closure_20261209/` and `browser_closure_20261209/` (local, git-ignored).

### Performance (one machine, sequential requests; latency only, not capacity)
| Path | 200 devices | 1,000 devices |
|---|---|---|
| Cold facility analysis | 0.3 to 0.5 s | about 25 s (previous record 44 to 51 s) |
| Benchmarking, first / repeated | 0.05 s / 0.04 s | 4.8 s / 0.06 s median (previously 13 s every call) |
| Open an investigation | 0.6 s | 0.1 s with cached analysis |
| Cached views | under 0.1 s median | under 0.2 s median |

The seeded data was one day older than in the previous run, so cold timings are not a like-for-like comparison. A 108,000-row upload validated in 22 to 28 s (previous record 18 s) with that code path unchanged, so timings on this machine are noisy; the new detection rule added about 1 s of CPU to its analysis (5.9 s against 5.0 s median). The 17 uploads per second envelope was not re-measured: the telemetry ingestion path did not change. The test stack was removed without removing its data volume.

## Final software freeze corrections (2026-12-09)

Detail, results and open findings: `ACCEPTANCE_AUDIT.md`. **Schema revision 7** (additive `access_revocations`). Hardware API version 1 unchanged. Nothing committed, pushed or deployed.

### Changed
- Background jobs ask the server's revocation record again before running, between investigation steps, before a step or report result is stored; refusals are audited (`core/access.py`, `/v1/access-revocations`).
- Uploads take a time zone (facility default or editable `Asia/Kolkata`); the analysis engine no longer hardcodes India.
- Counter-reset semantics aligned between uploads and meter ingestion; hand-calculated tests added.
- Vision banner figures replaced by qualitative statements; energy card consistent; secondary recovery buttons visible.
- Test fix: a clock-dependent hardware test now uses yesterday.

### Verification actually run (2026-12-09)
| Check | Result |
|---|---|
| Backend, SQLite | 614 passed, 2 skipped |
| Backend, PostgreSQL | 616 passed, no fixture schema left |
| Frontend | 87 of 87 tests, lint clean, build succeeded |
| Browser | 70 of 70 on the final run |
| Hardware contract (rebuilt release stack) | 18 of 18 on the rebuilt stack (revision 6 volume migrated to 7); no traceback or 5xx in service logs |

Commands: `python -m pytest` in `backend/` (PostgreSQL with `REGEN_TEST_POSTGRES=1`); `vitest run`, `oxlint`, `vite build` in `frontend/`; `.regen-verification/browser_freeze_20261209.py`; `.regen-verification/closure_stack_20261209.py contract`. No load, soak or detector benchmarks were repeated.

## Organization onboarding (2026-12-10)
- Built: revision 8 tables, membership hook SQL, `core/onboarding.py` (create, capacity under advisory lock, kill switch read from the database, operator commands), identity-only dependency in `core/auth.py`, optional `REGEN_MEMBERSHIP_SOURCE=database` enforcement (marker claim plus live membership check), gate with Create / Sign in, organization setup screen, in-memory session refresh.
- Production migration: logical backup of all 40 tables (checksummed manifest), restored into scratch PostgreSQL 17 with identical row counts, 7 to 8 rehearsed on the restored copy, then applied to production; RLS and grants verified on the new tables. The owner account was adopted under its existing tenant.

### Verification actually run (2026-12-10)
| Check | Result |
|---|---|
| Backend, SQLite | 652 passed, 4 skipped, 1 failed |
| Backend, PostgreSQL | 656 passed, 0 skipped, 1 failed, no fixture schema left |
| Frontend | 113 of 113 (five consecutive full runs), lint clean, build succeeded |
| Live | three public workflows anonymous on desktop and mobile; gate shows Create (disabled while closed) and Sign in; private routes 401 anonymously |

The one failure in both backend runs is `test_optional_research_reaches_deadline_while_semantic_batch_is_pending` (`0.1000000000003638 <= 0.1`, a clock-precision comparison). It fails the same way on a clean checkout of the previous commit 60e664f; it is not caused by this work and was left unchanged.

### Hosted authentication completed (2026-12-10)
- Supabase Auth settings enabled through the dashboard by the owner: custom access token hook `public.regen_access_token_hook`, new-user sign-ups (confirmation on, anonymous off), Google provider, Site URL and redirect. The Supabase MCP in this environment has no Auth-settings tool, so these were not changed by the assistant.
- Render: `REGEN_MEMBERSHIP_SOURCE=database` set and verified before `REGEN_SELF_SERVE_ORGS=1` and `REGEN_MAX_ORGANIZATIONS=25`; each change redeployed the existing service (no new resources, no cost).
- Live verification run with disposable accounts and organizations, all removed afterwards: `hook` (planted tenant/role/sites/source claims stripped, membership written into real tokens, revocation honoured, owner session reaches its facilities), `isolation` (organization B cannot list, read or write A's facility; anonymous reaches nothing; no self-elevation), `enforce` (revoked member's still-valid token refused within seconds; restore restores), `create` (verified account without organization reaches no data, creation, duplicate refused, refreshed token carries the organization, first facility, name validation, kill switch closes and reopens without a deploy). The first `enforce` run failed only because the previous instance was still serving; it passed once the new deploy was live.
- Browser: the deployed gate offers Create and Sign in; Create hands off to accounts.google.com with scope `email profile` and the Supabase callback, desktop and mobile (not signed in). Anonymous Waste-to-Wealth, Demo War Room and Upload Analysis pass on desktop and mobile; `/v1/sites` and `/v1/onboarding` return 401 anonymously; the anonymous upload left 0 analysis rows.
- Database after verification: 1 user, 1 organization (the owner's), 1 active membership, 0 test facilities, `platform_settings` empty.
- Limits: no real external Google account has completed onboarding; the owner's Google sign-in and identity linking are unverified; Google consent screen must be set to In production by the owner; the Supabase free tier and Render cold starts apply.

### External organization registration, final results (2026-12-11)
- **Creation:** an external Google account (not the owner) created the organization `REGEN TEST` (`org-4829c99c4b2271c2`) at 13:43:30 UTC through the live site, then its first facility `REGEN TEST` (10 zones) at 13:44:41. One active `admin` membership over its own organization only; no platform-wide role.
- **Audit:** `record_access_audit` holds `org_created` and `site_created` for that tenant and user. Supabase auth logs show the Google logins with `public.regen_access_token_hook` running successfully each time, and a token refresh right after creation that carried the new membership.
- **Owner:** the owner's Google sign-in linked to the existing account (same user id, identities `email` and `google`, membership unchanged) and the owner signed in again with Google at 11:59 UTC on 2026-12-10. The owner created the sample facility `Centralia` (zones included) through the live API under the owner's tenant.
- **Tenant isolation:** the two tenants' rows are separate (REGEN TEST: 1 facility, 10 zones; owner: Centralia and its zones). Live refusal of cross-tenant reads and writes, anonymous access and self-elevation was tested with disposable accounts (stages `isolation`, `enforce`, `create`); it was not repeated with the real external account, whose session was never used by the assistant. Final anonymous and forged-token calls to private routes return 401.
- **Not evidenced:** a sign-out followed by a fresh sign-in of the external account after its organization existed (its logins in the logs all precede creation). The 25-organization cap was exercised in tests, not with 25 live organizations.
- **Kept on purpose, by the owner's decision:** `REGEN TEST` and its account (disposable test data) and `Centralia` (sample facility, not an authorized client deployment). No database deletions were made. The assistant's delete of the test data was declined and the owner chose to keep it.
- **Registration:** open (`REGEN_SELF_SERVE_ORGS=1`, cap 25, `REGEN_MEMBERSHIP_SOURCE=database`); the kill switch works without redeploy (`python -m core.onboarding registration closed`).
- **Freeze:** the software is frozen; no code changed after `687f3d2`. Further changes only for defects found in hardware commissioning or the pilot.

### Remaining requirements for physical hardware integration
See `docs/HARDWARE_HANDOVER.md`. In short: commission real meters and gateways against hardware contract version 1 (so far proven only with software senders and the simulator); real-device accuracy and calibration evidence; per-device token lifecycle and rotation procedures; re-measure throughput on the pilot host (measured envelope about 17 telemetry batches/s with `REGEN_API_WORKERS=4`); an independent security assessment; certificates and a production identity-provider setup; support, backup and incident processes. Commercial deployment remains no-go until real-hardware evidence, a security assessment, privacy and legal review and an operated support process exist. Google branding verification is still pending.
