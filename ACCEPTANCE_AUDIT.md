# RE:GEN AI acceptance audit

**Release decision: hold the production pilot.** Facility staff can now resume unseen-material reviews, split weighed inventories, select evidenced recovery options and verify a meter-linked intervention. Source interpretation, demand and economic estimates remain explicitly scoped to their evidence.

## November 28 release checkpoint

Publication and hosted preview verification are BLOCKED by missing local Git identity/HTTPS authentication and unverified hosting branch configuration. Connected GitHub access and the existing main-branch Vercel deployment were observed. The release phase changed documentation only. Frontend 29 tests, lint, build, Python compilation and whitespace checks passed. See PROGRESS.md for the publication checkpoint.

## November 28 Analyze regression

Edge reproduced a client-side exception following successful demo API calls. The stale `isUploadMode` reference in `ImpactProjection` is removed. The frontend test fails on the original line and passes after the correction. Root and results boundaries provide retry controls. See [PROGRESS.md](PROGRESS.md) for browser cases and regression results.

## November 28 integrated resource checkpoint

| Area | State and evidence |
|---|---|
| Measurement semantics and water/electricity calculations | Verified through `test_normalize_counter_by_meter_and_skip_reset_missing_and_duplicates`, `test_mixed_resource_rates_need_endpoints_and_use_elapsed_time`, `test_documented_meter_rollover_reconciles_only_near_the_boundary`, and the authenticated upload flow. Cumulative deltas and rate integration require compatible endpoints. Legacy explicit consumption columns retain interval semantics with a warning. |
| Anomalies, decisions and reporting | Verified through `test_upload_integrates_flags_tariff_provenance_and_shared_zone_without_confirming_cause`, `test_historical_decision_rejects_unstructured_or_ineligible_narrative`, plus Edge and PDF export. Comparable anomalies remain signals. Joint review creates dependencies without assigning causality. |
| Forecast | `test_daily_forecast_uses_only_prior_values_and_rejects_missing_coverage` verifies rolling holdout performance and a gap triggering insufficient coverage. Seasonal planning beyond the daily weekly-pattern baseline remains open. |
| Sensors and execution | Authenticated synthetic gateway returned 50 L and current freshness. Existing tests cover stale data, tenant isolation and workflow transitions. Real sensor placement, field calibration and outcome evidence remain blocked pending authorized facility access. |
| UI and reports | Edge rendered matched totals across Dashboard and report, a logical Twin and meter-level Loss Map, War Room events, and an approval-aware Action Plan. JSON and A4 PDF generated. The inventory cleanup and Maps behavior have targeted regression coverage. |
| Release decision | HOLD. See [PROGRESS.md](PROGRESS.md) for exact commands, timings and remaining evidence. |

## November 28 targeted discovery verification

Regional coverage, material aliases, reviewed lead timing and deduplicated public counters were verified by `test_reviewed_regional_coverage_requires_publisher_scope_and_compatible_material` and `test_reviewed_services_stream_early_and_counts_deduplicate`. `test_public_supplier_without_procurement_is_rejected` rejects retail descriptions masquerading as buying services. `test_optional_research_reaches_deadline_while_semantic_batch_is_pending` and `test_empty_or_unavailable_provider_produces_terminal_state` verify progressive delivery and failure states. The frontend test checks reviewed source links and separate Maps links. SQLite and PostgreSQL 17.12 each passed 253 tests, PostgreSQL fixture cleanup passed, and frontend lint, 24 tests and the production build passed. See [PROGRESS.md](PROGRESS.md) for timings and public lead provenance. Live provider availability, confirmed acceptance and production deployment remain open.

## November 28 verification update

SQLite and PostgreSQL 17.12 each passed 248 tests. PostgreSQL fixture cleanup was confirmed. Frontend lint, 23 tests and production build passed. Local Ollama evaluated six representative inputs and a targeted three-item follow-up. The revised flow preserves product identity and separates uncertain material grade, service leads and valuation. Live geographic and commercial coverage remains partial. See [PROGRESS.md](PROGRESS.md) for measured timings and scope.

## Final research and database update

Live Edge acceptance rendered the new Bengaluru publisher rate and an independent indexed public lead. Source attribution, the out-of-area PIN rejection, cache use and report export were observed. The impacted tests passed on isolated SQLite and PostgreSQL 17.12, 246 on each database. No fixture schemas remained. See [PROGRESS.md](PROGRESS.md) for timing and counts. Public geographic activation and real facility outcomes remain pending. The historical matrix below describes the earlier audited snapshot.

## November 27 acceptance evidence

| Requirement | Status | Implementation | Supporting test | Observed behavior | Remaining limitation |
|---|---|---|---|---|---|
| WTW-01 One inventory, progressive results and cancellation | IMPLEMENTED | `backend/main.py:analyze_inventory`, `frontend/src/api.js:streamInventory`, `WasteAnalyzer.jsx:WasteAnalyzer` | `test_twenty_materials_stream_and_optional_pin`, `keeps completed rows on cancellation and ignores stale snapshots` | 20 mixed-unit rows produced acknowledgement, initial results and staged evidence updates. Cancelling preserved prior UI results. | Authenticated loopback delivered acknowledgement in 0.187 s, the first result in 0.203 s and all 20 in 0.234 s. Browser timing and transport-level cancellation remain unmeasured. In-flight inference can finish within its existing timeout. |
| WTW-02 Unseen material and safety | PARTIAL | `backend/core/waste_intelligence.py:investigate_recovery` | `test_restricted_and_unsuitable_donation`, `test_provider_failure_retains_conditional_guidance` | Battery case returned professional handling. Damaged fixture excluded donation. Ollama returned validated pathways for an unfamiliar textile description. | The lexical filter and typed proposal do not establish material composition, hazard classification or acceptance. Qualified review remains necessary. |
| WTW-03 Financial and unit evidence | PARTIAL | `backend/core/market_evidence.py:configured_market_feed/find_market_evidence`, `market_valuation.py:value_pathway` | `test_market_evidence_uses_compatible_units_and_keeps_negative_net`, `test_offline_catalogue_adds_evidenced_pathway_for_unfamiliar_material` | Fixtures calculated INR 14–28 gross and INR -16 at the low net bound. Piece units did not adopt per-kilogram rates. | No approved live feed or reviewed production rates were supplied during verification. |
| WTW-04 Public leads and verified offers | PARTIAL | `backend/main.py:inventory_item`, `backend/core/recovery_discovery.py:relevant_listing` | `test_reject_new_goods_listings_and_keep_published_purchase_signal`, `test_recovery_lifecycle` | Rejected unrelated showroom and accepted an explicit used-material buying signal in fixtures. Directory evidence remains separately tenant-scoped. | Live public lookups, actual buyers and pickup agreements are unverified. Current OSM discovery uses bounded fixed category queries with material-specific filtering. |
| WTW-05 Downstream reporting and outcomes | PARTIAL | `frontend/src/App.jsx:App`, `AgentWarRoom.jsx:AgentDetailPanel`, `ActionPlan.jsx:ActionPlan` | Frontend lint, regression and production build | Inventory execution and provider provenance render from actual results. Report exports carry a single proposed priority per material and preserve outcome uncertainty. | Full browser export and facility pilot verification are pending. Inventory analysis itself does not create persistent recovery missions. |

Current evidence and exact commands are in [PROGRESS.md](PROGRESS.md). The original matrix below remains the independent audit of the earlier snapshot. Final-tree PostgreSQL, authorized source lookups and operational release acceptance are pending. Production release remains on HOLD.

## Verification environment and observations

- Backend: Windows, Python 3.12, temporary SQLite database created before app import by `backend/tests/conftest.py`. Command: `$env:REGEN_TEST_POSTGRES='0'` followed by `backend/.venv/Scripts/python.exe -m pytest backend/tests -q -p no:cacheprovider --tb=line`. Current run: **181 passed**, two dependency deprecation warnings. Outbound DNS and connections blocked. Provider tests used fakes.
- Frontend: portable Node **22.22.0** verified using `node --version`. Copied the tracked manifest and lock into an empty workspace test directory. Ran `npm ci --offline --no-audit --no-fund` (198 packages), `npm run lint`, `npm run test`, and `npm run build` against copied frontend sources. **21 tests passed**. Build succeeded with a main-chunk size warning.
- Notebook: executed all **9 code cells** in order using the backend virtual environment, a Python audit hook rejecting socket connections, DNS and sendto, and a local display function. Bundled demo data only.
- PostgreSQL: a workspace-only PostgreSQL **17.12** fixture produced an intermediate clean **175-pass** result. Later broader suite had one failure; a focused rerun passed. Final-tree PostgreSQL verification is **pending**. See PROGRESS.md, “PostgreSQL fixture provenance”, for provisioning, test commands, failures and shutdown evidence. The fixture was stopped. Local development and CI now use isolated SQLite.
- No external model, partner, physical sensor or production resource participated. The original audit's redacted scan covered 85 files at that snapshot; it is not a security certification of later changes.

## Traceability

Source notation: **R** = backend/core/recovery.py, **T** = backend/core/telemetry.py, **AI** = backend/core/ai_client.py, **D** = backend/core/data_processor.py, **M** = backend/main.py, **W** = backend/agents/waste_agent.py. Other backend paths below are relative to backend/, frontend component filenames to frontend/src/components/. A symbol after a file is the implementation entry point. Exact Python test names refer to backend/tests/ (the test index below resolves each to its file). UI-event = `submits only service PIN and facility inputs and displays the actual decision event` in frontend/src/tests/RecoveryMission.test.jsx.

