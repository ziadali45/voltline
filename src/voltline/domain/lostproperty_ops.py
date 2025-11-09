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
    insert,
    load,
    require_status,
    require_text,
    sweep_due,
)
from voltline.store import Record, transaction

RETENTION_DAYS = 90


def log_item(conn: sqlite3.Connection, *, actor: str, site_id: int,
             description: str, found_by: str,
             found_on: date) -> Record:
    """Log an item found at a site."""
    stated = require_text(description, "an item states what it is",
                          code="blank_item_description")
    finder = require_text(found_by, "an item names its finder",
                          code="blank_found_by")
    with transaction(conn):
        item_site = load(conn, "site", site_id)
        return insert(conn, "found_item", actor,
                      site_id=as_int(item_site, "id"), status="held",
                      description=stated, found_by=finder,
                      found_on=found_on.isoformat(),
                      dispose_after=(found_on + timedelta(
                          days=RETENTION_DAYS)).isoformat())


def claim_item(conn: sqlite3.Connection, item_id: int, *,
               actor: str, claimant: str, proof: str,
               claimed_on: date,
               customer_id: int | None = None) -> Record:
    """Claim a held item with proof of ownership."""
    named_claimant = require_text(claimant,
                                  "a claim names its claimant",
                                  code="blank_claimant")
    stated_proof = require_text(proof, "a claim states its proof",
                                code="blank_proof")
    with transaction(conn):
        item = load(conn, "found_item", item_id)
        require_status(item, "found_item", ("held",), "claim")
        linked_customer_id = None
        if customer_id is not None:
            linked = load(conn, "customer", customer_id)
            linked_customer_id = as_int(linked, "id")
        return insert(conn, "item_claim", actor, found_item_id=item_id,
                      customer_id=linked_customer_id, status="open",
                      claimant=named_claimant, proof=stated_proof,
                      claimed_on=claimed_on.isoformat())


def decide_claim(conn: sqlite3.Connection, claim_id: int, *,
                 actor: str, approved: bool) -> Record:
    """Approve a claim, releasing the item to the claimant."""
    with transaction(conn):
        claim = load(conn, "item_claim", claim_id)
        require_status(claim, "item_claim", ("open",), "decide")
        decided = apply(conn, "item_claim", claim_id, actor,
                        status="approved" if approved else "rejected")
        if approved:
            apply(conn, "found_item", as_int(claim, "found_item_id"),
                  actor, status="claimed")
        return decided


def dispose_items(conn: sqlite3.Connection, today: date, *, actor: str) -> Record:
    """Dispose of items past their retention window."""
    ids = sweep_due(conn, "found_item", actor=actor,
                    date_field="dispose_after", before=today,
                    from_statuses=("held",), target="disposed")
    return {"disposed": len(ids), "today": today.isoformat()}


def lostproperty_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Items found and claimed in a period."""
    item_period = checked_period(start, end)
    items = conn.execute(
        "SELECT status, COUNT(*) AS n FROM found_items"
        " WHERE found_on >= ? AND found_on <= ? GROUP BY status",
        (item_period[0], item_period[1])).fetchall()
    claims = conn.execute(
        "SELECT status, COUNT(*) AS n FROM item_claims"
        " WHERE claimed_on >= ? AND claimed_on <= ? GROUP BY status",
        (item_period[0], item_period[1])).fetchall()
    return {"period": item_period,
            "item_count": sum(int(row["n"]) for row in items),
            "items_by_status": {row["status"]: int(row["n"])
                                for row in items},
            "claims_by_status": {row["status"]: int(row["n"])
                                 for row in claims}}
