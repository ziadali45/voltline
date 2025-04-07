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
    insert,
    load,
    require_positive_cents,
    require_status,
    require_text,
    transition,
)
from voltline.errors import StateError, ValidationError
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
    if not 1 <= share_bps <= 10000:
        raise ValidationError("share must be between 1 and 10000 bps",
                              code="bad_share_bps")
    if closes_on < opens_on:
        raise ValidationError("a programme cannot close before it opens",
                              code="programme_window_inverted")
    with transaction(conn):
        return insert(conn, "grant_programme", actor, status="draft",
                      name=programme_name, funder=programme_funder,
                      budget_cents=budget_cents, share_bps=share_bps,
                      cap_cents=cap_cents, opens_on=opens_on.isoformat(),
                      closes_on=closes_on.isoformat(), committed_cents=0)


def set_programme_status(conn: sqlite3.Connection, programme_id: int, *,
                         actor: str, status: str) -> Record:
    """Open or close a grant programme to claims."""
    if status not in ("open", "closed"):
        raise ValidationError(f"cannot move a programme to {status!r}",
                              code="bad_programme_status")
    allowed = ("draft",) if status == "open" else ("draft", "open")
    return transition(conn, "grant_programme", programme_id, actor=actor,
                      allowed=allowed, target=status, verb="move")


def submit_claim(conn: sqlite3.Connection, programme_id: int, *,
                 actor: str, site_id: int, eligible_cents: int,
                 submitted_on: date) -> Record:
    """Submit a claim for one site's eligible costs."""
    require_positive_cents(eligible_cents, "eligible costs")
    with transaction(conn):
        programme = load(conn, "grant_programme", programme_id)
        require_status(programme, "grant_programme", ("open",),
                       "claim against")
        if not str(programme["opens_on"]) <= submitted_on.isoformat() \
                <= str(programme["closes_on"]):
            raise ValidationError("claim is outside the programme window",
                                  code="claim_outside_window")
        claim_site = load(conn, "site", site_id)
        return insert(conn, "grant_claim", actor,
                      grant_programme_id=programme_id,
                      site_id=as_int(claim_site, "id"),
                      status="submitted", eligible_cents=eligible_cents,
                      grant_cents=0, paid_cents=0,
                      submitted_on=submitted_on.isoformat())


def approve_claim(conn: sqlite3.Connection, claim_id: int, *,
                  actor: str) -> Record:
    """Approve a claim, committing its grant against the budget."""
    with transaction(conn):
        claim = load(conn, "grant_claim", claim_id)
        require_status(claim, "grant_claim", ("submitted",), "approve")
        programme = load(conn, "grant_programme",
                         as_int(claim, "grant_programme_id"))
        grant = min(as_int(programme, "cap_cents"),
                    round_ratio(as_int(claim, "eligible_cents")
                                * as_int(programme, "share_bps"), 10_000))
        committed = as_int(programme, "committed_cents") + grant
        if committed > as_int(programme, "budget_cents"):
            raise StateError("programme budget cannot cover this claim",
                             code="budget_exhausted")
        apply(conn, "grant_programme", as_int(programme, "id"), actor,
              committed_cents=committed)
        return apply(conn, "grant_claim", claim_id, actor,
                     status="approved", grant_cents=grant)


def reject_claim(conn: sqlite3.Connection, claim_id: int, *, actor: str,
                 reason: str) -> Record:
    """Reject a submitted claim with grounds."""
    grounds = require_text(reason, "rejecting a claim states why",
                           code="blank_rejection_reason")
    return transition(conn, "grant_claim", claim_id, actor=actor,
                      allowed=("submitted",), target="rejected",
                      verb="reject", rejection_reason=grounds)

