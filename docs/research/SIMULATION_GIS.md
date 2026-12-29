# Simulation and geographical uncertainty

## Generate a world before generating observations

Use SimPy with separate seeded processes for customers, devices, merchants, counterparties and services. A customer's history evolves. Work schedules, pay cycles, weekend travel, occasional unfamiliar devices and changing habits shape behaviour. Sample household-independent fictional zones rather than precise residential addresses.

1. Sample home and work zones using documented assumptions. Route everyday journeys on a small licensed regional network. For long-distance travel use supported travel-time distributions with transfer delays. Never calculate an intercontinental road journey.
2. Generate realistic device and network states independently. A VPN exit is a network endpoint. A cardholder, merchant, ATM and payment processor can have different locations. Neither merchant headquarters nor a network endpoint establishes the customer's physical presence.
3. Produce financially consistent customer actions. Separate logins from payments, background sessions, recurring mandates and payments without fresh interactive authentication. Keep the initiator and the account distinct.
4. Sample the observation process. Model delayed delivery, clock uncertainty, missing sensors, stale mobile network estimates, incorrect VPN indicators, changing shared addresses and independent evidence of device binding.
5. Write observed records to the normal contract, truth to evaluation-only storage and scenario metadata to a private manifest. Only the evaluator can join them. Never train on actual actor identity, scripted incident IDs, fixed seeds or coordinates visible only inside the simulator.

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

- Left side lists cases by time, severity and evidence quality. The center shows coarse, role-filtered points, clusters and uncertainty areas. The right side displays a chronological evidence panel and the linked runbook.
- Give network endpoints a different symbol from physical observations. Use dashed relations for related observations. Show a physical path only for justified simulation truth views with a visible research label. A network jump must never appear as an observed customer flight.
- Supply replay, time window, zoom, accessible keyboard focus, a table alternative and a legend with shape and text. Fit heatmaps to rates with minimum group size or show clearly labelled counts. Do not equate transaction volume with fraud.
- Locally host reviewed map data and assets. Keep attribution visible. Avoid third-party geocoding of customer information. Use packaged regional extracts rather than bulk downloads of a public tile service.
- Hide exact points, rare groups and unnecessary identities at the query service, before data reaches the browser. Restrict exports and invalidate view state on logout.

## Calibration limits

Compare time-of-day, inter-event gaps, device turnover, missing data, transaction sizes and travel frequencies to defensible summaries where available. PaySim is a separate synthetic comparison for payments. LANL is enterprise authentication data. Neither establishes joined banking and geographic truth. Never join unrelated identities from different datasets. Label derived assumptions and report sensitivity to them.
