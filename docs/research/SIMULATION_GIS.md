# Simulation and geographical uncertainty

## Generate a world before generating observations

Use a deterministic discrete-event simulation architecture (implemented zero-dependency in Phase 06 under `src/geofintrust/simulation/` with optional future SimPy/NumPy adoption governed by [the dependency policy](../delivery/DEPENDENCIES.md)) with separate seeded processes for customers, devices, merchants, counterparties and services. A customer's history evolves. Work schedules, pay cycles, weekend travel, occasional unfamiliar devices and changing habits shape behaviour. Sample household-independent fictional zones rather than precise residential addresses. Phase 06 establishes the baseline 100-customer, 7-day pseudonymous population, SCC-anchored Münster–Dortmund coarse zones, `Europe/Berlin` DST-safe local-to-UTC schedules, four isolated seed streams (`population`, `mobility`, `network_noise`, `incident_selection`), connected regional road and long-distance rail/air journeys, repeat VPN and low-history cohorts, ordered event SHA-256 fingerprints, and strict evaluation-only truth separation (`geofintrust.simulation.truth`); Phase 07 adds the offline synthetic EUR ledger (`src/geofintrust/ledger_demo/`) and evaluation-only banking activity driver (`src/geofintrust/simulation/banking.py`); Phase 08 adds the noisy observation and location uncertainty model (`src/geofintrust/simulation/observations.py`, `T04`); Phase 09 adds controlled incidents, paired benign lookalikes and a replayable incident catalogue (`src/geofintrust/simulation/incidents.py`); Phase 10 adds the offline map, two-cutoff timeline replay (`T05`), case inspector and minimal case export (`src/geofintrust/dashboard/`).

1. Sample home and work zones using documented assumptions. Route everyday journeys on a small licensed regional network. For long-distance travel use supported travel-time distributions with transfer delays. Never calculate an intercontinental road journey.
2. Generate realistic device and network states independently. A VPN exit is a network endpoint. A cardholder, merchant, ATM and payment processor can have different locations. Neither merchant headquarters nor a network endpoint establishes the customer's physical presence.
3. Produce financially consistent customer actions. Separate logins from payments, background sessions, recurring mandates and payments without fresh interactive authentication. Keep the initiator and the account distinct.
4. Sample the observation process. Model delayed delivery, clock uncertainty, missing sensors, stale mobile network estimates, incorrect VPN indicators, changing shared addresses and independent evidence of device binding.
5. Write observed records to the normal contract, truth to evaluation-only storage and scenario metadata to a private manifest. Only the evaluator can join them. Never train on actual actor identity, scripted incident IDs, fixed seeds or coordinates visible only inside the simulator.

## Phase 06A activity and replay rules

Sample a single synthetic location for each customer stay between journeys. Multiple requests can share the same instant, with one location and a distinct slot for each request. Observation error is independent of that location choice. A VPN requires an installed client, an available endpoint and a successful usage draw. A future adopter can have a dormant installation before the effective day.

Each session requires a login and network observation. Reject unaffordable schedules early and check capacity before constructing each event, including physical estimates and step-up authentication. The event ceiling counts records. The scheduler and route cache have separate limits.

Replays use the same event and activity keys under equivalent inputs. Use distinct configuration IDs for independent replicates. The accepted ADR-16 defines how changes to geography, dates and seed domains affect identifiers. Phase 07 can join a planned slot to a session by tenant, session and trace. Treat the slot as evaluation-only. Validate payment intent and balance constraints independently.

## Phase 07 financial activity

Run `geofintrust.simulation.banking.run_phase07_simulation(engine)` in the isolated evaluation harness. The harness matches each planned activity to the successful login in the same tenant, subject, device, session and trace. It schedules customer requests once login evidence becomes available. A balance or salary check reads the balance as of that instant. An opening payday is independent of sessions. Controls for payment authorization belong to the later identity and payments phases.

Use the default seven-day fixture for engineering checks. EUR values are synthetic assumptions. Payroll ranges from 70,000 to 460,000 cents, purchases from 150 to 18,000, bills from 2,000 to 45,000 and transfers from 100 to 90,000. Cash withdrawals use multiples of 2,000 cents. When a peer exists, the generator routes 75% of transfer draws internally. Card purchases receive an 8% chance of a compensating refund after settlement. These are sample settings for exercising the ledger. They provide no empirical estimate of financial behaviour.

