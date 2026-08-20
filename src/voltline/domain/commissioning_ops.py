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
from datetime import date, datetime, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    as_opt_int,
    as_str,
    checked_period,
    count_by,
    insert,
    load,
    permille_of,
    refuse_if_exists,
    require_choice,
    require_text,
)
from voltline.domain.family import period_trend, refuse_invalid, refuse_when
from voltline.errors import StateError
from voltline.specs_commissioning import CHECK_KINDS, REQUIRED_CHECK_KINDS
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, resolve_moment

_WAIVABLE = ("network", "signage")
_OPEN_PROJECT = ("planned", "in_progress", "blocked")


def open_project(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    contractor: str,
    planned_on: date,
    charge_point_id: int | None = None,
    grid_connection_ref: str | None = None,
) -> Record:
    """Open an acceptance project for a site or one charge point."""
    contractor = require_text(
        contractor, "a commissioning project needs its contractor named", code="blank_contractor"
    )
    with transaction(conn):
        project_site = load(conn, "site", site_id)
        if charge_point_id is not None:
            point = load(conn, "charge_point", charge_point_id)
            refuse_when(
                as_int(point, "site_id") != as_int(project_site, "id"),
                f"charge point {charge_point_id} is not at site {site_id}",
                code="charge_point_site",
            )
        refuse_if_exists(
            conn,
            "SELECT id FROM commissioning_projects WHERE site_id = ?"
            " AND charge_point_id IS ? AND status IN ('planned', 'in_progress',"
            " 'blocked')",
            (site_id, charge_point_id),
            "open commissioning project {id} already covers this scope",
            code="project_already_open",
        )
        return insert(
            conn,
            "commissioning_project",
            actor,
            site_id=site_id,
            charge_point_id=charge_point_id,
            status="planned",
            contractor=contractor,
            grid_connection_ref=grid_connection_ref,
            planned_on=planned_on.isoformat(),
        )


def _project(conn: sqlite3.Connection, project_id: int) -> Record:
    return load(conn, "commissioning_project", project_id)


def _require_open(project: Record, verb: str) -> None:
    if as_str(project, "status") not in _OPEN_PROJECT:
        raise StateError(
            f"cannot {verb} project {project['id']} while it is {project['status']}",
            code="project_closed",
        )


def schedule_check(conn: sqlite3.Connection, project_id: int, *, actor: str, kind: str) -> Record:
    """Schedule a check attempt; a recheck follows a failure or waiver.

    Scheduling the same kind twice while an attempt is pending
    refuses — two pending earth tests would leave acceptance
    reading whichever finished last instead of the evidence.
    """
    require_choice(kind, CHECK_KINDS, "commissioning check", code="bad_check_kind")
    with transaction(conn):
        project = _project(conn, project_id)
        _require_open(project, "schedule checks on")
        latest = conn.execute(
            "SELECT status, attempt FROM commissioning_checks"
            " WHERE commissioning_project_id = ? AND kind = ?"
            " ORDER BY attempt DESC LIMIT 1",
            (project_id, kind),
        ).fetchone()
        if latest is not None and latest["status"] == "pending":
            raise StateError(
                f"{kind} attempt {latest['attempt']} is already pending on this project",
                code="check_pending",
            )
        if latest is not None and latest["status"] == "passed":
            raise StateError(
                f"{kind} already passed on attempt "
                f"{latest['attempt']}; a recheck needs a failure "
                "to answer",
                code="check_already_passed",
            )
        attempt = int(latest["attempt"]) + 1 if latest else 1
        check = insert(
            conn,
            "commissioning_check",
            actor,
            commissioning_project_id=project_id,
            kind=kind,
            status="pending",
            attempt=attempt,
        )
        if as_str(project, "status") == "planned":
            apply(conn, "commissioning_project", project_id, actor, status="in_progress")
        return check


def record_check_result(
    conn: sqlite3.Connection,
    check_id: int,
    *,
    actor: str,
    result: str,
    checker: str,
    at: datetime | None = None,
    measured_value: str | None = None,
    notes: str | None = None,
) -> Record:
    """Record a pending check's outcome with who measured what."""
    moment = resolve_moment(at)
    refuse_invalid(
        result not in ("passed", "failed", "waived"),
        f"check result must be passed, failed or waived, not {result!r}",
        code="bad_check_result",
    )
    checker = require_text(checker, "a check result needs its checker named", code="blank_checker")
    with transaction(conn):
        check = load(conn, "commissioning_check", check_id)
        if as_str(check, "status") != "pending":
            raise StateError(
                f"check {check_id} already recorded {check['status']}; schedule a recheck instead",
                code="check_recorded",
            )
        kind = as_str(check, "kind")
        refuse_when(
            result == "waived" and kind not in _WAIVABLE,
            f"{kind} evidence cannot be waived; only {' and '.join(_WAIVABLE)} may",
            code="check_not_waivable",
        )
        if result == "waived":
            notes = require_text(
                notes or "", "a waiver needs its justification recorded", code="blank_waiver"
            )
        if result == "failed":
            notes = require_text(
                notes or "",
                "a failure needs what was found, so the recheck knows what to fix",
                code="blank_failure",
            )
        return apply(
            conn,
            "commissioning_check",
            check_id,
            actor,
            status=result,
            checker=checker,
            checked_at=format_ts(moment),
            measured_value=measured_value,
            notes=notes,
        )


