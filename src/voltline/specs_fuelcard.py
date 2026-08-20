"""Fuel card specs: cards and transactions.

Fleet fuel cards have monthly limits; transactions are
checked against the limit and card status.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref_to, status, text

CARD_STATUSES = ("active", "suspended", "cancelled")
TXN_STATUSES = ("approved", "declined")

FUEL_CARD = entity(
    "fuel_card",
    "fuel_cards",
    "A fleet fuel card.",
    text("card_code", required=True, max_length=50, indexed=True),
    text("holder", required=True, max_length=200),
    status(CARD_STATUSES, "active"),
    cents("monthly_limit_cents", required=True, minimum=0),
    day("issued_on", required=True, indexed=True),
)

FUEL_TXN = entity(
    "fuel_txn",
    "fuel_txns",
    "A fuel card transaction.",
    ref_to("fuel_card"),
    text("merchant", required=True, max_length=200),
    status(TXN_STATUSES, "approved"),
    cents("amount_cents", required=True, minimum=0),
    integer("litres", required=True, minimum=0),
    day("transacted_on", required=True, indexed=True),
)

FUELCARD_ENTITIES = (FUEL_CARD, FUEL_TXN)