The financial activity seed belongs to the Phase 07 driver. Changing it gives a distinct replay scope without mutating Phase 06A. Keep each book isolated when customer references repeat. The evaluator may project v1 transfer events to scoped offline replay. Restrict profiles, private locations, schedules, account balances, journals, inquiries and final receipts to the offline harness.

## Phase 08 observation and location uncertainty

Run `geofintrust.simulation.observations.run_phase08_simulation(engine)` (or `simulate_observations(...)`) in the isolated evaluation harness to transform Phase 06A true movement/sessions and Phase 07 banking receipts into noisy v1 `ObservationRecord` streams across five separate sources (`sim-network` for `network.endpoint`, `sim-sensor` for `physical.estimate`, `sim-atm` for `atm.terminal`, `sim-merchant` for `merchant.pos`, and `sim-processor` for `processor.event`). The model includes commercial VPNs, corporate gateways, mobile carrier routing, shared NAT, multi-endpoint legitimate sessions without invented physical travel, both missed VPN detection and mistaken VPN flags, stale mobile estimates, explicit absent GPS (`None` coordinates, never `(0.0, 0.0)`), device switches and missing device observations, delayed availability, bidirectional clock skew preserving `occurred_at <= received_at <= available_at`, and distinct ATM, local POS, merchant headquarters and payment processor locations.

Only `ObservableObservationOutput` crosses into feature consumers (`FeatureConsumerBoundary`) or Phase 03/04 replay. `ObservationRun`, `ObservationTruthLink` and `ObservationTruthManifest` remain evaluation-only (`_evaluation_only = True`), so only an isolated evaluation identity (`gft_eval_role`) can join an observation back to `research_truth.simulation_truth`. Known VPN sessions with no independent physical signal (`T04`) never establish physical presence, physical travel or implied speed.

### Corrective replay for Phases 07 and 08

The evaluator generates the private banking plan and its session-to-truth references together. A private content digest binds the run metadata, timed deliveries, population, sessions, activity slots and evaluation rows. Before sensor generation the driver verifies the financial inputs and checks every receipt against a freshly derived plan. Reject a mixed run as a unit. Join by session reference and explicit evaluation record ID. A subject and time alone can match multiple legitimate requests.

For observation revision `08A`, replay keys include the scoped simulation, banking activity variant and observation settings that can change evidence. Raising a capacity ceiling preserves keys. Compare variants in separate evaluation runs, since their sessions may correspond to the same trace. Capture sensor time once, apply client skew, then account for transport and availability lag. The maximum delay covers capture through final availability. A VPN requires an installed client on the selected enrolled device. With no active VPN, retain the actual population and record zero guaranteed VPN examples. Original terminal evidence uses submission time. Processor evidence has its own one-to-five-second simulated delay. A later refund cannot reschedule either signal.

Regenerate related private fixtures and observation projections together before replay. Earlier observation IDs and evaluation bundles belong to the initial generator. Only the isolated evaluator reads the joins. The checks detect inconsistent offline artifacts within that boundary. Authenticating externally supplied simulation artifacts would require a separate trust mechanism.

## Phase 09 controlled incidents and benign counterexamples

Run `geofintrust.simulation.incidents.run_phase09_simulation(engine)` (or `simulate_incidents(...)`) in the isolated evaluation harness to synthesize local v1 observable event fixtures paired with isolated evaluation-only labels, provenance, `SimulationTruthRecord` entries and retrospective `LaterOutcomeRecord` outcomes across all six required incident families (`identity_compromise`, `suspicious_session`, `new_beneficiary_fraud`, `inconsistent_device_observations`, `unusual_transfer_activity`, `coordinated_accounts`), paired 1-to-1 with plausible benign lookalikes across eight experimental pairs (`PAIR-01` through `PAIR-08`).

The replayable catalogue covers low-value suspicious transfers, valid high-value purchases, a familiar enrolled device in an anomalous session on a familiar network, feasible Münster–Dortmund travel without fraud versus concurrent incompatible high-confidence observations, payment retry/delayed receipt versus distinct rapid suspicious requests, concurrent multi-label threats, varied severities and event orderings, and an evaluation-reserved `unseen_holdout` split (`PAIR-08`, configurable via `IncidentConfig.include_unseen_holdout`, `enabled_pair_ids`, and `replicates_per_pair`). Before emitting records, `validate_phase08_handoff()` rejects mixed or tampered Phase 06A/07/08 runs. Only `ObservableIncidentOutput` crosses into `FeatureConsumerBoundary` or Phase 03/04 replay, using opaque non-leaking identifiers and standard observable sources (`sim-auth`, `sim-network`, `sim-sensor`, `sim-merchant`, `sim-processor`, `sim-ledger`). All scenario names, generator flags, seeds, exact truth coordinates, event/incident labels, provenance metadata, and future outcomes stay isolated inside `_evaluation_only = True` models and `gft_eval_role` storage (`research_truth.simulation_truth` and `research_truth.later_outcomes`).