def _latest_by_kind(conn: sqlite3.Connection, project_id: int) -> dict[str, Record]:
    rows = conn.execute(
        "SELECT id, kind, status, attempt, checker, checked_at, measured_value"
        " FROM commissioning_checks WHERE commissioning_project_id = ?"
        " ORDER BY kind, attempt",
        (project_id,),
    ).fetchall()
    latest: dict[str, Record] = {}
    for row in rows:
        latest[str(row["kind"])] = {
            "check_id": int(row["id"]),
            "kind": str(row["kind"]),
            "status": str(row["status"]),
            "attempt": int(row["attempt"]),
            "checker": row["checker"],
            "checked_at": row["checked_at"],
            "measured_value": row["measured_value"],
        }
    return latest


def project_readiness(conn: sqlite3.Connection, project_id: int) -> Record:
    """Acceptance readiness from the latest attempt of each kind."""
    project = _project(conn, project_id)
    latest = _latest_by_kind(conn, project_id)
    missing = [kind for kind in REQUIRED_CHECK_KINDS if kind not in latest]
    failed = [kind for kind, check in latest.items() if check["status"] == "failed"]
    pending = [kind for kind, check in latest.items() if check["status"] == "pending"]
    satisfied = [
        kind
        for kind in REQUIRED_CHECK_KINDS
        if kind in latest and latest[kind]["status"] in ("passed", "waived")
    ]
    return {
        "project_id": project_id,
        "status": as_str(project, "status"),
        "checks": [latest[kind] for kind in CHECK_KINDS if kind in latest],
        "missing_required": missing,
        "failed_kinds": sorted(failed),
        "pending_kinds": sorted(pending),
        "required_satisfied": len(satisfied),
        "required_total": len(REQUIRED_CHECK_KINDS),
        "ready": not missing
        and not failed
        and not pending
        and len(satisfied) == len(REQUIRED_CHECK_KINDS),
    }


def accept_project(conn: sqlite3.Connection, project_id: int, *, actor: str, on: date) -> Record:
    """Accept a ready project and bring its site live atomically."""
    with transaction(conn):
        project = _project(conn, project_id)
        _require_open(project, "accept")
        if as_str(project, "status") == "blocked":
            raise StateError(
                f"project {project_id} is blocked ({project['blocked_reason']}); unblock it first",
                code="project_blocked",
            )
        readiness = project_readiness(conn, project_id)
        if not readiness["ready"]:
            raise StateError(
                f"project {project_id} is not ready: missing "
                f"{readiness['missing_required']}, failed "
                f"{readiness['failed_kinds']}, pending "
                f"{readiness['pending_kinds']}",
                code="project_not_ready",
            )
        accepted = apply(
            conn,
            "commissioning_project",
            project_id,
            actor,
            status="accepted",
            accepted_on=on.isoformat(),
        )
        site = load(conn, "site", as_int(project, "site_id"))
        site_live = as_str(site, "status") == "active"
        if not site_live:
            apply(conn, "site", as_int(project, "site_id"), actor, status="active")
        point_id = as_opt_int(project, "charge_point_id")
        if point_id is not None:
            point = load(conn, "charge_point", point_id)
            if as_str(point, "status") in ("offline", "maintenance"):
                apply(conn, "charge_point", point_id, actor, status="online")
        return {
            "project": accepted,
            "site_was_already_live": site_live,
            "accepted_on": on.isoformat(),
            "days_late": max(0, (on - date.fromisoformat(as_str(project, "planned_on"))).days),
        }


def block_project(conn: sqlite3.Connection, project_id: int, *, actor: str, reason: str) -> Record:
    """Block an open project on a named external dependency."""
    reason = require_text(reason, "blocking needs the dependency named", code="blank_block_reason")
    with transaction(conn):
        project = _project(conn, project_id)
        _require_open(project, "block")
        return apply(
            conn,
            "commissioning_project",
            project_id,
            actor,
            status="blocked",
            blocked_reason=reason,
        )


def unblock_project(conn: sqlite3.Connection, project_id: int, *, actor: str) -> Record:
    """Return a blocked project to in-progress work."""
    with transaction(conn):
        project = _project(conn, project_id)
        if as_str(project, "status") != "blocked":
            raise StateError(
                f"project {project_id} is {project['status']}, not blocked", code="not_blocked"
            )
        return apply(
            conn,
            "commissioning_project",
            project_id,
            actor,
            status="in_progress",
            blocked_reason=None,
        )


