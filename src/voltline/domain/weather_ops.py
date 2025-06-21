"""Weather operations: alerts, plans and closures.

A site closes once at a time; reopening stamps the closure so
downtime is measurable. Alerts expire by sweep after their end.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    insert,
    load,
    require_text,
    sweep_due,
)
from voltline.errors import ValidationError
from voltline.store import Record, transaction

ALERT_KINDS = ("heat", "storm", "flood", "snow", "high_wind", "fog")
SEVERITIES = ("watch", "warning", "emergency")


def issue_alert(conn: sqlite3.Connection, *, actor: str, kind: str,
                severity: str, region: str, starts_on: date,
                ends_on: date, guidance: str | None = None) -> Record:
    """Issue a severe-weather alert for a region."""
    if kind not in ALERT_KINDS:
        raise ValidationError(f"unknown alert kind {kind!r}",
                              code="bad_alert_kind")
    if severity not in SEVERITIES:
        raise ValidationError(f"unknown severity {severity!r}",
                              code="bad_severity")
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


def sweep_alerts(conn: sqlite3.Connection, *, actor: str,
                 today: date) -> Record:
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
        raise ValidationError(f"unknown alert kind {kind!r}",
                              code="bad_alert_kind")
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

