"""Expense CLI verbs: claims, items and travel bookings."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import expense_ops

EXPENSE_VERBS: tuple[Verb, ...] = (
    Verb("expense-claim", "create-claim", "open an expense claim",
         expense_ops.create_claim, args=(
             arg("--claimant", required=True),
             arg("--period-start", date_arg, required=True),
             arg("--period-end", date_arg, required=True))),
    Verb("expense-claim", "add-item", "add an item to a claim",
         expense_ops.add_item, with_id=True, args=(
             arg("--category", required=True,
                 choices=("travel", "lodging", "meals", "equipment",
                          "training", "other")),
             arg("--description", required=True),
             arg("--amount-cents", int, required=True),
             arg("--spent-on", date_arg, required=True),
             arg("--receipt-ref"))),
    Verb("expense-item", "void", "void an expense item",
         expense_ops.void_item, with_id=True),
    Verb("expense-claim", "submit", "submit a claim",
         expense_ops.submit_claim, with_id=True, args=(
             arg("--submitted-on", date_arg, required=True),)),
    Verb("expense-claim", "approve", "approve a submitted claim",
         expense_ops.approve_claim, with_id=True, args=(
             arg("--approver", required=True),)),
    Verb("expense-claim", "reject", "reject a submitted claim",
         expense_ops.reject_claim, with_id=True, args=(
             arg("--reason", required=True),)),
    Verb("expense-claim", "reimburse", "reimburse an approved claim",
         expense_ops.reimburse_claim, with_id=True, args=(
             arg("--paid-on", date_arg, required=True),)),
    Verb("travel-booking", "book", "book travel",
         expense_ops.book_travel, args=(
             arg("--kind", required=True,
                 choices=("flight", "rail", "hotel", "car_hire",
                          "taxi")),
             arg("--traveller", required=True),
             arg("--reference", required=True),
             arg("--cost-cents", int, required=True),
             arg("--starts-on", date_arg, required=True),
             arg("--ends-on", date_arg, required=True),
             arg("--expense-claim-id", int))),
    Verb("travel-booking", "cancel", "cancel a booking",
         expense_ops.cancel_booking, with_id=True),
    period_verb("expense-claim", "report",
                "claims and category spend in a period",
                expense_ops.expense_report),
)
