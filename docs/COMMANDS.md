# Command reference

Global options come before the command: `--db PATH` (or `$VOLTLINE_DB`,
default `voltline.db`), `--actor NAME` (or `$VOLTLINE_ACTOR`, required
for every mutation), `--json` for machine-readable output, `--log-json`
for structured JSON logs on stderr, and `--version`.

Exit codes: `0` answered, `1` negative or partial answer (not found,
conflict, invalid state, failed verification, degraded health, partial
import), `2` unusable input or environment (validation, missing actor,
unreadable files, argparse errors). Errors print `error[code]: message`
on stderr, or a JSON object `{"error": code, "message": ...}` with
`--json`.

## Record commands (generated from the entity specs)

Every entity supports `list` and `show ID`. Master-data entities also
support `create`, `update ID` and `delete ID` with one flag per writable
field (`--grid-capacity-kw`, `--energy-rate-cents-per-kwh`, ...).
Operational records refuse generic writes with `domain_writes_only` and
change only through the verbs below, so state machines cannot be
bypassed. Protected operation-owned fields (amounts, balances, hashes)
have no flags at all.

Entities: `site`, `charge-point`, `connector`, `customer`, `vehicle`,
`api-key`, `tariff`, `tariff-band`, `roaming-partner`, `fault`,
`maintenance-job`, `session`, `meter-reading`, `reservation`,
`settlement`, `invoice`, `payment`, `load-event`, `notification`,
`firmware-campaign`, `campaign-target`, `service-contract`, `inspection`,
`warranty-claim`, `storage-unit`, `storage-dispatch`,
`renewable-certificate`, `credit-note`, `refund`, `dunning-case`,
`fleet-account`, `fleet-driver`, `fleet-assignment`, `access-credential`,
`access-grant`, `access-attempt`, `grid-constraint`, `flexibility-offer`,
`curtailment-event`, `spare-part`, `part-stock`, `part-movement`,
`queue-policy`, `queue-entry`, `queue-offer`,
`payment-dispute`, `dispute-evidence`,
`support-ticket`, `ticket-message`, `subscription-plan`,
`customer-subscription`, `points-entry`,
`consent-record`, `privacy-request`,
`commissioning-project`, `commissioning-check`,
`purchase-order`, `purchase-order-line`, `goods-receipt`,
`supply-contract`, `supply-bill`, `rate-change`,
`pricing-experiment`, `experiment-assignment`,
`payment-method-record`, `billing-run`, `billing-run-item`,
`technician`, `technician-certification`, `shift-assignment`,
`site-lease`, `rent-review`, `lease-payment`,
`referral-code`, `referral`,
`safety-incident`, `corrective-action`,
`expansion-project`, `expansion-milestone`, `expansion-budget-line`,
`insurance-policy`, `insurance-claim`, `premium-instalment`,
`remote-command`, `connectivity-outage`, `charger-configuration`,
`meter-calibration`, `calibration-reading`, `calibration-certificate`,
`host-agreement`, `host-statement`, `host-payout`,
`tax-jurisdiction`, `tax-rate`, `tax-filing`, `emission-factor`,
`offset-project`, `offset-retirement`, `v2g-enrolment`,
`v2g-dispatch`, `v2g-earning`, `webhook-subscription`,
`webhook-delivery`, `fraud-case`, `fraud-signal`,
`account-hold`, `installation-survey`,
`installation-quote`, `installation-visit`,
`workplace-scheme`, `workplace-enrolment`, `allowance-period`,
`voucher-batch`, `voucher`, `voucher-redemption`,
`payment-terminal`, `terminal-sale`, `terminal-settlement`,
`internal-audit`, `audit-finding`, `audit-action`,
`fixed-asset`, `depreciation-run`, `asset-disposal`,
`grant-programme`, `grant-claim`, `grant-tranche`,
`vulnerability`, `patch-release`, `patch-deployment`,
`upkeep-plan`, `upkeep-visit`, `upkeep-issue`,
`battery-passport`, `battery-health-test`, `battery-repurpose`,
`parking-permit`, `parking-fine`, `bay-obstruction`,
`solar-array`, `generation-reading`, `export-settlement`,
`debt-case`, `repayment-plan`, `plan-instalment`,
`collection-contact`,
`training-course`, `course-session`, `training-enrolment`,
`assessment-result`,
`legal-matter`, `court-deadline`, `settlement-agreement`,
`expense-claim`, `expense-item`, `travel-booking`,
`survey-campaign`, `survey-response`, `survey-followup`,
`competitor`, `price-observation`, `market-survey`,
`land-parcel`, `acquisition-offer`, `due-diligence-item`,
`site-sign`, `sign-inspection`, `sign-remediation`,
`waste-contract`, `waste-collection`,
`weather-alert`, `contingency-plan`, `site-closure`,
`rental-vehicle`, `rental-booking`, `rental-damage`,
`document-record`, `document-version`, `retention-policy`,
`trademark`, `domain-registration`, `licence-agreement`,
`emergency-drill`, `drill-finding`, `evacuation-plan`,
`community-event`, `sponsorship`, `stakeholder-meeting`,
`demand-forecast`, `forecast-assumption`,
`churn-risk`, `save-offer`, `winback-campaign`,
`decommission-project`, `asset-removal`, `site-restoration`,
`accessibility-audit`, `access-barrier`,
`timesheet`, `overtime-request`, `leave-balance`,
`gift-card`, `card-load`, `card-redemption`,
`locale`, `translation`, `locale-release`,
`vacancy`, `candidate`, `interview`,
`import-job`, `import-error`, `field-mapping`,
`partner-onboarding`, `onboarding-check`,
`press-enquiry`, `media-asset`,
`charger-relocation`, `relocation-transport`,
`mentor-pairing`, `mentor-session`, `mentor-goal`,
`room-booking`, `catering-order`,
`eco-challenge`, `challenge-entry`,
`found-item`, `item-claim`,
`site-tour`, `tour-visitor`,
`ppe-item`, `ppe-issue`, `ppe-inspection`,
`assistance-case`, `assistance-dispatch`,
`helpdesk-ticket`, `device-loan`, `software-licence`,
`shift`, `appraisal`, `exit-interview`,
`depot-bay`, `vehicle-movement`, `vehicle-wash`, `fuel-log`,
`env-reading`, `water-usage`, `biodiversity-action`,
`swap-pack`, `battery-swap`,
`partner-service`, `service-booking`,
`apprentice`, `placement`, `module-assessment`,
`driver-check`,
`office-move`, `move-crate`, `desk-assignment`,
`parcel`, `delivery-attempt`,
`archive-box`, `box-retrieval`,
`cleaning-contract`, `cleaning-visit`,
`security-patrol`, `security-incident`,
`grounds-visit`, `tree-inspection`,
`fuel-card`, `fuel-txn`,
`print-job`, `paper-stock`,
`inbound-mail`, `franking`,
`pest-visit`, `pest-finding`,
`winter-run`,
`statutory-check`, `compliance-action`,
`energy-audit`, `audit-recommendation`,
`asbestos-entry`, `asbestos-survey`,
`facade-visit`, `facade-defect`,
`hvac-unit`, `hvac-visit`,
`firstaid-device`, `firstaid-check`,
`entry-barrier`, `barrier-event`,
`cctv-camera`, `footage-request`,
`luminaire`, `lamp-replacement`,
`plumbing-job`, `water-meter`,
`appliance`, `appliance-test`,
`extinguisher`, `extinguisher-service`,
`roof-inspection`, `roof-leak`,
`passenger-lift`, `lift-exam`,
`automatic-door`, `door-service`,
`water-cooler`, `bottle-delivery`,
`indoor-plant`, `plant-visit`,
`cycle-rack`, `bike-locker`,
`staff-room`, `room-clean`,
`staff-locker`, `locker-audit`,
`drainage-asset`, `drainage-service`,
`surface-area`, `surface-defect`,
`charging-canopy`, `canopy-inspection`,
`bollard`, `bollard-strike`,
`kerb-section`, `kerb-repair`,
`fence-section`, `fence-repair`,
`outdoor-item`, `item-repair`,
`flagpole`, `flag-replacement`,
`price-totem`, `totem-update`,
`charging-cable`, `cable-inspection`,
`connector-holster`, `holster-repair`,
`card-reader`, `reader-check`,
`info-display`, `display-update`,
`identity-check`, `identity-document`, `verification-review`,
`tender`, `tender-bid`, `tender-award`.

`list` accepts `--filter field=value` (repeatable), `--search TEXT`
(substring over text fields, wildcards escaped), `--limit` (1–10000,
default 100) and `--offset`. The result always carries `total`, so a
page is never silently truncated.

## Charging

- `session start --connector-id --tariff-id --start-meter-mwh
  [--customer-id] [--vehicle-id] [--roaming-partner-id] [--external-id]
  [--at TS]` — validates site/charge-point/connector/customer/vehicle/
  tariff and the site load cap in one transaction.