## Experimental pairs

| Benign situation | Comparable suspicious situation | Test question |
|---|---|---|
| Customer enables a VPN | Unauthorized session also using a VPN | Is reduced location confidence handled without automatic trust? |
| Genuine device replacement | Unapproved device in a compromised session | Does evidence of enrollment matter? |
| Scheduled large expense | New-payee transfer with similar amount | Does the model rely too much on amount? |
| Long-distance trip with sufficient elapsed time | Concurrent incompatible high-confidence observations | Does temporal feasibility help? |
| Mobile carrier change | Abnormal session on an otherwise familiar network | Does a stable endpoint conceal risk? |
| Payment retry or delayed receipt | Distinct suspicious requests | Does deduplication preserve incident meaning? |

Include valid unusual purchases and low-value malicious examples. Vary event order and severity. Reserve unseen configurations for evaluation. Unless a real source justifies prevalence, publish sensitivity analyses at several declared rates.

## Uncertainty-aware features

Use WGS 84 point coordinates with longitude first in GeoJSON. Compute physical distances using PostGIS geography in metres or a justified projected CRS. Validate axis ordering and time-zone transitions. Store source, purpose, observed time, confidence meaning, age and availability separately. Radius semantics depend on the source.

Where both observations describe possible physical positions with compatible bounded radii, calculate a conservative separation estimate `max(0, d − r1 − r2)`. For positive elapsed time divide by the largest plausible elapsed duration after clock uncertainty. Treat estimated radii as probabilistic where appropriate. Overlapping regions provide no evidence of separation. Invalid times, VPN exits and unknown physical positions suppress physical-speed inference. Preserve the reason for suppression.

Derive familiarity from prior coarse regions, previous reliable observations, cluster distance, regional visitation variability, event gaps, time of week, device continuity and payee age. Fit clusters on past data. Test new-region behavior and avoid treating country or nationality as evidence of fraud. Keep H3 optional until benchmarking justifies another dependency.

## Analyst map

Phase 10 implements the offline analyst workstation under `src/geofintrust/dashboard/` (`DashboardService`, `create_dashboard_app()`, `render_standalone_dashboard_html()`, and local `dashboard.css` / `dashboard.js` assets) over read-only Phase 04 `CaseReadService` (`DEMO-PAY@1` deterministic rules) and Phase 05 `GeographyService`. It delivers Acceptance Test `T05` two-cutoff replay (`DashboardReplayBundle`: two reproducible states with stable `state_sha256`, one timeline, explicit source times and completeness watermarks, late-arriving receipt highlighting, VPN uncertainty guidance, unverified control gaps, linked runbook `RB-TRANSFER@1`, server-side coordinate coarsening, strict offline CSP, `Cache-Control: no-store`, logout state clearing, and redacted `MinimalCaseExport`).

- Left side lists cases by time, severity and evidence quality. The center shows coarse, role-filtered points, clusters and uncertainty areas. The right side displays a chronological evidence panel and the linked runbook.
- Give network endpoints a different symbol from physical observations. Use dashed relations for related observations. Show a physical path only for justified simulation truth views with a visible research label. A network jump must never appear as an observed customer flight.
- Supply replay, time window, zoom, accessible keyboard focus, a table alternative and a legend with shape and text. Fit heatmaps to rates with minimum group size or show clearly labelled counts. Do not equate transaction volume with fraud.
- Locally host reviewed map data and assets. Keep attribution visible. Avoid third-party geocoding of customer information. Use packaged regional extracts rather than bulk downloads of a public tile service.
- Hide exact points, rare groups and unnecessary identities at the query service, before data reaches the browser. Restrict exports and invalidate view state on logout.

## Calibration limits

Compare time-of-day, inter-event gaps, device turnover, missing data, transaction sizes and travel frequencies to defensible summaries where available. PaySim is a separate synthetic comparison for payments. LANL is enterprise authentication data. Neither establishes joined banking and geographic truth. Never join unrelated identities from different datasets. Label derived assumptions and report sensitivity to them.
