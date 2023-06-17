"""Platform CLI verbs: reports, transfer, backup, audit, health, metrics."""

from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import date
from pathlib import Path

from voltline.backup import create_backup, restore_backup, verify_database
from voltline.cli_common import Context, add_group, add_verb, date_arg
from voltline.domain import reports, reports_ops
from voltline.errors import ValidationError
from voltline.health import healthcheck
from voltline.observability import render_metrics
from voltline.queries import list_audit
from voltline.transfer import import_data, transfer_schema, write_export

_PERIOD_REPORTS: dict[str, Callable[..., object]] = {
    "revenue-by-site": reports.revenue_by_site,
    "revenue-by-tariff": reports.revenue_by_tariff,
    "revenue-by-day": reports.revenue_by_day,
    "site-utilisation": reports.site_utilisation,
    "session-statistics": reports.session_statistics,
    "roaming-summary": reports_ops.roaming_summary,
    "reservation-outcomes": reports_ops.reservation_outcomes,
}

_PLAIN_REPORTS: dict[str, Callable[..., object]] = {
    "connector-status": reports.connector_status_counts,
    "fault-summary": reports_ops.fault_summary,
    "charge-point-health": reports_ops.charge_point_health,
    "settlement-totals": reports_ops.settlement_totals,
}

REPORT_NAMES = tuple(sorted([*_PERIOD_REPORTS, *_PLAIN_REPORTS,
                             "top-customers", "overdue-invoices", "maintenance-due"]))


def _register_report(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = add_group(subparsers, "report", "operational reports")

    def run(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        name = args.report_name
        if name in _PERIOD_REPORTS:
            if args.period_start is None or args.period_end is None:
                raise ValidationError(
                    f"report {name} needs --from and --to", code="missing_period"
                )
            result = _PERIOD_REPORTS[name](ctx.conn, args.period_start, args.period_end)
        elif name in _PLAIN_REPORTS:
            result = _PLAIN_REPORTS[name](ctx.conn)
        elif name == "top-customers":
            if args.period_start is None or args.period_end is None:
                raise ValidationError(
                    "report top-customers needs --from and --to", code="missing_period"
                )
            result = reports_ops.top_customers(
                ctx.conn, args.period_start, args.period_end, limit=args.limit
            )
        elif name == "overdue-invoices":
            result = reports_ops.overdue_invoices(ctx.conn, args.today or date.today())
        elif name == "maintenance-due":
            result = reports_ops.maintenance_due(
                ctx.conn, args.today or date.today(), horizon_days=args.horizon_days
            )
        else:  # argparse choices make this unreachable; fail loudly anyway
            raise ValidationError(f"unknown report {name!r}", code="unknown_report")
        if isinstance(result, list):
            return {"report": name, "rows": result, "total": len(result)}, 0
        return {"report": name, **result}, 0  # type: ignore[dict-item]

    parser = add_verb(verbs, "report", "run", "run a named report", run)
    parser.add_argument("report_name", choices=list(REPORT_NAMES))
    parser.add_argument("--from", dest="period_start", type=date_arg)
    parser.add_argument("--to", dest="period_end", type=date_arg)
    parser.add_argument("--limit", type=int, default=10)
    parser.add_argument("--today", type=date_arg)
    parser.add_argument("--horizon-days", type=int, default=30)

    def names(_ctx: Context, _args: argparse.Namespace) -> tuple[object, int]:
        return {"reports": list(REPORT_NAMES)}, 0

    add_verb(verbs, "report", "list", "list report names", names)


def _register_transfer(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = add_group(subparsers, "transfer", "JSON export/import")

    def export(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        names = [n.strip() for n in args.entities.split(",")] if args.entities else None
        return write_export(ctx.conn, Path(args.path), names), 0

    parser = add_verb(verbs, "transfer", "export", "export records to JSON", export)
    parser.add_argument("path")
    parser.add_argument("--entities", help="comma list of entity names (default: all)")

    def import_(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        return import_data(ctx.conn, Path(args.path), actor=ctx.require_actor()), 0

    parser = add_verb(verbs, "transfer", "import", "import a transfer file", import_)
    parser.add_argument("path")

    def schema(_ctx: Context, _args: argparse.Namespace) -> tuple[object, int]:
        return transfer_schema(), 0

    add_verb(verbs, "transfer", "schema", "print the transfer JSON Schema", schema)


def _register_backup(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    verbs = add_group(subparsers, "backup", "database backup and restore")

    def create(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        ctx.require_actor()
        return create_backup(ctx.conn, Path(args.path)), 0

    parser = add_verb(verbs, "backup", "create", "create a verified backup", create)
    parser.add_argument("path")

    def restore(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        ctx.require_actor()
        # Release the live connection first: restore replaces the file
        # and removes WAL sidecars, which must not happen under an open
        # connection to the replaced database.
        ctx.conn.close()
        return restore_backup(Path(args.path), Path(ctx.db_path)), 0

    parser = add_verb(verbs, "backup", "restore", "restore over the current database",
                      restore)
    parser.add_argument("path")

    def verify(_ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        report = verify_database(Path(args.path))
        return report, 0 if report["ok"] else 1

    parser = add_verb(verbs, "backup", "verify", "verify a database file", verify)
    parser.add_argument("path")


def _register_platform(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    audit_verbs = add_group(subparsers, "audit", "mutation audit trail")

    def audit_list(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
        rows = list_audit(
            ctx.conn, entity=args.entity, actor=args.actor_filter, limit=args.limit
        )
        return {"rows": rows, "total": len(rows)}, 0

    parser = add_verb(audit_verbs, "audit", "list", "recent audit entries", audit_list)
    parser.add_argument("--entity")
    parser.add_argument("--actor-filter", dest="actor_filter")
    parser.add_argument("--limit", type=int, default=100)

    def health(ctx: Context, _args: argparse.Namespace) -> tuple[object, int]:
        report = healthcheck(ctx.conn)
        return report, 0 if report["ok"] else 1

    health_parser = subparsers.add_parser("healthcheck", help="database and network health")
    health_parser.set_defaults(handler=health, command="healthcheck")

    def metrics(ctx: Context, _args: argparse.Namespace) -> tuple[object, int]:
        return render_metrics(ctx.conn), 0

    metrics_parser = subparsers.add_parser(
        "metrics", help="Prometheus exposition format"
    )
    metrics_parser.set_defaults(handler=metrics, command="metrics")


def register_platform_commands(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    _register_report(subparsers)
    _register_transfer(subparsers)
    _register_backup(subparsers)
    _register_platform(subparsers)