- `session meter ID --meter-mwh [--power-kw-milli] [--at TS]`
- `session energy ID` — energy from the latest meter reading.
- `session stop ID --end-meter-mwh [--idle-minutes] [--at TS]` — prices
  exactly (band rate at start minute, idle fee after grace, session fee,
  minimum charge, tax), frees the connector, moves the balance.
- `session cancel ID`, `session fault ID`
- `tariff quote ID --energy-mwh [--idle-minutes] [--at TS]`

## Site queues

- `queue-policy set --site-id [--offer-ttl-minutes] [--max-waiting]
  [--max-offers-per-entry] [--priority-enabled] [--status]` — waiting-list
  bounds for one site (defaults apply where no policy is set).
- `queue-entry join --customer-id --site-id --connector-standard
  --joined-at [--vehicle-id] [--min-power-kw] [--priority]` — join the
  waiting list; one open entry per customer per site.
- `queue-entry offer-next --site-id [--at]` — reserve a free connector
  for the earliest waiting entry it can serve (priority order where the
  policy enables it); reports why when no offer can be made.
- `queue-offer respond ID --accept true|false [--at]` — answer a pending
  offer before it expires; declining frees the connector.
- `queue-entry expire-offers --site-id [--at]` — sweep lapsed offers,
  requeueing entries or closing them once their offer allowance ends.
- `queue-entry cancel ID [--at] [--reason]`,
  `queue-entry fulfil ID [--at]` — leave the queue, or close the wait
  as the driver plugs in.
- `queue-entry position ID [--at]`, `queue-entry report --site-id [--at]`,
  `queue-entry wait-times --from --to --site-id` — place in line with a
  history-based wait estimate, site queue snapshot, and fulfilled wait
  distribution.

## Payment disputes

- `payment-dispute open --payment-id --reason --opened-at
  [--amount-cents] [--fee-cents] [--evidence-due-at]
  [--processor-reference]` — open a chargeback against a completed
  payment; amount defaults to what remains after processed refunds.
- `payment-dispute submit-evidence ID --kind --reference
  [--submitted-at] [--note]`, `payment-dispute under-review ID` —
  bundle evidence before the deadline, then send the case to review
  (review requires at least one evidence item).
- `payment-dispute accept ID [--at]`,
  `payment-dispute resolve ID --outcome won|lost [--at]` — accepting
  or losing claws amount plus fee back onto the customer balance and
  reduces a linked invoice's paid total; winning moves no money.
- `payment-dispute deadlines [--at] [--within-days]`,
  `payment-dispute report --from --to`,
  `customer dispute-history ID` — evidence deadlines at risk, period
  outcomes with win rate over decided contests, and one customer's
  dispute record with a repeat-risk flag.

## Support tickets

- `support-ticket open --category --subject --opened-at [--priority]
  [--customer-id] [--site-id] [--charge-point-id] [--description]` —
  open a case; the SLA deadline is set from priority at opening and
  never moves.
- `support-ticket message ID --author-kind --body [--sent-at]
  [--internal]` — append to the thread; an agent's first public reply
  stamps first response, a customer reply reopens waiting tickets.
- `support-ticket assign ID --assignee`,
  `support-ticket transition ID --target triaged|in_progress|waiting_customer`
  — ownership and workflow moves.
- `support-ticket resolve ID --resolution [--at]`,
  `support-ticket close ID`, `support-ticket reopen ID [--at]` —
  resolve with the outcome recorded, close the thread, or reopen
  within seven days under the original SLA clock.
- `support-ticket sla-report [--at] [--due-within-hours]`,
  `support-ticket report --from --to`,
  `customer ticket-history ID` — breached and due-soon cases, period
  responsiveness, and one customer's ticket record.

## Reservations

- `reservation book --connector-id --customer-id --starts-at --ends-at
  [--hold-fee-cents]` — half-open overlap conflicts, 12h maximum.
- `reservation check-in ID --tariff-id --start-meter-mwh [--vehicle-id]
  [--at TS]` — from 15 minutes before the window until its end.
- `reservation cancel ID`, `reservation sweep [--at TS]` (expiry and
  no-show after a 30-minute grace), `reservation upcoming
  --customer-id [--at TS]`

## Faults, maintenance, network

- `fault open --charge-point-id --code --severity
  [--connector-id] [--source] [--description] [--at TS]` — high/critical
  faults take the charge point down; a connector fault faults its
  active session.
- `fault acknowledge|start-work|resolve|close ID`
- `maintenance-job schedule --charge-point-id --title --scheduled-for
  [--fault-id] [--technician] [--estimated-cost-cents]`
- `maintenance-job start|complete --actual-cost-cents|cancel ID`
- `charge-point heartbeat ID [--at TS] [--firmware-version]` — brings an
  offline point online; never overrides faulted/maintenance.
- `charge-point sweep-stale [--at TS] [--stale-minutes]`
- `site availability ID`, `site capacity-plan ID
  --additional-connectors --connector-kw`
- `site load-status ID [--at TS]`, `site curtailment-plan ID [--at TS]`
- `load-event schedule --site-id --starts-at --ends-at --cap-kw --reason`
- `load-event activate|complete|cancel ID`, `load-event sweep [--at TS]`

## Roaming and settlement

- `roaming-partner authorize ID --connector-id --tariff-id
  --start-meter-mwh --external-id [--at TS]`
- `settlement preview --partner-id --from DATE --to DATE` and
  `settlement generate --partner-id --from DATE --to DATE [--due-days]` — gross, commission (basis points) and net over
  completed roaming sessions; duplicate periods are refused.
- `settlement issue|pay|dispute|cancel ID`

## Customers, invoicing, payments

- `customer suspend|reactivate|close ID`, `customer statement ID`
- `invoice generate --customer-id --from --to [--tax-bps] [--due-days]`
  — claims uninvoiced completed sessions so none is billed twice.
- `invoice issue ID`, `invoice void ID`, `invoice sweep-overdue [--today DATE]`
- `payment record --customer-id --amount-cents --method [--invoice-id]
  [--reference] [--at TS]` — overpayment is refused, never clamped.
- `payment refund ID` — reverses balance and invoice allocation exactly.

## API keys, campaigns, notifications

- `api-key issue --label [--customer-id] [--scopes read,charge,reserve,
  admin] [--expires-at TS]` — the secret is printed once; only its
  SHA-256 hash is stored.
- `api-key verify [--scope] [--at TS]` — exit 0 valid, 1 invalid.
  The secret is read from `$VOLTLINE_API_KEY` only, never from the
  command line, so it stays out of the process list and history.
- `api-key revoke ID`, `api-key expire-sweep [--at TS]`
- `firmware-campaign create` (record command), `enrol ID
  --charge-point-id`, `roll-out ID`, `roll-back ID`
- `campaign-target report ID --outcome updated|failed`
- `notification queue --customer-id --channel --template
  [--payload-summary]`, `notification mark ID --outcome sent|failed`.
  Voltline records delivery outcomes; it does not send messages.

## Reports

`report list`, and `report run NAME` with `--from/--to` for period
reports: `revenue-by-site`, `revenue-by-tariff`, `revenue-by-day`,
`site-utilisation`, `session-statistics`, `roaming-summary`,
`reservation-outcomes`, `top-customers` (`--limit`). Without a period:
`connector-status`, `fault-summary`, `charge-point-health`,
`settlement-totals`, `overdue-invoices` (`--today`), `maintenance-due`
(`--today`, `--horizon-days`).

## Platform

- `init`, `version`
- `transfer export PATH [--entities a,b]`, `transfer import PATH`
  (schema-validated; refuses hidden/protected fields; row failures are
  partial with exit 1), `transfer schema`
- `backup create PATH`, `backup restore PATH`, `backup verify PATH`
  (exit 1 when verification fails)
- `audit list [--entity] [--actor-filter] [--limit]`
- `healthcheck` — exit 1 when degraded or failed.
- `metrics` — Prometheus exposition format.

## Insights and reconciliation

Read-model verbs over existing records; the mutating ones name the
write in their help text and require `--actor` like every mutation.
- `session meter-series ID [--gap-minutes]` — reading count, energy,
  span, peak/average power and telemetry gaps over the threshold.
- `session reconcile --from DATE --to DATE` — recompute completed
  prices against current tariffs; flag amount/energy mismatches.
- `session sweep-stuck [--at TS] [--max-hours]` — fault abandoned
  active sessions and take their connectors out of service.
- `session idle-analysis --from DATE --to DATE` — idle dwell totals,
  share with any idle time, and the per-tariff split.
- `session duration-distribution --from DATE --to DATE
  [--bucket-minutes]` — completed durations in fixed buckets.
- `connector history ID [--limit]` — lifetime status counts plus the
  newest sessions with payer identity.
- `tariff band-coverage ID` — weekly minutes per band, overlaps that
  would refuse pricing, and uncovered fallback time.
- `tariff compare --tariff-ids 1,2 --energy-mwh [--idle-minutes]
  [--at TS]` — ranked quotes with saving versus the dearest.