| ID and requirement | Status | Implementation | Supporting test or check | Observed behavior | Remaining limitation |
|---|---|---|---|---|---|
| 1a Contract, branch, existing names, architecture and compatibility | IMPLEMENTED | M app, W analyze_waste, frontend/src/App.jsx App | test_unpriced_legacy_upload, test_contains_all_agent_traces, git status | Named agents, FastAPI, React, legacy single-material form and existing tests remain. Audit was local on requested branch. | Compatibility exercised on covered clients only. |
| 1b Work log, scope and baseline | IMPLEMENTED | PROGRESS.md, this audit, .github/workflows/ci.yml | before/after commands above | Read both root documents, checked current worktree and compared implementation against numbered sections. Kept user work and recorded red cases. | Earlier historical environment measurements are identified separately. |
| 1c Synthetic data isolation, private information, external actions | IMPLEMENTED | M demo_waste/analyze_water_endpoint/analyze_energy_endpoint/generate_action_plan; core/device_control.py execute_action | test_manual_measurement_preserves_period_total, test_execute_known_action | Demo endpoint provenance and mock actuation identified; live facility data loaded separately. | Historical demo clients may rely on the legacy executed status. |
| 2a Reproducible stack and dependencies | PARTIAL | frontend/.nvmrc, frontend/package-lock.json, backend/requirements.txt, .github/workflows/ci.yml | Node 22 clean install/build; SQLite suite above | Pinned runtime and clean npm install reproduced. Per-run PostgreSQL schema tested on intermediate tree. | Final-tree PostgreSQL pending per environment instruction. |
| 2b/3a Unknown/hazardous single upload, no fabricated value | IMPLEMENTED | M analyze_upload, W analyze_waste/analyze_waste_batch, core/guardrails.py apply_hazard_guardrail | test_unpriced_legacy_upload, test_mass_cannot_price_count_or_volume_rates | Unknown and hazardous examples return successful analysis with nullable valuation. Mass cannot price per-piece/per-litre references. | Estimates for priced mass still use reference KB. |
| 2c/3b Taxonomy, quantity, aggregation and confidence | IMPLEMENTED | W normalize_waste_key/analyze_waste_batch, core/guardrails.py validate_quantity | test_canonical_weighted_mass, test_unseen_and_mixed_inventory | 9 kg cartons + 1 kg PET yields 90% paper. Mixed 5 kg sample reports 1 priced kg. Missing mission quantity gives 422. No fixed numeric confidence on waste. | Circularity uses known mass only. Alias coverage is finite. |
| 2d/3c Reporting windows, tariff, capex, ROI, normalized priority | PARTIAL | M analyze_upload, agents/decision_agent.py _roi/generate_decisions | test_facility_tariff_requires_source_and_preserves_zero, test_reporting_window_roi_and_unpriced_inventory | Facility rate with reference flows into decision ROI. Zero retained. Mixed inventory action identifies measured batch mass. | Actual capex, intervention conflict optimization and site-specific uncertainty require more evidence and modeling. |
| 2e/3d Scores, coverage, potential vs observed improvement | IMPLEMENTED | D compute_coverage, MissionSummary.jsx MissionSummary, agents/regen_score_agent.py compute_regen_score | test_weights_sum_to_one, test_no_waste_uses_neutral_60; UI inspection | Coverage preview consumes server weights and score carries projected evidence type. | Neutral imputations are model assumptions. |
| 2f/3e Emissions boundaries and provenance | PARTIAL | agents/impact_agent.py analyze_impact | test_fuel_is_emitted_carbon, test_total_co2_is_sum_of_components | Test distinguishes combustion emissions from avoided emissions. Response identifies region, unit and accounting boundary for water and energy. | Source is inherited reference assumptions and source_date is null. External factor validation outstanding. |
| 2g Benchmarks, anomaly and report evidence | PARTIAL | agents/benchmark_agent.py compute_benchmark, core/anomaly_detection.py _detect, agents/report_agent.py generate_report, core/audit.py build_audit_record | test_skip_when_no_occupancy, test_insufficient_reference_disclosed, test_if_detects_planted_water_spike, test_hash_changes_when_payload_changes | Missing occupancy suppresses the comparison. Planted spike detected, serialized audit payload changes its digest when edited. | Fixture accuracy and deterministic hash do not establish facility performance or externally attested provenance. |
| 2h/3f Demo/live state, hardcoded claims | PARTIAL | M agent_war_room, App.jsx App, SustainabilityAchievements.jsx SustainabilityAchievements | UI-event; uses upload findings without awarding demo achievements | Removed literal demo report confidence. Live achievements use uploaded findings. | Full visual regression across every dashboard state unexecuted. |
| 2i API base, proxy, CORS and upload compatibility | IMPLEMENTED | frontend/src/api.js BASE/validateUpload/analyzeUpload, frontend/vite.config.js, M CORSMiddleware | exports BASE_URL as a string, test_valid_water_csv_accepted, inspection | Relative /api default or explicit API URL, localhost Vite proxy, exact CORS origin list with wildcard removed. | Hosted origins and reverse-proxy behavior require staging. |
| 2j/3g Simplification, duplicated logic and unused paths | PARTIAL | D compute_coverage, MissionSummary.jsx MissionSummary, frontend/src/projectionRates.js, ImpactProjection.jsx ImpactProjection | test_canonical_weighted_mass, clean UI tests and build | Preview consumes backend coverage, projection panels share fallback rates and prefer resource tariffs. | Legacy visualizers retain unreachable upload branches from the earlier matrix. |
| 3h Upload byte, row, type, decompression, ambiguity, exports | IMPLEMENTED | M RequestSizeLimit.__call__/validate_upload, D _parse_bytes, T import_readings | test_oversized_file_rejected, test_invalid_meter_file_returns_client_error | Limits actual bytes before parsing; spools over 256 KiB and replays bounded chunks. | Production disk capacity, proxy limits and concurrent load remain operational tests. |
| 3i Authentication, tenant authorization, unowned legacy runs | IMPLEMENTED | core/auth.py require_member, core/database.py get_history/get_run_by_id, R owned/admin, frontend/src/api.js signIn/finishSignIn | test_explicit_role_and_invalid_token, test_tenant_boundary, test_revision_one_preserves_unassigned_legacy_analysis, test_recovery_lifecycle | Invalid token 401, viewer write 403, other facility's audit/PDF and mission 404, history empty. RS256 pinned issuer key, audience, subject, tenant and app role checked. Browser uses PKCE and in-memory access token. | Hosted claims, signing-key rotation, logout/session integration need staging. |
| 3j Access records, retention, deletion, least privilege | PARTIAL | core/schema.py expire_records, R inspect_photo, core/database.py delete_run | test_terminal_retention_preserves_open_missions, test_tenant_boundary | Photo access audited, retention preview and apply remove aged terminal missions, receipts and service outcomes. Active allocations preserved. | Grouped inventories, unresolved reviews and directory retention require explicit facility disposition. DB grants and backup retention need staging. |
| 3k Rate limiting, HTTPS, sanitized errors/logs, secrets and privacy | PARTIAL | M limiter/RequestSizeLimit/database_error, AI call_ai | test_rate_limit_enforced_when_enabled, test_storage_tool_outage_preserves_checkpoint | Fixed raw string false acting truthy; 10 accepted requests followed by 429 in enabled fixture. Production forces enforcement. | Shared enforcement, hosted TLS, logs and reverse proxy unverified. |
| 3l Prompt injection and policy isolation | PARTIAL | core/guardrails.py sanitize_prompt_input, agents/report_agent.py generate_report, AI call_ai, R transition | test_strips_ignore_previous_instructions, test_strips_null_bytes, test_recovery_lifecycle | Filters known markers and length. Narrative result cannot authorize reservations, handovers or hardware actions. | Pattern filtering and bounded text cannot establish factual accuracy or guarantee instruction isolation. |
| 4a Configurable Gemini first, explicit production consent, lazy initialization | IMPLEMENTED | AI cloud_enabled/_provider/call_ai, M ai_consent | test_offline_even_with_key, test_startup_never_imports_generative_sdk, test_cache_scoped_to_tenant_and_provider_budget | Default deterministic. Production flag, provider, model and allowed consented route required. Fresh development interpreter using synthetic key produced fallback without importing Gemini SDK. | Actual production connectivity, privacy consent process and quota deliberately untested. |
| 4b Local provider and deterministic final fallback | IMPLEMENTED | AI _ollama/call_ai/ai_status | test_mock_provider_chain_reports_local_success, test_both_mock_providers_unavailable | Mock Ollama success reports local provider available after fix. Mock Gemini then Ollama failure yields supplied rule text with two attempts. Ollama URL fixed to loopback without redirects/proxy env. | Actual local model not invoked. Metadata is request-context last call, not provider health. |
| 4c Other optional configured cloud provider | IMPLEMENTED | AI _alternative/call_ai/ai_status, M ai_consent | test_schema_validated_provider_fallback_and_offline_gate | Mock invalid Gemini payload fell through to configured Groq. No Groq call in development. Status reports actual provider. | Actual provider availability and quota require operator validation. |
| 4d Schema validation, budgets, cache and circuit | PARTIAL | AI call_ai, R Interpretation/material_question | test_schema_validated_provider_fallback_and_offline_gate, test_cache_scoped_to_tenant_and_provider_budget | Pydantic validates typed proposals before caching. Schema, tenant and model separate cache entries. Provider failures trigger bounded fallback. | Narratives still use text validation. Usage counters measure attempts, not billed tokens. |
| 4e Zero cloud traffic in development and tests | IMPLEMENTED | tests/conftest.py pytest_configure/_offline_connect/_offline_resolve, AI cloud_enabled | test_startup_never_imports_generative_sdk, test_offline_even_with_key, test_api_exception_returns_fallback, test_both_mock_providers_unavailable | Startup audit hook rejects network; suite blocks external DNS/connect and uses fake clients for enabled paths. All runs completed under these controls. | Tested Python entry points only. This is not an OS-level egress policy for arbitrary future code. |
| 5a Persistent tenant mission with goal, tasks, attempts, approval and evidence | IMPLEMENTED | R Mission/analysis_mission/advance_analysis/create_mission | test_checkpointed_goal_review_resumes_without_repeating_tools, test_recovery_lifecycle | DB row stores inputs, pending tools, findings, state/version, event history and actor. A fresh client resumes with only remaining energy step pending. | Fresh client uses same server/database. No process-kill or distributed failover drill. |
| 5b Goal/evidence planning, dynamic selection, typed read-only tools and skips | IMPLEMENTED | R analysis_mission/advance_analysis/material_question/options/collective_candidates | test_evidence_selected_meter_and_retry, test_resumable_non_catalogue_classification, test_collective_consent_volume_date_and_rejection | Evidence prioritizes domains; compatible registered meter adds an observation tool. Unknown lot invokes clarification. Eligible offers invoke scoring; short compatible batches trigger collective search. | Tool set intentionally finite. No model-generated executable tools. |
| 5c Adaptive replanning, partial outcomes, failure recovery and limits | PARTIAL | R advance_analysis/transition/options | test_evidence_selected_meter_and_retry, test_unavailable_service_replans_without_reservation, test_storage_tool_outage_preserves_checkpoint | One transient storage read retried; repeat step did not rerun it. Revoked offer at approval replanned without reservation. Resource assessment has a one-day freshness bound. | Complete persistence outage cannot commit an event; retry is required. A concurrent capacity loss during reservation can still return conflict. |
| 5d Approval, coordination, idempotency, cancellation, concurrency | IMPLEMENTED | R transition/aggregate/current_snapshot/advance_analysis | test_new_offer_needs_replan_before_approval, test_recovery_lifecycle, test_collective_consent_volume_date_and_rejection, test_retry_filters_revoked_service | Replayed approval does not double reserve. Revocation hidden on replay. A later service needs a new plan before approval. Cancel releases grouped batches. SQL predicates enforce capacity/version. | Tested sequential stale/replayed calls. Concurrent stress across multiple DB workers outstanding. |
| 5e Outcome verification and feasible interventions | PARTIAL | R advance_analysis, T verify_work_order, agents/decision_agent.py generate_decisions | test_evidence_selected_meter_and_retry, test_synchronized_balance_and_maintenance_evidence | Inspection may attach a same-tenant reviewed work order from the mission meter. Source evidence and measured difference distinct. | No comprehensive conflict optimizer or field verification of intervention effects. |
| 5f Actual progress, human-readable reasons, War Room | PARTIAL | R event/advance_analysis/transition, RecoveryMission.jsx RecoveryMission, App.jsx App, M analyze_upload | UI-event, test_checkpointed_goal_review_resumes_without_repeating_tools | Facility component polls mission GET every five seconds and renders stored events. Demo timers remain in labelled replay. Upload also displays completed synchronous agent summaries. | No live event stream of each agent during the upload itself. Mission steps explicitly advanced by caller. |
| 5g Physical safety and deterministic services | IMPLEMENTED | core/device_control.py execute_action, M execute_device_action, agents/report_agent.py generate_report, core/scoring.py calculate_regen_score | test_execute_known_action, test_weights_sum_to_one | Device action explicitly simulated. Resource decisions and score deterministic. Narration optionally delegated. | Actual intervention requires authorized personnel and separate evidence. |
| 6a Material inputs, language, context, uncertainty | IMPLEMENTED | R Batch/material_question/material_photo/clarify_material; RecoveryMission.jsx RecoveryMission | UI-event, test_manual_review_evidence_photo_and_relay, test_weighed_inventory_mass_balance_and_unresolved_review | Form supports grams/kg, context, photo, mixed inventory and reviewed lots. Staff can inspect original private evidence. | Tamil coverage beyond known aliases depends on provider and human interpretation. |
| 6b Reason about previously unseen materials beyond exact knowledge | IMPLEMENTED | R Interpretation/material_question/clarify_material/create_mission, RecoveryMission.jsx clarify | test_resumable_non_catalogue_classification, test_weighed_inventory_mass_balance_and_unresolved_review; resumes the same material mission with documented facility clarification | Uncatalogued insert obtained a reviewed repair match after a cited identification in the same mission. Split masses validated; rejected replay/cross-tenant mutation or reused idempotent response as appropriate. | Unresolved material ends in professional review. AI candidates remain untrusted; staff evidence is essential. |
| 6c Unknown/hazardous safe pathway | IMPLEMENTED | R clarify_material/options/Service.check_limits | test_unsafe_review_stays_with_authorized_services, test_unpriced_legacy_upload | Unsafe flag cannot be cleared by clarification. Only a reviewed authorized disposal service matched after documented review. | Regulatory authorization must be independently checked by a qualified reviewer. |
| 6d Sell, donate, reuse, recycle and alternate pathways | IMPLEMENTED | R Service/options/transition, RecoveryMission.jsx RecoveryMission | test_resumable_non_catalogue_classification, test_competing_options_and_rejected_offer, test_symbiosis_and_expired_quote | Repair added; service-specific evidence, next action, constraints, preparation when supplied, and current recipient shown. | No practical service yields no actionable match. |
| 6e Economics, eligibility, assumptions, practical evidence and ranking | IMPLEMENTED | R Service/options/ServiceOutcome, RecoveryMission.jsx RecoveryMission | test_competing_options_and_rejected_offer, test_quote_must_cover_collection_day; source inspection | Net quote/avoided purchase accounts for service costs. Historical accepted fraction and optional reviewed emissions evidence enter ranking. Card identifies mass assumption, source and itemized costs. | Environmental and economic projections rely on reviewed inputs; a field outcome is separate. |
| 6f No buyer, quote, approval by authorized staff, no private coordination | IMPLEMENTED | R options/transition/queue_relay | test_recovery_lifecycle, test_symbiosis_and_expired_quote, test_manual_review_evidence_photo_and_relay | No demand yields no match; expired/unpriced sale excluded. Non-admin approval and relay denied. Relay creates internal queue entry. | Identity operator must assign roles to authorized adults. Queue alone does not confirm capacity or contact anyone. |
| 7a PIN-only privacy, location and matching | IMPLEMENTED | R Pin/Batch/options/postal_area, core/schema.py import_postal, RecoveryMission.jsx RecoveryMission | UI-event, test_reviewed_postal_import_preserves_provenance, test_recovery_lifecycle | Invalid PIN rejected, only covered service PIN matches. Reviewed locality fixture retains dated provenance, missing PIN returns unmapped. No geolocation call in searched UI/API sources. | Coverage expansion requires reviewed service areas. Six-digit format alone cannot verify a locality. |
| 7b Service directory, opt-in and independent review | PARTIAL | R Service/submit_service/review_service | test_recovery_lifecycle, test_symbiosis_and_expired_quote | Registers pending partner, PINs/material/condition/limits, transfer, expiry and evidence references; review requires different subject and admin. Assisted collector registration type present. | Confirmation and source are text references without document validation. Assisted onboarding process and actual current acceptance unverified. |
| 7c Authorized business contact publication | IMPLEMENTED | R Review/published_services/withdraw_publication, frontend/src/api.js readBusinessChannels | test_publication_requires_separate_current_consent | Only current independently reviewed consented role mailbox returned for the tenant and PIN; withdrawal and expired verification suppress publication. | Human reviewer must confirm organization controls mailbox. Publication is restricted to facility members. |
| 7d Expiry, revocation, re-review, abuse, admin audit and relay | PARTIAL | R review_service/report_service/withdraw_publication/published_services/transition | test_publication_requires_separate_current_consent, test_unavailable_service_replans_without_reservation | Verification and service expiry checked; suspension/review workflow and relay deduplication. Stale proposal at approval triggers replanning. | No automated external relay delivery or proactive reviewer notifications. |
| 7e Production Chennai directory and licensed import | BLOCKED | core/schema.py import_postal, R postal_area/review_service | test_reviewed_postal_import_preserves_provenance, test_symbiosis_and_expired_quote | Local fixture import required reviewer, permitted reuse and dates. Matching uses tenant-entered reviewed records. | Approved production postal source, independent business checks and consent must be supplied. No scraping, fabricated partners or external outreach. |
| 8a Industrial symbiosis supply, demand, status and coverage | IMPLEMENTED | R Batch/Service/options/transition | test_symbiosis_and_expired_quote, test_competing_options_and_rejected_offer | Supply and demand scoped to authorized facility, with optional supply expiry, reviewed demand coverage and remaining capacity. | No cross-tenant publication of private supply; real demand requires external verification. |
| 8b Collective consent, grouping, capacity and ownership | IMPLEMENTED | R aggregate/transition | test_collective_consent_volume_date_and_rejection | Two consented compatible 550 g batches reach 1,100 g minimum. Mixed material/duplicate allocation rejected. Source records retained; cancellation restores availability. | Staff select batch IDs; exact PIN/date and within-tenant grouping. No automatic discovery of adjacent collections. Inspection also found grouped replan can list ordinary services that the collective approval branch will decline. |
| 8c Buyer selection and bounded alternatives | IMPLEMENTED | R options/collective_candidates/transition | test_collective_consent_volume_date_and_rejection, test_unavailable_service_replans_without_reservation | Short lot can trigger bounded pair search using reviewed capacity, consent, location and time. Administrator confirms allocation. | Candidate search checks a bounded subset; staff can explicitly group larger sets. |
| 8d Passport, audit and private handover accounting | IMPLEMENTED | R transition/passport/passport_pdf | test_recovery_lifecycle | Accepted 1,800 g of 2,000 g; public token returned exactly state and accepted grams. Private route generated PDF and separate downstream record of 1,700 g. | Staff-entered receipt and economic figures. QR carries opaque token; no independent validation of the scanned recipient. |
| 8e Verified real recovery outcomes | BLOCKED | R confirm_processing/transition | test_recovery_lifecycle | Workflow enforces processed mass at most accepted mass and distinct private processing reference. | Authenticity, confirmed payment/cost and actual recycling require independent receipt or recipient confirmation. No production outcome to audit. |
| 9a Canonical observation and inventory adapters | PARTIAL | D _parse_bytes/_observation_fields, T Reading/store_readings/import_readings | test_legacy_interval_adapter_converts_units_and_preserves_hour, test_mapped_device_import_previews_before_commit | Shared canonical conversion; local hour and UTC instant preserved in historical analysis. Registered file, manual and HTTP paths share one device schema. | Unregistered historical summaries are not registered meter observations. |
| 9b Normalization, timestamps, missing data and duplicates | PARTIAL | D _observation_fields, T validate_readings/store_readings | test_meter_equivalent_units_raw_evidence_and_cost, test_legacy_interval_adapter_converts_units_and_preserves_hour, test_counter_resets_gaps_and_transactional_batch | Equivalent W and kW observations deduplicate. Original and normalized measurements retained. Invalid timestamp/unit/gap cases checked. | Legacy file duplicates depend on available record identity. |
| 9c Registration, ingestion, calibration and stale/offline | IMPLEMENTED | T DeviceInput/register_device/ingest/observations | test_meter_ingestion, test_counter_resets_gaps_and_transactional_batch | Admin registers meter, per-device bearer hash checked, 1–500 readings per request. Empty/stale or insufficient series cannot establish a current work order. Calibration reference/due stored. | Device token lifecycle/rotation and actual calibration require operator procedures. Current fixture suite disables rate limits. |
| 9d Hierarchy, evidence-backed spatial localization and uncertainty | IMPLEMENTED | T register_device/observations/meter_balance | test_synchronized_balance_and_maintenance_evidence, test_old_meter_file_rejected_in_preview_and_commit | Parent meter must be same tenant, metric and compatible parent hierarchy. Residual and uncertainty computed for synchronized registered meters only. | Physical installation and completeness of mapped branches require facility verification. |
| 9e Energy, equipment state, integration and costs | IMPLEMENTED | T DeviceInput/register_device/store_readings/observations/verify_work_order | test_meter_equivalent_units_raw_evidence_and_cost, test_meter_ingestion | Power integrated over time. Source-backed tariff produces interval cost. Equipment state participates in baseline and maintenance comparisons. | Absent equipment signal does not establish equipment identity or cause. |
| 9f Work-order evidence and savings | PARTIAL | T open_work_order/verify_work_order | test_synchronized_balance_and_maintenance_evidence, test_counter_resets_gaps_and_transactional_batch | Three elevated intervals and comparable post-maintenance time/occupancy yielded measured fixture difference 27 L. No inferred hardware action. | Difference is observational; causal attribution, equipment changes and calibration validity need facility review. |
| 9g Real hardware demonstration | BLOCKED | T ingest/register_device | test_meter_ingestion (synthetic only) | HTTP input path executed in-process with invented, isolated fixture values. | No approved calibrated physical meter, installation or genuine observations. |
| 10a Production architecture, DB, migration, rollback and backups | PARTIAL | core/database.py engine, core/schema.py upgrade/require_schema, README.md Deployment and rollback | test_revision_one_preserves_unassigned_legacy_analysis | Production guard requires PostgreSQL and schema revision, separate migration instructions and backup-based rollback. | Backup schedule, least-privilege grants, TLS, proxy and restore drill not exercised on production/staging. |
| 10b Windows/local setup, hosting, quota and clean CI | PARTIAL | README.md, frontend/.nvmrc, .github/workflows/ci.yml | clean Node 22 install/lint/test/build, notebook audit hook | Clean pinned frontend verification reproduced. Default CI uses isolated SQLite per latest operator direction. | Hosted CI and final-tree PostgreSQL not executed. |
| 10c Runtime, provider counts, integration and failure recovery | PARTIAL | AI call_ai, R advance_analysis/transition, tests/conftest.py pytest_configure | test_storage_tool_outage_preserves_checkpoint, test_cache_scoped_to_tenant_and_provider_budget, test_meter_ingestion, test_tenant_boundary | Suite times above, fake-call counts, retries and hand-computable synthetic outputs observed. | No representative labeled corpus, sustained load measurements, real provider quota data or production SLA. |
| 10d Pilot acceptance | BLOCKED | R confirm_processing, T verify_work_order, core/auth.py require_member | test_recovery_lifecycle, test_synchronized_balance_and_maintenance_evidence (fixtures) | Software boundary tested with isolated examples. | Owner approval, configured hosted identity, permitted postal data, verified services/outcomes, real meter and tested restore required. |
| 11a Executed suites, change review, handoff and manual smoke steps | IMPLEMENTED | ACCEPTANCE_AUDIT.md, PROGRESS.md | execution ledger above and route index below | Local results, initial failures, limitations and changes recorded. | Public deployment and independent field acceptance remain on hold. |

