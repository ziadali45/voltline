"""Home installation operations: survey, quote, visit, commission.

Money on a quote is computed once from its parts minus any
grant, and frozen at issue. A looped service or a supply under
60 amps fails the survey outright — quoting against it would
sell an install the network operator will not energise.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    count_by,
    grouped_counts,
    horizon_after,
    horizon_window,
    insert,
    load,
    permille_of,
    require_choice,
    require_status,
    require_text,
    rows_total,
    sweep_due,
)
from voltline.domain.family import grouped_sum, load_in_status, refuse_when
from voltline.errors import StateError, ValidationError
from voltline.queries import grouped_rows
from voltline.specs_install import SUPPLY_TYPES, VISIT_KINDS
from voltline.store import Record, transaction

MIN_SUPPLY_AMPS = 60


def book_survey(conn: sqlite3.Connection, *, actor: str, customer_id: int,
                address: str, survey_on: date) -> Record:
    """Book a home survey; one live survey per customer address."""
    address = require_text(address, "a survey names the address",
                           code="blank_address")
    with transaction(conn):
        surveyed_customer = load(conn, "customer", customer_id)
        live = conn.execute(
            "SELECT id FROM installation_surveys WHERE customer_id = ?"
            " AND address = ? AND status = 'booked'",
            (as_int(surveyed_customer, "id"), address)).fetchone()
        if live is not None:
            raise StateError(f"survey {live['id']} is already booked for "
                             "this address", code="survey_already_booked")
        return insert(conn, "installation_survey", actor,
                      customer_id=customer_id, status="booked",
                      address=address, survey_on=survey_on.isoformat(),
                      consumer_unit_upgrade=False)


def record_survey(conn: sqlite3.Connection, survey_id: int, *,
                  actor: str, supply_type: str, supply_amps: int,
                  cable_run_m: int, findings: str,
                  consumer_unit_upgrade: bool = False) -> Record:
    """Record survey findings; weak supply fails the survey."""
    require_choice(supply_type, SUPPLY_TYPES, "supply type", code="bad_supply_type")
    refuse_when(not (1 <= supply_amps <= 400), "supply amps sits outside 1..400",
                code="bad_supply_amps", error=ValidationError)
    refuse_when(cable_run_m < 0, "cable run must not be negative", code="bad_cable_run",
                error=ValidationError)
    findings = require_text(findings, "a survey records its findings",
                            code="blank_findings")
    with transaction(conn):
        load_in_status(conn, "installation_survey", survey_id, ("booked",),
                    f"cannot record installation_survey {survey_id} while it is" " {status}"
                    " (allowed: booked)", code="invalid_state")
        failure = None
        if supply_type == "looped_service":
            failure = "looped service needs network operator unlooping"
        elif supply_amps < MIN_SUPPLY_AMPS:
            failure = (f"supply of {supply_amps}A is below the "
                       f"{MIN_SUPPLY_AMPS}A minimum")
        return apply(conn, "installation_survey", survey_id, actor,
                     status="failed" if failure else "passed",
                     supply_type=supply_type, supply_amps=supply_amps,
                     cable_run_m=cable_run_m, findings=findings,
                     consumer_unit_upgrade=consumer_unit_upgrade,
                     failure_reason=failure)


def cancel_survey(conn: sqlite3.Connection, survey_id: int, *, actor: str) -> Record:
    """Cancel a booked survey that has not happened yet."""
    with transaction(conn):
        load_in_status(conn, "installation_survey", survey_id, ("booked",),
                    f"cannot cancel installation_survey {survey_id} while it is" " {status}"
                    " (allowed: booked)", code="invalid_state")
        return apply(conn, "installation_survey", survey_id, actor, status="cancelled")


def draft_quote(conn: sqlite3.Connection, survey_id: int, *, actor: str,
                charger_cents: int, labour_cents: int,
                issued_on: date, expires_on: date,
                materials_cents: int = 0,
                grant_cents: int = 0) -> Record:
    """Draft a quote against a passed survey, total computed."""
    for label, amount in (("charger", charger_cents),
                          ("labour", labour_cents),
                          ("materials", materials_cents),
                          ("grant", grant_cents)):
        refuse_when(amount < 0, f"{label} amount must not be negative", code="bad_quote_amount",
                    error=ValidationError)
    refuse_when(expires_on < issued_on, "a quote cannot expire before it is issued",
                code="quote_expires_before_issue", error=ValidationError)
    total = charger_cents + labour_cents + materials_cents - grant_cents
    refuse_when(total < 0, "the grant cannot exceed the quote total", code="grant_exceeds_quote",
                error=ValidationError)
    with transaction(conn):
        load_in_status(conn, "installation_survey", survey_id, ("passed",),
                    f"cannot quote against installation_survey {survey_id} while it is" " {status}"
                    " (allowed: passed)", code="invalid_state")
        return insert(conn, "installation_quote", actor,
                      installation_survey_id=survey_id, status="draft",
                      charger_cents=charger_cents,
                      labour_cents=labour_cents,
                      materials_cents=materials_cents,
                      grant_cents=grant_cents, total_cents=total,
                      issued_on=issued_on.isoformat(), expires_on=expires_on.isoformat())


def send_quote(conn: sqlite3.Connection, quote_id: int, *, actor: str) -> Record:
    """Send a drafted quote to the customer."""
    with transaction(conn):
        load_in_status(conn, "installation_quote", quote_id, ("draft",),
                    f"cannot send installation_quote {quote_id} while it is" " {status} (allowed:"
                    " draft)", code="invalid_state")
        return apply(conn, "installation_quote", quote_id, actor, status="sent")


def accept_quote(conn: sqlite3.Connection, quote_id: int, *, actor: str,
                 accepted_on: date) -> Record:
    """Accept a sent quote before it expires."""
    with transaction(conn):
        quote = load_in_status(conn, "installation_quote", quote_id, ("sent",),
                    f"cannot accept installation_quote {quote_id} while it is" " {status}"
                    " (allowed: sent)", code="invalid_state")
        if accepted_on.isoformat() > str(quote["expires_on"]):
            raise StateError(f"quote {quote_id} expired on "
                             f"{quote['expires_on']}",
                             code="quote_expired")
        return apply(conn, "installation_quote", quote_id, actor, status="accepted",
                     accepted_on=accepted_on.isoformat())


def decline_quote(conn: sqlite3.Connection, quote_id: int, *, actor: str) -> Record:
    """Record the customer declining a sent quote."""
    with transaction(conn):
        load_in_status(conn, "installation_quote", quote_id, ("sent",),
                    f"cannot decline installation_quote {quote_id} while it is" " {status}"
                    " (allowed: sent)", code="invalid_state")
        return apply(conn, "installation_quote", quote_id, actor, status="declined")


def sweep_quotes(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Expire sent quotes whose expiry date has passed."""
    ids = sweep_due(conn, "installation_quote", actor=actor,
                    date_field="expires_on", before=today,
                    from_statuses=("sent",), target="expired")
    return {"today": today.isoformat(), "expired": len(ids), "quote_ids": ids}