- `tariff price-curve ID --max-energy-mwh [--steps] [--idle-minutes]
  [--at TS]` — exact totals from zero to the maximum energy.
- `tariff break-even ID --other-id [--idle-minutes] [--at TS]
  [--max-energy-mwh]` — first whole kWh where cheaper flips.
- `tariff band-earnings ID --from DATE --to DATE` — completed
  revenue split by the band covering each session start.
- `tariff simulate ID --from DATE --to DATE [--rate-delta-cents]
  [--session-fee-delta-cents]` — repriced revenue, nothing written.
- `connector availability-window ID --starts-at TS --ends-at TS
  [--slot-minutes]` — free/busy slots naming blocking bookings.
- `connector earliest-slot ID --not-before TS --duration-minutes
  [--search-days]` — true earliest fit between held bookings.
- `reservation utilisation --from DATE --to DATE` — held minutes,
  occupancy permille and outcomes per connector.
- `customer reservation-profile ID [--at TS]` — outcomes, hold fees,
  no-show rate, favourite connector and next booking.
- `connector conflict-check ID --starts-at TS --ends-at TS` — every
  overlapping booking with overlap minutes, plus neighbours.
- `reservation hold-fees --from DATE --to DATE` — fees kept,
  released and pending, by outcome and by site.
- `roaming-partner scorecard ID --from DATE --to DATE` — outcomes,
  gross/commission/net and share of network gross.
- `settlement reconcile ID` — recompute from sessions, diff stored
  amounts; exit 1 when they no longer match.
- `roaming-partner commission-simulate ID --from DATE --to DATE
  --commission-bps N` — commission/net deltas, nothing written.
- `settlement aging --today DATE` — issued/disputed settlements
  bucketed by days overdue, ids listed per bucket.
- `roaming-partner site-mix ID --from DATE --to DATE` — completed
  sessions, energy and gross share per site.
- `settlement dispute-pack ID [--limit]` — stored amounts, session
  totals and evidence rows, truncation stated.
- `invoice aging --today DATE` — issued/overdue invoices bucketed
  by days overdue on outstanding money only.
- `customer payment-allocation ID --amount-cents N` — oldest-due
  first spread over open invoices, remainder stated.
- `invoice credit-note-preview ID --credit-cents N` — proportional
  tax share and new outstanding, nothing written.
- `customer balance-audit ID` — stored versus recomputed balance;
  exit 1 on drift, credit headroom included.
- `invoice detail ID [--limit]` — claimed sessions, payments,
  outstanding and paid permille, truncation stated.
- `invoice dunning-plan --today DATE [--grace-days]` — overdue
  invoices grouped by customer with a stage per age.
- `fault sla-report [--at TS]` — open faults against per-severity
  SLA hours, breaches with overdue minutes.
- `fault mttr --from DATE --to DATE` — mean/median repair minutes
  per severity for faults resolved in the period.
- `fault recurrence --from DATE --to DATE [--min-count]` — codes
  repeating on one charge point, share of all faults.
- `maintenance-job technician-workload --today DATE
  [--horizon-days]` — open jobs, overdue and estimates per tech.
- `maintenance-job cost-rollup --from DATE --to DATE` — completed
  spend versus estimates per site, variance included.
- `fault age-buckets [--at TS]` — open faults by exact age bucket
  with severity split and blocking count.
- `site headroom-timeline ID --starts-at TS [--hours]` — cap and
  headroom segments across load-event windows.
- `site curtailment-impact ID [--at TS]` — per-session kW
  reduction and hourly revenue impact at tariff rate.
- `site demand-charge ID --from DATE --to DATE
  --demand-rate-cents-per-kw N` — concurrent peak, charge,
  load factor from exact draw-minutes.
- `site load-event-audit ID --from DATE --to DATE` — overlapping
  events, union capped minutes and strictest cap.
- `site peak-profile ID --from DATE --to DATE` — sessions, energy
  and revenue for all 24 start hours, peak named.
- `site cap-compliance ID --from DATE --to DATE` — concurrent
  draw versus effective cap at every session start.
- `charge-point staleness-report [--at TS] [--stale-minutes]` —
  fresh/aging/stale/silent/never tiers with attention list.
- `charge-point firmware-compliance --target-version V` — eligible
  fleet compliance permille, versions and laggards.
- `connector heatmap --from DATE --to DATE` — weekday/hour cells
  with energy share, weekday totals and peak cell.
- `site scorecard ID --from DATE --to DATE` — assets, charging,
  bookings, faults and upkeep for one site period.
- `charge-point reliability ID --from DATE --to DATE` — faults,
  MTTR, maintenance and charging for one unit.
- `connector standard-mix --from DATE --to DATE` — installed
  connectors, vehicle demand and charging per plug standard.
- `customer credit-risk [--limit]` — open accounts ranked by
  over-limit, overdue and utilisation risk tiers.
- `api-key expiry-report [--at TS] [--horizon-days]` — expired and
  expiring active keys by prefix, never the hash.
- `api-key scope-audit [--at TS]` — scope counts, combinations,
  admin/service keys and expired-but-active keys.
- `customer cohort --from DATE --to DATE` — joined-month cohorts
  with period sessions, revenue and balances.
- `vehicle compatibility ID` — matching/available connectors,
  fastest plug and exact 10-to-80 percent estimate.
- `notification backlog [--limit]` — queued messages by channel,
  template and customer, failure permille included.
- `firmware-campaign rollout-progress ID` — decided/remaining
  targets, completion and success permille, by site.
- `firmware-campaign failure-clusters ID` — failed targets by
  site, vendor, model and previous version.
- `firmware-campaign readiness ID [--limit]` — eligible and
  unknown-firmware candidates, blockers counted by reason.
- `audit actor-activity --from DATE --to DATE [--limit]` —
  mutations, breadth and action mix per actor.
- `audit entity-activity --from DATE --to DATE` — mutations,
  actors, records and share permille per entity.
- `audit trail-check --from DATE --to DATE` — missing entity
  ids, unknown actions and payload gaps; exit 1 if unsound.
- `invoice revenue-recognition --from DATE --to DATE` — gross,
  tax, net, roaming and uninvoiced revenue by currency, plus cash.
- `payment method-mix --from DATE --to DATE` — completed share
  and average by method, refunded/pending/failed beside it.
- `payment refund-audit --from DATE --to DATE` — refunded
  receipts by method/customer, rate and largest refund.
- `invoice tax-reconciliation --from DATE --to DATE` — stored
  versus expected tax by rate, void excluded.
- `settlement currency-exposure --today DATE` — open gross,
  commission and net payable by partner currency.
- `invoice collection-forecast --today DATE [--horizon-days]` —
  overdue/due-soon/later outstanding with history-based expectation.
- `audit data-quality` — missing optional fields per entity
  with completeness permille and worst checks.
- `audit schema-stats` — schema version, per-entity rows,
  database objects and page usage; exit 1 on version drift.
- `transfer manifest` — per-entity record counts with exported
  versus protected/hidden excluded fields.
- `maintenance-job schedule-plan --today DATE [--horizon-days]` —
  open jobs by bucket/technician/day plus uncovered equipment.
- `site expansion-ranking --from DATE --to DATE` — sessions and
  energy per connector, grid headroom, expand/watch/hold.
- `site energy-forecast --today DATE [--history-days]`
  `[--forecast-days]` — expected sessions/energy by weekday.
- `session anomaly-scan --from DATE --to DATE [--limit]` —
  zero-energy, tax, meter, duration and idle invariant breaks.
- `session meter-quality --from DATE --to DATE [--limit]` —
  backwards/duplicate/outside readings, gaps, missing power.
- `session idle-fee-audit --from DATE --to DATE` — billable idle
  minutes and recomputed idle cents by tariff.
- `tariff minimum-charge-impact ID --from DATE --to DATE` —
  affected sessions, uplift and revenue without the minimum.
- `tariff band-overlap-repair ID [--limit]` — overlap minutes
  per weekday with a trim/manual-review suggestion per pair.
- `tariff elasticity-simulation ID --from DATE --to DATE`
  `[--rate-delta-bps] [--elasticity-bps]` — exact demand-scaled
  revenue scenario at the new base rate.
- `reservation no-show-risk [--at TS] [--horizon-hours] [--limit]` —
  upcoming bookings scored from history, fee, length and timing.
- `reservation booking-cadence --from DATE --to DATE [--limit]` —
  bookings, outcomes, duration and mean gap per customer.
- `reservation hold-fee-refund-preview ID [--at TS]` — full/half/
  no refund by hours to start, exact cents, read-only.
- `customer dormancy-risk --today DATE [--dormant-days] [--limit]` —
  dormant/watch/active/no-activity from last session/payment/booking.
- `customer credit-limit-recommendation ID` — twenty-average-
  session headroom, overdue/suspended adjustments, action.
- `vehicle efficiency --from DATE --to DATE [--limit]` — per-
  vehicle energy, average power and acceptance use.
