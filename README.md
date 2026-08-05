# Voltline

Voltline is an EV charging network operations CLI for operators who run
charging sites, charge points and connectors, sell energy under tariffs,
roam with partner networks, and need fault handling, reservations, load
management, invoicing and settlement in one auditable local tool.

State lives in a single SQLite database created with `0600` permissions on
POSIX systems. Every mutation requires an actor and is written to an audit
trail in the same transaction. Money is integer cents; energy is integer
milli-watt-hours; rates and taxes are exact integer arithmetic. No float
ever touches a price.

## Install

```bash
uv sync --locked
uv run voltline --help
```

Python 3.10 or newer is required. Runtime dependencies are `structlog`
(structured logging), `prometheus-client` (metrics exposition),
`sentry-sdk` (error tracking, active only when `SENTRY_DSN` is set) and
`jsonschema` (transfer-file validation).

## Quick start

```bash
voltline --db network.db init
voltline --db network.db --actor ops site create \
  --name "Harbour Yard" --code HARBOUR --grid-capacity-kw 400 --status active
voltline --db network.db --actor ops charge-point create \
  --site-id 1 --serial CP-001 --max-power-kw 150 --status online
voltline --db network.db --actor ops connector create \
  --charge-point-id 1 --label A --standard ccs --max-power-kw 150
voltline --db network.db --actor ops tariff create \
  --name Standard --energy-rate-cents-per-kwh 45 --session-fee-cents 50 \
  --status active
voltline --db network.db --actor ops customer create \
  --name "Ada Driver" --email ada@example.com --credit-limit-cents 10000
voltline --db network.db --actor ops session start \
  --connector-id 1 --customer-id 1 --tariff-id 1 --start-meter-mwh 1000000
voltline --db network.db --actor ops session stop 1 \
  --end-meter-mwh 21000000 --idle-minutes 5
voltline --db network.db report revenue-by-site
voltline --db network.db healthcheck
```

Add `--json` before the subcommand for machine-readable output on every
command. Exit codes are part of the contract: `0` answered, `1` a
negative or partial answer (not found, conflict, failed verification,
degraded health), `2` unusable input or environment (validation errors,
missing actor, unreadable files).

## What it covers

- **Network**: sites, charge points, connectors, firmware campaigns.
- **Charging**: sessions with meter readings, time-of-use tariff bands,
  idle fees, minimum charges and tax, all priced exactly.
- **Customers**: accounts with credit limits and balances, vehicles,
  invoices, payments, notifications, hashed API keys.
- **Reservations**: conflict-checked connector bookings with check-in,
  expiry and no-show handling.
- **Roaming**: partner agreements, authorised roaming sessions, periodic
  settlement with commission.
- **Operations**: faults with severity-driven status propagation,
  maintenance jobs, load events with curtailment plans.
- **Platform**: audit trail, JSON export/import validated against a
  schema derived from the entity specs, backup/restore, healthcheck,
  Prometheus metrics, structured logs.

Voltline manages 350 entity types through 3451 leaf commands: generated
record commands (create, list, show, update, delete per entity, with
operational records refusing generic writes) plus the operational verbs
described in [docs/COMMANDS.md](docs/COMMANDS.md). Both counts are pinned
by tests against the live parser and registry.

## Configuration

Every setting has a flag and, where it makes sense, an environment
default. See [.env.example](.env.example) for the annotated list.

| Variable | Default | Meaning |
| --- | --- | --- |
| `VOLTLINE_DB` | `voltline.db` | SQLite database path (`--db`) |
| `VOLTLINE_ACTOR` | unset | Audit actor for mutations (`--actor`) |
| `VOLTLINE_LOG_JSON` | unset | `1` renders structured logs as JSON |
| `VOLTLINE_DEBUG` | unset | `1` re-raises unexpected errors |
| `VOLTLINE_API_KEY` | unset | Secret for `api-key verify` (never argv) |
| `SENTRY_DSN` | unset | Enables Sentry error tracking when set |