## Confirmed defects and disposition

| ID | Evidence before correction | Correction and regression evidence |
|---|---|---|
| D1 | A valid-today sale quote was offered for collection two days after quote expiry. | R options checks service and quote against current instant and planned India calendar date. test_quote_must_cover_collection_day. |
| D2 | Repeating POST after revocation returned a service already suppressed by GET. Approval separately accepted any newly eligible service without requiring its presence in the reviewed proposal (source inspection). | R current_snapshot filters pending proposals for reads/retries and approval. test_retry_filters_revoked_service and test_new_offer_needs_replan_before_approval. |
| D3 | Old observation preview returned 200, commit returned 422. | T validate_readings shares timestamp and unit rules. test_old_meter_file_rejected_in_preview_and_commit. Row conflicts against existing DB state are still decided at commit. |
| D4 | Successful fake local narration reported Ollama and available=false. | AI ai_status now reports actual returned-provider status. test_mock_provider_chain_reports_local_success. Renamed misleading pre-existing no-candidates test to reflect its actual assertion. |
| D5 | Ordinary invalid workbook and unfinished CSV each produced a 500 meter-import response. | T import_readings returns a generic 422 for these parser errors. test_invalid_meter_file_returns_client_error. |
| D6 | Upload UI shared unconditional demo recovery/hazard awards, invented progress and certification copy. | SustainabilityAchievements renders counts from upload evidence. UI regression: uses upload findings without awarding demo achievements. |
| D7 | Even a water-only upload offered fixed segregation and compost income scenarios and solar savings based on an invented 200 kWh. | InterventionSimulator confines the generic waste scenarios to demo, requires energy evidence for live solar projection and preserves unknown/zero baseline scores. UI regression: excludes unsupported financial scenarios from a water-only upload. Other percentage-based scenarios are estimates. |
| D8 | Admin declining a proposed quotation before reservation received 409. | R transition now excludes the declined option and replans without recording handover history or changing capacity. Other-tenant admin receives 404. RecoveryMission displays service evidence and offers a decline control. test_decline_proposed_quote_before_reservation and the UI decline test. |