- `audit reference-scan [--limit]` — orphans per declared
  reference field plus SQLite foreign-key check; exit 1 if broken.
- `audit stale-record-scan [--at TS] [--stale-days] [--limit]` —
  past-end bookings, stuck sessions, old faults/jobs/invoices/keys.
- `transfer export-size` — real export document bytes, per-
  entity compact bytes, share and largest contributor.
- `audit retention-plan --today DATE [--retain-days]` — rows
  and payload bytes past cutoff, by entity/action, read-only.
- `audit index-report` — declared indexes present/missing,
  unique autoindexes and system indexes; exit 1 if missing.
- `audit duplicate-candidates [--limit]` — case-insensitive
  natural-key groups with record ids; exit 1 if any found.
- `connector downtime --from DATE --to DATE [--limit]` — merged
  fault intervals per plug; point faults down every plug.
- `charge-point firmware-distribution [--limit]` — share,
  vendor/model/status mix and heartbeat coverage per version.
- `charge-point age-profile --today DATE [--limit]` — age
  buckets, vendor average age and oldest points with faults.
- `connector utilisation-by-standard --from DATE --to DATE` —
  sessions, energy, utilisation and pace per standard.
- `charge-point replacement-candidates --today DATE [--limit]` —
  stated points for age, severe faults, disuse and status.
- `site power-capacity-audit [--limit]` — connector nameplate
  versus grid capacity, plus points over their own cap.
- `session completion-funnel --from DATE --to DATE` — outcomes,
  completion share, completed energy/revenue and linkage.
- `session external-id-audit --from DATE --to DATE [--limit]` —
  partner sessions missing ids, case-duplicate groups; exit 1 if dirty.
- `site energy-by-site --from DATE --to DATE [--limit]` —
  sessions, energy share, revenue and silent sites included.
- `tariff idle-fee-simulation --from DATE --to DATE
  [--fee-cents-per-minute] [--grace-minutes]` — scenario vs current fees.
- `roaming-partner settlement-readiness ID --from DATE --to DATE` —
  preview money plus blockers; exit 1 when not ready.
- `roaming-partner growth --from DATE --to DATE [--limit]` —
  current vs previous equal window, new/dormant named.
- `maintenance-job backlog-burndown --today DATE [--horizon-days]` —
  overdue/horizon/later jobs, cost and required clearing rate.
- `notification delivery-audit --from DATE --to DATE [--limit]` —
  status, failure share, delivery lag, channel/template mix.
- `firmware-campaign target-audit ID [--limit]` — target
  outcomes, previous versions, remaining and blocked points.
- `tariff catalogue-audit [--limit]` — status/currency mix,
  band counts, rate spread and all-time completed use.
- `session hourly-profile --from DATE --to DATE` — completed
  charging by start hour, all 24 hours, peak hour named.
- `session energy-bands --from DATE --to DATE` — completed
  sessions by delivered-energy band with average amounts.
- `session customer-concentration --from DATE --to DATE
  [--limit]` — customer revenue shares and concentration index.
- `connector yield --from DATE --to DATE [--limit]` — revenue
  and energy per installed kW, idle plugs included.
- `session day-type-mix --from DATE --to DATE` — weekday versus
  weekend charging per active day.
- `tariff revenue-mix --from DATE --to DATE [--limit]` — revenue
  and energy share per tariff, unused tariffs included.
- `tariff idle-burden --from DATE --to DATE` — idle dwell versus
  session duration per tariff.
- `tariff band-depth [--limit]` — band coverage minutes per week
  and rate spread per tariff.
- `roaming-partner commission-yield --from DATE --to DATE
  [--limit]` — gross, commission and net per partner.
- `settlement cycle [--limit]` — settlement counts, money and
  payment terms by status.
- `roaming-partner session-quality --from DATE --to DATE
  [--limit]` — roaming outcomes and missing external ids.
- `roaming-partner concentration --from DATE --to DATE` —
  roaming gross dependency on the largest partners.
- `settlement exposure --today DATE` — open issued/disputed
  settlement money by partner, drafts apart.
- `reservation duration-bands --from DATE --to DATE` — bookings
  by held-window length with outcomes per band.
- `connector booking-density --from DATE --to DATE [--limit]` —
  held minutes and no-show share per connector.
- `customer booking-value --from DATE --to DATE [--limit]` —
  booking outcomes, conversion and hold fees per customer.
- `reservation status-funnel --from DATE --to DATE` — booking
  outcomes with completion share of decided bookings.
- `reservation start-hour-profile --from DATE --to DATE` —
  bookings and held minutes by start hour.
- `fault severity-mix --from DATE --to DATE` — faults, open
  share and repair time by severity.
- `fault source-mix --from DATE --to DATE` — fault origin,
  severe share and distinct codes per source.
- `charge-point fault-density --from DATE --to DATE [--limit]`
  — fault pressure per charge point, severe first.
- `fault repair-bands --from DATE --to DATE` — resolved faults
  by repair duration, open backlog apart.
- `fault code-recurrence --from DATE --to DATE [--limit]` —
  recurring fault codes across points and units.
- `site cap-utilisation --from DATE --to DATE [--limit]` —
  energy and revenue per grid kW, oversubscription named.
- `site load-event-impact --from DATE --to DATE` — capped
  minutes and cap depth by load-event reason.
- `site curtailment-exposure --today DATE` — strictest upcoming
  cap per site against grid capacity.
- `session power-bands --from DATE --to DATE` — completed
  sessions by average charging power band.
- `site demand-growth --from DATE --to DATE [--limit]` — site
  energy and revenue against the previous equal window.
- `invoice collection-rate --from DATE --to DATE [--limit]` —
  billed against collected per customer, drafts apart.
- `customer payment-behaviour --from DATE --to DATE [--limit]`
  — payment method mix, lateness and unallocated money.
- `invoice tax-rate-mix --from DATE --to DATE` — subtotal, tax
  and collection by applied invoice tax rate.
- `invoice partial-profile --from DATE --to DATE` — open
  invoices by paid-share band with money at risk.
- `invoice size-bands --from DATE --to DATE` — billed invoices
  by size band with per-band collection.
- `customer credit-headroom [--limit]` — credit utilisation
  and headroom per customer, tightest first.
- `customer spend-tiers --from DATE --to DATE` — customers by
  completed charging spend, dormant base included.
- `customer session-cadence --from DATE --to DATE [--limit]` —
  active days and session pace per customer.
- `vehicle fleet-mix [--limit]` — vehicles by connector
  standard and battery band against installed plugs.
- `api-key posture --today DATE` — key estate by status, scope
  and expiry horizon, hashes never rendered.
- `firmware-campaign status-mix --today DATE` — campaign
  portfolio by lifecycle status with target outcomes.
- `firmware-campaign version-adoption [--limit]` — target
  versions by rollout success and fleet adoption.
- `site campaign-exposure [--limit]` — campaign target
  exposure, failures and remaining work per site.
- `charge-point campaign-vendor-outcomes [--limit]` —
  rollout success and open work by vendor and model.
- `firmware-campaign schedule-horizon --today DATE` —
  open campaigns bucketed by scheduled-date horizon.
- `notification channel-mix` — queued, sent and failed
  messages by channel, empty channels included.
- `notification template-outcomes [--limit]` — templates
  ranked by failures with channel spread and share.
- `customer notification-pressure [--limit]` — queued,
  failed and total messages per customer, silent included.
- `notification retry-candidates [--limit]` — failed
  customer/channel groups ranked by retry priority.
- `notification payload-coverage [--limit]` — payload
  summary presence by template and channel, text unread.
- `site status-mix` — sites, grid capacity and estate
  counts by lifecycle status, empty statuses included.
- `site country-footprint [--limit]` — sites, plugs, grid
  and online share by country, unknown named apart.
- `charge-point status-mix` — points, plugs, heartbeat
  presence and firmware spread by operating status.
- `charge-point vendor-footprint [--limit]` — estate,
  online share and plug power by vendor and model.
- `charge-point installed-cohorts [--limit]` — points by
  installation year with online and faulted shares.
- `connector status-mix` — plugs, power and known cable
  lengths by operating status, empty statuses included.
- `connector power-bands --from DATE --to DATE` —
  nameplate power bands against completed use.
- `connector cable-profile [--limit]` — cable reach,
  missing lengths and availability by standard.
- `site connector-balance [--limit]` — standard mix,
  dominance and plug power against grid per site.
- `connector outcome-mix --from DATE --to DATE [--limit]` —
  completed, cancelled, faulted and active per plug.
- `maintenance-job status-mix --today DATE` — jobs by
  lifecycle status with overdue and cost variance.
- `maintenance-job technician-outcomes --today DATE [--limit]` —
  overdue, open and completed work per technician.
- `site maintenance-burden --today DATE [--limit]` — open,
  overdue and completed jobs per site, quiet included.
- `maintenance-job fault-linkage --from DATE --to DATE` —
  scheduled jobs by linked fault severity, unlinked apart.