Mutations refuse to run without an actor: the audit trail records who
changed what, in the same transaction as the change itself. The actor
is attribution, not authentication — see [SECURITY.md](SECURITY.md) for
the honest limits of that model and the file-permission guarantees.

## Concepts worth knowing

- **Exact pricing.** A session is priced once, at stop time, from the
  tariff band covering its start minute: energy, session fee, idle fee
  after the grace period, minimum charge, then tax. Every step is
  integer cents with half-up rounding at defined points, so a price can
  be recomputed by hand from the stored inputs.
- **Protected fields.** Amounts, balances, totals and timestamps that
  operations own cannot be written through generic record commands or
  JSON import; only the domain verbs that compute them may set them.
- **Hidden fields.** API keys are stored as SHA-256 hashes. The secret
  is shown once at issue time and never rendered, exported or audited.
- **One transaction per operation.** Multi-row writes (stopping a
  session, generating an invoice, importing a file) commit or roll
  back as a unit, under `BEGIN IMMEDIATE` so concurrent writers
  serialise instead of interleaving.
- **Operational families.** Beyond the charging core, the estate is
  run through operational families (access credentials, calibration,
  decommissioning, rental, signage and many more), each a small set of
  typed verbs over its own records. Most families share one
  register/event/report engine: the transaction boundary, parent load,
  child insert, status guard and grouped period arithmetic live in a
  single module, while each family keeps its own signatures, choice
  sets, refusal wording and stable error codes. A new family is a spec
  module, an operations module of typed verbs, and its CLI verbs; the
  record shape, validation and transfer schema derive from the spec.
- **No silent correction.** Invalid input, overlapping tariff bands,
  overpayment, double billing and similar states fail loudly with a
  typed error, a stable machine-readable code and exit code `1` or `2`.

## Docker

```bash
docker build -t voltline .
docker run --rm -v voltline-data:/data voltline init
docker run --rm -v voltline-data:/data voltline --actor ops site list
```

Or with Compose, which wires the same volume and environment:
`docker compose run --rm voltline healthcheck`. The image runs as a
non-root user, installs locked dependencies only, and health-checks
itself with `voltline healthcheck`.

## Troubleshooting

- **`missing_actor` (exit 2)** — pass `--actor NAME` or set
  `VOLTLINE_ACTOR`. Reads never need an actor; mutations always do.
- **`domain_writes_only` (exit 1)** — the record is operational
  (session, invoice, fault, …). Use its operational verbs instead of
  generic create/update/delete; see [docs/COMMANDS.md](docs/COMMANDS.md).
- **Degraded healthcheck (exit 1)** — the JSON output names the exact
  warning: stale active sessions, faulted charge points, open critical
  faults or overdue invoices. `voltline report run …` drills in.
- **Locked database** — writers serialise on a busy timeout; a writer
  holding the lock past it fails with a typed conflict rather than
  corrupting state. Check for a long-running import or backup first.

## Documentation

- [docs/COMMANDS.md](docs/COMMANDS.md) — command reference.
- [docs/EXAMPLES.md](docs/EXAMPLES.md) — worked examples; every command in
  it is executed by the test suite against a fresh database.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — layering and invariants.
- [docs/OPERATIONS.md](docs/OPERATIONS.md) — runbook: backup, restore,
  health, metrics, logging, error tracking.
- [docs/DATA.md](docs/DATA.md) — data model, transfer format, egress.
- [SECURITY.md](SECURITY.md) — security model and its honest limits.
- [CONTRIBUTING.md](CONTRIBUTING.md) — development workflow and gates.
- [CHANGELOG.md](CHANGELOG.md) — release history.

## Development

```bash
uv sync --locked
uv run pytest --cov=voltline --cov-report=term-missing
uv run ruff check .
uv run mypy
uv run pip-audit
python3 scripts/duplication.py
```

## Licence

MIT. See [LICENSE](LICENSE).
