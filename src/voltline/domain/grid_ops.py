"""Grid operations: constraints, flexibility and curtailment.

A constraint caps a site for a window; offers sell flexibility
against it and curtailment events measure delivery. Settlement pays
for delivered kilowatts only, and a shortfall completes as failed
rather than being rounded up to the target.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from voltline.domain.common import (
    apply,
    apply_many,
    as_int,
    as_str,
    insert,
    load,
    refuse_if_exists,
    require_status,
    transition,
)
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import format_ts


def _window(starts_at: datetime, ends_at: datetime, label: str) -> None:
    if ends_at <= starts_at:
        raise ValidationError(
            f"{label} ends {format_ts(ends_at)} at or before it starts {format_ts(starts_at)}",
            code=f"{label}_window",
        )


def announce_constraint(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    kind: str,
    limit_kw: int,
    starts_at: datetime,
    ends_at: datetime,
    source: str,
    reference: str | None = None,
) -> Record:
    """Announce a grid constraint; one live cap per site and kind."""
    _window(starts_at, ends_at, "constraint")
    if limit_kw <= 0:
        raise ValidationError("limit must be positive", code="bad_limit_kw")
    with transaction(conn):
        constrained_site = load(conn, "site", site_id)
        require_status(constrained_site, "site", ("planned", "active", "maintenance"), "constrain")
        refuse_if_exists(
            conn,
            "SELECT id FROM grid_constraints WHERE site_id = ? AND kind = ?"
            " AND status IN ('announced', 'active')"
            " AND starts_at < ? AND ends_at > ?",
            (site_id, kind, format_ts(ends_at), format_ts(starts_at)),
            f"constraint {{id}} already caps this site for {kind} in that window",
            code="constraint_overlap",
            error=ConflictError,
        )
        return insert(
            conn,
            "grid_constraint",
            actor,
            site_id=site_id,
            kind=kind,
            limit_kw=limit_kw,
            starts_at=format_ts(starts_at),
            ends_at=format_ts(ends_at),
            status="announced",
            source=source,
            reference=reference,
        )


def activate_constraint(
    conn: sqlite3.Connection, constraint_id: int, *, actor: str, moment: datetime
) -> Record:
    """Activate an announced constraint inside its window."""
    with transaction(conn):
        constraint = load(conn, "grid_constraint", constraint_id)
        require_status(constraint, "grid_constraint", ("announced",), "activate")
        stamp = format_ts(moment)
        if not as_str(constraint, "starts_at") <= stamp < as_str(constraint, "ends_at"):
            raise ConflictError(
                f"constraint {constraint_id} window"
                f" {constraint['starts_at']}..{constraint['ends_at']}"
                f" does not include {stamp}",
                code="constraint_not_current",
            )
        return apply(conn, "grid_constraint", constraint_id, actor, status="active")


def lift_constraint(conn: sqlite3.Connection, constraint_id: int, *, actor: str) -> Record:
    return transition(
        conn,
        "grid_constraint",
        constraint_id,
        actor=actor,
        allowed=("announced", "active"),
        target="lifted",
        verb="lift",
    )


def sweep_expired_constraints(conn: sqlite3.Connection, *, actor: str, moment: datetime) -> Record:
    """Expire announced or active constraints whose window has ended."""
    expired = 0
    with transaction(conn):
        rows = conn.execute(
            "SELECT id, limit_kw FROM grid_constraints"
            " WHERE status IN ('announced', 'active') AND ends_at <= ?"
            " ORDER BY ends_at, id",
            (format_ts(moment),),
        ).fetchall()
        expired = len(
            apply_many(
                conn, "grid_constraint", [int(row["id"]) for row in rows], actor, status="expired"
            )
        )
    return {
        "expired": expired,
        "moment": format_ts(moment),
        "limit_kw_total": sum(int(r["limit_kw"]) for r in rows),
    }


def offer_flexibility(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    direction: str,
    offered_kw: int,
    price_cents_per_kw: int,
    starts_at: datetime,
    ends_at: datetime,
    grid_constraint_id: int | None = None,
) -> Record:
    """Offer site flexibility, inside any linked constraint window."""
    _window(starts_at, ends_at, "offer")
    if offered_kw <= 0:
        raise ValidationError("offered kilowatts must be positive", code="bad_offered_kw")
    if price_cents_per_kw < 0:
        raise ValidationError("price must not be negative", code="negative_price")
    with transaction(conn):
        flexibility_site = load(conn, "site", site_id)
        require_status(
            flexibility_site, "site", ("active", "maintenance"), "offer flexibility from"
        )
        if grid_constraint_id is not None:
            constraint = load(conn, "grid_constraint", grid_constraint_id)
            require_status(constraint, "grid_constraint", ("announced", "active"), "offer against")
            if as_int(constraint, "site_id") != site_id:
                raise ConflictError(
                    "constraint belongs to a different site", code="constraint_site_mismatch"
                )
            if format_ts(starts_at) < as_str(constraint, "starts_at") or format_ts(
                ends_at
            ) > as_str(constraint, "ends_at"):
                raise ConflictError(
                    "offer window sits outside the constraint window"
                    f" {constraint['starts_at']}..{constraint['ends_at']}",
                    code="offer_outside_constraint",
                )
        return insert(
            conn,
            "flexibility_offer",
            actor,
            site_id=site_id,
            grid_constraint_id=grid_constraint_id,
            direction=direction,
            offered_kw=offered_kw,
            price_cents_per_kw=price_cents_per_kw,
            starts_at=format_ts(starts_at),
            ends_at=format_ts(ends_at),
            status="offered",
        )


def accept_offer(
    conn: sqlite3.Connection, offer_id: int, *, actor: str, accepted_kw: int
) -> Record:
    """Accept part or all of an offer; never more than was offered."""
    with transaction(conn):
        offer = load(conn, "flexibility_offer", offer_id)
        require_status(offer, "flexibility_offer", ("offered",), "accept")
        if accepted_kw <= 0 or accepted_kw > as_int(offer, "offered_kw"):
            raise ValidationError(
                f"accepted {accepted_kw} kW outside offered {offer['offered_kw']} kW",
                code="accepted_out_of_range",
            )
        return apply(
            conn, "flexibility_offer", offer_id, actor, status="accepted", accepted_kw=accepted_kw
        )


def reject_offer(conn: sqlite3.Connection, offer_id: int, *, actor: str) -> Record:
    return transition(
        conn,
        "flexibility_offer",
        offer_id,
        actor=actor,
        allowed=("offered",),
        target="rejected",
        verb="reject",
    )


def cancel_offer(conn: sqlite3.Connection, offer_id: int, *, actor: str) -> Record:
    return transition(
        conn,
        "flexibility_offer",
        offer_id,
        actor=actor,
        allowed=("offered", "accepted"),
        target="cancelled",
        verb="cancel",
    )


def dispatch_offer(
    conn: sqlite3.Connection, offer_id: int, *, actor: str, moment: datetime
) -> Record:
    """Dispatch an accepted offer inside its window."""
    with transaction(conn):
        offer = load(conn, "flexibility_offer", offer_id)
        require_status(offer, "flexibility_offer", ("accepted",), "dispatch")
        stamp = format_ts(moment)
        if not as_str(offer, "starts_at") <= stamp < as_str(offer, "ends_at"):
            raise ConflictError(
                f"offer {offer_id} window {offer['starts_at']}"
                f"..{offer['ends_at']} does not include {stamp}",
                code="offer_not_current",
            )
        return apply(conn, "flexibility_offer", offer_id, actor, status="dispatched")


def settle_offer(
    conn: sqlite3.Connection, offer_id: int, *, actor: str, delivered_kw: int
) -> Record:
    """Settle a dispatched offer for delivered kilowatts only."""
    with transaction(conn):
        offer = load(conn, "flexibility_offer", offer_id)
        require_status(offer, "flexibility_offer", ("dispatched",), "settle")
        accepted = as_int(offer, "accepted_kw")
        if delivered_kw < 0 or delivered_kw > accepted:
            raise ValidationError(
                f"delivered {delivered_kw} kW outside accepted {accepted} kW",
                code="delivered_out_of_range",
            )
        settled = delivered_kw * as_int(offer, "price_cents_per_kw")
        return apply(
            conn,
            "flexibility_offer",
            offer_id,
            actor,
            status="settled",
            delivered_kw=delivered_kw,
            settled_cents=settled,
        )


def schedule_curtailment(
    conn: sqlite3.Connection,
    *,
    actor: str,
    grid_constraint_id: int,
    starts_at: datetime,
    ends_at: datetime,
    target_kw: int,
    notes: str | None = None,
) -> Record:
    """Schedule curtailment inside a constraint, target within its cap."""
    _window(starts_at, ends_at, "curtailment")
    with transaction(conn):
        constraint = load(conn, "grid_constraint", grid_constraint_id)
        require_status(constraint, "grid_constraint", ("announced", "active"), "curtail under")
        if target_kw <= 0 or target_kw > as_int(constraint, "limit_kw"):
            raise ValidationError(
                f"target {target_kw} kW outside constraint limit {constraint['limit_kw']} kW",
                code="target_out_of_range",
            )
        if format_ts(starts_at) < as_str(constraint, "starts_at") or format_ts(ends_at) > as_str(
            constraint, "ends_at"
        ):
            raise ConflictError(
                "curtailment window sits outside the constraint window"
                f" {constraint['starts_at']}..{constraint['ends_at']}",
                code="curtailment_outside_constraint",
            )
        return insert(
            conn,
            "curtailment_event",
            actor,
            grid_constraint_id=grid_constraint_id,
            starts_at=format_ts(starts_at),
            ends_at=format_ts(ends_at),
            target_kw=target_kw,
            status="scheduled",
            notes=notes,
        )


def start_curtailment(
    conn: sqlite3.Connection, event_id: int, *, actor: str, moment: datetime
) -> Record:
    """Start a scheduled curtailment inside its window."""
    with transaction(conn):
        event = load(conn, "curtailment_event", event_id)
        require_status(event, "curtailment_event", ("scheduled",), "start")
        stamp = format_ts(moment)
        if not as_str(event, "starts_at") <= stamp < as_str(event, "ends_at"):
            raise ConflictError(
                f"curtailment {event_id} window {event['starts_at']}"
                f"..{event['ends_at']} does not include {stamp}",
                code="curtailment_not_current",
            )
        return apply(conn, "curtailment_event", event_id, actor, status="running")


def complete_curtailment(
    conn: sqlite3.Connection,
    event_id: int,
    *,
    actor: str,
    achieved_kw: int,
    rate_cents_per_kw: int,
) -> Record:
    """Complete curtailment; compensation pays achieved kilowatts.

    Meeting the target completes the event; falling short fails it,
    with compensation still paid for what was delivered.
    """
    if achieved_kw < 0 or rate_cents_per_kw < 0:
        raise ValidationError(
            "achieved kilowatts and rate must not be negative", code="negative_curtailment"
        )
    with transaction(conn):
        event = load(conn, "curtailment_event", event_id)
        require_status(event, "curtailment_event", ("running",), "complete")
        target = as_int(event, "target_kw")
        outcome = "completed" if achieved_kw >= target else "failed"
        return apply(
            conn,
            "curtailment_event",
            event_id,
            actor,
            status=outcome,
            achieved_kw=achieved_kw,
            compensation_cents=achieved_kw * rate_cents_per_kw,
        )


def cancel_curtailment(conn: sqlite3.Connection, event_id: int, *, actor: str) -> Record:
    return transition(
        conn,
        "curtailment_event",
        event_id,
        actor=actor,
        allowed=("scheduled",),
        target="cancelled",
        verb="cancel",
    )


def grid_summary(conn: sqlite3.Connection, site_id: int) -> Record:
    """Constraint, offer and curtailment totals for one site."""
    summarised_site = load(conn, "site", site_id)
    row = conn.execute(
        "SELECT"
        " (SELECT COUNT(*) FROM grid_constraints WHERE site_id = ?"
        "   AND status = 'active') AS active_constraints,"
        " (SELECT COALESCE(SUM(accepted_kw), 0) FROM flexibility_offers"
        "   WHERE site_id = ? AND status IN ('accepted', 'dispatched',"
        "   'settled')) AS accepted_kw,"
        " (SELECT COALESCE(SUM(settled_cents), 0) FROM flexibility_offers"
        "   WHERE site_id = ? AND status = 'settled') AS settled_cents,"
        " (SELECT COALESCE(SUM(ce.achieved_kw), 0) FROM curtailment_events ce"
        "   JOIN grid_constraints gc ON gc.id = ce.grid_constraint_id"
        "   WHERE gc.site_id = ? AND ce.status IN ('completed', 'failed'))"
        "   AS achieved_kw,"
        " (SELECT COALESCE(SUM(ce.compensation_cents), 0)"
        "   FROM curtailment_events ce"
        "   JOIN grid_constraints gc ON gc.id = ce.grid_constraint_id"
        "   WHERE gc.site_id = ?) AS compensation_cents",
        (site_id,) * 5,
    ).fetchone()
    return {
        "site_id": site_id,
        "site_status": as_str(summarised_site, "status"),
        "active_constraints": int(row["active_constraints"]),
        "accepted_kw": int(row["accepted_kw"]),
        "settled_cents": int(row["settled_cents"]),
        "achieved_kw": int(row["achieved_kw"]),
        "compensation_cents": int(row["compensation_cents"]),
    }
