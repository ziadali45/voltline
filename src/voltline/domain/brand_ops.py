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
    count_by,
    horizon_after,
    horizon_window,
    insert,
    load,
    require_status,
    require_text,
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def file_trademark(conn: sqlite3.Connection, *, actor: str, mark: str,
                   jurisdiction: str, classes: str, filed_on: date,
                   expires_on: date) -> Record:
    """File a trade mark application."""
    if expires_on < filed_on:
        raise ValidationError("a mark cannot expire before filing",
                              code="mark_expires_before_filed")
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


def register_mark(conn: sqlite3.Connection, mark_id: int, *,
                  actor: str) -> Record:
    """Mark an application registered."""
    return transition(conn, "trademark", mark_id, actor=actor,
                      allowed=("pending", "opposed"),
                      target="registered", verb="register")


def renew_mark(conn: sqlite3.Connection, mark_id: int, *,
               actor: str, years: int = 10) -> Record:
    """Renew a registered mark from its current expiry."""
    if years < 1:
        raise ValidationError("renewal is at least a year",
                              code="bad_renewal_years")
    with transaction(conn):
        mark = load(conn, "trademark", mark_id)
        require_status(mark, "trademark", ("registered",), "renew")
        expiry = date.fromisoformat(str(mark["expires_on"]))
        return apply(conn, "trademark", mark_id, actor,
                     expires_on=(expiry + timedelta(
                         days=365 * years)).isoformat())


def register_domain(conn: sqlite3.Connection, *, actor: str,
                    domain: str, registrar: str,
                    registered_on: date, expires_on: date,
                    renewal_cents: int = 0) -> Record:
    """Record a domain registration."""
    if expires_on < registered_on:
        raise ValidationError("a domain cannot expire before "
                              "registration",
                              code="domain_expires_before_registered")
    domain_name = require_text(domain, "a registration names its "
                               "domain", code="blank_domain").lower()
    if "." not in domain_name:
        raise ValidationError("a domain contains a dot",
                              code="bad_domain")
    domain_registrar = require_text(
        registrar, "a registration names its registrar",
        code="blank_registrar")
    with transaction(conn):
        clash = conn.execute(
            "SELECT id FROM domain_registrations WHERE domain = ?",
            (domain_name,)).fetchone()
        if clash is not None:
            raise StateError(f"domain {domain_name} already held",
                             code="domain_held")
        return insert(conn, "domain_registration", actor,
                      status="active", domain=domain_name,
                      registrar=domain_registrar,
                      registered_on=registered_on.isoformat(),
                      expires_on=expires_on.isoformat(),
                      renewal_cents=renewal_cents)


def renew_domain(conn: sqlite3.Connection, domain_id: int, *,
                 actor: str, years: int = 1) -> Record:
    """Renew a domain from its current expiry."""
    if years < 1:
        raise ValidationError("renewal is at least a year",
                              code="bad_renewal_years")
    with transaction(conn):
        domain = load(conn, "domain_registration", domain_id)
        require_status(domain, "domain_registration",
                       ("active", "expiring"), "renew")
        expiry = date.fromisoformat(str(domain["expires_on"]))
        return apply(conn, "domain_registration", domain_id, actor,
                     status="active",
                     expires_on=(expiry + timedelta(
                         days=365 * years)).isoformat())


def licence_brand(conn: sqlite3.Connection, *, actor: str,
                  licensee: str, starts_on: date, ends_on: date,
                  royalty_bps: int = 0,
                  trademark_id: int | None = None) -> Record:
    """Draft a brand licence for a partner."""
    if ends_on < starts_on:
        raise ValidationError("a licence cannot end before it starts",
                              code="licence_ends_before_start")
    if not 0 <= royalty_bps <= 10000:
        raise ValidationError("royalty sits outside 0..10000 bps",
                              code="bad_royalty_bps")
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
                      starts_on=starts_on.isoformat(),
                      ends_on=ends_on.isoformat())


def activate_licence(conn: sqlite3.Connection, licence_id: int, *,
                     actor: str) -> Record:
    """Activate a drafted licence."""
    return transition(conn, "licence_agreement", licence_id,
                      actor=actor, allowed=("draft",),
                      target="active", verb="activate")


def renewals_due(conn: sqlite3.Connection, today: date, *,
                 within_days: int = 90) -> Record:
    """Marks and domains expiring inside the horizon."""
    window = horizon_window(today, within_days)
    horizon = horizon_after(today, within_days).isoformat()
    marks = conn.execute(
        "SELECT * FROM trademarks WHERE status = 'registered'"
        " AND expires_on <= ? ORDER BY expires_on",
        (horizon,)).fetchall()
    domains = conn.execute(
        "SELECT * FROM domain_registrations WHERE status = 'active'"
        " AND expires_on <= ? ORDER BY expires_on",
        (horizon,)).fetchall()
    return {"mark_count": len(marks), "domain_count": len(domains),
            **window, "marks": [dict(row) for row in marks],
            "domains": [dict(row) for row in domains]}


def brand_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Marks, domains and licences expiring in a period."""
    brand_period = checked_period(start, end)
    marks = conn.execute(
        "SELECT status, jurisdiction FROM trademarks"
        " WHERE expires_on >= ? AND expires_on <= ?",
        (brand_period[0], brand_period[1])).fetchall()
    domains = conn.execute(
        "SELECT status, renewal_cents FROM domain_registrations"
        " WHERE expires_on >= ? AND expires_on <= ?",
        (brand_period[0], brand_period[1])).fetchall()
    return {"period": brand_period, "mark_count": len(marks),
            "marks_by_jurisdiction": count_by(
                row["jurisdiction"] for row in marks),
            "domain_count": len(domains),
            "renewal_cents": sum(int(row["renewal_cents"])
                                 for row in domains)}