**Open acceptance work.** The PARTIAL rows distinguish local engineering gaps from operational evidence. Remaining examples include full upload-time event visibility, legacy record identity, intervention conflict modeling, retained open inventories and field validation. An independent admin reference supports a software workflow, not proof of recycling, payment, regulatory authorization or metered savings.

**Manual staging smoke sequence for the authorized operator.**

1. Restore a backup to a separate staging PostgreSQL database. Run the documented migration using the migration role, serve with the restricted application role, verify TLS/proxy limits and test rollback to the backup.
2. Sign in with two staging tenant identities via PKCE. Submit a facility upload. Verify the other tenant cannot read its audit, photo or mission and that a viewer cannot approve.
3. With approved reuse permission, import a reviewed postal locality and independently review a consenting business service. Check pending, revoked and expired records, fee and quote validity, then approve through authorized staff. Retain actual handover and downstream evidence separately.
4. Have qualified staff register a calibrated meter. Compare timestamped readings to the instrument, confirm missing coverage is reported, then verify a maintenance comparison using comparable intervals. Record the uncertainty and occupancy conditions.
5. Keep provider transfer disabled until the operator validates privacy, consent, model settings and quotas. Confirm the offline path still works. Record manual results before any release decision.

## Route and test indexes

The route index below comes from the current handler decorators. Auth categories identify the primary caller. Method-specific admin checks are specified in the matrix and handlers. FastAPI's generated schema/documentation routes are outside this application-handler list.

