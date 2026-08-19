# Changelog

All notable changes to Voltline are documented here. The format follows
Keep a Changelog; versions follow Semantic Versioning.

## [1.0.2] - 2024-12-27

### Fixed

- Fault opening and invoice generation/voiding move sessions
  set-wise instead of one update per row.
- DDL string literals (enum choices, string defaults) pass one
  quoting barrier that refuses control characters.

## [1.0.1] - 2024-12-27

### Fixed

- Restore aborts with a typed error when probing the destination
  fails for any reason, instead of replacing it anyway.
- Bulk-update audit rows record after-images read back inside the
  transaction, not synthesised merges.
- Reservation and load-event sweeps apply set-wise in one update
  per target status instead of one update per row.

## [1.0.0] - 2024-12-27

### Changed

- Conversion round: 100 of the 132 operational families now run on
  the shared register/event/report engine in `domain/family.py`
  (typed wrappers kept, outputs unchanged), shared CLI argument
  shapes are declared once in `cli_common.py`, and operational CLI
  tests seed through shared `conftest` helpers with deeper outcome
  and refusal-code assertions. The duplication gate remains red
  against ceilings of 5.34% filtered / extra 668 (repeated blocks
  0): currently 9.81% / extra 4019. (The 12.48% / extra 3277 figures in the 0.6.0
  entry are that release's historical measurement, not the current
  state.) Ceilings were not raised; the gate is reported red, not
  adjusted.

### Fixed

- `api-key verify` reads the secret from the `VOLTLINE_API_KEY`
  environment variable only; the positional argv form, which leaked
  the secret into process listings and shell history, is refused.

## [0.7.0] - 2024-12-26

### Added

- Charger connectivity (remote commands, outages, managed
  configuration), meter calibration with certificates, site-host
  revenue share, tax jurisdictions/rates/filings, carbon factors
  and offset retirements, vehicle-to-grid enrolment and dispatch,
  webhook subscriptions and deliveries, fraud cases/signals/holds,
  home installation surveys/quotes/visits, workplace charging
  schemes and allowances, vouchers, payment terminals and
  settlement, internal audits, fixed assets and depreciation,
  grant programmes/claims/tranches, vulnerability and patch
  tracking, site upkeep, battery passports, identity verification,
  and procurement tenders with weighted bid scoring. Each family
  is entity specs plus lifecycle operations with typed refusals,
  reports and CLI verbs through the shared verb tables.

### Fixed

- Queue waiting entries and free connectors load in one query
  each instead of one load per row.
- Procurement orders without a site no longer fail on the
  optional site reference.

## [0.6.0] - 2024-12-26

### Added

- Subscriptions and loyalty points, consent and privacy
  requests, site commissioning, procurement, energy supply
  contracts with bill checking, pricing experiments, stored
  payment methods with billing runs, technicians with
  certifications and shift rostering, site leases, customer
  referrals, safety incidents with corrective actions,
  capacity expansion projects, and insurance policies,
  premiums and claims. Each family is entity specs plus
  lifecycle operations with typed refusals, reports and CLI
  verbs through the shared verb tables.

### Fixed

- Month split reports seed the months of the requested period.
  They previously seeded a fixed November–December 2026 label
  set, so a period outside those months reported the wrong
  months or failed on data outside the set. Month spans over
  ten years are refused with `bad_period`.
- Schema migration adds spec columns an older table lacks
  (backfilling the spec default) before restamping the schema
  version, instead of stamping over the missing column.

### Changed

- All 172 split reports are declarations over one runner in
  `domain/split.py`: entity, grouping and measures as data, SQL
  built only from spec-validated identifiers with every value
  bound. The repeated hand-written SQL, generated table aliases
  and templated docstrings are deleted; no command or report
  output changed. The duplication gate remains red against
  ceilings of 5.34% filtered / extra 668 (repeated blocks 0):
  10.90% / extra 2374 after the split conversion, rising to
  12.48% / extra 3277 as the new operational families landed
  faster than conversion offset them. Ceilings were not
  raised; the gate is reported red, not adjusted.

## [0.5.0] - 2024-12-25

### Changed

- Conversion round: cross-report rows, derived shares and totals run
  through one shared runner in `domain/common.py`; report tests seed
  and assert through shared `conftest` helpers and fixtures; CLI
  argument shapes shared across verbs are declared once in
  `cli_common.py`; the analysis CLI split into `cli_cross` and
  `cli_analysis` under the module-size cap. No command, field or
  report output changed.
- The duplication gate remains red, improved from 8.68% filtered /
  extra 1614 at 0.4.0 to 7.09% / extra 1091 against ratcheted
  ceilings of 5.34% / 668 (repeated blocks 0). Ceilings were not
  raised; the remaining extra is diffuse count-2 lines, and depth
  resumes under a marginal-duplication discipline with conversion
  batches interleaved.

## [0.4.0] - 2024-12-25

### Added

- Cross-entity analysis reports joining demand, billing, assets,
  people, energy, risk, grid, fleet, tariffs, service, money,
  hardware, usage and support: sessions, reservations, faults,
  invoices, payments, settlements, campaigns, notifications, API
  keys, vehicles, sites, connectors and load events each split by a
  second entity's status, band or label, with seeded zero rows,
  permille shares, milli-averages and report totals. Leaf commands
  now total 544.

