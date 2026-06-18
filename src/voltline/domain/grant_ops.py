"""Grant operations: claims against a programme budget.

Approving a claim computes the grant as the programme share of
eligible costs capped per claim, and commits it against the
budget in the same transaction; tranches then release slices
of that committed amount and cannot exceed it in total.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    grouped_counts,
    horizon_after,
    horizon_window,
    insert,
    load,
    permille_of,
    require_positive_cents,
    require_text,
    rows_sum,
    rows_total,
    transition,
)
from voltline.domain.family import load_in_status, move_record, refuse_when
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.store import Record, transaction


def create_programme(conn: sqlite3.Connection, *, actor: str, name: str,
                     funder: str, budget_cents: int, share_bps: int,
                     cap_cents: int, opens_on: date,
                     closes_on: date) -> Record:
    """Create a draft grant programme."""
    programme_name = require_text(name, "a programme names itself",
                                  code="blank_programme_name")
    programme_funder = require_text(funder, "a programme names its funder",
                                    code="blank_funder")
    require_positive_cents(budget_cents, "budget")
    require_positive_cents(cap_cents, "cap")
    refuse_when(not (1 <= share_bps <= 10000), "share must be between 1 and 10000 bps",
                code="bad_share_bps", error=ValidationError)
    refuse_when(closes_on < opens_on, "a programme cannot close before it opens",
                code="programme_window_inverted", error=ValidationError)
    with transaction(conn):
        return insert(conn, "grant_programme", actor, status="draft",
                      name=programme_name, funder=programme_funder,
                      budget_cents=budget_cents, share_bps=share_bps,
                      cap_cents=cap_cents, opens_on=opens_on.isoformat(),
                      closes_on=closes_on.isoformat(), committed_cents=0)


def set_programme_status(conn: sqlite3.Connection, programme_id: int, *,
                         actor: str, status: str) -> Record:
    """Open or close a grant programme to claims."""
    refuse_when(status not in ("open", "closed"), f"cannot move a programme to {status!r}",
                code="bad_programme_status", error=ValidationError)
    allowed = ("draft",) if status == "open" else ("draft", "open")
    return transition(conn, "grant_programme", programme_id, actor=actor,
                      allowed=allowed, target=status, verb="move")


def submit_claim(conn: sqlite3.Connection, programme_id: int, *,
                 actor: str, site_id: int, eligible_cents: int,
                 submitted_on: date) -> Record:
    """Submit a claim for one site's eligible costs."""
    require_positive_cents(eligible_cents, "eligible costs")
    with transaction(conn):
        programme = load_in_status(conn, "grant_programme", programme_id, ("open",),
                    f"cannot claim against grant_programme {programme_id} while it is" " {status}"
                    " (allowed: open)", code="invalid_state")
        refuse_when(not (str(programme["opens_on"]) <= submitted_on.isoformat()
                    <= str(programme["closes_on"])), "claim is outside the programme window",
                    code="claim_outside_window", error=ValidationError)
        claim_site = load(conn, "site", site_id)
        return insert(conn, "grant_claim", actor,
                      grant_programme_id=programme_id,
                      site_id=as_int(claim_site, "id"),
                      status="submitted", eligible_cents=eligible_cents,
                      grant_cents=0, paid_cents=0,
                      submitted_on=submitted_on.isoformat())


def approve_claim(conn: sqlite3.Connection, claim_id: int, *, actor: str) -> Record:
    """Approve a claim, committing its grant against the budget."""
    with transaction(conn):
        claim = load_in_status(conn, "grant_claim", claim_id, ("submitted",),
                    f"cannot approve grant_claim {claim_id} while it is" " {status} (allowed:"
                    " submitted)", code="invalid_state")
        programme = load(conn, "grant_programme",
                         as_int(claim, "grant_programme_id"))
        grant = min(as_int(programme, "cap_cents"),
                    round_ratio(as_int(claim, "eligible_cents")
                                * as_int(programme, "share_bps"), 10_000))
        committed = as_int(programme, "committed_cents") + grant
        refuse_when(committed > as_int(programme, "budget_cents"),
                    "programme budget cannot cover this claim", code="budget_exhausted")
        apply(conn, "grant_programme", as_int(programme, "id"), actor,
              committed_cents=committed)
        return apply(conn, "grant_claim", claim_id, actor,
                     status="approved", grant_cents=grant)


def reject_claim(conn: sqlite3.Connection, claim_id: int, *, actor: str, reason: str) -> Record:
    """Reject a submitted claim with grounds."""
    grounds = require_text(reason, "rejecting a claim states why",
                           code="blank_rejection_reason")
    return move_record(conn, "grant_claim", claim_id, actor, ("submitted",), "rejected",
                f"cannot reject grant_claim {claim_id} while it is" " {status} (allowed:"
                " submitted)", code="invalid_state", rejection_reason=grounds)