- `maintenance-job cost-bands --from DATE --to DATE` —
  completed jobs by actual-cost band with estimate variance.
- `session meter-power-bands --from DATE --to DATE` —
  readings by instantaneous power band, unknown apart.
- `session meter-coverage --from DATE --to DATE [--limit]` —
  readings, span and coverage status per completed session.
- `connector metering --from DATE --to DATE [--limit]` —
  readings, per-session span and power per connector.
- `session meter-hourly-profile --from DATE --to DATE` —
  readings and average power by recorded hour.
- `session reading-cadence --from DATE --to DATE` —
  consecutive-reading gaps bucketed by minutes.
- `payment method-outcomes --from DATE --to DATE` —
  completed/refunded/net cents and share per payment method.
- `payment status-mix --from DATE --to DATE` —
  payments by status with reference coverage counted, never shown.
- `customer payments --from DATE --to DATE [--limit N]` —
  net paid per customer with silent accounts listed at zero.
- `payment allocation --from DATE --to DATE` —
  completed money allocated to invoices against on-account money.
- `payment daily-profile --from DATE --to DATE` —
  net cash per received day (92-day cap) with a cumulative line.
- `vehicle standard-mix --from DATE --to DATE` —
  registered vehicles and period charging by connector standard.
- `vehicle capacity-bands --from DATE --to DATE` —
  vehicles by battery band (unknown kept apart) with period charging.
- `customer fleet --from DATE --to DATE [--limit N]` —
  vehicles, standards, battery and vehicle charging per customer.
- `vehicle utilisation --from DATE --to DATE [--limit N]` —
  per-vehicle sessions, energy and milli-cycles; plates never shown.
- `vehicle charge-capability --from DATE --to DATE` —
  vehicle max-charge bands beside installed connector power.
- `tariff fee-composition --from DATE --to DATE [--limit N]` —
  session/idle fees, tax and energy residual per tariff.
- `tariff tax-yield --from DATE --to DATE` —
  stored tax and effective permille by tariff tax rate.
- `tariff currency-mix --from DATE --to DATE` —
  sessions and amount per tariff currency, share of sessions.
- `tariff min-charge --from DATE --to DATE [--limit N]` —
  sessions sitting at each tariff's minimum charge.
- `tariff idle-yield --from DATE --to DATE [--limit N]` —
  idle dwell, billable minutes and idle fee per tariff.
- `session linkage-mix --from DATE --to DATE` —
  completed sessions by vehicle/reservation/invoice/external linkage.
- `session payer-mix --from DATE --to DATE` —
  completed sessions by customer, roaming partner or unattributed.
- `session value-bands --from DATE --to DATE` —
  completed sessions by amount band with free sessions apart.
- `load-event reason-mix --from DATE --to DATE` —
  load events, capped minutes and cap depth by reason.
- `load-event cap-depth --from DATE --to DATE` —
  caps banded by share of site grid capacity.
- `load-event weekday-profile --from DATE --to DATE` —
  load events and capped minutes by start weekday.
- `reservation hold-fee-outcomes --from DATE --to DATE` —
  hold fees and held minutes by booking outcome.
- `fault hour-profile --from DATE --to DATE` —
  fault reports by reported hour with severe/open weight.
- `reservation weekday-profile --from DATE --to DATE` —
  bookings, outcomes and hold fees by start weekday.
- `charge-point firmware-mix [--limit N]` —
  charge points, online/faulted health and connectors by firmware.
- `site grid-bands` —
  sites, grid capacity, points and connectors by capacity band.
- `customer balance-bands` —
  customers by balance against credit limit, over-limit apart.
- `api-key expiry-bands --today DATE` —
  active keys by time to expiry, past-expiry actives apart.
- `notification sent-hour-profile --from DATE --to DATE` —
  sent notifications by hour and channel, queue counted apart.
- `roaming-partner status-mix --from DATE --to DATE` —
  partners by lifecycle status with period gross/commission/net.
- `settlement due-weekday --from DATE --to DATE` —
  settlements by due weekday with open net money.
- `firmware-campaign age-profile --today DATE` —
  campaigns by scheduled age with target outcomes.
- `invoice due-weekday --from DATE --to DATE` —
  invoices and outstanding cents by due weekday.
- `session weekday-profile --from DATE --to DATE` —
  completed sessions, energy and amount by start weekday.
- `payment weekday-profile --from DATE --to DATE` —
  completed/refunded/net cash by received weekday.
- `fault weekday-profile --from DATE --to DATE` —
  fault reports by weekday with severe/open weight.
- `tariff band-masks` —
  time-of-use bands by daily/weekday/weekend/custom day mask.
- `session stop-hour-profile --from DATE --to DATE` —
  completed sessions and idle dwell by stop hour.
- `maintenance-job scheduled-weekday --from DATE --to DATE` —
  jobs, completion and cost by scheduled weekday.
- `notification sent-weekday --from DATE --to DATE` —
  sent notifications by weekday and channel, payloads never shown.
- `invoice period-lengths --from DATE --to DATE` —
  invoices by weekly/fortnightly/monthly/extended billing period.
- `settlement period-lengths --from DATE --to DATE` —
  settlements by weekly/fortnightly/monthly/extended period.
- `firmware-campaign scheduled-weekday --from DATE --to DATE` —
  firmware campaigns and target outcomes by scheduled weekday.
- `connector standard-power` —
  installed plugs by standard and slow/fast/rapid/ultra power band.
- `customer status-mix` —
  accounts by active/suspended/closed with credit exposure.
- `tariff band-starts` —
  time-of-use bands by overnight/morning/midday/evening start.
- `tariff session-fees --from DATE --to DATE` —
  tariffs by free/low/standard/premium session-fee band with use.
- `meter-reading gap-bands --from DATE --to DATE` —
  gaps between consecutive readings by frequent/regular/sparse/stale.
- `load-event durations --from DATE --to DATE` —
  load events by short/standard/long/extended window with cap weight.
- `fault source-severity --from DATE --to DATE` —
  faults by telemetry/customer/operator/inspection and severity.
- `maintenance-job estimate-accuracy --from DATE --to DATE` —
  completed jobs by under/accurate/over/no-estimate cost band.
- `payment allocation-lag --from DATE --to DATE` —
  allocated payments by early/on-time/late/very-late against due date.
- `session idle-bands --from DATE --to DATE` —
  completed sessions by none/brief/lingering/blocking idle dwell.
- `firmware-campaign target-status` —
  campaign targets by pending/updating/updated/failed/rolled-back.
- `connector standard-outcomes --from DATE --to DATE` —
  session outcomes and completion share by connector standard.
- `connector cable-fault-bands --from DATE --to DATE` —
  connectors and period faults by cable band, unknown apart.
- `site country-charging --from DATE --to DATE` —
  completed sessions, energy and revenue by site country.
- `charge-point model-faults --from DATE --to DATE` —
  faults, severe and open weight by charge point model.
- `site status-open-faults` —
  sites, points, plugs and open faults by site status.
- `connector standard-reservations --from DATE --to DATE` —
  bookings, outcomes and hold fees by connector standard.
- `charge-point heartbeat-bands --today DATE` —
  points by heartbeat age against today, never apart.
- `site grid-load-events --from DATE --to DATE` —
  load events and capped minutes by site grid band.
- `charge-point power-maintenance --from DATE --to DATE` —
  jobs, completion and estimate accuracy by point power.
- `tariff currency-sessions --from DATE --to DATE` —
  completed sessions, energy and amount by tariff currency.
- `vehicle make-sessions --from DATE --to DATE` —
  completed sessions and energy by vehicle make, no-vehicle apart.
- `connector standard-meter-power --from DATE --to DATE` —
  readings, known power and peak by connector standard.
- `reservation hold-fee-sessions --from DATE --to DATE` —
  reservations with sessions, outcomes by hold fee band.
- `tariff idle-fee-sessions --from DATE --to DATE` —
  completed sessions and idle dwell by tariff idle fee band.
- `vehicle battery-session-energy --from DATE --to DATE` —
  completed session energy by vehicle battery capacity band.
- `customer status-payments --from DATE --to DATE` —
  payment outcomes and net cash by customer status.
- `customer joined-cohort-sessions --from DATE --to DATE` —
  customers and period sessions by joined-year cohort.
- `vehicle standard-customer-status` —
  vehicles, owners and suspended owners by connector standard.
- `customer status-api-keys` —
  key counts and scopes by customer status; hashes never shown.
- `notification channel-customer-status` —
  notification outcomes by channel, suspended recipients apart.
- `customer credit-band-reservations --from DATE --to DATE` —
  bookings and outcomes by customer credit limit band.
- `invoice status-payments --from DATE --to DATE` —
  payment outcomes grouped by the status of the invoice each payment was linked to, unlinked payments apart.
- `payment method-invoice-linkage --from DATE --to DATE` —
  how often each payment method arrives linked to an invoice, with failure and amount beside it.
- `customer status-invoices --from DATE --to DATE` —
  invoice counts, totals and outstanding money split by whether the customer account is active or suspended.
