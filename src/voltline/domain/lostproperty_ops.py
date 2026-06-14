"""Lost property operations: logging, claims, disposal sweep.

Approving a claim marks the item claimed in the same
transaction; unclaimed items are swept after retention.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    grouped_counts,
    load,
    require_text,
    rows_total,
    sweep_due,
)
from voltline.domain.family import create_child, load_in_status
from voltline.queries import grouped_rows
from voltline.store import Record, transaction

RETENTION_DAYS = 90


def log_item(conn: sqlite3.Connection, *, actor: str, site_id: int, description: str,
             found_by: str, found_on: date) -> Record:
    """Log an item found at a site."""
    return create_child(conn, actor, "found_item", "site", site_id, "site_id", status="held",
                        description=require_text(description, "an item states what it is",
                                                 code="blank_item_description"),
                        found_by=require_text(found_by, "an item names its finder",
                                              code="blank_found_by"),
                        found_on=found_on.isoformat(),
                        dispose_after=(found_on + timedelta(days=RETENTION_DAYS)).isoformat())


def claim_item(conn: sqlite3.Connection, item_id: int, *, actor: str, claimant: str,
               proof: str, claimed_on: date, customer_id: int | None = None) -> Record:
    """Claim a held item with proof of ownership."""
    named_claimant = require_text(claimant, "a claim names its claimant", code="blank_claimant")
    stated_proof = require_text(proof, "a claim states its proof", code="blank_proof")
    with transaction(conn):
        load_in_status(conn, "found_item", item_id, ("held",),
                       f"cannot claim found_item {item_id} while it is"
                       " {status} (allowed: held)", code="invalid_state")
        linked_customer_id = None
        if customer_id is not None:
            linked_customer_id = as_int(load(conn, "customer", customer_id), "id")
        return create_child(conn, actor, "item_claim", "found_item", item_id, "found_item_id",
                            customer_id=linked_customer_id, status="open",
                            claimant=named_claimant, proof=stated_proof,
                            claimed_on=claimed_on.isoformat())


def decide_claim(conn: sqlite3.Connection, claim_id: int, *, actor: str,
                 approved: bool) -> Record:
    """Approve a claim, releasing the item to the claimant."""
    with transaction(conn):
        claim = load_in_status(conn, "item_claim", claim_id, ("open",),
                               f"cannot decide item_claim {claim_id} while it is"
                               " {status} (allowed: open)", code="invalid_state")
        decided = apply(conn, "item_claim", claim_id, actor,
                        status="approved" if approved else "rejected")
        if approved:
            apply(conn, "found_item", as_int(claim, "found_item_id"), actor, status="claimed")
        return decided


def dispose_items(conn: sqlite3.Connection, today: date, *, actor: str) -> Record:
    """Dispose of items past their retention window."""
    ids = sweep_due(conn, "found_item", actor=actor, date_field="dispose_after", before=today,
                    from_statuses=("held",), target="disposed")
    return {"disposed": len(ids), "today": today.isoformat()}


def lostproperty_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Items found and claimed in a period."""
    period = checked_period(start, end)
    items = grouped_rows(conn, "found_item", "status", date_field="found_on", period=period)
    claims = grouped_rows(conn, "item_claim", "status", date_field="claimed_on", period=period)
    return {"period": period, "item_count": rows_total(items),
            "items_by_status": grouped_counts(items),
            "claims_by_status": grouped_counts(claims)}
