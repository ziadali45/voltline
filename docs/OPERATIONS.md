# Operations runbook

## Daily checks

```bash
voltline --db network.db healthcheck        # exit 1 = degraded/failed
voltline --db network.db report run charge-point-health
voltline --db network.db report run fault-summary
voltline --db network.db metrics            # Prometheus exposition
```

Health warnings to act on: `stale_active_sessions` (charging over 24h —
check the connector and meter), `open_critical_faults`,
`faulted_charge_points`, `overdue_invoices`.

## Scheduled sweeps

Run these from cron or a systemd timer with a dedicated actor so the
audit trail shows the automation:

```bash
voltline --db network.db --actor sweeper reservation sweep
voltline --db network.db --actor sweeper load-event sweep
voltline --db network.db --actor sweeper charge-point sweep-stale --stale-minutes 30
voltline --db network.db --actor sweeper invoice sweep-overdue
voltline --db network.db --actor sweeper api-key expire-sweep
```

## Backup and restore

```bash
voltline --db network.db --actor ops backup create /backups/network-2026-12-25.db
voltline backup verify /backups/network-2026-12-25.db
voltline --db network.db --actor ops backup restore /backups/network-2026-12-25.db
```

Backups are exact SQLite copies via the online backup API, verified
(integrity, schema version, foreign keys) before the command reports
success, and created `0600` on POSIX. Restore verifies the source
first, writes a temporary sibling, atomically replaces the target and
removes stale WAL sidecars. A corrupt backup is refused and the live
database is untouched. Test restores regularly; `backup verify` on a
schedule catches silent corruption.

Transfer export is **not** a backup: it excludes hidden and
operation-owned fields by design (see DATA.md).

## Logging and error tracking

- `--log-json` (or `VOLTLINE_LOG_JSON=1`) switches structlog to JSON
  lines on stderr. Expected typed failures log at debug so `--json`
  stderr stays a single parseable error object; crashes log with
  tracebacks.
- Set `SENTRY_DSN` to enable Sentry error tracking for unexpected
  exceptions. Without it, nothing leaves the machine and `healthcheck`
  says so.
- Scrape `voltline metrics` output with a textfile collector or a
  small wrapper; gauges refresh from the database on each run.

## Incident playbooks

**Site over its load cap** — `site load-status ID` shows load vs the
effective cap (grid or active load event); `site curtailment-plan ID`
gives per-session caps summing exactly to the cap. Schedule a
`load-event` to formalise a grid-signal cap.

**Charge point faulted** — `fault list --filter charge_point_id=N`
shows open faults; high/critical faults hold the point down until
resolved. Schedule maintenance against the fault, complete the job,
resolve the fault; equipment returns online only when no blocking
fault remains.

**Driver disputes a session price** — `session show ID` carries the
priced amounts; `tariff quote` reproduces the arithmetic for the
energy/idle/start moment. The audit trail (`audit list --entity
session`) shows who started/stopped it and the before/after records.

**Settlement disagreement with a partner** — `settlement preview`
re-aggregates completed roaming sessions for the period without
writing; compare against the issued settlement before disputing it
(`settlement dispute ID`), then `pay` from disputed once agreed.

## Upgrades

The schema version is stamped in `schema_meta` and checked by
`healthcheck` and `backup verify`. Back up before upgrading; restore
refuses backups whose schema version does not match the binary.