- `roaming-partner status-settlements --from DATE --to DATE` —
  settlement money grouped by whether the partner is active, suspended or terminated.
- `tariff status-sessions --from DATE --to DATE` —
  charging sold on draft, active and retired tariffs, so retired-price leakage is visible.
- `customer balance-band-invoices --from DATE --to DATE` —
  invoice totals for settled customers against each balance band still owing money.
- `fault severity-maintenance --from DATE --to DATE` —
  jobs, estimate and actual cost for faults of each severity, with faults still open beside them.
- `maintenance-job technician-faults --from DATE --to DATE` —
  jobs per technician with how many came from a fault and how severe those faults were.
- `site status-load-events --from DATE --to DATE` —
  curtailment events and caps grouped by whether the site is active, in maintenance or planned.
- `firmware-campaign status-targets --from DATE --to DATE` —
  target outcomes grouped by whether the firmware campaign is draft, rolling or finished.
- `notification template-customer-status` —
  delivery outcomes per template, with how many went to suspended accounts.
- `api-key scope-customer-status` —
  key counts by widest scope held, with keys belonging to suspended accounts called out.
- `site timezone-sessions --from DATE --to DATE` —
  completed sessions by site timezone.
- `charge-point vendor-sessions --from DATE --to DATE` —
  completed sessions by charger vendor.
- `connector cable-band-sessions --from DATE --to DATE` —
  completed sessions by connector cable length band.
- `site grid-band-faults --from DATE --to DATE` —
  faults by site grid capacity band.
- `charge-point firmware-faults --from DATE --to DATE` —
  faults by charge point firmware.
- `connector status-reservations --from DATE --to DATE` —
  reservations by current connector status.
- `vehicle model-sessions --from DATE --to DATE` —
  completed sessions by vehicle model.
- `customer email-domain-notifications` —
  notifications by customer email domain.
- `api-key expiry-band-customers --today DATE` —
  api keys by expiry band as of a date.
- `vehicle charge-band-sessions --from DATE --to DATE` —
  completed sessions by vehicle charge rate band.
- `customer joined-weekday-sessions --from DATE --to DATE` —
  sessions by weekday the customer joined.
- `customer credit-band-notifications` —
  notifications by customer credit limit band.
- `meter-reading power-band-sessions --from DATE --to DATE` —
  meter readings by delivered power band.
- `session duration-band-meter-readings --from DATE --to DATE` —
  meter readings by completed session duration band.
- `connector power-band-meter-readings --from DATE --to DATE` —
  meter readings by connector nameplate power band.
- `site country-faults --from DATE --to DATE` —
  faults by site country.
- `charge-point age-band-faults --today DATE` —
  faults by charge point age band as of a date.
- `vehicle battery-band-meter-readings --from DATE --to DATE` —
  meter readings by vehicle battery size band.
- `fault source-maintenance --from DATE --to DATE` —
  maintenance raised per fault source.
- `payment reference-band-outcomes --from DATE --to DATE` —
  payment outcomes by reference completeness.
- `invoice tax-band-payments --from DATE --to DATE` —
  payments against invoices by invoice tax band.
- `roaming-partner commission-band-partners --from DATE --to DATE` —
  settlements by partner commission band.
- `firmware-campaign target-version-outcomes --from DATE --to DATE` —
  campaign target outcomes by target firmware version.
- `load-event reason-site-status --from DATE --to DATE` —
  load events by reason with site status split.
- `site city-sessions --from DATE --to DATE` —
  completed sessions by site city.
- `connector standard-faults --from DATE --to DATE` —
  connector faults by plug standard.
- `charge-point model-sessions --from DATE --to DATE` —
  completed sessions by charger model.
- `site status-reservations --from DATE --to DATE` —
  reservations by current site status.
- `load-event cap-band-sites --from DATE --to DATE` —
  load events by cap size band.
- `connector power-band-reservations --from DATE --to DATE` —
  reservations by connector power band.
- `customer vehicle-count-band-sessions --from DATE --to DATE` —
  sessions by how many vehicles the customer holds.
- `vehicle standard-sessions --from DATE --to DATE` —
  completed sessions by vehicle plug standard.
- `customer status-reservations --from DATE --to DATE` —
  reservations by customer account status.
- `customer balance-band-notifications` —
  notifications by customer balance band.
- `vehicle battery-band-customers` —
  vehicles by battery size band and owner status.
- `customer joined-year-notifications` —
  notifications by year the customer joined.
- `tariff session-fee-band-sessions --from DATE --to DATE` —
  completed sessions by tariff session fee band.
- `tariff min-charge-band-sessions --from DATE --to DATE` —
  completed sessions by tariff minimum charge band.
- `tariff idle-grace-band-sessions --from DATE --to DATE` —
  completed sessions by tariff idle grace band.
- `tariff tax-band-sessions --from DATE --to DATE` —
  completed sessions by tariff tax rate band.
- `tariff band-count-band-sessions --from DATE --to DATE` —
  sessions by how many time bands the tariff carries.
- `tariff status-bands` —
  time bands by tariff status.
- `maintenance-job status-fault-severity --from DATE --to DATE` —
  maintenance jobs by status and linked fault severity.
- `fault code-recurrence-sites --from DATE --to DATE` —
  fault recurrence by code across sites.
- `firmware-campaign scheduled-weekday-targets --from DATE --to DATE` —
  campaign targets by scheduled weekday.
- `load-event duration-band-sites --from DATE --to DATE` —
  load events by duration band with site split.
- `notification status-channel-customers` —
  notifications by status with channel and customer split.
- `api-key status-scope-customers` —
  api keys by status with scope and owner split.
- `invoice status-customer-balance --from DATE --to DATE` —
  invoices by status with customer balance split.
- `payment status-method-customers --from DATE --to DATE` —
  payments by status with method and linkage split.
- `settlement status-partner-commission --from DATE --to DATE` —
  settlements by status with partner commission spread.
- `customer credit-limit-band-payments --from DATE --to DATE` —
  payments by customer credit limit band.
- `invoice due-band-customers --today DATE` —
  invoices by due band as of a date.
- `roaming-partner currency-sessions --from DATE --to DATE` —
  roaming sessions by partner settlement currency.
- `site grid-capacity-band-sessions --from DATE --to DATE` —
  completed sessions by site grid capacity band.
- `charge-point power-band-faults --from DATE --to DATE` —
  faults by charge point power band.
- `connector standard-maintenance --from DATE --to DATE` —
  connector fault maintenance by plug standard.
- `vehicle make-customers` —
  vehicles by make with owner status split.
- `customer status-vehicles` —
  vehicles by owner account status.
- `site country-reservations --from DATE --to DATE` —
  reservations by site country.
- `session start-hour-band-customers --from DATE --to DATE` —
  completed sessions by start hour band.
- `reservation start-hour-band-outcomes --from DATE --to DATE` —
  reservation outcomes by start hour band.
- `site status-sessions --from DATE --to DATE` —
  completed sessions by site status.
- `connector status-sessions --from DATE --to DATE` —
  completed sessions by current connector status.
- `customer joined-month-sessions --from DATE --to DATE` —
  sessions by month the customer joined.
- `session energy-band-customers --from DATE --to DATE` —
  completed sessions by energy delivered band.
- `fault severity-source-matrix --from DATE --to DATE` —
  faults by severity with reporting source split.
- `maintenance-job estimate-band-outcomes --from DATE --to DATE` —
  maintenance outcomes by estimate size band.
- `firmware-campaign status-version-targets --from DATE --to DATE` —
  campaign targets by status with version spread.
- `notification template-channel-status` —
  notifications by template with channel split.
- `api-key scope-band-expiry --today DATE` —
  api keys by scope band with expiry exposure.
- `load-event reason-duration --from DATE --to DATE` —
  load events by reason with total capped duration.
- `invoice period-length-band-customers --from DATE --to DATE` —
  invoices by billing period length band.
- `payment method-customer-status --from DATE --to DATE` —
  payments by method with customer status split.
- `settlement due-band-partners --today DATE` —
  settlements by due band as of a date.
- `customer balance-band-payments --from DATE --to DATE` —
  payments by customer balance band.
- `roaming-partner status-sessions --from DATE --to DATE` —
  roaming sessions by current partner status.
- `invoice customer-credit-band --from DATE --to DATE` —
  invoices by customer credit limit band.
- `charge-point vendor-faults --from DATE --to DATE` —
  faults by charge point vendor.
- `connector cable-band-faults --from DATE --to DATE` —
  connector faults by cable length band.
- `site timezone-faults --from DATE --to DATE` —
  faults by site timezone.
- `vehicle connector-standard-customers` —
  vehicles by plug standard with owner split.
- `charge-point status-sessions --from DATE --to DATE` —
  completed sessions by current charge point status.
- `connector standard-customers --from DATE --to DATE` —
  sessions and customers by connector standard.
- `session weekday-band-customers --from DATE --to DATE` —
  completed sessions by weekday with customer spread.
