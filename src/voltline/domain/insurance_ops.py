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
from datetime import date, timedelta

from voltline.specs_insurance import COVER_KINDS

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    count_by,
    insert,
    load,
    permille_of,
    refuse_if_exists,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import add_months, require_period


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


def reinstate_policy(conn: sqlite3.Connection, policy_id: int, *,
                     actor: str) -> Record:
    """Reinstate a lapsed policy once overdue premiums are paid."""
    with transaction(conn):
        policy = load(conn, "insurance_policy", policy_id)
        if as_str(policy, "status") != "lapsed":
            raise StateError(f"policy {policy_id} is {policy['status']}, "
                             "not lapsed", code="policy_not_lapsed")
        overdue = conn.execute(
            "SELECT COUNT(*) AS n FROM premium_instalments"
            " WHERE insurance_policy_id = ? AND status = 'overdue'",
            (policy_id,)).fetchone()
        if int(overdue["n"]):
            raise StateError(f"policy {policy_id} still has {overdue['n']} "
                             "overdue instalment(s); pay them first",
                             code="premiums_overdue")
        return apply(conn, "insurance_policy", policy_id, actor,
                     status="active")


def report_claim(conn: sqlite3.Connection, policy_id: int, *, actor: str,
                 incident_on: date, reported_on: date, description: str,
                 claimed_cents: int,
                 site_id: int | None = None) -> Record:
    """Report a claim, checking the incident sits inside the term."""
    description = require_text(description, "a claim describes the loss",
                               code="blank_description")
    if claimed_cents <= 0:
        raise ValidationError("claimed amount must be positive",
                              code="bad_claim_amount")
    if reported_on < incident_on:
        raise ValidationError("a claim cannot be reported before the "
                              "incident", code="reported_before_incident")
    with transaction(conn):
        policy = load(conn, "insurance_policy", policy_id)
        if as_str(policy, "status") not in ("active", "lapsed", "expired"):
            raise StateError(f"policy {policy_id} is {policy['status']}; "
                             "claims need cover that was in force",
                             code="policy_not_in_force")
        if not as_str(policy, "starts_on") <= incident_on.isoformat() \
                < as_str(policy, "ends_on"):
            raise StateError(
                f"incident {incident_on} sits outside the policy term "
                f"{policy['starts_on']}..{policy['ends_on']}",
                code="incident_outside_term")
        if site_id is not None:
            load(conn, "site", site_id)
        return insert(conn, "insurance_claim", actor,
                      insurance_policy_id=policy_id, site_id=site_id,
                      status="reported", incident_on=incident_on.isoformat(),
                      reported_on=reported_on.isoformat(),
                      description=description, claimed_cents=claimed_cents)


def assess_claim(conn: sqlite3.Connection, claim_id: int, *, actor: str,
                 assessor: str, approved_cents: int) -> Record:
    """Assess a claim, capping approval at sum insured less excess."""
    assessor = require_text(assessor, "assessment names its assessor",
                            code="blank_assessor")
    if approved_cents < 0:
        raise ValidationError("approved amount must not be negative",
                              code="bad_claim_amount")
    with transaction(conn):
        claim = load(conn, "insurance_claim", claim_id)
        if as_str(claim, "status") not in ("reported", "assessing"):
            raise StateError(f"claim {claim_id} is {claim['status']}; only "
                             "open claims are assessed", code="claim_not_open")
        policy = load(conn, "insurance_policy",
                      as_int(claim, "insurance_policy_id"))
        already_settled = conn.execute(
            "SELECT COALESCE(SUM(settled_cents), 0) AS n FROM insurance_claims"
            " WHERE insurance_policy_id = ? AND status = 'settled'",
            (as_int(policy, "id"),)).fetchone()
        headroom = as_int(policy, "sum_insured_cents") \
            - int(already_settled["n"]) - as_int(policy, "excess_cents")
        if approved_cents > headroom:
            raise StateError(
                f"approval {approved_cents} exceeds remaining cover "
                f"{headroom} cents (sum insured less settled claims and "
                "excess)", code="approval_exceeds_cover")
        return apply(conn, "insurance_claim", claim_id, actor,
                     status="approved", assessor=assessor,
                     approved_cents=approved_cents)


