"""Platform CLI verbs: reports, transfer, backup, audit, health, metrics.

Declared as a verb table (see cli_common.Verb); report dispatch and
the file-moving verbs keep small custom handlers because they
transform names/paths or close the live connection before restore.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from datetime import date
from pathlib import Path

from voltline.backup import create_backup, restore_backup, verify_database
from voltline.cli_common import Context, Verb, arg, date_arg, register_verbs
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

REPORT_NAMES = tuple(
    sorted(
        [*_PERIOD_REPORTS, *_PLAIN_REPORTS, "top-customers", "overdue-invoices", "maintenance-due"]
    )
)


def _run_report(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
    name = args.report_name
    result: object
    if name in _PERIOD_REPORTS or name == "top-customers":
        if args.period_start is None or args.period_end is None:
            raise ValidationError(f"report {name} needs --from and --to", code="missing_period")
        if name == "top-customers":
            result = reports_ops.top_customers(
                ctx.conn, args.period_start, args.period_end, limit=args.limit
            )
        else:
            result = _PERIOD_REPORTS[name](ctx.conn, args.period_start, args.period_end)
    elif name in _PLAIN_REPORTS:
        result = _PLAIN_REPORTS[name](ctx.conn)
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


def _export(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
    names = [n.strip() for n in args.entities.split(",")] if args.entities else None
    return write_export(ctx.conn, Path(args.path), names), 0


def _restore(ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
    ctx.require_actor()
    # Release the live connection first: restore replaces the file
    # and removes WAL sidecars, which must not happen under an open
    # connection to the replaced database.
    ctx.conn.close()
    return restore_backup(Path(args.path), Path(ctx.db_path)), 0


def _verify(_ctx: Context, args: argparse.Namespace) -> tuple[object, int]:
    report = verify_database(Path(args.path))
    return report, 0 if report["ok"] else 1


_PLATFORM_VERBS = (
    Verb(
        "report",
        "run",
        "run a named report",
        handler=_run_report,
        actor=False,
        args=(
            arg("report_name", choices=REPORT_NAMES, param=""),
            arg("--from", date_arg, dest="period_start", param=""),
            arg("--to", date_arg, dest="period_end", param=""),
            arg("--limit", int, default=10, param=""),
            arg("--today", date_arg, param=""),
            arg("--horizon-days", int, default=30, param=""),
        ),
    ),
    Verb(
        "report",
        "list",
        "list report names",
        actor=False,
        handler=lambda _ctx, _args: ({"reports": list(REPORT_NAMES)}, 0),
    ),
    Verb(
        "transfer",
        "export",
        "export records to JSON",
        handler=_export,
        actor=False,
        args=(
            arg("path", param=""),
            arg("--entities", param="", help="comma list of entity names (default: all)"),
        ),
    ),
    Verb(
        "transfer",
        "import",
        "import a transfer file",
        import_data,
        args=(arg("path", Path, positional=True),),
    ),
    Verb(
        "transfer",
        "schema",
        "print the transfer JSON Schema",
        actor=False,
        handler=lambda _ctx, _args: (transfer_schema(), 0),
    ),
    Verb(
        "backup",
        "create",
        "create a verified backup",
        create_backup,
        pass_actor=False,
        args=(arg("path", Path, positional=True),),
    ),
    Verb(
        "backup",
        "restore",
        "restore over the current database",
        handler=_restore,
        args=(arg("path", param=""),),
    ),
    Verb(
        "backup",
        "verify",
        "verify a database file",
        handler=_verify,
        actor=False,
        args=(arg("path", param=""),),
    ),
    Verb(
        "audit",
        "list",
        "recent audit entries",
        list_audit,
        actor=False,
        rows=True,
        args=(
            arg("--entity"),
            arg("--actor-filter", dest="actor_filter", param="actor"),
            arg("--limit", int, default=100),
        ),
    ),
)

_GROUP_HELP = {
    "report": "operational reports",
    "transfer": "JSON export/import",
    "backup": "database backup and restore",
    "audit": "mutation audit trail",
}


def register_platform_commands(subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, _PLATFORM_VERBS, group_help=_GROUP_HELP)

    def health(ctx: Context, _args: argparse.Namespace) -> tuple[object, int]:
        report = healthcheck(ctx.conn)
        return report, 0 if report["ok"] else 1

    health_parser = subparsers.add_parser("healthcheck", help="database and network health")
    health_parser.set_defaults(handler=health, command="healthcheck")

    def metrics(ctx: Context, _args: argparse.Namespace) -> tuple[object, int]:
        return render_metrics(ctx.conn), 0

    metrics_parser = subparsers.add_parser("metrics", help="Prometheus exposition format")
    metrics_parser.set_defaults(handler=metrics, command="metrics")