- `reservation weekday-outcomes --from DATE --to DATE` —
  reservation outcomes by weekday.
- `site city-faults --from DATE --to DATE` —
  faults by site city.
- `connector power-band-customers --from DATE --to DATE` —
  sessions and customers by connector power band.
- `customer status-sessions --from DATE --to DATE` —
  completed sessions by customer account status.
- `vehicle model-customers` —
  vehicles by model with owner status split.
- `fault status-severity-sources --from DATE --to DATE` —
  faults by status with severity and source split.
- `maintenance-job technician-status-faults --from DATE --to DATE` —
  maintenance jobs by technician and status.
- `firmware-campaign target-status-versions --from DATE --to DATE` —
  campaign targets by status with version spread.
- `notification channel-status-customers` —
  notifications by channel with status and owner split.
- `customer status-api-key-scopes` —
  api keys by owner status with scope split.
- `load-event site-status-reason --from DATE --to DATE` —
  load events by site status with reason split.
- `session tariff-currency-customers --from DATE --to DATE` —
  completed sessions by tariff currency and customers.
- `reservation connector-standard-customers --from DATE --to DATE` —
  reservations by connector standard and customers.
- `fault connector-standard-sites --from DATE --to DATE` —
  connector faults by standard across sites.
- `invoice status-due-customers --from DATE --to DATE` —
  invoices by status with tax and customer split.
- `payment customer-credit-band-status --from DATE --to DATE` —
  payments by customer credit band and status.
- `firmware-campaign target-charge-point-status` —
  campaign targets by charge point status.
- `load-event reason-site-country --from DATE --to DATE` —
  load events by reason across site countries.
- `notification customer-credit-band` —
  notifications by customer credit limit band.
- `api-key customer-balance-band` —
  api keys by owner balance band.
- `vehicle customer-credit-band` —
  vehicles by owner credit limit band.

## Subscriptions and loyalty

- `subscription-plan define --code --name --monthly-fee-cents
  --included-energy-mwh --overage-rate-cents-per-kwh
  [--discount-bps] [--rollover-months]` — a draft plan; `activate ID`
  opens it, `retire ID` refuses while enrolments are live.
- `customer-subscription subscribe --customer-id --plan-id --starts-on
  [--trial-days]` — one live enrolment per customer; the first fee
  charges immediately unless trialling.
- `customer-subscription pause|resume ID --on DATE` — pausing stops
  the period clock; resuming extends the period by the paused span.
- `customer-subscription cancel ID [--at-period-end true|false]`,
  `renew-due --today DATE` — convert ended trials, roll due periods
  (charging each elapsed month), end flagged cancellations.
- `customer-subscription record-usage ID --energy-mwh --on DATE` —
  book energy against the included allowance; only the slice beyond
  it is priced at the discounted overage rate.
- `customer-subscription report --today DATE` — statuses, monthly
  recurring fees (active only), paused fees at risk, allowance use.
- `points-entry award|redeem|adjust --customer-id ... --reason --on
  DATE`, `expire-due --today DATE`, `customer loyalty ID --today
  DATE` — dated point buckets spent oldest-expiry first; tiers come
  from lifetime earnings, so spending never demotes a driver.

## Consent and privacy requests

- `consent-record grant|withdraw --customer-id --purpose --source
  [--at] [--expires-at]` — one live answer per purpose; a fresh
  grant supersedes the old, withdrawal is stamped.
- `consent-record status --customer-id --purpose [--at]`,
  `overview [--at]` — expiry is judged at read time, so a lapsed
  grant never reads as granted while awaiting a sweep.
- `privacy-request open --customer-id --kind [--at]` — a
  data-subject request on a thirty-day clock; a duplicate open
  request of the same kind refuses.
- `privacy-request request-identity|verify-identity ID [--method]`
  — identity proof gates the work.
- `privacy-request extend ID --reason --today` — once, sixty
  days, only before the deadline lapses.
- `privacy-request complete ID --summary [--export-reference]`,
  `reject ID --reason` — erasure anonymises the customer in the
  same transaction and refuses an open balance or live
  subscription; access/portability must name their export.
- `privacy-request overdue --today`, `report --from --to`,
  `customer privacy-summary ID` — clock pressure, period
  timeliness, and everything held about one customer.

## Commissioning and acceptance

- `commissioning-project open --site-id --contractor --planned-on
  [--charge-point-id]` — acceptance scope; one open project per
  site/charge-point scope.
- `commissioning-project schedule-check ID --kind`,
  `commissioning-check record ID --result --checker [--measured-value
  --notes]` — attempts stay on record; a recheck follows a failure,
  and only network/signage evidence may be waived, with justification.
- `commissioning-project readiness ID` — latest attempt per kind,
  missing/failed/pending required evidence named.
- `commissioning-project accept ID --on DATE` — refuses until every
  required kind passes; brings the site live in the same transaction.
- `commissioning-project block|unblock|reject ID [--reason]`,
  `overdue --today [--grace-days]`, `report --from --to`,
  `site commissioning-history ID` — blockers, lateness against plan,
  and first-time pass rate.

## Procurement

- `purchase-order draft --supplier --order-number --ordered-on
  [--expected-on --site-id --currency]`, `add-line ID --sku
  --description --quantity --unit-price-cents` — draft orders;
  lines reprice the total, duplicate skus refuse.
- `purchase-order approve ID --approver` — empty orders refuse;
  above 500,000 cents the approver must differ from the actor.
  `send ID` opens receiving; `cancel ID --reason` only before
  anything arrives.
- `purchase-order-line receive ID --accepted-quantity --received-on
  --receiver --delivery-note [--rejected-quantity
  --rejection-reason]` — over-receipt refuses, damaged units are
  split out, and the order status follows the lines.
- `purchase-order summary ID`, `match ID --invoice-amount-cents
  --invoice-reference` — received value, fill rate, and the
  three-way verdict against accepted goods.
- `purchase-order overdue --today`, `report --from --to` —
  late deliveries with outstanding value, supplier spend and
  rejection rate.

## Energy supply contracts

- `supply-contract draft --site-id --supplier --contract-number
  --starts-on --ends-on --unit-rate-cents-per-kwh
  --standing-charge-cents-per-day --contracted-capacity-kw
  [--indexation-cap-bps --notice-days]`, `activate ID` — activation
  refuses a second live contract supplying the same site then.
- `supply-contract record-bill ID --bill-reference --period-start
  --period-end --metered-energy-mwh --billed-energy-mwh
  --billed-amount-cents` — expected amount recomputed from terms;
  overlapping bill periods refuse.
- `supply-bill verify ID` — variance inside the greater of 100
  cents or 0.5% verifies; outside, the bill disputes itself with
  the reason. `pay ID --paid-on` only pays verified bills;
  `resolve-dispute ID --outcome corrected|accepted` records the fix.
- `supply-contract index ID --index-change-bps --effective-on` —
  rises capped by contract, falls in full, backdating refused.
- `supply-contract terminate ID --effective-on --today
  [--for-breach]`, `expire-due --today`, `expiring --today`,
  `supply-bill report --from --to` — notice discipline, expiry
  sweep, and billed-versus-expected variance by supplier.

## Pricing experiments

- `pricing-experiment draft --name --hypothesis
  --treatment-discount-bps --allocation-permille --starts-on
  --ends-on [--tariff-id]` — hypothesis stated before results exist;
  allocation must leave both variants populated.
- `pricing-experiment start|pause|resume ID [--today]` — assignment
  only while running and inside the window.
- `pricing-experiment assign ID --customer-id --on` — deterministic
  hash bucket per customer; re-assigning returns the existing
  variant instead of re-rolling. `variant ID --customer-id` answers
  the discount that driver should see right now.
- `pricing-experiment results ID` — revenue per assigned driver by
  variant, lift in permille, declared versus actual allocation, and
  sample-size warnings named rather than hidden.
- `pricing-experiment conclude ID --decision adopt|reject|
  inconclusive --summary --on`, `report --from --to` — the decision
  is stored with the results it rests on.

## Stored payment methods and billing runs

- `payment-method-record register --customer-id --kind --last4
  --token-reference --on [--brand --expiry-month --expiry-year
  --make-default]` — token plus last four digits only, never a card
  number; expired methods refuse storage. `set-default ID`,
  `revoke ID` (promotes the next active default), `expiring --today`.
- `billing-run draft --period-start --period-end` — snapshots
  invoices due in the period plus arrears, binding each customer's
  default method; no-method invoices are skipped visibly.
  `start ID` opens collection.
- `billing-run-item attempt ID --outcome success|failure --on
  [--failure-reason]` — success pays through the ordinary payment
  path in the same transaction; failure climbs a 1/3/7-day retry
  ladder then exhausts; settled-elsewhere invoices skip, and a
  success against a revoked or expired method refuses.
- `billing-run-item due-retries --today`, `billing-run summary ID`,
  `report --from --to` — ladder pressure, collection rate by value,
  and failure reasons across runs.

