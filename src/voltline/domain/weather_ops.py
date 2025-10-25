"""Weather operations: alerts, plans and closures.

A site closes once at a time; reopening stamps the closure so
downtime is measurable. Alerts expire by sweep after their end.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    require_status,
    require_text,
    sweep_due,
)
from voltline.errors import StateError, ValidationError
from voltline.specs_weather import ALERT_KINDS, SEVERITIES
from voltline.store import Record, transaction


def issue_alert(conn: sqlite3.Connection, *, actor: str, kind: str,
                severity: str, region: str, starts_on: date,
                ends_on: date, guidance: str | None = None) -> Record:
    """Issue a severe-weather alert for a region."""
    if kind not in ALERT_KINDS:
        raise ValidationError(f"unknown alert kind {kind!r}", code="bad_alert_kind")
    if severity not in SEVERITIES:
        raise ValidationError(f"unknown severity {severity!r}", code="bad_severity")
    if ends_on < starts_on:
        raise ValidationError("an alert cannot end before it starts",
                              code="alert_ends_before_start")
    alert_region = require_text(region, "an alert names its region",
                                code="blank_region")
    with transaction(conn):
        return insert(conn, "weather_alert", actor, status="active",
                      kind=kind, severity=severity,
                      region=alert_region,
                      starts_on=starts_on.isoformat(),
                      ends_on=ends_on.isoformat(), guidance=guidance)


def sweep_alerts(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Expire alerts whose end date has passed."""
    ids = sweep_due(conn, "weather_alert", actor=actor,
                    date_field="ends_on", before=today,
                    from_statuses=("active",), target="expired")
    return {"today": today.isoformat(), "expired": len(ids)}


def approve_plan(conn: sqlite3.Connection, *, actor: str, site_id: int,
                 kind: str, actions: str, reviewed_on: date,
                 derate_percent: int = 0) -> Record:
    """Record an approved contingency plan for a site."""
    if kind not in ALERT_KINDS:
        raise ValidationError(f"unknown alert kind {kind!r}", code="bad_alert_kind")
    if not 0 <= derate_percent <= 100:
        raise ValidationError("derate sits outside 0..100",
                              code="bad_derate")
    plan_actions = require_text(actions, "a plan states its actions",
                                code="blank_plan_actions")
    with transaction(conn):
        plan_site = load(conn, "site", site_id)
        return insert(conn, "contingency_plan", actor,
                      site_id=as_int(plan_site, "id"),
                      status="approved", kind=kind,
                      actions=plan_actions,
                      derate_percent=derate_percent,
                      reviewed_on=reviewed_on.isoformat())



def close_site(conn: sqlite3.Connection, *, actor: str, site_id: int,
               reason: str, closed_on: date,
               weather_alert_id: int | None = None) -> Record:
    """Close a site; one open closure at a time."""
    closure_reason = require_text(reason, "a closure states its reason",
                                  code="blank_closure_reason")
    with transaction(conn):
        closure_site = load(conn, "site", site_id)
        open_closure = conn.execute(
            "SELECT id FROM site_closures WHERE site_id = ?"
            " AND status = 'closed'", (site_id,)).fetchone()
        if open_closure is not None:
            raise StateError(f"site already closed by closure "
                             f"{open_closure['id']}",
                             code="site_already_closed")
        linked_alert_id = None
        if weather_alert_id is not None:
            linked = load(conn, "weather_alert", weather_alert_id)
            linked_alert_id = as_int(linked, "id")
        return insert(conn, "site_closure", actor,
                      site_id=as_int(closure_site, "id"),
                      weather_alert_id=linked_alert_id,
                      status="closed", reason=closure_reason,
                      closed_on=closed_on.isoformat())


def reopen_site(conn: sqlite3.Connection, closure_id: int, *,
                actor: str, reopened_on: date) -> Record:
    """Reopen a closed site, stamping downtime."""
    with transaction(conn):
        closure = load(conn, "site_closure", closure_id)
        require_status(closure, "site_closure", ("closed",), "reopen")
        if reopened_on.isoformat() < str(closure["closed_on"]):
            raise ValidationError("reopening cannot precede closure",
                                  code="reopened_before_closed")
        return apply(conn, "site_closure", closure_id, actor,
                     status="reopened",
                     reopened_on=reopened_on.isoformat())


def weather_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Alerts and closure downtime in a period."""
    weather_period = checked_period(start, end)
    alerts = conn.execute(
        "SELECT kind, severity, COUNT(*) AS n FROM weather_alerts"
        " WHERE starts_on >= ? AND starts_on <= ?"
        " GROUP BY kind, severity",
        (weather_period[0], weather_period[1])).fetchall()
    closures = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(CASE"
        " WHEN reopened_on IS NOT NULL THEN"
        " CAST(julianday(reopened_on) - julianday(closed_on)"
        " AS INTEGER) ELSE 0 END), 0) AS downtime"
        " FROM site_closures WHERE closed_on >= ?"
        " AND closed_on <= ?",
        (weather_period[0], weather_period[1])).fetchone()
    by_kind: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    for row in alerts:
        by_kind[row["kind"]] = by_kind.get(row["kind"], 0) + int(row["n"])
        by_severity[row["severity"]] = (by_severity.get(row["severity"], 0)
                                        + int(row["n"]))
    return {"period": weather_period,
            "alert_count": sum(int(row["n"]) for row in alerts),
            "alerts_by_kind": by_kind,
            "alerts_by_severity": by_severity,
            "closure_count": int(closures["n"]),
            "downtime_days": int(closures["downtime"])}