| Method and route | File and handler | Caller |
|---|---|---|
| `GET /health` | `backend/main.py::health_check` | public demo or system metadata |
| `GET /system/architecture` | `backend/main.py::system_architecture` | public demo or system metadata |
| `GET /analyze/waste/materials` | `backend/main.py::get_waste_materials` | public demo or system metadata |
| `POST /analyze/waste` | `backend/main.py::analyze_waste_endpoint` | facility member (role checked on writes) |
| `POST /demo/waste` | `backend/main.py::demo_waste` | public demo or system metadata |
| `GET /analyze/water` | `backend/main.py::analyze_water_endpoint` | public demo or system metadata |
| `GET /analyze/energy` | `backend/main.py::analyze_energy_endpoint` | public demo or system metadata |
| `GET /dashboard/summary` | `backend/main.py::dashboard_summary` | public demo or system metadata |
| `GET /agent-war-room` | `backend/main.py::agent_war_room` | public demo or system metadata |
| `POST /generate/action-plan` | `backend/main.py::generate_action_plan` | public demo or system metadata |
| `POST /upload/validate` | `backend/main.py::validate_upload` | facility member (role checked on writes) |
| `POST /interpret/datasets` | `backend/main.py::interpret_datasets` | facility member (role checked on writes) |
| `POST /analyze/upload` | `backend/main.py::analyze_upload` | facility member (role checked on writes) |
| `DELETE /history/runs/{analysis_id}` | `backend/main.py::remove_analysis` | facility member (role checked on writes) |
| `GET /history/{org_name}` | `backend/main.py::analysis_history` | facility member (role checked on writes) |
| `GET /report/{analysis_id}/audit-record` | `backend/main.py::get_audit_record` | facility member (role checked on writes) |
| `GET /report/{analysis_id}/audit-record.pdf` | `backend/main.py::get_audit_record_pdf` | facility member (role checked on writes) |
| `POST /actions/{action_id}/execute` | `backend/main.py::execute_device_action` | public demo or system metadata |
| `GET /demo-data/{dataset_type}` | `backend/main.py::download_demo_data` | public demo or system metadata |
| `POST /recovery/photos` | `backend/core/recovery.py::material_photo` | facility member (role checked on writes) |
| `GET /recovery/photos/{identifier}` | `backend/core/recovery.py::inspect_photo` | facility member (role checked on writes) |
| `POST /recovery/guidance` | `backend/core/recovery.py::approve_guidance` | facility member (role checked on writes) |
| `POST /recovery/services` | `backend/core/recovery.py::submit_service` | facility member (role checked on writes) |
| `POST /recovery/services/{identifier}/review` | `backend/core/recovery.py::review_service` | facility member (role checked on writes) |
| `POST /missions` | `backend/core/recovery.py::create_mission` | facility member (role checked on writes) |
| `GET /missions` | `backend/core/recovery.py::open_material_missions` | facility member (role checked on writes) |
| `GET /missions/{identifier}` | `backend/core/recovery.py::mission` | facility member (role checked on writes) |
| `POST /analysis-missions` | `backend/core/recovery.py::analysis_mission` | facility member (role checked on writes) |
| `POST /analysis-missions/{identifier}/steps` | `backend/core/recovery.py::advance_analysis` | facility member (role checked on writes) |
| `POST /missions/{identifier}/transitions` | `backend/core/recovery.py::transition` | facility member (role checked on writes) |
| `GET /passports/{token}` | `backend/core/recovery.py::passport` | public opaque handover token |
| `POST /recovery/collectives` | `backend/core/recovery.py::aggregate` | facility member (role checked on writes) |
| `GET /postal/{pin}` | `backend/core/recovery.py::postal_area` | facility member (role checked on writes) |
| `POST /missions/{identifier}/processing-evidence` | `backend/core/recovery.py::confirm_processing` | facility member (role checked on writes) |
| `POST /recovery/services/{identifier}/reports` | `backend/core/recovery.py::report_service` | facility member (role checked on writes) |
| `GET /missions/{identifier}/passport.pdf` | `backend/core/recovery.py::passport_pdf` | facility member (role checked on writes) |
| `POST /recovery/relay` | `backend/core/recovery.py::queue_relay` | facility member (role checked on writes) |
| `GET /recovery/relay` | `backend/core/recovery.py::list_relay` | facility member (role checked on writes) |
| `POST /devices` | `backend/core/telemetry.py::register_device` | facility member (role checked on writes) |
| `POST /devices/{identifier}/telemetry` | `backend/core/telemetry.py::ingest` | registered device bearer |
| `POST /devices/{identifier}/import` | `backend/core/telemetry.py::import_readings` | facility member (role checked on writes) |
| `POST /devices/{identifier}/manual` | `backend/core/telemetry.py::manual_reading` | facility member (role checked on writes) |
| `GET /devices/{identifier}/observations` | `backend/core/telemetry.py::observations` | facility member (role checked on writes) |
| `POST /devices/{identifier}/work-orders` | `backend/core/telemetry.py::open_work_order` | facility member (role checked on writes) |
| `POST /work-orders/{identifier}/verify` | `backend/core/telemetry.py::verify_work_order` | facility member (role checked on writes) |
| `GET /devices` | `backend/core/telemetry.py::list_devices` | facility member (role checked on writes) |
| `GET /devices/{identifier}/balance` | `backend/core/telemetry.py::meter_balance` | facility member (role checked on writes) |

**Test index.** Python test names cited by the matrix and defect ledger are grouped by their exact repository file.

| Test file | Cited tests |
|---|---|
| `backend/tests/test_acceptance_audit.py` | `test_decline_proposed_quote_before_reservation`, `test_both_mock_providers_unavailable`, `test_competing_options_and_rejected_offer`, `test_invalid_meter_file_returns_client_error`, `test_mock_provider_chain_reports_local_success`, `test_new_offer_needs_replan_before_approval`, `test_old_meter_file_rejected_in_preview_and_commit`, `test_quote_must_cover_collection_day`, `test_retry_filters_revoked_service`, `test_storage_tool_outage_preserves_checkpoint`, `test_unseen_and_mixed_inventory` |
| `backend/tests/test_ai_client.py` | `test_api_exception_returns_fallback`, `test_cache_scoped_to_tenant_and_provider_budget`, `test_max_tokens_returns_fallback`, `test_nonempty_text_without_candidates_is_accepted`, `test_offline_even_with_key`, `test_startup_never_imports_generative_sdk` |
| `backend/tests/test_alerting.py` | `test_url_error_returns_false` |
| `backend/tests/test_api.py` | `test_explicit_role_and_invalid_token`, `test_json_preview_mapping_and_invalid_units`, `test_manual_measurement_preserves_period_total`, `test_oversized_file_rejected`, `test_tenant_boundary`, `test_unpriced_legacy_upload`, `test_valid_water_csv_accepted` |
| `backend/tests/test_audit.py` | `test_contains_all_agent_traces`, `test_hash_changes_when_payload_changes`, `test_pdf_endpoint_returns_pdf` |
| `backend/tests/test_benchmark.py` | `test_insufficient_reference_disclosed`, `test_skip_when_no_occupancy` |
| `backend/tests/test_device_control.py` | `test_execute_known_action`, `test_known_action_returns_executed` |
| `backend/tests/test_domain_correctness.py` | `test_canonical_weighted_mass`, `test_fuel_is_emitted_carbon`, `test_if_detects_planted_water_spike`, `test_mass_cannot_price_count_or_volume_rates`, `test_reporting_window_roi_and_unpriced_inventory`, `test_total_co2_is_sum_of_components`, `test_w1_cost_basis_is_scaled` |
| `backend/tests/test_guardrails.py` | `test_high_suppresses_profit`, `test_strips_ignore_previous_instructions`, `test_strips_null_bytes` |
| `backend/tests/test_missions.py` | `test_checkpointed_goal_review_resumes_without_repeating_tools`, `test_collective_consent_volume_date_and_rejection`, `test_counter_resets_gaps_and_transactional_batch`, `test_manual_review_evidence_photo_and_relay`, `test_mapped_device_import_previews_before_commit`, `test_meter_ingestion`, `test_recovery_lifecycle`, `test_reviewed_postal_import_preserves_provenance`, `test_symbiosis_and_expired_quote`, `test_synchronized_balance_and_maintenance_evidence` |
| `backend/tests/test_persistence.py` | `test_revision_one_preserves_unassigned_legacy_analysis` |
| `backend/tests/test_regen_score_agent.py` | `test_no_actions_fallback_neutral`, `test_no_waste_uses_neutral_60` |
| `backend/tests/test_scoring.py` | `test_weights_sum_to_one` |
| `frontend/src/tests/RecoveryMission.test.jsx` | UI-event (full name above), displays service evidence and declines an offer before reservation |
| `frontend/src/tests/SustainabilityAchievements.test.jsx` | uses upload findings without awarding demo achievements, excludes unsupported financial scenarios from a water-only upload |
| `frontend/src/tests/api_exports.test.js` | exports BASE_URL as a string |


## Universal facility platform (2026-12-06)

| Requirement | Status | Evidence |
|---|---|---|
| Configurable facility types, templates without fabricated data | Pass in fixtures | `backend/tests/test_facility.py` |
| Tenant isolation for sites, zones, assets, devices, telemetry, exports, jobs | Pass in fixtures | `test_tenant_isolation_across_every_facility_object`, `test_tenant_cannot_read_other_telemetry`, `test_credentials_are_bound_to_one_device_and_tenant`, `test_rollups_retention_and_late_invalidation` (cross-tenant maintenance), simulator isolation tests |
| Safe migration | Pass on SQLite | `test_revision_three_upgrades_additively_to_universal_facility_schema`; PostgreSQL not executed |
| Device security lifecycle | Pass in fixtures | `backend/tests/test_hardware.py` provisioning, rotation, revocation, rate-limit and malformed-request tests |
| Ingestion correctness, history beyond 500 rows, aggregation accuracy | Pass in fixtures | `test_long_history_is_queryable_beyond_500_observations`, `test_hour_day_month_aggregation_in_site_timezone`, counter reset/rollover tests |
| Gateway interruption and replay | Pass in fixtures | `backend/tests/test_gateway.py` |
| Simulator reproducibility and isolation | Pass in fixtures | `backend/tests/test_simulator.py` |
| Physical hardware integration | NOT VERIFIED | No real device, calibration certificate or witnessed comparison exists. Simulated data does not satisfy this gate. |
| PostgreSQL acceptance of revision 4 | NOT EXECUTED | DSN unavailable to the session. |

## Operational platform (2026-12-06)
| Item | Status | Evidence |
|---|---|---|
| Context-aware intelligence | PASS in fixtures | `tests/test_intelligence.py`; insufficient-data states explicit; no AI in numbers |
| Continuous monitoring | PASS in fixtures | `tests/test_monitoring.py`; worker script `--once`/`--check`; no operational run evidence |
| Work orders and verified outcomes | PASS in fixtures | `tests/test_workorders.py`; categories never combined |
| Agent safety | PASS in fixtures | `tests/test_agent_safety.py` |
| Security scope | PASS in fixtures | `tests/test_security_scope.py` (site-scoped tokens, 404 out of scope) |
| Four-facility end to end | PASS with simulated data | `tests/test_end_to_end.py` (university, apartment, hotel, custom) |
| Frontend | PASS lint/test/build; not browser-smoked | `src/tests/ops.test.jsx`, `npm run build` |
| Backup/restore | NOT PROVEN | scripts syntax-checked only; drill required |
| TLS proxy, real notification receivers, physical hardware | NOT PROVEN | sample config only; operational evidence required |
| Python dependency audit | NOT RUN | `pip-audit` unavailable; `npm audit --omit=dev` clean |
Production readiness is not claimed: it needs the operational evidence listed above.

## Final acceptance matrix (2026-12-07)

