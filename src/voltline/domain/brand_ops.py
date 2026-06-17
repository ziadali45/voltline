"""Brand operations: marks, domains and licences.

Renewals extend expiry from the current expiry date, not the
payment date, so early renewal never shortens protection.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    horizon_after,
    horizon_window,
    insert,
    load,
    require_text,
    rows_total,
)
from voltline.domain.family import load_in_status, move_record, refuse_when, require_unique
from voltline.errors import ValidationError
from voltline.queries import due_rows, grouped_rows
from voltline.store import Record, transaction


def file_trademark(conn: sqlite3.Connection, *, actor: str, mark: str,
                   jurisdiction: str, classes: str, filed_on: date,
                   expires_on: date) -> Record:
    """File a trade mark application."""
    refuse_when(expires_on < filed_on, "a mark cannot expire before filing",
                code="mark_expires_before_filed", error=ValidationError)
    mark_text = require_text(mark, "a mark states its text",
                             code="blank_mark")
    mark_jurisdiction = require_text(
        jurisdiction, "a mark names its jurisdiction",
        code="blank_jurisdiction")
    mark_classes = require_text(classes, "a mark lists its classes",
                                code="blank_classes")
    with transaction(conn):
        return insert(conn, "trademark", actor, status="pending",
                      mark=mark_text, jurisdiction=mark_jurisdiction,
                      classes=mark_classes,
                      filed_on=filed_on.isoformat(),
                      expires_on=expires_on.isoformat())


def register_mark(conn: sqlite3.Connection, mark_id: int, *, actor: str) -> Record:
    """Mark an application registered."""
    return move_record(conn, "trademark", mark_id, actor, ("pending", "opposed"), "registered",
                       f"cannot register trademark {mark_id} while it is" " {status} (allowed:"
                       " pending, opposed)", code="invalid_state")


def renew_mark(conn: sqlite3.Connection, mark_id: int, *,
               actor: str, years: int = 10) -> Record:
    """Renew a registered mark from its current expiry."""
    refuse_when(years < 1, "renewal is at least a year", code="bad_renewal_years",
                error=ValidationError)
    with transaction(conn):
        mark = load_in_status(conn, "trademark", mark_id, ("registered",),
                              f"cannot renew trademark {mark_id} while it is" " {status} (allowed:"
                              " registered)", code="invalid_state")
        expiry = date.fromisoformat(str(mark["expires_on"]))
        return apply(conn, "trademark", mark_id, actor,
                     expires_on=(expiry + timedelta( days=365 * years)).isoformat())


def register_domain(conn: sqlite3.Connection, *, actor: str,
                    domain: str, registrar: str,
                    registered_on: date, expires_on: date,
                    renewal_cents: int = 0) -> Record:
    """Record a domain registration."""
    refuse_when(expires_on < registered_on, "a domain cannot expire before registration",
                code="domain_expires_before_registered", error=ValidationError)
    domain_name = require_text(domain, "a registration names its "
                               "domain", code="blank_domain").lower()
    refuse_when("." not in domain_name, "a domain contains a dot", code="bad_domain",
                error=ValidationError)
    domain_registrar = require_text(
        registrar, "a registration names its registrar",
        code="blank_registrar")
    with transaction(conn):
        require_unique(conn, "domain_registration", f"domain {domain_name} already held",
                       code="domain_held", domain=domain_name)
        return insert(conn, "domain_registration", actor,
                      status="active", domain=domain_name,
                      registrar=domain_registrar,
                      registered_on=registered_on.isoformat(),
                      expires_on=expires_on.isoformat(), renewal_cents=renewal_cents)


def renew_domain(conn: sqlite3.Connection, domain_id: int, *,
                 actor: str, years: int = 1) -> Record:
    """Renew a domain from its current expiry."""
    refuse_when(years < 1, "renewal is at least a year", code="bad_renewal_years",
                error=ValidationError)
    with transaction(conn):
        domain = load_in_status(conn, "domain_registration", domain_id, ("active", "expiring"),
                                f"cannot renew domain_registration {domain_id} while it"
                                " is" " {status} (allowed: active, expiring)", code="invalid_state")
        expiry = date.fromisoformat(str(domain["expires_on"]))
        return apply(conn, "domain_registration", domain_id, actor,
                     status="active", expires_on=(expiry + timedelta(
                         days=365 * years)).isoformat())


def licence_brand(conn: sqlite3.Connection, *, actor: str,
                  licensee: str, starts_on: date, ends_on: date,
                  royalty_bps: int = 0,
                  trademark_id: int | None = None) -> Record:
    """Draft a brand licence for a partner."""
    refuse_when(ends_on < starts_on, "a licence cannot end before it starts",
                code="licence_ends_before_start", error=ValidationError)
    refuse_when(not (0 <= royalty_bps <= 10000), "royalty sits outside 0..10000 bps",
                code="bad_royalty_bps", error=ValidationError)
    named_licensee = require_text(licensee, "a licence names licensee",
                                  code="blank_licensee")
    with transaction(conn):
        linked_mark_id = None
        if trademark_id is not None:
            linked = load(conn, "trademark", trademark_id)
            linked_mark_id = as_int(linked, "id")
        return insert(conn, "licence_agreement", actor,
                      trademark_id=linked_mark_id, status="draft",
                      licensee=named_licensee,
                      royalty_bps=royalty_bps,
                      starts_on=starts_on.isoformat(), ends_on=ends_on.isoformat())


def activate_licence(conn: sqlite3.Connection, licence_id: int, *, actor: str) -> Record:
    """Activate a drafted licence."""
    return move_record(conn, "licence_agreement", licence_id, actor, ("draft",), "active",
                       f"cannot activate licence_agreement {licence_id} while it is" " {status}"
                       " (allowed: draft)", code="invalid_state")


def renewals_due(conn: sqlite3.Connection, today: date, *, within_days: int = 90) -> Record:
    """Marks and domains expiring inside the horizon."""
    window = horizon_window(today, within_days)
    horizon = horizon_after(today, within_days).isoformat()
    marks = due_rows(conn, "trademark", statuses=("registered",), date_field="expires_on",
                     horizon=horizon)
    domains = due_rows(conn, "domain_registration", statuses=("active",), date_field="expires_on",
                       horizon=horizon)
    return {"mark_count": len(marks), "domain_count": len(domains),
            **window, "marks": [dict(row) for row in marks],
            "domains": [dict(row) for row in domains]}


def brand_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Marks, domains and licences expiring in a period."""
    brand_period = checked_period(start, end)
    marks = grouped_rows(conn, "trademark", "jurisdiction", date_field="expires_on",
                         period=brand_period)
    domains = conn.execute(
        "SELECT COUNT(*) AS n," " COALESCE(SUM(renewal_cents), 0) AS cents"
        " FROM domain_registrations"
        " WHERE expires_on >= ? AND expires_on <= ?",
        (brand_period[0], brand_period[1])).fetchone()
    return {"period": brand_period,
            "mark_count": rows_total(marks),
            "marks_by_jurisdiction": {row["jurisdiction"]:
                                      int(row["n"]) for row in marks},
            "domain_count": int(domains["n"]),
            "renewal_cents": int(domains["cents"])}
