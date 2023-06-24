"""Logging, metrics and error tracking — real libraries, really wired.

- structlog renders JSON log lines to stderr when ``--log-json`` is set
  (or ``VOLTLINE_LOG_JSON=1``); otherwise a plain console renderer.
- prometheus-client owns the metric registry; ``voltline metrics``
  refreshes gauges from the database and prints the exposition format.
- sentry-sdk initialises only when ``SENTRY_DSN`` is present in the
  environment. Without a DSN nothing is sent anywhere, and the health
  report says so plainly instead of implying coverage that is absent.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import sys

import sentry_sdk
import structlog
from prometheus_client import CollectorRegistry, Gauge, generate_latest

from voltline import __version__
from voltline.queries import counts_by_entity
from voltline.store import Record

REGISTRY = CollectorRegistry()
# Gauges only, refreshed from the database on every scrape: a CLI
# process lives for one command, so an in-process counter would only
# ever read 1. Audit rows are the persistent record of mutations.
AUDIT_ROWS = Gauge(
    "voltline_audit_rows",
    "Audit trail rows by action",
    ["action"],
    registry=REGISTRY,
)
ENTITY_ROWS = Gauge(
    "voltline_entity_rows",
    "Rows per entity table",
    ["entity"],
    registry=REGISTRY,
)
ACTIVE_SESSIONS = Gauge(
    "voltline_active_sessions", "Charging sessions currently active", registry=REGISTRY
)
OPEN_FAULTS = Gauge(
    "voltline_open_faults", "Faults not yet resolved", registry=REGISTRY
)
DB_SIZE = Gauge("voltline_database_bytes", "Database size in bytes", registry=REGISTRY)

_configured = False
_sentry_enabled = False


def configure_logging(*, json_logs: bool) -> None:
    global _configured
    renderer: structlog.types.Processor = (
        structlog.processors.JSONRenderer()
        if json_logs
        else structlog.dev.ConsoleRenderer(colors=False)
    )
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            renderer,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.INFO),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )
    _configured = True


def get_logger(name: str = "voltline") -> structlog.stdlib.BoundLogger:
    if not _configured:
        configure_logging(json_logs=os.environ.get("VOLTLINE_LOG_JSON") == "1")
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger


def init_error_tracking() -> bool:
    """Initialise Sentry iff a DSN is configured; returns whether active."""
    global _sentry_enabled
    dsn = os.environ.get("SENTRY_DSN", "").strip()
    if not dsn:
        _sentry_enabled = False
        return False
    sentry_sdk.init(dsn=dsn, release=f"voltline@{__version__}", traces_sample_rate=0.0)
    _sentry_enabled = True
    return True


def error_tracking_enabled() -> bool:
    return _sentry_enabled


def capture_exception(exc: BaseException) -> None:
    if _sentry_enabled:
        sentry_sdk.capture_exception(exc)


def refresh_metrics(conn: sqlite3.Connection) -> None:
    for entity, count in counts_by_entity(conn).items():
        ENTITY_ROWS.labels(entity=entity).set(count)
    row = conn.execute(
        "SELECT"
        " (SELECT COUNT(*) FROM sessions WHERE status = 'active') AS active,"
        " (SELECT COUNT(*) FROM faults"
        "   WHERE status IN ('open', 'acknowledged', 'in_progress')) AS faults,"
        " (SELECT page_count * page_size FROM pragma_page_count(),"
        "   pragma_page_size()) AS bytes"
    ).fetchone()
    for audit in conn.execute(
        "SELECT action, COUNT(*) AS n FROM audit_log GROUP BY action"
    ).fetchall():
        AUDIT_ROWS.labels(action=str(audit["action"])).set(int(audit["n"]))
    ACTIVE_SESSIONS.set(int(row["active"]))
    OPEN_FAULTS.set(int(row["faults"]))
    DB_SIZE.set(int(row["bytes"]))


def render_metrics(conn: sqlite3.Connection) -> str:
    refresh_metrics(conn)
    return generate_latest(REGISTRY).decode("utf-8")


def observability_status() -> Record:
    return {
        "structured_logging": "structlog (JSON with --log-json)",
        "metrics": "prometheus-client exposition via `voltline metrics`",
        "error_tracking": "sentry enabled" if _sentry_enabled else "sentry disabled (no DSN)",
        "version": __version__,
    }