This table supersedes the status rows above that are dated earlier. Evidence, figures and limits: `docs/AUDIT_REPORT.md`. All data was synthetic.

| Requirement | Status | Evidence | Remaining limitation |
|---|---|---|---|
| Configure a facility and run it end to end without code changes (API and UI) | PASS | `test_end_to_end`; browser acceptance 43/43 for university, apartment, hotel, custom | headless Edge only |
| Accessibility | PARTIAL | automated overflow, name, contrast and keyboard sample: no findings | no manual audit or screen reader |
| User access | PARTIAL | roles and site scope; `test_security_scope` | no in-app user management; real identity provider not integrated |
| Tenant and site isolation, device credentials, replay | PASS | tests, live probes, hardware contract 18/18 | no penetration test |
| Resource exhaustion and rate limits | PASS | shared database limits, body limits, `test_ratelimit`, `test_security_hardening` | per-process fallback if the store is down |
| Uploads, injection, prompt injection | PARTIAL | validators, existing tests, probes | not fuzzed; no third-party test |
| Units, counters, time zones, coverage, tariffs | PASS | hand-calculated tests | stored late flag can be stale (totals unaffected) |
| RE:GEN Score, waste valuation, water balance arithmetic | PASS for arithmetic | `test_coverage_and_derivations` | score weighting is a heuristic, not validated; legacy demo pages not re-derived |
| Verified savings and waste payments | PARTIAL | `test_workorders`; measured before/after | amounts recorded by staff; no external verification |
| Telemetry P95 < 500 ms | PARTIAL | release containers: 3 of 3 runs at 17 batches/s, 3 of 4 at 33, 5 of 10 at 66 | pilot limited to 17 batches/s; cause of earlier stalls not established; one machine |
| Large-site intelligence and reports | PARTIAL | 9 of 9 succeeded in the soak: 16-27 s analysis, 22-53 s report | slow when cold; up to 590 MiB per process |
| Soak | PASS for 45 minutes | release candidate: integrity exact, no duplicate notifications, recovery from five interruptions, no restart or OOM | ran before the last low-tank change; one run left marked running |
| Notification delivery, escalation, acknowledgement, restart | PASS with local receivers | verified TLS webhook, STARTTLS SMTP, worker killed mid-delivery | at-least-once; no real third-party receivers |
| TLS and proxy chain | PASS with a test CA | release stack behind the example proxy | no real certificate or rotation |
| Backup, restore, failed migration | PASS on throwaway data | revision 6 counts match; destroy-and-restore drill at revision 5 | not on production infrastructure |
| Upgrade of the release stack | PASS (after fix) | backend recreated at a new address, frontend not restarted, ready 200 | rolling upgrade without downtime not attempted |
| Hardware contract version 1 | PASS in software | 18/18 on the frozen release stack, `test_gateway`, soak | no physical device |
| Dependency audit, secret scan | PASS | `pip-audit`, `npm audit` (hardening round; dependencies unchanged), pattern scan | point in time |
| Hardware accuracy, installation safety, client authorization, real savings | NOT APPLICABLE | - | needs site commissioning |
| High availability | NOT PROVEN | - | one PostgreSQL container |
| Release backend stays up under load | PASS (after critical fix) | 18 benchmark runs without a 500; threads at most 149 of 512 | tested to 66 batches/s on one machine |
| Memory behaviour | PASS: no leak found | `memory_20261207.py`, soak | high-water mark must be sized for and watched |
| Raw evidence archival | NOT PROVEN | retention deletes raw readings only behind rollups (test) | no built-in archive |

## Product UI/UX refinement (2026-12-08)

| Item | Status | Evidence | Limit |
|---|---|---|---|
| Vision sections on the public landing page, both Explore buttons | PASS | `browser_ux_20261208.py`; component files byte-unchanged | - |
| Onboarding: university, apartment, hotel, custom | PASS | browser run, stored zone parents checked in PostgreSQL; `ops.ux.test.jsx` | no usability testing with clients |
| Settings, navigation, facility switching, existing modules | PASS | browser run (50/50) | simulated data only |
| Mobile layout without horizontal overflow | PASS | 360, 390 and 768 px | headless Edge, no physical phone |
| Development identity absent from production builds | PASS | bundle search with the flag forced on | - |
| OIDC sign-in in a production build | PASS with stand-in provider | PKCE flow, declined state, token not persisted | real provider NOT PROVEN |
| Provider sign-out from a release build | NOT PROVEN | no `VITE_OIDC_LOGOUT_URL` build argument | needs build configuration |
| Viewer restrictions and tenant isolation | PASS | server 403 in browser run; `test_security_scope` | no penetration test |

## Product parity, Digital Twin, security and code audit (2026-12-08)

Source review plus local tests on synthetic data. Not an independent penetration test.

### Parity matrix

| Area | Demo analysis | Uploaded files | Facility Operations | Classification |
|---|---|---|---|---|
| Waste-to-Wealth | Manual analyzer (pathways) | Batch result panel | Collection and receipt records; link to recovery missions | Partial: the manual analyzer is not inside facility screens |
| Water and energy intelligence | Demo agents, exceptions read from an `anomaly` column in the sample | `core/anomaly_detection` | `core/intelligence`, contextual baselines | Three engines. Totals identical, exception results differ |
| Digital Twin | Shared renderer, zones from file | Shared renderer, zones from file | Shared renderer, stored hierarchy, assets, sensors, alerts, trends | Shared; data depth differs |
| Agent War Room | Replay view of 7 agents | Separate short list | None ("Explain current signals" summary only) | Duplicated between demo and upload; missing in facility |
| Loss Map | Zone heatmap from exceptions | Same component | None; Water tab has an hour-of-day usage heatmap, twin highlights alerts | Missing in facility |
| RE:GEN Score | Yes (illustrative) | Indicative, before only | None | Missing in facility by design of the evidence |
| Impact projections | 30-day projection, simulator | Projection | Estimated value per signal; verification after work orders | Partial |
| Benchmarking | Achievements | Peer comparison when denominators supplied | Intensity in reports only | Partial |
| Recommendations and action plans | Action plan | Action plan with approval state | Recommended checks, work orders with approval and verification | Different implementations |
| Reports | PDF/JSON export of action plan | Same | JSON, print and background site reports | Different implementations |
| Continuous monitoring, maintenance, work orders | None | None | Yes | Facility only |

**Open inconsistency for the owner.** On the same sample files the demo reports 2 water events (678.8 L) and 2 energy events (228.98 kWh), taken from the pre-labelled `anomaly` column. Uploading the identical files finds none, and facility intelligence raises no signal. Totals agree exactly (20,279 L; 4,690.9 kWh), also per zone. The screens now state that demo exceptions are marked in the file, not detected. No engine or formula was changed. Evidence: `.regen-verification/parity_20261208/engine_parity.txt`.

### Security findings

| Severity | Finding | State |
|---|---|---|
| Medium | Any `Authorization` header, valid or not, exempted public routes from the anonymous rate limit | Fixed; 4 tests fail without the fix |
| Low | Failed legacy device authentication was not rate limited | Fixed |
| Low | Organisation names could inject Slack mentions into notifications | Fixed |
| Low (open) | `frontend/Dockerfile` and `compose.release.yaml` pass no `VITE_OIDC_LOGOUT_URL`, so release sign-out does not end the provider session | Open |

Tested: every authenticated `/v1` object route as anonymous, another tenant, a differently scoped administrator and a viewer, with an owner positive control (no cross-tenant or cross-site access found); device enrolment, rotation, revocation and replay (existing tests); markup in facility and zone names rendered as text; development identity absent from the production bundle, no source maps; `npm audit` 0 and `pip-audit` no known vulnerabilities on 2026-12-08. Source review only: SSRF pinning, CSV formula neutralisation, upload size and XLSX archive limits, print-HTML escaping, absence of raw SQL, OIDC PKCE and state, authorization before cached intelligence.

External verification still required: independent penetration test, a real identity provider, TLS and proxy configuration of the actual host, a secret scan of the full Git history, upload fuzzing, and denial-of-service testing.

### AI and agent safety

- Fixed: several model-written text fields shown to staff were not screened for unsafe actions or unsourced claims (`tests/test_adversarial_ai.py` failed first).
- Held under stubbed hostile inputs: hostile upload text does not reach a prompt; hostile replies cannot unlock restricted materials; malformed replies are ignored; public routes call no provider; prompt size and attempts are bounded. No shell, database or equipment-control access exists for agents.
- Residual: screening is a keyword filter and can be evaded by other wording; narrative text is not numerically grounded; the material description is sent to the local model, and its suggested search term influences research queries. No test used a live model.

### Code quality

Removed: fabricated demo values (hero confidence and coverage, War Room scripted text, confidence and timestamps, simulator totals and rupee amounts, score history, twin buildings and scan animation, Loss Map zones); an unused component (`SmartWasteRecovery.jsx`); unused imports in 10 backend files; a score-history request whose result was never shown. Fixed: duplicate sibling keys on upload results, a War Room style conflict, a silent reload failure, a docstring claiming AI output that never occurs, keyboard and assistive-technology selection in the 3D twin. Left: unused imports in test files; one deliberate silent catch when marking a notification read; the post-creation "Register a device" banner stays after devices exist; hard-coded landing-page metrics (landing page preserved).

### Readiness

| Use | Decision |
|---|---|
| Demonstration | Ready, if demo exceptions are presented as marked in the sample file |
| Supervised pilot | Conditional: needs real devices and identity provider, a deployed host with TLS and tested backup restore, and named staff reviewing findings |
| Commercial production | Not ready: no operational evidence, no independent security test, no field validation of detection accuracy |

## Product parity and evidence integrity (2026-12-08)

Supersedes the parity matrix, AI safety residual and readiness table of the previous entry, and closes its `VITE_OIDC_LOGOUT_URL` finding and Git-history scan item.

