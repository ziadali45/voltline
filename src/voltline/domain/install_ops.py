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
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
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
    if supply_type not in SUPPLY_TYPES:
        raise ValidationError(f"unknown supply type {supply_type!r}",
                              code="bad_supply_type")
    if not 1 <= supply_amps <= 400:
        raise ValidationError("supply amps sits outside 1..400",
                              code="bad_supply_amps")
    if cable_run_m < 0:
        raise ValidationError("cable run must not be negative",
                              code="bad_cable_run")
    findings = require_text(findings, "a survey records its findings",
                            code="blank_findings")
    with transaction(conn):
        survey = load(conn, "installation_survey", survey_id)
        require_status(survey, "installation_survey", ("booked",),
                       "record")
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


def cancel_survey(conn: sqlite3.Connection, survey_id: int, *,
                  actor: str) -> Record:
    """Cancel a booked survey that has not happened yet."""
    with transaction(conn):
        survey = load(conn, "installation_survey", survey_id)
        require_status(survey, "installation_survey", ("booked",),
                       "cancel")
        return apply(conn, "installation_survey", survey_id, actor,
                     status="cancelled")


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
        if amount < 0:
            raise ValidationError(f"{label} amount must not be negative",
                                  code="bad_quote_amount")
    if expires_on < issued_on:
        raise ValidationError("a quote cannot expire before it is issued",
                              code="quote_expires_before_issue")
    total = charger_cents + labour_cents + materials_cents - grant_cents
    if total < 0:
        raise ValidationError("the grant cannot exceed the quote total",
                              code="grant_exceeds_quote")
    with transaction(conn):
        survey = load(conn, "installation_survey", survey_id)
        require_status(survey, "installation_survey", ("passed",),
                       "quote against")
        return insert(conn, "installation_quote", actor,
                      installation_survey_id=survey_id, status="draft",
                      charger_cents=charger_cents,
                      labour_cents=labour_cents,
                      materials_cents=materials_cents,
                      grant_cents=grant_cents, total_cents=total,
                      issued_on=issued_on.isoformat(),
                      expires_on=expires_on.isoformat())


def send_quote(conn: sqlite3.Connection, quote_id: int, *,
               actor: str) -> Record:
    """Send a drafted quote to the customer."""
    with transaction(conn):
        quote = load(conn, "installation_quote", quote_id)
        require_status(quote, "installation_quote", ("draft",), "send")
        return apply(conn, "installation_quote", quote_id, actor,
                     status="sent")


def accept_quote(conn: sqlite3.Connection, quote_id: int, *, actor: str,
                 accepted_on: date) -> Record:
    """Accept a sent quote before it expires."""
    with transaction(conn):
        quote = load(conn, "installation_quote", quote_id)
        require_status(quote, "installation_quote", ("sent",), "accept")
        if accepted_on.isoformat() > str(quote["expires_on"]):
            raise StateError(f"quote {quote_id} expired on "
                             f"{quote['expires_on']}",
                             code="quote_expired")
        return apply(conn, "installation_quote", quote_id, actor,
                     status="accepted",
                     accepted_on=accepted_on.isoformat())


def decline_quote(conn: sqlite3.Connection, quote_id: int, *,
                  actor: str) -> Record:
    """Record the customer declining a sent quote."""
    with transaction(conn):
        quote = load(conn, "installation_quote", quote_id)
        require_status(quote, "installation_quote", ("sent",), "decline")
        return apply(conn, "installation_quote", quote_id, actor,
                     status="declined")


def sweep_quotes(conn: sqlite3.Connection, *, actor: str,
                 today: date) -> Record:
    """Expire sent quotes whose expiry date has passed."""
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM installation_quotes WHERE status = 'sent'"
            " AND expires_on < ? ORDER BY id",
            (today.isoformat(),)).fetchall()
        for row in rows:
            apply(conn, "installation_quote", int(row["id"]), actor,
                  status="expired")
        return {"today": today.isoformat(), "expired": len(rows),
                "quote_ids": [int(row["id"]) for row in rows]}


def schedule_visit(conn: sqlite3.Connection, quote_id: int, *,
                   actor: str, kind: str, visit_on: date,
                   engineer: str | None = None) -> Record:
    """Schedule an install visit against an accepted quote."""
    if kind not in VISIT_KINDS:
        raise ValidationError(f"unknown visit kind {kind!r}",
                              code="bad_visit_kind")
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


def complete_visit(conn: sqlite3.Connection, visit_id: int, *,
                   actor: str, outcome_note: str,
                   charger_serial: str | None = None,
                   commissioned_kw: int | None = None) -> Record:
    """Complete a visit; installs record serial and power."""
    note = require_text(outcome_note, "a completed visit states outcome",
                        code="blank_outcome")
    with transaction(conn):
        visit = load(conn, "installation_visit", visit_id)
        require_status(visit, "installation_visit", ("scheduled",),
                       "complete")
        if visit["kind"] == "install" and not (charger_serial or "").strip():
            raise ValidationError("an install records the charger serial",
                                  code="blank_charger_serial")
        if commissioned_kw is not None and not 1 <= commissioned_kw <= 350:
            raise ValidationError("commissioned kW sits outside 1..350",
                                  code="bad_commissioned_kw")
        return apply(conn, "installation_visit", visit_id, actor,
                     status="completed", outcome_note=note,
                     charger_serial=charger_serial,
                     commissioned_kw=commissioned_kw)


def fail_visit(conn: sqlite3.Connection, visit_id: int, *, actor: str,
               reason: str) -> Record:
    """Fail a scheduled visit, with grounds for the rebook."""
    grounds = require_text(reason, "failing a visit states why",
                           code="blank_visit_failure")
    with transaction(conn):
        visit = load(conn, "installation_visit", visit_id)
        require_status(visit, "installation_visit", ("scheduled",),
                       "fail")
        return apply(conn, "installation_visit", visit_id, actor,
                     status="failed", failure_reason=grounds)


def cancel_visit(conn: sqlite3.Connection, visit_id: int, *,
                 actor: str) -> Record:
    """Cancel a scheduled visit before the engineer travels."""
    with transaction(conn):
        visit = load(conn, "installation_visit", visit_id)
        require_status(visit, "installation_visit", ("scheduled",),
                       "cancel")
        return apply(conn, "installation_visit", visit_id, actor,
                     status="cancelled")

