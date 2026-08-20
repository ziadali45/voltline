"""Retention operations: risk flags, save offers, win-backs.

Accepting a save offer marks the risk saved in the same
transaction; expired offers are swept so reports never count
stale promises.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    grouped_counts,
    insert,
    load,
    permille_of,
    require_positive_cents,
    require_text,
    rows_total,
    sweep_due,
)
from voltline.domain.family import grouped_sum, load_in_status, refuse_when
from voltline.errors import StateError, ValidationError
from voltline.queries import grouped_rows
from voltline.store import Record, transaction


def flag_risk(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    risk_score: int,
    signal: str,
    flagged_on: date,
) -> Record:
    """Flag a customer as likely to churn."""
    refuse_when(
        not (0 <= risk_score <= 1000),
        "risk score sits outside 0..1000",
        code="bad_risk_score",
        error=ValidationError,
    )
    named_signal = require_text(signal, "a flag names its signal", code="blank_signal")
    with transaction(conn):
        flagged_customer = load(conn, "customer", customer_id)
        live = conn.execute(
            "SELECT id FROM churn_risks WHERE customer_id = ?"
            " AND status IN ('flagged', 'contacted')",
            (customer_id,),
        ).fetchone()
        if live is not None:
            raise StateError("customer already has a live risk flag", code="risk_already_flagged")
        return insert(
            conn,
            "churn_risk",
            actor,
            customer_id=as_int(flagged_customer, "id"),
            status="flagged",
            risk_score=risk_score,
            signal=named_signal,
            flagged_on=flagged_on.isoformat(),
        )


def make_offer(
    conn: sqlite3.Connection,
    risk_id: int,
    *,
    actor: str,
    discount_cents: int,
    valid_days: int,
    offered_on: date,
) -> Record:
    """Make a save offer to a flagged customer."""
    require_positive_cents(discount_cents, "discount")
    refuse_when(
        valid_days < 1,
        "an offer is valid at least a day",
        code="bad_valid_days",
        error=ValidationError,
    )
    with transaction(conn):
        load_in_status(
            conn,
            "churn_risk",
            risk_id,
            ("flagged", "contacted"),
            f"cannot offer to churn_risk {risk_id} while it is"
            " {status} (allowed:"
            " flagged, contacted)",
            code="invalid_state",
        )
        apply(conn, "churn_risk", risk_id, actor, status="contacted")
        return insert(
            conn,
            "save_offer",
            actor,
            churn_risk_id=risk_id,
            status="offered",
            discount_cents=discount_cents,
            valid_days=valid_days,
            offered_on=offered_on.isoformat(),
            expires_on=(offered_on + timedelta(days=valid_days)).isoformat(),
        )


def decide_offer(conn: sqlite3.Connection, offer_id: int, *, actor: str, accepted: bool) -> Record:
    """Accept or decline a save offer; acceptance saves the risk."""
    with transaction(conn):
        offer = load_in_status(
            conn,
            "save_offer",
            offer_id,
            ("offered",),
            f"cannot decide save_offer {offer_id} while it is {{status}} (allowed: offered)",
            code="invalid_state",
        )
        decided = apply(
            conn, "save_offer", offer_id, actor, status="accepted" if accepted else "declined"
        )
        if accepted:
            apply(conn, "churn_risk", as_int(offer, "churn_risk_id"), actor, status="saved")
        return decided


def expire_offers(conn: sqlite3.Connection, today: date, *, actor: str) -> Record:
    """Expire save offers past their validity."""
    ids = sweep_due(
        conn,
        "save_offer",
        actor=actor,
        date_field="expires_on",
        before=today,
        from_statuses=("offered",),
        target="expired",
    )
    return {"expired": len(ids), "today": today.isoformat()}


def plan_winback(
    conn: sqlite3.Connection, *, actor: str, name: str, starts_on: date, ends_on: date
) -> Record:
    """Plan a win-back campaign for lapsed customers."""
    refuse_when(
        ends_on < starts_on,
        "a campaign cannot end before it starts",
        code="campaign_ends_before_start",
        error=ValidationError,
    )
    campaign_name = require_text(name, "a campaign carries its name", code="blank_campaign_name")
    with transaction(conn):
        return insert(
            conn,
            "winback_campaign",
            actor,
            status="planned",
            name=campaign_name,
            starts_on=starts_on.isoformat(),
            ends_on=ends_on.isoformat(),
        )


def record_winback(
    conn: sqlite3.Connection, campaign_id: int, *, actor: str, targeted: int, returned: int
) -> Record:
    """Record win-back targeting and returns, ending the campaign."""
    refuse_when(
        targeted < 0 or returned < 0 or returned > targeted,
        "returns cannot exceed targeted",
        code="bad_winback_counts",
        error=ValidationError,
    )
    with transaction(conn):
        load_in_status(
            conn,
            "winback_campaign",
            campaign_id,
            ("planned", "running"),
            f"cannot record winback_campaign {campaign_id} while it is"
            " {status}"
            " (allowed: planned, running)",
            code="invalid_state",
        )
        return apply(
            conn,
            "winback_campaign",
            campaign_id,
            actor,
            status="ended",
            targeted=targeted,
            returned=returned,
        )


def retention_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Risk outcomes, offer acceptance and win-back returns."""
    retention_period = checked_period(start, end)
    risks = grouped_rows(
        conn, "churn_risk", "status", date_field="flagged_on", period=retention_period
    )
    offers = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(discount_cents) AS cents"
        " FROM save_offers WHERE offered_on >= ?"
        " AND offered_on <= ? GROUP BY status",
        (retention_period[0], retention_period[1]),
    ).fetchall()
    accepted = grouped_sum(offers, "status", "accepted", "n")
    offer_count = rows_total(offers)
    return {
        "period": retention_period,
        "risk_count": rows_total(risks),
        "risks_by_status": grouped_counts(risks),
        "offer_count": offer_count,
        "acceptance_permille": permille_of(accepted, offer_count),
        "discount_cents": grouped_sum(offers, "status", "accepted", "cents"),
    }
