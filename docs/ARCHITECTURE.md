# Architecture

Voltline is a layered Python CLI over a single SQLite database. The
layers, and the one direction dependencies flow:

```text
cli / cli_entities / cli_ops / cli_finance / cli_platform   (parse, format)
        |
domain/  charging, pricing, reservations, faults, loadmgmt, network,
         roaming, invoicing, accounts, campaigns, reports*
        |
queries (reads)        store (connections, transactions, audited writes)
        |                       |
schema (DDL, identifier barrier)   validation (spec-driven)
        \                       /
         specs_*  ->  specs registry  ->  spec (Field/Entity types)
```

## Specs are the one home for record shape

Each of the 336 entities is declared once as an `Entity` of `Field`s
(kind, required, default, choices, bounds, references, hidden,
protected, unique, indexed). Everything else derives from that
declaration: SQLite DDL with database-level foreign keys and CHECK
constraints, input validation, generated CLI flags, the JSON transfer
schema, rendering (hidden fields never render) and import rules
(protected operation-owned fields are refused). Adding a field means
editing one spec.

Two field flags carry the security model:

- **protected** — operation-owned (session amounts, balances, settlement
  totals). Callers and imports may not set them; only domain code
  writing with `allow_protected=True` may.
- **hidden** — additionally never rendered, exported or audited. Only
  the API-key hash is hidden, and writing it needs a separate
  `allow_hidden=True` that only key issuance passes.

## Transactions and concurrency

Every multi-row write runs in one `BEGIN IMMEDIATE` transaction
(`store.transaction`); nested calls join the outer transaction.
Check-then-write rules (reservation overlap, load cap, credit limit,
invoice session claiming) re-read inside the write lock, so concurrent
writers serialise and exactly one wins. The audit row for each mutation
is written in the same transaction as the change, with a required
non-blank actor.

`PRAGMA foreign_keys = ON` is set on every connection from the start;
deleting a still-referenced record is refused by the database and
reported as a typed conflict.

## SQL discipline

Values are always bound parameters. Identifiers cannot be bound, so
they pass through `schema.ident`, which accepts only names declared in
the specs or a small system-table allowlist — the single barrier
between caller input and SQL syntax. Reports are grouped SQL queries,
not Python loops over rows; reference checks are batched per table.
LIKE searches escape wildcards.

## Exact arithmetic

Money is integer cents, energy integer milli-watt-hours, power integer
kW (milli-kW for meter samples), percentages basis points. Pricing,
commission, tax, curtailment splits and averages are exact integer
ratios rounded half-up; `Decimal` appears only at parsing boundaries,
where fractional cents are refused. No float touches a price.

## Errors and exit codes

Domain code raises typed errors with stable codes (`load_cap`,
`reservation_conflict`, `overpayment`, ...). The CLI maps them once:
exit 1 for negative/partial answers, 2 for unusable input or
environment, 0 for answered. Unexpected exceptions are captured to
Sentry when configured and reported as `internal_error` exit 2, never
as a traceback (unless `VOLTLINE_DEBUG=1`).

## Observability

structlog renders JSON logs with `--log-json`; prometheus-client owns
the registry behind `voltline metrics` (entity row gauges, active
sessions, open faults, database size, command counters); sentry-sdk
initialises only when `SENTRY_DSN` is set. `healthcheck` verifies
integrity, foreign keys and schema version, and reports degraded state
(stale sessions, critical faults, overdue invoices) as exit 1.

## What Voltline is not

It is the operations system of record for a charge-point network —
sites, connectors, sessions, tariffs, roaming and settlement. It does
not speak OCPP to hardware (heartbeats and meter readings are recorded
through the CLI/API surface an integration would call), does not send
notifications (outcomes are recorded), and does not process card
payments (payments are recorded and allocated). Those boundaries are
deliberate and stated wherever the surface implies otherwise.
