"""Gift card specs: cards, loads and redemptions.

Gift cards are sold, loaded and spent against charging. Balance
moves only through load and redemption rows, never by editing.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, ref_to, status, text

CARD_STATUSES = ("active", "frozen", "exhausted", "expired")
LOAD_STATUSES = ("applied", "reversed")

GIFT_CARD = entity(
    "gift_card",
    "gift_cards",
    "A prepaid gift card for charging.",
    status(CARD_STATUSES, "active"),
    text("code", required=True, max_length=64, unique=True),
    cents("balance_cents", default=0, minimum=0, protected=True),
    day("issued_on", required=True, indexed=True),
    day("expires_on", required=True, indexed=True),
)

CARD_LOAD = entity(
    "card_load",
    "card_loads",
    "Money loaded onto a gift card.",
    ref_to("gift_card"),
    status(LOAD_STATUSES, "applied"),
    cents("amount_cents", required=True, minimum=1),
    day("loaded_on", required=True, indexed=True),
)

CARD_REDEMPTION = entity(
    "card_redemption",
    "card_redemptions",
    "Gift card balance spent on charging.",
    ref_to("gift_card"),
    ref_to("customer", required=False),
    cents("amount_cents", required=True, minimum=1),
    day("redeemed_on", required=True, indexed=True),
)

GIFTCARD_ENTITIES = (GIFT_CARD, CARD_LOAD, CARD_REDEMPTION)
