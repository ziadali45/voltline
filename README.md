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

Voltline manages 21 entity types through 177 leaf commands: generated
record commands (create, list, show, update, delete per entity, with
operational records refusing generic writes) plus the operational verbs
described in [docs/COMMANDS.md](docs/COMMANDS.md). Both counts are pinned
by tests against the live parser and registry.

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
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pip-audit
python3 scripts/duplication.py
```

## Licence

MIT. See [LICENSE](LICENSE).
