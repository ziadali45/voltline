"""Expense CLI verbs: claims, items and travel bookings."""

from __future__ import annotations

from voltline.cli_common import (
    AMOUNT_CENTS_ARG,
    COST_CENTS_ARG,
    DESCRIPTION_ARG,
    ENDS_ON_ARG,
    PAID_ON_ARG,
    PERIOD_END_ARG,
    PERIOD_START_ARG,
    REASON_ARG,
    STARTS_ON_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
)
from voltline.domain import expense_ops
from voltline.specs_expense import BOOKING_KINDS, ITEM_CATEGORIES

EXPENSE_VERBS: tuple[Verb, ...] = (
    Verb(
        "expense-claim",
        "create-claim",
        "open an expense claim",
        expense_ops.create_claim,
        args=(arg("--claimant", required=True), PERIOD_START_ARG, PERIOD_END_ARG),
    ),
    Verb(
        "expense-claim",
        "add-item",
        "add an item to a claim",
        expense_ops.add_item,
        with_id=True,
        args=(
            arg("--category", required=True, choices=ITEM_CATEGORIES),
            DESCRIPTION_ARG,
            AMOUNT_CENTS_ARG,
            arg("--spent-on", date_arg, required=True),
            arg("--receipt-ref"),
        ),
    ),
    Verb("expense-item", "void", "void an expense item", expense_ops.void_item, with_id=True),
    Verb(
        "expense-claim",
        "submit",
        "submit a claim",
        expense_ops.submit_claim,
        with_id=True,
        args=(arg("--submitted-on", date_arg, required=True),),
    ),
    Verb(
        "expense-claim",
        "approve",
        "approve a submitted claim",
        expense_ops.approve_claim,
        with_id=True,
        args=(arg("--approver", required=True),),
    ),
    Verb(
        "expense-claim",
        "reject",
        "reject a submitted claim",
        expense_ops.reject_claim,
        with_id=True,
        args=(REASON_ARG,),
    ),
    Verb(
        "expense-claim",
        "reimburse",
        "reimburse an approved claim",
        expense_ops.reimburse_claim,
        with_id=True,
        args=(PAID_ON_ARG,),
    ),
    Verb(
        "travel-booking",
        "book",
        "book travel",
        expense_ops.book_travel,
        args=(
            arg("--kind", required=True, choices=BOOKING_KINDS),
            arg("--traveller", required=True),
            arg("--reference", required=True),
            COST_CENTS_ARG,
            STARTS_ON_ARG,
            ENDS_ON_ARG,
            arg("--expense-claim-id", int),
        ),
    ),
    Verb("travel-booking", "cancel", "cancel a booking", expense_ops.cancel_booking, with_id=True),
    period_verb(
        "expense-claim",
        "report",
        "claims and category spend in a period",
        expense_ops.expense_report,
    ),
    period_verb(
        "expense-claim", "trend", "expense trend vs previous period", expense_ops.expense_trend
    ),
)
