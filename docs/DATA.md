# Data model, transfer format and egress

## Storage

One SQLite database (WAL mode, foreign keys enforced, `0600` on POSIX).
344 entity tables derived from the specs in `src/voltline/specs_*.py`,
plus `schema_meta` (schema version) and `audit_log` (actor, action,
entity, id, before/after JSON for every mutation; hidden fields are
excluded before the audit row is written).

Units are exact integers everywhere: money in cents, energy in
milli-watt-hours, power in kW (milli-kW for meter samples), rates in
cents per kWh, percentages in basis points, timestamps as UTC ISO-8601
seconds (`2026-12-25T10:00:00Z`), dates as ISO dates. Naive timestamps
are refused at input rather than guessed.

## Entities and relationships

- **Network**: `site` → `charge_point` → `connector`;
  `firmware_campaign` → `campaign_target` → `charge_point`.
- **People**: `customer` → `vehicle`, `api_key` (hashed, scoped),
  `notification`.
- **Pricing**: `tariff` → `tariff_band` (time-of-use override by minute
  of day and weekday mask; the band covering the session start minute
  prices the whole session).
- **Charging**: `session` references connector, tariff, and a customer
  or roaming partner; `meter_reading` samples belong to a session;
  `reservation` books a connector window and links to its session.
- **Operations**: `fault` (charge point, optionally connector),
  `maintenance_job`, `load_event` (site cap window).
- **Finance**: `settlement` per roaming partner and period;
  `invoice` claims a customer's sessions; `payment` allocates against
  an invoice.

## Transfer format

`transfer export` writes JSON: `{format, format_version, exported_at,
voltline_version, entities: {name: [records]}}`. Records carry `id`
plus writable fields only — **hidden fields (API key hashes) and
protected operation-owned fields (amounts, balances, totals) are never
exported**. A transfer file is master data and record skeletons for
moving a network between systems, not a billing archive; use
backup/restore for exact copies.

`transfer import` validates the document against a JSON Schema derived
from the same specs (`transfer schema` prints it), refuses hidden and
protected fields by name, then applies rows in entity order inside one
transaction with a savepoint per row. Row failures are reported by
entity and index and the command exits 1 (partial) — applied rows stay
applied, failed rows do not, and a crash rolls back the whole file.
Imported ids are not preserved; references must point at ids that exist
in the target (import into a fresh database, or adjust references).

## Egress

Nothing leaves the machine by default. The only outbound paths are
operator-initiated: files written by `transfer export` and
`backup create`, metrics printed by `voltline metrics`, and Sentry
error reports when the operator sets `SENTRY_DSN`. There is no
telemetry, no phone-home, and no network client in the codebase.
API key secrets are shown once at issue and stored only as SHA-256
hashes; they cannot be recovered from the database, exports or audit
trail.
