"""Insurance operations: activation, premium schedule, claims.

Activating a policy splits the annual premium into monthly
instalments with the rounding remainder on the first, so
the schedule sums exactly. Claims check the incident date
against the term at report time; settlement applies the
excess and the sum-insured cap arithmetically rather than
trusting the assessor's arithmetic.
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
    refuse_if_exists,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.specs_insurance import COVER_KINDS
from voltline.store import Record, transaction
from voltline.timeutil import add_months


def quote_policy(conn: sqlite3.Connection, *, actor: str, insurer: str,
                 policy_number: str, cover_kind: str, starts_on: date,
                 ends_on: date, sum_insured_cents: int,
                 annual_premium_cents: int, excess_cents: int = 0,
                 site_id: int | None = None,
                 broker: str | None = None) -> Record:
    """Record a quoted policy; activation starts cover and premiums."""
    insurer = require_text(insurer, "a policy needs its insurer",
                           code="blank_insurer")
    policy_number = require_text(policy_number,
                                 "a policy needs its number",
                                 code="blank_policy_number")
    if cover_kind not in COVER_KINDS:
        raise ValidationError(f"unknown cover kind {cover_kind!r}",
                              code="bad_cover_kind")
    if ends_on <= starts_on:
        raise ValidationError(f"policy ends {ends_on} no later than it "
                              f"starts {starts_on}", code="bad_policy_term")
    if min(sum_insured_cents, annual_premium_cents, excess_cents) < 0:
        raise ValidationError("insured sum, premium and excess must not be "
                              "negative", code="bad_policy_amount")
    if excess_cents >= sum_insured_cents and sum_insured_cents:
        raise ValidationError("an excess at or above the sum insured covers "
                              "nothing", code="excess_too_high")
    with transaction(conn):
        if site_id is not None:
            load(conn, "site", site_id)
        refuse_if_exists(
            conn, "SELECT id FROM insurance_policies WHERE policy_number = ?",
            (policy_number,),
            f"policy number {policy_number} already exists as policy {{id}}",
            code="policy_taken")
        return insert(conn, "insurance_policy", actor, site_id=site_id,
                      insurer=insurer, policy_number=policy_number,
                      cover_kind=cover_kind, status="quoted",
                      starts_on=starts_on.isoformat(),
                      ends_on=ends_on.isoformat(),
                      sum_insured_cents=sum_insured_cents,
                      excess_cents=excess_cents,
                      annual_premium_cents=annual_premium_cents, broker=broker)


def activate_policy(conn: sqlite3.Connection, policy_id: int, *,
                    actor: str, instalments: int = 12) -> Record:
    """Activate cover and split the premium into monthly instalments."""
    if not 1 <= instalments <= 12:
        raise ValidationError("premium instalments must be 1..12",
                              code="bad_instalments")
    with transaction(conn):
        policy = load(conn, "insurance_policy", policy_id)
        if as_str(policy, "status") != "quoted":
            raise StateError(f"policy {policy_id} is {policy['status']}, "
                             "not quoted", code="policy_not_quoted")
        premium = as_int(policy, "annual_premium_cents")
        base, remainder = divmod(premium, instalments)
        start = date.fromisoformat(as_str(policy, "starts_on"))
        for index in range(instalments):
            insert(conn, "premium_instalment", actor,
                   insurance_policy_id=policy_id, status="due",
                   due_on=add_months(start, index).isoformat(),
                   amount_cents=base + (remainder if index == 0 else 0))
        updated = apply(conn, "insurance_policy", policy_id, actor,
                        status="active")
        return {"policy": updated, "instalments_created": instalments,
                "first_instalment_cents": base + remainder,
                "regular_instalment_cents": base}


def pay_premium(conn: sqlite3.Connection, instalment_id: int, *, actor: str,
                paid_on: date, payment_reference: str) -> Record:
    """Mark a premium instalment paid."""
    payment_reference = require_text(payment_reference,
                                     "premium payment needs its reference",
                                     code="blank_payment_reference")
    with transaction(conn):
        instalment = load(conn, "premium_instalment", instalment_id)
        if as_str(instalment, "status") not in ("due", "overdue"):
            raise StateError(f"instalment {instalment_id} is "
                             f"{instalment['status']}; only due premium pays",
                             code="premium_not_due")
        return apply(conn, "premium_instalment", instalment_id, actor,
                     status="paid", paid_on=paid_on.isoformat(),
                     payment_reference=payment_reference)


def sweep_premiums(conn: sqlite3.Connection, *, actor: str,
                   today: date) -> Record:
    """Flag overdue premiums and lapse policies two instalments behind."""
    with transaction(conn):
        overdue = conn.execute(
            "SELECT id, insurance_policy_id FROM premium_instalments"
            " WHERE status = 'due' AND due_on < ?",
            (today.isoformat(),)).fetchall()
        for row in overdue:
            apply(conn, "premium_instalment", int(row["id"]), actor,
                  status="overdue")
        lapsed: list[int] = []
        behind = conn.execute(
            "SELECT insurance_policy_id, COUNT(*) AS n"
            " FROM premium_instalments WHERE status = 'overdue'"
            " GROUP BY insurance_policy_id HAVING n >= 2").fetchall()
        for row in behind:
            policy = load(conn, "insurance_policy",
                          int(row["insurance_policy_id"]))
            if as_str(policy, "status") == "active":
                apply(conn, "insurance_policy", as_int(policy, "id"), actor,
                      status="lapsed")
                lapsed.append(as_int(policy, "id"))
        return {"today": today.isoformat(), "marked_overdue": len(overdue),
                "policies_lapsed": lapsed}


