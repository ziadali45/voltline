"""Voucher specs: batches, issued vouchers, redemptions.

A batch fixes face value and validity for a run of vouchers;
each voucher carries its own remaining balance, and every spend
or reversal is a redemption row, so a balance can always be
rebuilt from the rows that moved it.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref_to, status, text

BATCH_STATUSES = ("draft", "active", "closed")
VOUCHER_STATUSES = ("issued", "part_spent", "spent", "expired", "void")
REDEMPTION_STATUSES = ("applied", "reversed")

VOUCHER_BATCH = entity(
    "voucher_batch",
    "voucher_batches",
    "A run of prepaid vouchers at one face value and validity.",
    status(BATCH_STATUSES, "draft"),
    text("name", required=True, max_length=160),
    cents("face_cents", required=True, minimum=1),
    integer("quantity", required=True, minimum=1),
    day("valid_from", required=True, indexed=True),
    day("valid_until", required=True, indexed=True),
    integer("issued_count", default=0, minimum=0, protected=True),
)

VOUCHER = entity(
    "voucher",
    "vouchers",
    "One issued voucher with its remaining balance.",
    ref_to("voucher_batch"),
    ref_to("customer", required=False),
    status(VOUCHER_STATUSES, "issued"),
    text("code", required=True, unique=True, max_length=40),
    cents("face_cents", required=True, minimum=1, protected=True),
    cents("balance_cents", required=True, minimum=0, protected=True),
    day("issued_on", required=True),
    day("expires_on", required=True, indexed=True),
    text("void_reason", max_length=500, protected=True),
)

VOUCHER_REDEMPTION = entity(
    "voucher_redemption",
    "voucher_redemptions",
    "One spend against a voucher, reversible with grounds.",
    ref_to("voucher"),
    ref_to("invoice", required=False),
    status(REDEMPTION_STATUSES, "applied"),
    cents("amount_cents", required=True, minimum=1, protected=True),
    day("redeemed_on", required=True, indexed=True),
    text("reversal_reason", max_length=500, protected=True),
)

VOUCHER_ENTITIES = (VOUCHER_BATCH, VOUCHER, VOUCHER_REDEMPTION)