def settle_claim(conn: sqlite3.Connection, claim_id: int, *, actor: str,
                 settled_on: date) -> Record:
    """Settle an approved claim at its approved amount."""
    with transaction(conn):
        claim = load(conn, "insurance_claim", claim_id)
        if as_str(claim, "status") != "approved":
            raise StateError(f"claim {claim_id} is {claim['status']}; only "
                             "approved claims settle", code="claim_not_approved")
        return apply(conn, "insurance_claim", claim_id, actor,
                     status="settled",
                     settled_cents=as_int(claim, "approved_cents"),
                     settled_on=settled_on.isoformat())


def reject_claim(conn: sqlite3.Connection, claim_id: int, *, actor: str,
                 reason: str) -> Record:
    """Reject an open claim with the grounds recorded."""
    reason = require_text(reason, "rejecting a claim states its grounds",
                          code="blank_rejection")
    with transaction(conn):
        claim = load(conn, "insurance_claim", claim_id)
        if as_str(claim, "status") not in ("reported", "assessing"):
            raise StateError(f"claim {claim_id} is {claim['status']}; "
                             "decided claims stand", code="claim_decided")
        return apply(conn, "insurance_claim", claim_id, actor,
                     status="rejected", rejected_reason=reason)


def expire_policies(conn: sqlite3.Connection, *, actor: str,
                    today: date) -> Record:
    """Expire active policies whose term has ended."""
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM insurance_policies WHERE status IN"
            " ('active', 'lapsed') AND ends_on <= ?",
            (today.isoformat(),)).fetchall()
        for row in rows:
            apply(conn, "insurance_policy", int(row["id"]), actor,
                  status="expired")
        return {"today": today.isoformat(), "expired": len(rows)}


def renewals_due(conn: sqlite3.Connection, today: date, *,
                 within_days: int = 60) -> Record:
    """Active policies ending soon, with claims history attached."""
    if within_days < 0:
        raise ValidationError("within_days must not be negative",
                              code="bad_within_days")
    horizon = today + timedelta(days=within_days)
    rows = conn.execute(
        "SELECT id, policy_number, insurer, cover_kind, ends_on,"
        " annual_premium_cents FROM insurance_policies"
        " WHERE status = 'active' AND ends_on >= ? AND ends_on <= ?"
        " ORDER BY ends_on, id",
        (today.isoformat(), horizon.isoformat())).fetchall()
    renewals: list[Record] = []
    for row in rows:
        claims = conn.execute(
            "SELECT COUNT(*) AS n,"
            " COALESCE(SUM(settled_cents), 0) AS settled"
            " FROM insurance_claims WHERE insurance_policy_id = ?",
            (int(row["id"]),)).fetchone()
        renewals.append({
            "policy_id": int(row["id"]),
            "policy_number": str(row["policy_number"]),
            "insurer": str(row["insurer"]),
            "cover_kind": str(row["cover_kind"]),
            "ends_on": str(row["ends_on"]),
            "days_left": (date.fromisoformat(str(row["ends_on"])) - today).days,
            "annual_premium_cents": int(row["annual_premium_cents"]),
            "claims_made": int(claims["n"]),
            "claims_settled_cents": int(claims["settled"])})
    return {"today": today.isoformat(), "within_days": within_days,
            "renewals": renewals, "renewal_count": len(renewals)}


def insurance_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Premium, claims and loss ratio for incidents in a period."""
    require_period(start, end)
    claims = conn.execute(
        "SELECT status, claimed_cents, settled_cents FROM insurance_claims"
        " WHERE incident_on >= ? AND incident_on <= ?",
        (start.isoformat(), end.isoformat())).fetchall()
    by_status = count_by(row["status"] for row in claims)
    claimed = sum(int(row["claimed_cents"]) for row in claims)
    settled = sum(int(row["settled_cents"] or 0) for row in claims)
    premiums = conn.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) AS due,"
        " COALESCE(SUM(CASE WHEN status = 'paid' THEN amount_cents ELSE 0 END),"
        " 0) AS paid FROM premium_instalments"
        " WHERE due_on >= ? AND due_on <= ?",
        (start.isoformat(), end.isoformat())).fetchone()
    premium_due = int(premiums["due"])
    return {"period": [start.isoformat(), end.isoformat()],
            "claims": len(claims), "by_status": by_status,
            "claimed_cents": claimed, "settled_cents": settled,
            "premium_due_cents": premium_due,
            "premium_paid_cents": int(premiums["paid"]),
            "loss_ratio_permille": permille_of(settled, premium_due)
            if premium_due else None}