def add_tranche(conn: sqlite3.Connection, claim_id: int, *, actor: str,
                milestone: str, share_bps: int, due_on: date) -> Record:
    """Schedule a milestone tranche of an approved claim."""
    tranche_milestone = require_text(milestone,
                                     "a tranche names its milestone",
                                     code="blank_milestone")
    refuse_when(not (1 <= share_bps <= 10000), "tranche share must be 1..10000 bps",
                code="bad_tranche_share", error=ValidationError)
    with transaction(conn):
        claim = load_in_status(conn, "grant_claim", claim_id, ("approved",),
                    f"cannot schedule tranches for grant_claim {claim_id} while it is" " {status}"
                    " (allowed: approved)", code="invalid_state")
        existing = conn.execute(
            "SELECT COALESCE(SUM(share_bps), 0) AS bps FROM grant_tranches"
            " WHERE grant_claim_id = ? AND status != 'cancelled'",
            (claim_id,)).fetchone()
        refuse_when(int(existing["bps"]) + share_bps > 10000, "tranches would exceed the grant",
                    code="tranches_exceed_grant", error=ValidationError)
        amount = round_ratio(as_int(claim, "grant_cents") * share_bps,
                             10_000)
        return insert(conn, "grant_tranche", actor,
                      grant_claim_id=claim_id, status="pending",
                      milestone=tranche_milestone, share_bps=share_bps,
                      amount_cents=amount, due_on=due_on.isoformat())


def release_tranche(conn: sqlite3.Connection, tranche_id: int, *,
                    actor: str, released_on: date) -> Record:
    """Release a tranche, paying its slice of the grant."""
    with transaction(conn):
        tranche = load_in_status(conn, "grant_tranche", tranche_id, ("pending",),
                    f"cannot release grant_tranche {tranche_id} while it is" " {status} (allowed:"
                    " pending)", code="invalid_state")
        claim = load(conn, "grant_claim", as_int(tranche, "grant_claim_id"))
        paid = as_int(claim, "paid_cents") \
            + as_int(tranche, "amount_cents")
        refuse_when(paid > as_int(claim, "grant_cents"), "tranches would overpay the grant",
                    code="grant_overpaid")
        apply(conn, "grant_claim", as_int(claim, "id"), actor,
              paid_cents=paid,
              status="paid" if paid == as_int(claim, "grant_cents")
              else "approved")
        return apply(conn, "grant_tranche", tranche_id, actor,
                     status="released", released_on=released_on.isoformat())


def programme_summary(conn: sqlite3.Connection,
                      programme_id: int) -> Record:
    """One programme: budget committed, paid and remaining."""
    programme = load(conn, "grant_programme", programme_id)
    claims = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(paid_cents) AS paid"
        " FROM grant_claims WHERE grant_programme_id = ?"
        " GROUP BY status", (programme_id,)).fetchall()
    budget = as_int(programme, "budget_cents")
    committed = as_int(programme, "committed_cents")
    return {"programme_id": programme_id, "name": programme["name"],
            "status": programme["status"], "budget_cents": budget,
            "committed_cents": committed,
            "remaining_cents": budget - committed,
            "committed_permille": permille_of(committed, budget),
            "claims": rows_total(claims),
            "claims_by_status": grouped_counts(claims),
            "paid_cents": rows_sum(claims, "paid")}


def tranches_due(conn: sqlite3.Connection, today: date, *,
                 within_days: int = 30) -> Record:
    """Pending tranches due inside the horizon."""
    tranche_horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT id, milestone, amount_cents, due_on FROM grant_tranches"
        " WHERE status = 'pending' AND due_on <= ? ORDER BY due_on, id",
        (tranche_horizon.isoformat(),)).fetchall()
    due = [{"tranche_id": int(row["id"]),
            "milestone": str(row["milestone"]),
            "amount_cents": int(row["amount_cents"]),
            "due_on": str(row["due_on"]), "overdue": str(row["due_on"]) < today.isoformat()}
           for row in rows]
    return {**horizon_window(today, within_days), "due": due, "tranche_count": len(due),
            "amount_cents": rows_sum(rows, "amount_cents")}


def grant_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Claims submitted and grants committed in a period."""
    grant_period = checked_period(start, end)
    claims = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(eligible_cents) AS eligible,"
        " SUM(grant_cents) AS granted, SUM(paid_cents) AS paid"
        " FROM grant_claims WHERE submitted_on >= ?"
        " AND submitted_on <= ? GROUP BY status",
        (start.isoformat(), end.isoformat())).fetchall()
    eligible = rows_sum(claims, "eligible")
    granted = rows_sum(claims, "granted")
    return {"period": grant_period,
            "claims": rows_total(claims),
            "claims_by_status": grouped_counts(claims),
            "eligible_cents": eligible, "grant_cents": granted,
            "paid_cents": rows_sum(claims, "paid"),
            "grant_permille": permille_of(granted, eligible)
            if eligible else None}
