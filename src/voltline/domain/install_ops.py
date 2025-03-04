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
from voltline.specs_install import SUPPLY_TYPES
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