def reject_project(conn: sqlite3.Connection, project_id: int, *, actor: str, reason: str) -> Record:
    """Reject acceptance outright; a new project starts the evidence again."""
    reason = require_text(reason, "rejection needs its grounds recorded", code="blank_rejection")
    with transaction(conn):
        project = _project(conn, project_id)
        _require_open(project, "reject")
        return apply(
            conn,
            "commissioning_project",
            project_id,
            actor,
            status="rejected",
            rejection_reason=reason,
        )


def overdue_projects(conn: sqlite3.Connection, today: date, *, grace_days: int = 14) -> Record:
    """Open projects past their planned date plus grace, with blockers."""
    refuse_invalid(grace_days < 0, "grace_days must not be negative", code="bad_grace")
    rows = conn.execute(
        "SELECT cp.id, cp.site_id, cp.status, cp.contractor, cp.planned_on,"
        " cp.blocked_reason, s.code AS site_code FROM commissioning_projects cp"
        " JOIN sites s ON s.id = cp.site_id"
        " WHERE cp.status IN ('planned', 'in_progress', 'blocked')"
        " AND cp.planned_on < ? ORDER BY cp.planned_on, cp.id",
        ((today - timedelta(days=grace_days)).isoformat(),),
    ).fetchall()
    projects: list[Record] = []
    for row in rows:
        planned = date.fromisoformat(str(row["planned_on"]))
        readiness = project_readiness(conn, int(row["id"]))
        projects.append(
            {
                "project_id": int(row["id"]),
                "site_code": str(row["site_code"]),
                "status": str(row["status"]),
                "contractor": str(row["contractor"]),
                "planned_on": str(row["planned_on"]),
                "days_overdue": (today - planned).days - grace_days,
                "blocked_reason": row["blocked_reason"],
                "missing_required": readiness["missing_required"],
                "failed_kinds": readiness["failed_kinds"],
            }
        )
    return {
        "today": today.isoformat(),
        "grace_days": grace_days,
        "overdue": projects,
        "overdue_count": len(projects),
        "blocked_count": sum(1 for p in projects if p["status"] == "blocked"),
    }


def commissioning_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Acceptance throughput and first-time pass rate in a period."""
    projects = conn.execute(
        "SELECT status, planned_on, accepted_on FROM commissioning_projects"
        " WHERE planned_on >= ? AND planned_on <= ?",
        (start.isoformat(), end.isoformat()),
    ).fetchall()
    by_status = count_by(row["status"] for row in projects)
    late_days: list[int] = []
    for row in projects:
        if row["accepted_on"]:
            late_days.append(
                max(
                    0,
                    (
                        date.fromisoformat(str(row["accepted_on"]))
                        - date.fromisoformat(str(row["planned_on"]))
                    ).days,
                )
            )
    checks = conn.execute(
        "SELECT kind, status, attempt FROM commissioning_checks"
        " WHERE checked_at >= ? AND checked_at < ?",
        (f"{start.isoformat()}T00:00:00Z", f"{(end + timedelta(days=1)).isoformat()}T00:00:00Z"),
    ).fetchall()
    first_attempts = [row for row in checks if int(row["attempt"]) == 1]
    first_passed = sum(1 for row in first_attempts if row["status"] == "passed")
    by_kind: dict[str, dict[str, int]] = {}
    for row in checks:
        tally = by_kind.setdefault(str(row["kind"]), {})
        tally[str(row["status"])] = tally.get(str(row["status"]), 0) + 1
    return {
        "period": checked_period(start, end),
        "projects_planned": len(projects),
        "by_status": by_status,
        "checks_recorded": len(checks),
        "by_kind": by_kind,
        "first_time_pass_permille": permille_of(first_passed, len(first_attempts))
        if first_attempts
        else None,
        "median_days_late": (sorted(late_days)[len(late_days) // 2] if late_days else None),
    }


def site_commissioning_history(conn: sqlite3.Connection, site_id: int) -> Record:
    """Every acceptance project a site has been through, newest first."""
    commissioned_site = load(conn, "site", site_id)
    rows = conn.execute(
        "SELECT id, charge_point_id, status, contractor, planned_on, accepted_on"
        " FROM commissioning_projects WHERE site_id = ? ORDER BY id DESC",
        (site_id,),
    ).fetchall()
    history: list[Record] = []
    for row in rows:
        readiness = project_readiness(conn, int(row["id"]))
        history.append(
            {
                "project_id": int(row["id"]),
                "charge_point_id": row["charge_point_id"],
                "status": str(row["status"]),
                "contractor": str(row["contractor"]),
                "planned_on": str(row["planned_on"]),
                "accepted_on": row["accepted_on"],
                "required_satisfied": readiness["required_satisfied"],
                "failed_kinds": readiness["failed_kinds"],
            }
        )
    return {
        "site_id": site_id,
        "site_status": as_str(commissioned_site, "status"),
        "projects": history,
        "total_projects": len(history),
        "accepted_projects": sum(1 for p in history if p["status"] == "accepted"),
    }


def commissioning_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Commissioning trend against the previous equal period.

    The commissioning metrics for ``start``..``end`` beside the equal
    window before it, one delta per commissioning metric.
    """
    return period_trend(conn, start, end, commissioning_report)