### Parity matrix
| Module | Facility data source | Shared with demo/upload | Needs | When missing | Tested |
|---|---|---|---|---|---|
| Water and energy detection | Meter readings | Baseline rule `core/detection.py`; input parsing and aggregation stay separate | 4 earlier hours in the same context | Hour not judged | Equivalence tests; browser demo = upload |
| Digital Twin | Hierarchy, devices, alerts, work orders | Same 3D renderer | Zones | List or empty state | Browser |
| Resource Loss Map | Signals, alerts, verified work orders | Same renderer; separate screen from the demo heatmap | Meter placed in a zone | Not monitored or insufficient evidence | API tests, browser |
| Agent War Room | Frozen signals in persistent missions | Mission table, queue and approval; separate screen from the demo | Judged meters | States insufficient evidence | API tests, browser through verification |
| Action plan and work orders | Current signals | Existing work-order lifecycle | A signal | No recommendation | API tests, browser |
| RE:GEN Score | Judged excess, collections | `core/scoring.py` | 7 judged days per enabled resource | No score; CO2, urgency and feasibility always unavailable | API tests, browser |
| Impact projections | Judged excess, tariffs, factors, user assumption | Tariff pricing | 7 judged days; tariff; factor | Figure omitted; verified savings separate | API tests, browser |
| Benchmarking | Report totals, documented denominator | `benchmark_agent` references | Denominator; matching reference | Unavailable | API tests, browser |
| Waste-to-Wealth | Collection records, receipts | `waste_agent`, recovery missions, manual analyzer | Records; PIN for a mission | Unavailable; no price or buyer invented | API tests, browser |
| Reports | Existing | Same benchmark and excess calculations | Existing | Existing | Existing tests, browser |

### Detection evaluation (synthetic data; not field accuracy; not tuned to it)
| | Hour precision / recall | Events found | False episodes |
|---|---|---|---|
| Water, committed demo seed | 0.82 / 0.61 | 2 of 4 | 6 of 9 |
| Electricity, committed demo seed | 0.83 / 0.63 | 2 of 3 | 2 of 4 |
| Water, 50 other seeds | 0.87 / 0.68 | 109 of 200 | 225 of 450 |
| Electricity, 50 other seeds | 0.61 / 0.63 | 100 of 150 | 305 of 405 |

On the earlier labelled week with labels withheld the rule finds no episode (about 20 periods per resource have enough history to be judged).

### AI safety and its limits
Facility explanations accept only structured choices checked against the evidence; otherwise deterministic text is used. Prompt injection is not solved: a manipulated model can still choose an unhelpful but permitted order or check. Other model-written narrative (material and recovery guidance) is still screened by rules, which wording can evade. No live-model test was run in this pass, and no Gemini or Groq quota was used.

### Open findings
- Older tenant-level routes (`/missions`, `/analysis-missions` creation, `/history`, `/report/{id}`, legacy telemetry) check the organisation but not a member's site list. Facility investigations do check it. Recovery missions opened from facility records are organisation-wide.
- The score uses fixed absolute divisors, so it depends on facility size.
- Cold analysis of a 1,000-device site approaches the 90 s browser and 120 s proxy timeouts if history grows; benchmarking there takes 13 s every time.
- The facility views share the limit of 60 expensive requests per user per minute; fast switching between sections can show "Rate limit exceeded" with a retry.
- The recovery mission form's inputs have no visible borders, and it has no direct link back to Facility Operations (both older than this pass).
- The preserved `WhyThisMatters.jsx` states "200-500 kWh/week" after-hours recovery with no source; not edited.

### Readiness
| Use | Decision |
|---|---|
| Demonstration | Ready; present findings as detections on synthetic data, with misses and false alarms |
| Supervised pilot | Conditional: real devices and identity provider, deployed TLS host, tested restore, staff reviewing every finding |
| Commercial production | Not ready: no operational evidence, independent security test or field validation of detection |

## Authorization and detection quality closure (2026-12-09)

Supersedes the open findings and readiness table of the previous entry. Local tests on synthetic data. Not an independent penetration test and not field validation.

### Authorization (release gate)
**Breaking change before deployment:** every token must carry `app_metadata.regen_sites`, a list of site ids or `"*"`. A missing or empty claim, which used to mean organization-wide access, is now refused with 403. Policy: `docs/OPERATIONS.md` section 5.

| Area | State |
|---|---|
| Organization-level routes that ignored the site list (`/missions`, analysis missions, `/history`, reports and downloads, legacy `/devices` meters and work orders) | Fixed |
| Site records, including nested zones, assets and devices | Site membership; other sites get 404 |
| Uploaded analyses and missions without a site | Creator and organization-wide members |
| Legacy records with no recorded owner | Organization-wide members only |
| Relay queue, collectives, candidate batches, material photos | Restricted; cross-site candidates removed |
| Partner review, guidance, facility templates, notification channels, creating sites | Organization-wide only |
| Cached analysis | Authorization is checked before the cache is read |

`tests/test_site_authorization.py` (17 tests): two organizations, two sites, administrators, staff and viewers with different grants, and a check that fails when an authenticated route has no stated policy. Browser: a one-site account saw only its facility and got 404 for another; an account with no grant was told so.

Residual at the time (closed by the freeze corrections below): a background job already queued ran with the authorization it was queued under.

### Anomaly detection
Causes in the previous rule: a single noisy hour was reported as an event; its 25 % relative floor sat inside normal hour-to-hour variation; and weekends with fewer than four comparable samples were not judged, which hid events. Changes for hourly data (`core/detection.py`): relative floor raised to 35 % (median-absolute-deviation multiple lowered from 3.5 to 3.0), two-hour confirmation unless double the usual level, hysteresis, gaps break a run, and thin weekend history borrows the same hour of other days. Daily totals are judged as before.

Datasets: development, validation, test and stress use separate seeds. The rule was designed on development and chosen on validation (among settings cutting false alerts by at least 90 %, fewest significant misses). Test and stress were not used to tune. `scripts/detection_benchmark.py` runs both rules on identical readings; the previous rule is frozen in `scripts/detection_baseline.py`.

| Held-out test (60 seeds) | Previous | Current |
|---|---|---|
| Hour precision / recall / F1 | 0.63 / 0.49 / 0.55 | 0.92 / 0.66 / 0.77 |
| Event precision / recall / F1 | 0.19 / 0.78 / 0.31 | 0.68 / 0.76 / 0.72 |
| False alert episodes per meter per day (count) | 0.224 (5,265) | 0.021 (500) |
| Significant events missed, of 798 | 132 | 14 |
| Median detection delay | 1 h | 1 h |

| Facility type | False per meter-day | Event F1 | Hour F1 | Significant missed | Median delay (h) |
|---|---|---|---|---|---|
| Apartment | 0.191 to 0.013 | 0.32 to 0.75 | 0.51 to 0.78 | 39 to 3 of 158 | 1 to 1 |
| Custom | 0.245 to 0.026 | 0.29 to 0.70 | 0.56 to 0.75 | 14 to 1 of 157 | 1 to 2 |
| Hotel | 0.222 to 0.019 | 0.32 to 0.73 | 0.55 to 0.77 | 42 to 4 of 229 | 1 to 2 |
| University | 0.235 to 0.025 | 0.32 to 0.71 | 0.57 to 0.77 | 37 to 6 of 254 | 1 to 1 |

| Anomaly type | Events found | Significant missed | Hour recall | Median delay (h) |
|---|---|---|---|---|
| Sustained flow | 134 to 157 of 157 | 22 to 0 of 151 | 0.78 to 0.99 | 1 to 1 |
| Sudden change | 224 to 276 of 303 | 71 to 9 of 277 | 0.74 to 0.95 | 1 to 1 |
| Off-hours load | 145 to 176 of 179 | 34 to 3 of 179 | 0.78 to 0.98 | 1 to 1 |
| Raised level | 300 to 300 of 311 | 5 to 2 of 191 | 0.52 to 0.74 | 2 to 2 |
| Small drift | **184 to 53 of 320** | none significant | 0.10 to 0.06 | 4 to 9 |

Overall event recall fell slightly, from 0.78 to 0.76: fewer small drifts are found and more significant events are.

By resource: electricity false alerts 0.226 to 0.021 per meter-day, event F1 0.31 to 0.72, significant missed 80 to 10 of 467; water 0.221 to 0.022, 0.31 to 0.72, 52 to 4 of 331.

Stress set (more noise and shifted weekend levels, never designed for): false alerts 0.355 to 0.151 per meter-day, event precision 0.14 to 0.26, significant missed 78 to 15 of 420. **Findings stay advisory.** A significant event is at least 100 % above normal, or at least 50 % above for 2 hours or more.

Demonstration files: water 2 of 4 events (missed: one before enough history, one 20 % drip), energy 3 of 3, no false episode.

### Analysis consistency
- Fixed: a counter's increase across a gap or blank reading was dropped from upload totals but counted by meters (160 L against 230 L for identical readings). Uploads now count it and compare it with no hour.
- Verified equal: unit conversion, missing and irregular readings, schedules and findings in India Standard Time, demo against upload.
- Resolved by the freeze corrections below: uploads now use a chosen IANA time zone.
- Resolved by the freeze corrections below: uploads follow the meter rule after a counter reset.

### Agent integrity
Facility investigations state that no language model takes part; analysis investigations now say whether they were rule-based or AI-assisted. Existing tests reject model replies with another site, invented figures, wrong units, unpermitted actions or free text; approval and verification remain separate administrator actions. Two bounded calls to local Ollama (`qwen3:8b`) passed validation. No cloud provider was called. Prompt injection is not solved: a valid but unhelpful choice of order or checks remains possible.

### Defect found by this verification
Recovery missions that now store a site were listed as investigations and crashed the Agent War Room. Introduced by this work, found by the first full browser run, fixed with a test that failed first.