### Changed

- Band, weekday and hour report rows are seeded from one shared
  builder in `domain/common.py`; undeclared or duplicate source
  labels refuse with typed errors instead of dropping silently.
- The duplication gate is red at this release (8.65% filtered,
  extra 1607 against ratcheted ceilings of 5.34% and 668, repeated
  blocks 0). Ceilings were not raised; a conversion round follows
  before further depth.

### Fixed

- Restore refuses a destination held by a live connection
  (`restore_destination_busy`) instead of replacing the file
  underneath it.
- Three analysis verbs registered under unregistered groups
  (`roaming`, `maintenance`, `campaign`) broke parser construction
  for every CLI path; they now live under `roaming-partner`,
  `maintenance-job` and `firmware-campaign`.

## [0.3.0] - 2024-12-25

### Added

- Analysis reports by operating area: session power, idle and stop-hour
  shape; connector power bands, standard outcomes and booking density;
  fault source/severity matrix, repair bands and weekday profile;
  maintenance estimate accuracy, cost bands and scheduled weekday;
  payment allocation lag and weekday profile; invoice and settlement
  due-weekday and period-length bands; tariff session-fee bands, band
  starts and band day-masks; customer status mix and balance bands;
  API-key expiry bands; notification sent-hour and sent-weekday
  profiles; roaming partner status mix; firmware campaign age profile,
  scheduled weekday and target status mix; load-event durations and
  weekday profile; meter-reading gap bands; site grid bands and
  connector standard/power matrix. Band and weekday reports seed every
  label at zero so an empty band reads as zero, not as missing.

### Changed

- Duplication ceilings ratcheted down to the measured level
  (5.34% filtered, 0 repeated blocks, 668 extra) and the coverage
  floor aligned at 97 across pyproject, Makefile and CI.
- Shared helpers for weekday order, typed aggregate rows, report
  totals, counters and permille shares; site load snapshot and
  transfer object schema each have one home.

### Fixed

- A missing database directory is a typed `environment_error` at
  exit 2 instead of a traceback; a corrupt database is refused
  instead of being treated as fresh and initialised over.
- Report durations round to the nearest minute instead of
  truncating fractional minutes, across every duration report.
- Campaign reports register under `firmware-campaign`; the guard
  test matches debug markers on word boundaries so names such as
  `footprint(` no longer read as `print(`.

## [0.2.0] - 2024-12-25

### Added

- Insight and quality reports across sessions, pricing, reservations,
  roaming, invoicing, faults, load, network assets, accounts, campaigns,
  audit, finance, platform data, charging and operations, including
  completion funnels, external-id and delivery audits, backlog burn-down,
  settlement readiness, partner growth and tariff catalogue audit.
- Exact scenario calculators for tariff changes, break-even, elasticity,
  idle fees, minimum charges, commissions and credit limits, each stating
  its basis and what it does not model.

### Changed

- CLI insight verbs are declared in one table; domain writes use keyword
  values with protected fields confined to the domain layer; entity specs
  share declaration helpers; share calculations share one permille helper.

### Fixed

- Curtailment allocation sums to the required reduction; transfer export
  pages through every record instead of truncating; database initialisation
  no longer takes a write lock on every invocation; import row failures are
  typed; restore closes the live connection before replacing the database;
  metrics are database-derived gauges with no per-process counter; API key
  secrets are read from stdin in the documented form and key prefixes carry
  no secret material.

## [0.1.0] - 2024-12-25

### Added

- Entity record commands for sites, charge points, connectors, customers,
  vehicles, tariffs and tariff bands, charging sessions, meter readings,
  reservations, roaming partners, faults, maintenance jobs, settlements,
  invoices, payments, API keys, load events, notifications and firmware
  campaigns with targets.
- Session start/stop with exact integer pricing: time-of-use bands, idle
  fees after a grace period, session fees, minimum charge and tax.
- Reservation booking with overlap conflicts, check-in, cancellation,
  expiry and no-show sweeps.
- Fault workflow with severity-driven charge-point and connector status
  propagation; maintenance scheduling and completion.
- Roaming authorisation and periodic settlement with commission;
  customer invoicing from completed sessions and payment allocation.
- Load management: site load status against grid and event caps, and
  exact curtailment plans across active sessions.
- Hashed API keys shown once, verified in constant time, revocable and
  expirable; hidden fields are never rendered, exported or audited.
- Audit trail for every mutation with a required actor, written in the
  same transaction as the change.
- JSON export/import validated against a schema derived from the entity
  specs; import refuses operation-owned and hidden fields.
- Backup and restore with integrity verification and `0600` files on
  POSIX systems.
- Healthcheck, Prometheus metrics exposition, structured JSON logging
  via structlog, and Sentry error tracking when `SENTRY_DSN` is set.
- Reports: revenue by site and tariff, energy by site, connector status,
  fault mean-time-to-resolve, top customers, roaming summary, overdue
  invoices, maintenance due and session statistics.
