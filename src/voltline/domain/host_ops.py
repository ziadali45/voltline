"""Host operations: revenue-share statements from real sessions.

A statement is arithmetic over the site's completed sessions in
the period: gross takings, the host's basis-point share, and a
top-up to the monthly floor prorated by days when the share
falls short. Payouts settle an issued statement in parts; the
statement flips to paid only when recorded payouts cover it,
and reversing a payout reopens exactly the amount reversed.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def draft_agreement(conn: sqlite3.Connection, *, actor: str, site_id: int,
                    host_name: str, revenue_share_bps: int,
                    starts_on: date, ends_on: date,
                    minimum_monthly_cents: int = 0,
                    payment_terms_days: int = 30,
                    host_email: str | None = None) -> Record:
    """Draft a revenue-share agreement for a site's host."""
    host_name = require_text(host_name, "an agreement names its host",
                             code="blank_host_name")
    if not 0 <= revenue_share_bps <= 10_000:
        raise ValidationError(f"share {revenue_share_bps} bps sits outside "
                              "0..10000", code="bad_share_bps")
    if minimum_monthly_cents < 0 or not 0 <= payment_terms_days <= 180:
        raise ValidationError("minimum and payment terms must be sane",
                              code="bad_agreement_terms")
    if ends_on <= starts_on:
        raise ValidationError(f"agreement ends {ends_on} no later than it "
                              f"starts {starts_on}", code="bad_agreement_term")
    with transaction(conn):
        load(conn, "site", site_id)
        return insert(conn, "host_agreement", actor, site_id=site_id,
                      status="draft", host_name=host_name,
                      host_email=host_email,
                      revenue_share_bps=revenue_share_bps,
                      minimum_monthly_cents=minimum_monthly_cents,
                      starts_on=starts_on.isoformat(),
                      ends_on=ends_on.isoformat(),
                      payment_terms_days=payment_terms_days)


def activate_agreement(conn: sqlite3.Connection, agreement_id: int, *,
                       actor: str) -> Record:
    """Activate an agreement; one active host per site at a time."""
    with transaction(conn):
        agreement = load(conn, "host_agreement", agreement_id)
        require_status(agreement, "host_agreement", ("draft", "suspended"),
                       "activate")
        clash = conn.execute(
            "SELECT id FROM host_agreements WHERE site_id = ?"
            " AND status = 'active' AND id != ?"
            " AND starts_on <= ? AND ends_on >= ?",
            (as_int(agreement, "site_id"), agreement_id,
             as_str(agreement, "ends_on"),
             as_str(agreement, "starts_on"))).fetchone()
        if clash is not None:
            raise StateError(f"agreement {clash['id']} already pays this "
                             "site's host for an overlapping term",
                             code="host_agreement_overlap")
        return apply(conn, "host_agreement", agreement_id, actor,
                     status="active")


def suspend_agreement(conn: sqlite3.Connection, agreement_id: int, *,
                      actor: str, reason: str) -> Record:
    """Suspend an active agreement while a dispute is sorted out."""
    require_text(reason, "suspending an agreement states why",
                 code="blank_suspension")
    with transaction(conn):
        agreement = load(conn, "host_agreement", agreement_id)
        require_status(agreement, "host_agreement", ("active",), "suspend")
        return apply(conn, "host_agreement", agreement_id, actor,
                     status="suspended")


def end_agreement(conn: sqlite3.Connection, agreement_id: int, *,
                  actor: str, ended_on: date, reason: str) -> Record:
    """End an agreement early, with the grounds recorded."""
    grounds = require_text(reason, "ending an agreement states why",
                           code="blank_ending")
    with transaction(conn):
        agreement = load(conn, "host_agreement", agreement_id)
        require_status(agreement, "host_agreement",
                       ("draft", "active", "suspended"), "end")
        if ended_on.isoformat() < as_str(agreement, "starts_on"):
            raise ValidationError("an agreement cannot end before it starts",
                                  code="ended_before_start")
        return apply(conn, "host_agreement", agreement_id, actor,
                     status="ended", ended_on=ended_on.isoformat(),
                     ended_reason=grounds)