def schedule_visit(conn: sqlite3.Connection, quote_id: int, *,
                   actor: str, kind: str, visit_on: date,
                   engineer: str | None = None) -> Record:
    """Schedule an install visit against an accepted quote."""
    require_choice(kind, VISIT_KINDS, "visit kind", code="bad_visit_kind")
    with transaction(conn):
        quote = load(conn, "installation_quote", quote_id)
        if kind == "install":
            require_status(quote, "installation_quote", ("accepted",),
                           "schedule installs against")
        clash = conn.execute(
            "SELECT id FROM installation_visits"
            " WHERE installation_quote_id = ? AND kind = ?"
            " AND status = 'scheduled'", (quote_id, kind)).fetchone()
        if clash is not None:
            raise StateError(f"visit {clash['id']} already schedules a "
                             f"{kind} for this quote",
                             code="visit_already_scheduled")
        return insert(conn, "installation_visit", actor,
                      installation_quote_id=quote_id, kind=kind,
                      status="scheduled", visit_on=visit_on.isoformat(),
                      engineer=engineer)


def complete_visit(conn: sqlite3.Connection, visit_id: int, *, actor: str, outcome_note: str,
                   charger_serial: str | None = None,
                   commissioned_kw: int | None = None) -> Record:
    """Complete a visit; installs record serial and power."""
    note = require_text(outcome_note, "a completed visit states outcome",
                        code="blank_outcome")
    with transaction(conn):
        visit = load_in_status(conn, "installation_visit", visit_id, ("scheduled",),
                    f"cannot complete installation_visit {visit_id} while it is" " {status}"
                    " (allowed: scheduled)", code="invalid_state")
        refuse_when(visit["kind"] == "install" and not (charger_serial or "").strip(),
                    "an install records the charger serial", code="blank_charger_serial",
                    error=ValidationError)
        if commissioned_kw is not None and not 1 <= commissioned_kw <= 350:
            raise ValidationError("commissioned kW sits outside 1..350",
                                  code="bad_commissioned_kw")
        return apply(conn, "installation_visit", visit_id, actor,
                     status="completed", outcome_note=note,
                     charger_serial=charger_serial,
                     commissioned_kw=commissioned_kw)


def fail_visit(conn: sqlite3.Connection, visit_id: int, *, actor: str, reason: str) -> Record:
    """Fail a scheduled visit, with grounds for the rebook."""
    grounds = require_text(reason, "failing a visit states why",
                           code="blank_visit_failure")
    with transaction(conn):
        load_in_status(conn, "installation_visit", visit_id, ("scheduled",),
                    f"cannot fail installation_visit {visit_id} while it is" " {status} (allowed:"
                    " scheduled)", code="invalid_state")
        return apply(conn, "installation_visit", visit_id, actor,
                     status="failed", failure_reason=grounds)