## Technicians

Field technicians carry dated certifications; a shift that
requires one refuses scheduling when no valid certificate
covers the window. Rosters report lead coverage per site-day.

- `voltline technician register --name NAME --employee-code CODE [--base-site-id ID]`
- `voltline technician set-status ID --status active|on_leave|left`
- `voltline technician add-certification ID --kind KIND --issued-on DATE --expires-on DATE --issuer NAME --certificate-reference REF`
- `voltline technician-certification revoke ID --reason TEXT`
- `voltline technician-certification expiring DATE [--within-days N]`
- `voltline shift-assignment schedule --technician-id ID --site-id ID --role lead|technician|apprentice --starts-at TS --ends-at TS [--required-certification KIND]`
- `voltline shift-assignment complete|cancel|no-show ID`
- `voltline site roster ID --from DATE --to DATE`
- `voltline technician summary ID --today DATE`
- `voltline shift-assignment coverage-report --from DATE --to DATE`

## Site leases

The ground under a site: rent schedules generated at
activation, reviews repricing future instalments only, and
break notice checked against its deadline arithmetically.

- `voltline site-lease draft --site-id ID --landlord NAME --lease-reference REF --starts-on DATE --ends-on DATE --rent-cents N --rent-frequency monthly|quarterly|annual [--break-on DATE] [--notice-days N]`
- `voltline site-lease activate ID`
- `voltline site-lease review-rent ID --kind index|market|fixed_uplift --effective-on DATE --new-rent-cents N --basis TEXT`
- `voltline lease-payment pay ID --paid-on DATE --payment-reference REF`
- `voltline lease-payment waive ID --reason TEXT`
- `voltline lease-payment sweep-late DATE`
- `voltline site-lease serve-notice ID --served-on DATE [--use-break true]`
- `voltline site-lease end ID --ended-on DATE --reason TEXT`
- `voltline site-lease summary ID --today DATE`
- `voltline site-lease report --from DATE --to DATE`

## Referrals

Codes pay both sides only after the referred driver
completes qualifying sessions inside the window; first
attribution wins and self-referral refuses.

- `voltline referral-code issue --customer-id ID --code CODE --referrer-reward-cents N --referee-reward-cents N [--qualifying-sessions N] [--window-days N]`
- `voltline referral-code set-status ID --status active|paused|retired`
- `voltline referral redeem --code CODE --referee-id ID --on DATE`
- `voltline referral check-qualification ID --today DATE`
- `voltline referral pay-rewards ID --on DATE`
- `voltline referral reject ID --reason TEXT`
- `voltline referral expire-sweep DATE`
- `voltline customer referrals ID`
- `voltline referral report --from DATE --to DATE`

## Safety incidents

Severity sets the regulator notification clock; an incident
closes only when every corrective action is verified by
someone other than its owner.

- `voltline safety-incident log --site-id ID --kind KIND --severity minor|moderate|major|critical --occurred-at TS --description TEXT --reported-by NAME`
- `voltline safety-incident notify-regulator ID [--at TS]`
- `voltline safety-incident investigate ID --investigator NAME`
- `voltline safety-incident root-cause ID --root-cause TEXT`
- `voltline safety-incident add-action ID --action TEXT --owner NAME --due-on DATE`
- `voltline corrective-action complete ID --done-on DATE --evidence TEXT`
- `voltline corrective-action verify ID --verified-by NAME --verified-on DATE`
- `voltline corrective-action sweep-overdue DATE`
- `voltline safety-incident close ID --closed-on DATE`
- `voltline safety-incident summary ID --today DATE`
- `voltline safety-incident report --from DATE --to DATE`

## Capacity expansion

Capital projects adding chargers: milestone gates complete
in order, spend follows commitment follows budget, and site
grid capacity rises only at completion.

- `voltline expansion-project propose --site-id ID --name NAME --additional-charge-points N --additional-capacity-kw N --budget-cents N --target-on DATE --business-case TEXT`
- `voltline expansion-project approve ID --approved-by NAME --approved-on DATE`
- `voltline expansion-project add-milestone ID --kind KIND --due-on DATE --owner NAME`
- `voltline expansion-milestone complete ID --done-on DATE`
- `voltline expansion-milestone block ID --reason TEXT`
- `voltline expansion-project set-budget-line ID --category CATEGORY --budgeted-cents N`
- `voltline expansion-project commit-spend ID --category CATEGORY --amount-cents N`
- `voltline expansion-project record-spend ID --category CATEGORY --amount-cents N`
- `voltline expansion-project complete ID --completed-on DATE`
- `voltline expansion-project cancel ID --reason TEXT`
- `voltline expansion-project summary ID --today DATE`
- `voltline expansion-project report --from DATE --to DATE`

## Insurance

Policies split premiums into exact instalments, lapse when
two fall overdue, and claims settle within remaining cover
after the excess.

- `voltline insurance-policy quote --insurer NAME --policy-number REF --cover-kind KIND --starts-on DATE --ends-on DATE --sum-insured-cents N --annual-premium-cents N [--excess-cents N]`
- `voltline insurance-policy activate ID [--instalments N]`
- `voltline premium-instalment pay ID --paid-on DATE --payment-reference REF`
- `voltline premium-instalment sweep DATE`
- `voltline insurance-policy reinstate ID`
- `voltline insurance-policy report-claim ID --incident-on DATE --reported-on DATE --description TEXT --claimed-cents N`
- `voltline insurance-claim assess ID --assessor NAME --approved-cents N`
- `voltline insurance-claim settle ID --settled-on DATE`
- `voltline insurance-claim reject ID --reason TEXT`
- `voltline insurance-policy expire-sweep DATE`
- `voltline insurance-policy renewals-due DATE [--within-days N]`
- `voltline insurance-claim report --from DATE --to DATE`

## Connectivity

Remote commands are queued, dispatched to online units and
acknowledged inside a timeout window; outages open when a
heartbeat goes stale and close with a cause; configuration
values are pending until the charger confirms them.

- `voltline remote-command queue --charge-point-id ID --kind KIND [--connector-id ID] [--timeout-seconds N] [--at TS]`
- `voltline remote-command dispatch ID [--at TS]`
- `voltline remote-command acknowledge ID --accepted true|false [--detail TEXT] [--at TS]`
- `voltline remote-command cancel ID --reason TEXT`
- `voltline remote-command timeout-sweep [--at TS]`
- `voltline connectivity-outage detect [--stale-minutes N] [--at TS]`
- `voltline connectivity-outage escalate ID [--at TS]`
- `voltline charge-point restore-connectivity ID [--cause CAUSE] [--at TS]`
- `voltline charger-configuration set --charge-point-id ID --config-key KEY --value VALUE [--at TS]`
- `voltline charger-configuration confirm ID --accepted true|false [--reason TEXT] [--at TS]`
- `voltline charge-point configuration ID`
- `voltline connectivity-outage open [--min-minutes N] [--at TS]`
- `voltline remote-command report --from DATE --to DATE`

## Calibration

Meter calibrations evidence low, middle and high load points
inside tolerance before a certificate issues to the next due
date; missed schedules and expired certificates sweep daily.

- `voltline meter-calibration schedule --charge-point-id ID --scheduled-on DATE [--tolerance-bps N] [--interval-months N]`
- `voltline meter-calibration start ID [--technician NAME]`
- `voltline meter-calibration record-reading ID --load-percent N --reference-mwh N --indicated-mwh N`
- `voltline meter-calibration complete ID --performed-on DATE`
- `voltline meter-calibration issue-certificate ID --certificate-number REF --issuer NAME --issued-on DATE`
- `voltline calibration-certificate revoke ID --reason TEXT`
- `voltline meter-calibration cancel ID --reason TEXT`
- `voltline meter-calibration sweep --today DATE`
- `voltline charge-point calibration-status ID --today DATE`
- `voltline meter-calibration due --today DATE [--within-days N]`
- `voltline meter-calibration report --from DATE --to DATE`

## Site hosts

Hosts earn a basis-point share of completed-session takings
with a prorated monthly floor; statements issue on payment
terms and settle through part-payouts that never overpay.

- `voltline host-agreement draft --site-id ID --host-name NAME --revenue-share-bps N --starts-on DATE --ends-on DATE [--minimum-monthly-cents N]`
- `voltline host-agreement activate ID`
- `voltline host-agreement suspend ID --reason TEXT`
- `voltline host-agreement end ID --ended-on DATE --reason TEXT`
- `voltline host-agreement generate-statement ID --period-start DATE --period-end DATE`
- `voltline host-statement issue ID`
- `voltline host-statement dispute ID --reason TEXT`
- `voltline host-statement resolve-dispute ID`
- `voltline host-statement pay ID --amount-cents N --paid-on DATE --method METHOD [--reference REF]`
- `voltline host-payout reverse ID --reason TEXT`
- `voltline host-agreement summary ID --today DATE`
- `voltline host-statement due --today DATE [--within-days N]`
- `voltline host-statement report --from DATE --to DATE`
