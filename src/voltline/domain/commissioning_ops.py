"""Commissioning operations: checks, readiness and acceptance.

Readiness is computed from the latest attempt of each check
kind: a kind with no attempt is missing, a latest failure is
open, a waiver counts only for the kinds that may be waived
(network and signage — never the electrical or safety evidence
that keeps people alive). Acceptance flips the site live in
the same transaction, because a site accepted on paper but
still planned in the system is how drivers get sent to a
building site.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import apply, as_int, as_str, insert, load, require_text
from voltline.errors import StateError, ValidationError
from voltline.specs_commissioning import CHECK_KINDS
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, resolve_moment

_WAIVABLE = ("network", "signage")
_OPEN_PROJECT = ("planned", "in_progress", "blocked")


def open_project(conn: sqlite3.Connection, *, actor: str, site_id: int,
                 contractor: str, planned_on: date,
                 charge_point_id: int | None = None,
                 grid_connection_ref: str | None = None) -> Record:
    """Open an acceptance project for a site or one charge point."""
    contractor = require_text(contractor, "a commissioning project needs its "
                              "contractor named", code="blank_contractor")
    with transaction(conn):
        load(conn, "site", site_id)
        if charge_point_id is not None:
            point = load(conn, "charge_point", charge_point_id)
            if as_int(point, "site_id") != site_id:
                raise StateError(f"charge point {charge_point_id} is not at site "
                                 f"{site_id}", code="charge_point_site")
        clash = conn.execute(
            "SELECT id FROM commissioning_projects WHERE site_id = ?"
            " AND charge_point_id IS ? AND status IN ('planned', 'in_progress',"
            " 'blocked')", (site_id, charge_point_id)).fetchone()
        if clash is not None:
            raise StateError(f"open commissioning project {clash['id']} already "
                             "covers this scope", code="project_already_open")
        return insert(conn, "commissioning_project", actor, site_id=site_id,
                      charge_point_id=charge_point_id, status="planned",
                      contractor=contractor,
                      grid_connection_ref=grid_connection_ref,
                      planned_on=planned_on.isoformat())


def _project(conn: sqlite3.Connection, project_id: int) -> Record:
    return load(conn, "commissioning_project", project_id)


def _require_open(project: Record, verb: str) -> None:
    if as_str(project, "status") not in _OPEN_PROJECT:
        raise StateError(f"cannot {verb} project {project['id']} while it is "
                         f"{project['status']}", code="project_closed")


def schedule_check(conn: sqlite3.Connection, project_id: int, *, actor: str,
                   kind: str) -> Record:
    """Schedule a check attempt; a recheck follows a failure or waiver.

    Scheduling the same kind twice while an attempt is pending
    refuses — two pending earth tests would leave acceptance
    reading whichever finished last instead of the evidence.
    """
    if kind not in CHECK_KINDS:
        raise ValidationError(f"unknown commissioning check {kind!r}",
                              code="bad_check_kind")
    with transaction(conn):
        project = _project(conn, project_id)
        _require_open(project, "schedule checks on")
        latest = conn.execute(
            "SELECT status, attempt FROM commissioning_checks"
            " WHERE commissioning_project_id = ? AND kind = ?"
            " ORDER BY attempt DESC LIMIT 1", (project_id, kind)).fetchone()
        if latest is not None and latest["status"] == "pending":
            raise StateError(f"{kind} attempt {latest['attempt']} is already "
                             "pending on this project", code="check_pending")
        if latest is not None and latest["status"] == "passed":
            raise StateError(f"{kind} already passed on attempt "
                             f"{latest['attempt']}; a recheck needs a failure "
                             "to answer", code="check_already_passed")
        attempt = int(latest["attempt"]) + 1 if latest else 1
        check = insert(conn, "commissioning_check", actor,
                       commissioning_project_id=project_id, kind=kind,
                       status="pending", attempt=attempt)
        if as_str(project, "status") == "planned":
            apply(conn, "commissioning_project", project_id, actor,
                  status="in_progress")
        return check


def record_check_result(conn: sqlite3.Connection, check_id: int, *, actor: str,
                        result: str, checker: str,
                        at: datetime | None = None,
                        measured_value: str | None = None,
                        notes: str | None = None) -> Record:
    """Record a pending check's outcome with who measured what."""
    moment = resolve_moment(at)
    if result not in ("passed", "failed", "waived"):
        raise ValidationError(f"check result must be passed, failed or waived, "
                              f"not {result!r}", code="bad_check_result")
    checker = require_text(checker, "a check result needs its checker named",
                           code="blank_checker")
    with transaction(conn):
        check = load(conn, "commissioning_check", check_id)
        if as_str(check, "status") != "pending":
            raise StateError(f"check {check_id} already recorded "
                             f"{check['status']}; schedule a recheck instead",
                             code="check_recorded")
        kind = as_str(check, "kind")
        if result == "waived" and kind not in _WAIVABLE:
            raise StateError(f"{kind} evidence cannot be waived; only "
                             f"{' and '.join(_WAIVABLE)} may", code="check_not_waivable")
        if result == "waived":
            notes = require_text(notes or "", "a waiver needs its justification "
                                 "recorded", code="blank_waiver")
        if result == "failed":
            notes = require_text(notes or "", "a failure needs what was found, "
                                 "so the recheck knows what to fix",
                                 code="blank_failure")
        return apply(conn, "commissioning_check", check_id, actor, status=result,
                     checker=checker, checked_at=format_ts(moment),
                     measured_value=measured_value, notes=notes)


