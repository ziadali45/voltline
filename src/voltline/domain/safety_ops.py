"""Safety operations: reporting, investigation, corrective actions.

Severity sets the regulator notification clock: critical
within a day, major within three. An incident cannot close
with actions unverified, and the person who did an action
cannot verify their own work — the same separation the
procurement approval rule applies to money.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from voltline.domain.common import apply, as_int, as_str, insert, load, require_text
from voltline.errors import StateError, ValidationError
from voltline.specs_safety import INCIDENT_KINDS, SEVERITIES
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, parse_ts, resolve_moment

_NOTIFY_HOURS = {"critical": 24, "major": 72, "moderate": 168, "minor": None}


def report_incident(conn: sqlite3.Connection, *, actor: str, site_id: int,
                    kind: str, severity: str, occurred_at: datetime,
                    description: str, reported_by: str,
                    charge_point_id: int | None = None,
                    injured_party: str | None = None,
                    immediate_action: str | None = None,
                    at: datetime | None = None) -> Record:
    """Report an incident; the notification deadline derives from severity."""
    description = require_text(description, "an incident needs its account",
                               code="blank_description")
    reported_by = require_text(reported_by, "an incident needs its reporter",
                               code="blank_reporter")
    if kind not in INCIDENT_KINDS:
        raise ValidationError(f"unknown incident kind {kind!r}",
                              code="bad_incident_kind")
    if severity not in SEVERITIES:
        raise ValidationError(f"severity must be one of {SEVERITIES}, not "
                              f"{severity!r}", code="bad_severity")
    moment = resolve_moment(at)
    if occurred_at > moment:
        raise ValidationError("an incident cannot be reported before it "
                              "happens", code="incident_in_future")
    if severity in ("major", "critical") and not immediate_action:
        raise ValidationError(f"a {severity} incident records the immediate "
                              "action taken", code="missing_immediate_action")
    with transaction(conn):
        load(conn, "site", site_id)
        if charge_point_id is not None:
            point = load(conn, "charge_point", charge_point_id)
            if as_int(point, "site_id") != site_id:
                raise StateError(f"charge point {charge_point_id} is not at "
                                 f"site {site_id}", code="point_not_at_site")
        incident = insert(conn, "safety_incident", actor, site_id=site_id,
                          charge_point_id=charge_point_id, kind=kind,
                          severity=severity, status="reported",
                          occurred_at=format_ts(occurred_at),
                          description=description, reported_by=reported_by,
                          injured_party=injured_party,
                          immediate_action=immediate_action)
        hours = _NOTIFY_HOURS[severity]
        return {"incident": incident,
                "notify_by": (format_ts(occurred_at + timedelta(hours=hours))
                              if hours else None),
                "notification_required": hours is not None}


def notify_regulator(conn: sqlite3.Connection, incident_id: int, *,
                     actor: str, at: datetime | None = None) -> Record:
    """Record regulator notification, flagging a missed deadline."""
    moment = resolve_moment(at)
    with transaction(conn):
        incident = load(conn, "safety_incident", incident_id)
        if incident["notified_at"] is not None:
            raise StateError(f"incident {incident_id} was already notified "
                             f"{incident['notified_at']}",
                             code="already_notified")
        hours = _NOTIFY_HOURS[as_str(incident, "severity")]
        if hours is None:
            raise StateError(f"a {incident['severity']} incident needs no "
                             "regulator notification",
                             code="notification_not_required")
        deadline = parse_ts(as_str(incident, "occurred_at")) \
            + timedelta(hours=hours)
        updated = apply(conn, "safety_incident", incident_id, actor,
                        notified_at=format_ts(moment))
        return {"incident": updated, "deadline": format_ts(deadline),
                "on_time": moment <= deadline,
                "hours_late": max(0, int((moment - deadline).total_seconds())
                                  // 3600)}


def start_investigation(conn: sqlite3.Connection, incident_id: int, *,
                        actor: str, investigator: str) -> Record:
    """Open the investigation under a named investigator."""
    investigator = require_text(investigator,
                                "an investigation needs its investigator",
                                code="blank_investigator")
    with transaction(conn):
        incident = load(conn, "safety_incident", incident_id)
        if as_str(incident, "status") != "reported":
            raise StateError(f"incident {incident_id} is {incident['status']}; "
                             "investigation starts from reported",
                             code="incident_not_reported")
        if investigator == as_str(incident, "reported_by") \
                and as_str(incident, "severity") in ("major", "critical"):
            raise StateError("a major incident is not investigated by its "
                             "reporter alone", code="investigator_conflict")
        return apply(conn, "safety_incident", incident_id, actor,
                     status="investigating", investigator=investigator)


def record_root_cause(conn: sqlite3.Connection, incident_id: int, *,
                      actor: str, root_cause: str) -> Record:
    """Record the root cause, moving the incident to actions."""
    root_cause = require_text(root_cause, "a root cause states the cause, "
                              "not the symptom", code="blank_root_cause")
    with transaction(conn):
        incident = load(conn, "safety_incident", incident_id)
        if as_str(incident, "status") != "investigating":
            raise StateError(f"incident {incident_id} is {incident['status']}; "
                             "root cause follows investigation",
                             code="incident_not_investigating")
        return apply(conn, "safety_incident", incident_id, actor,
                     status="actions_open", root_cause=root_cause)