def cancel_visit(conn: sqlite3.Connection, visit_id: int, *, actor: str) -> Record:
    """Cancel a scheduled visit before the engineer travels."""
    with transaction(conn):
        load_in_status(conn, "installation_visit", visit_id, ("scheduled",),
                    f"cannot cancel installation_visit {visit_id} while it is" " {status}"
                    " (allowed: scheduled)", code="invalid_state")
        return apply(conn, "installation_visit", visit_id, actor, status="cancelled")


def customer_installations(conn: sqlite3.Connection, customer_id: int, today: date) -> Record:
    """One customer: surveys, quotes and visits in flight."""
    load(conn, "customer", customer_id)
    surveys = conn.execute(
        "SELECT id, status FROM installation_surveys"
        " WHERE customer_id = ?", (customer_id,)).fetchall()
    survey_ids = [int(row["id"]) for row in surveys]
    quotes = conn.execute(
        "SELECT q.status AS status, COUNT(*) AS n,"
        " SUM(q.total_cents) AS total"
        " FROM installation_quotes q"
        " JOIN installation_surveys s" " ON s.id = q.installation_survey_id"
        " WHERE s.customer_id = ? GROUP BY q.status",
        (customer_id,)).fetchall()
    visits = conn.execute(
        "SELECT v.status AS status, COUNT(*) AS n"
        " FROM installation_visits v" " JOIN installation_quotes q"
        " ON q.id = v.installation_quote_id"
        " JOIN installation_surveys s" " ON s.id = q.installation_survey_id"
        " WHERE s.customer_id = ? GROUP BY v.status",
        (customer_id,)).fetchall()
    return {"customer_id": customer_id, "today": today.isoformat(), "surveys": len(surveys),
            "surveys_by_status": count_by(
                row["status"] for row in surveys),
            "quotes": rows_total(quotes),
            "quotes_by_status": grouped_counts(quotes),
            "accepted_cents": sum(
                int(row["total"]) for row in quotes
                if row["status"] == "accepted"), "visits": rows_total(visits),
            "visits_by_status": grouped_counts(visits), "survey_ids": survey_ids}


def visits_due(conn: sqlite3.Connection, today: date, *, within_days: int = 14) -> Record:
    """Scheduled visits inside the horizon, soonest first."""
    visit_horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT v.id, v.kind, v.visit_on, v.engineer, s.address"
        " FROM installation_visits v"
        " JOIN installation_quotes q ON q.id = v.installation_quote_id"
        " JOIN installation_surveys s ON s.id = q.installation_survey_id"
        " WHERE v.status = 'scheduled' AND v.visit_on <= ?"
        " ORDER BY v.visit_on, v.id",
        (visit_horizon.isoformat(),)).fetchall()
    due = [{"visit_id": int(row["id"]), "kind": str(row["kind"]),
            "visit_on": str(row["visit_on"]),
            "engineer": row["engineer"],
            "address": str(row["address"]),
            "overdue": str(row["visit_on"]) < today.isoformat()}
           for row in rows]
    return {**horizon_window(today, within_days), "due": due, "visit_count": len(due)}


def install_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Survey pass rate and quote conversion for a period."""
    install_period = checked_period(start, end)
    surveys = grouped_rows(conn, "installation_survey", "status", date_field="survey_on",
                period=(start.isoformat(), end.isoformat()))
    quotes = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(total_cents) AS cents" " FROM installation_quotes"
        " WHERE issued_on >= ? AND issued_on <= ? GROUP BY status",
        (start.isoformat(), end.isoformat())).fetchall()
    visits = grouped_rows(conn, "installation_visit", "status", date_field="visit_on",
                period=(start.isoformat(), end.isoformat()))
    decided_surveys = sum(int(row["n"]) for row in surveys
                          if row["status"] in ("passed", "failed"))
    passed = grouped_sum(surveys, "status", "passed", "n")
    decided_quotes = sum(int(row["n"]) for row in quotes
                         if row["status"] in ("accepted", "declined",
                                              "expired"))
    accepted = grouped_sum(quotes, "status", "accepted", "n")
    return {"period": install_period,
            "surveys": rows_total(surveys),
            "survey_pass_permille": permille_of(passed, decided_surveys)
            if decided_surveys else None,
            "quotes": rows_total(quotes),
            "quote_conversion_permille": permille_of(accepted,
                                                     decided_quotes)
            if decided_quotes else None,
            "accepted_cents": grouped_sum(quotes, "status", "accepted", "cents"),
            "visits": rows_total(visits),
            "visits_by_status": grouped_counts(visits)}