### Open findings
- Small increases (10 to 25 %) are mostly not reported.
- Noisy meters still produce mostly false alerts.
- (The two upload and meter differences above are resolved below; one boundary-stamp convention difference is documented.)
- (Resolved below: the unsupported figures were replaced by qualitative statements.)
- (Resolved below: secondary recovery buttons have a visible boundary.)
- The score uses fixed absolute divisors, so it depends on facility size.
- Cold analysis of a 1,000-device site takes tens of seconds.
- The facility views share the limit of 60 expensive requests per user per minute.

### Readiness
| Use | Decision |
|---|---|
| Demonstration | Ready; present findings as advisory detections on synthetic data |
| Supervised pilot | Conditional: identity provider issuing `regen_sites`, real devices, deployed TLS host, tested restore, staff reviewing every finding and checking small leaks by other means |
| Commercial production | Not ready: no operational evidence, independent security test or field validation of detection |

## Final software freeze corrections (2026-12-09)

Supersedes the open findings and readiness table of the previous entry where it says so. Local tests on synthetic data; not an independent penetration test and not field validation. No new feature, no retuning of the detector (`core/detection.py` byte-identical), hardware API v1 unchanged, no cloud AI, nothing committed, pushed or deployed. `README.md`, the vision section and its images are byte-identical.

### 1. Background job authorization
Cause: an investigation or report queued by a member kept running after the identity provider's token for that member stopped being valid for them, because the queue held only the member's subject and the job checked nothing.

(Superseded 2026-12-10 by schema revision 8: organization membership now lives in `org_members` and is written into tokens by a Supabase token hook; see PROJECT_STATE.md. The paragraph below describes revision 7.) The identity architecture had no server-side membership table: role and sites lived in the provider's signed token until it expired. Immediate revocation therefore needs a server-side record, added as schema **revision 7** (`access_revocations`, additive; `python -m core.schema` before deploying). An organization administrator adds a revocation for a subject (whole organization or one site) with `POST /v1/access-revocations`; background work asks that record again:

| Moment | Check |
|---|---|
| Investigation claimed by a worker or run by a member | before the first step |
| Each investigation step | at the start and again immediately before the step is committed |
| Background report | before it is built and again before its result is stored |
| New request to queue work | refused with 403 while a revocation is in force |

A refused job leaves an auditable record: investigation job `cancelled`, mission event "Access control: refused" and mission `cancelled`, access-audit entry `job_refused_revoked`; report job `refused` with no result and `report_refused_revoked`. If the record cannot be read the job does not run. Jobs queued before a revocation stay stopped even if it is later lifted. **System monitoring** (schedules, runs, alerts, notifications) has no initiating member and is unaffected; a test shows monitoring still runs while members are revoked.

Limits, stated plainly: the record stops background work, not a member's interactive session, which lasts until the token expires, so keep tokens short-lived and withdraw the member in the identity provider too. A step already computing finishes its calculation before the next check, though its result is not committed. Revocation covers a member as a whole; role changes are not modelled. There is no administration screen; the API is the interface.

Tests (`tests/test_job_authorization.py`, 14): queued job refused after organization revocation (no step run); same job runs for a member still authorized; running job stops at the next checkpoint (exactly two steps attempted); site revocation stops that site only, other site and other organization unaffected; organization revocation covers every site; same subject name in another organization unaffected; revoked member cannot queue and a lifted revocation does not revive old jobs; fails closed when the check raises a database error; queued report refused after site removal while another site's report completes; report not stored when access is withdrawn while it is built; monitoring continues; only organization administrators manage revocations, other organizations get 404. Browser: a revoked member's queued report was refused by the real worker, the refusal text appeared in Reports, and a new request got 403.

### 2. Time zone of uploaded files
Uploads were read in India Standard Time only. The upload form now has a "Time zone of the files" field: any IANA zone, defaulting to the selected facility's configured zone (facility list shown when signed in), otherwise `Asia/Kolkata` with the default stated beside it and editable. Timestamps with an explicit offset keep it; clock times without one are read in the chosen zone, and an ambiguous or non-existent daylight-saving time is refused with a request to add the offset. An unknown zone is refused (422). The analysis engine no longer hardcodes India: local days (23, 24 or 25 hours), hours, schedules, weekends and anomaly findings use the chosen zone. Tests (`tests/test_upload_timezone.py`, 11; frontend 2): India, UTC, New York across the 2026-11-01 fall-back and Sydney across the 2026-10-04 spring-forward; daily totals computed independently with the standard library agree between upload and meter in all four; the same flagged hours; offsets preserved whichever zone is chosen; ambiguous time refused. Browser: default shown, changed to America/New_York, sent with both validations and the analysis.

**Remaining documented difference:** a reading stamped exactly on a boundary is the interval that ends there for a meter (API v1) but the hour that starts there in an uploaded file, so for hourly readings stamped on the hour the midnight reading lands in different days (hand-calculated test pins it; readings stamped inside the hour agree). Not changed: it follows the frozen v1 text and the common labelling of utility exports.

### 3. Counter reset consistency
The remaining one-reading difference: after a counter reset a meter counted the reading since the reset (a flagged lower bound) while an upload counted nothing for that interval (for example 230 L against 220 L for the same readings). Decision: align uploads to the frozen v1 rule, since changing v1 would break the contract. After a reset only the reading since the reset is counted, as a lower bound, nothing is estimated for the time before it and it is compared with no hour; a fall close to the rollover limit is a rollover; an increase across a gap or blank reading is counted and compared with no hour. Stricter alternative (count nothing after a reset in both paths) needs a v1 text change and is left as a decision. `tests/test_counter_semantics.py` (hand-calculated before the code: reset 45, rollover 45, reset not near the limit 25, blank reading 40, irregular intervals 31, reset after a gap 19, two resets 22) agrees for both paths.

### 4. Visual and factual corrections
Water, CO2 and rupee "projected impact" figures and the 5,000-student framing in `WhyThisMatters.jsx` replaced by four qualitative statements (Spot leaks, Cut idle load, Trace emissions, Prioritise spend) in one value / unit / label style, so the energy card matches the others; the footnote now says these are aims, not measured results. Layout, images, animations, order and the "Built for India" section (sourced reference figures, unchanged) are untouched. Unclassed secondary buttons on the recovery page ("Recheck evidence", "Request facility review", "Cancel mission", "Add separately weighed lot", "Record review and continue mission") now have a visible border, fill and spacing under `.recovery-workspace` only.

### Defect found by this verification
`test_configured_thresholds_detect_tank_pump_energy_and_leak_patterns` depended on the clock: it failed when run between 03:20 and 12:00 UTC because it asked for 12:00 of the same day. Fixed by using yesterday. Not a product defect.

### Verification actually run (2026-12-09, final code)
| Check | Result |
|---|---|
| Backend, SQLite | 614 passed, 2 skipped |
| Backend, PostgreSQL 17.12 (disposable loopback cluster) | 616 passed, no fixture schema left |
| Frontend (Node 22.22.0 run through `node`; npm not invoked) | 87 of 87 tests; lint: no problems; production build succeeded |
| Browser, headless Edge, real API and workers, PostgreSQL | 70 of 70 on the final run (a first complete run found a defect in my new button check, which assumed buttons on the empty form; a later run gave 70 of 70 before a spacing tweak, then the final run above) |
| Hardware API v1 contract on the rebuilt release stack | 18 of 18 on the rebuilt stack (revision 6 volume migrated to 7); no traceback or 5xx in service logs |
| Protected files | README.md, IndiaGlobalSection.jsx, hero-campus.jpg and `core/detection.py` hashes unchanged; HEAD 9e1a322; nothing staged |

Raw evidence: `.regen-verification/freeze_20261209/` and `.regen-verification/browser_freeze_20261209/`. Not repeated, by instruction: load, soak and performance tests; detector benchmarks.

### Open findings
- Small increases (10 to 25 %) are mostly not reported; noisy meters still produce mostly false alerts (unchanged).
- Meter and upload still differ for readings stamped exactly on a boundary (section 2); counter-reset rule follows v1 and the stricter alternative is undecided.
- Revocation stops background work only; interactive access ends at token expiry; no administration screen; revision 7 migration must be applied before deploying.
- The score uses fixed absolute divisors; cold analysis of a 1,000-device site takes tens of seconds; the facility views share the limit of 60 expensive requests per user per minute (unchanged).

### Readiness
| Use | Decision |
|---|---|
| Demonstration | Ready; findings are advisory detections on synthetic data |
| Supervised pilot | Conditional: identity provider issuing `regen_sites` and short-lived tokens, revision 7 applied, real devices, deployed TLS host, tested restore, staff reviewing every finding |
| Commercial production | Not ready: no operational evidence, independent security test or field validation of detection |

Software work is frozen. The next phase is physical hardware integration.

### Organization onboarding and Google sign-in (2026-12-10)
| Item | Status | Evidence | Limits |
|---|---|---|---|
| Hook, DB-backed membership, revocation | PASS (live) | `onboarding_live_verify.py` stages hook and enforce | disposable accounts; revocation seen within the 5 s cache |
| Cross-organization isolation | PASS (live) | stage isolation | one pair of organizations |
| Organization creation, duplicate refusal, cap, kill switch | PASS (live) | stage create; cap and concurrency in `test_onboarding.py` | the 25 cap was exercised in tests, not by creating 25 live organizations |
| Google handoff, scopes `email profile` | PASS (browser) | deployed gate to accounts.google.com, desktop and mobile | consent not completed |
| External user completes onboarding with Google | PASS (live) | account created `REGEN TEST` (`org-4829c99c4b2271c2`) and a facility; `org_created` and `site_created` audit rows; hook ran in auth logs | one external account; the organization is kept as disposable test data |
| Owner's Google sign-in links to existing account | PASS (live) | same user id, identities `email,google`, membership unchanged, later sign-in 2026-12-10 11:59 UTC | none |
| Returning sign-in of the external account after creation | NOT EVIDENCED | logins in the logs all precede creation | not repeated by the tester |
| Sample data | NOTE | `REGEN TEST` is test data; `Centralia` is a sample facility, not a client deployment | kept by the owner's decision |
