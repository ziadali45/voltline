# Changelog

All notable changes to Voltline are documented here. The format follows
Keep a Changelog; versions follow Semantic Versioning.

## [Unreleased]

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
