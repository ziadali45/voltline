# Changelog

All notable changes to Voltline are documented here. The format follows
Keep a Changelog; versions follow Semantic Versioning.

## [Unreleased]

## [0.2.0] - 2026-12-25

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

## [0.1.0] - 2026-12-25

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
