"""IT operations CLI verbs: tickets, loans, licences."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import itops_ops
from voltline.specs_itops import TICKET_PRIORITIES

ITOPS_VERBS: tuple[Verb, ...] = (
    Verb(
        "helpdesk-ticket",
        "raise",
        "raise a helpdesk ticket",
        itops_ops.raise_ticket,
        args=(
            arg("--requester", required=True),
            arg("--subject", required=True),
            arg("--priority", required=True, choices=TICKET_PRIORITIES),
            arg("--opened-on", date_arg, required=True),
        ),
    ),
    Verb(
        "helpdesk-ticket",
        "resolve",
        "resolve a ticket",
        itops_ops.resolve_ticket,
        with_id=True,
        args=(arg("--resolved-on", date_arg, required=True), arg("--satisfaction", int)),
    ),
    Verb(
        "device-loan",
        "loan",
        "loan a device",
        itops_ops.loan_device,
        args=(
            arg("--asset-tag", required=True),
            arg("--borrower", required=True),
            arg("--loaned-on", date_arg, required=True),
            arg("--due-on", date_arg, required=True),
        ),
    ),
    Verb(
        "device-loan",
        "return",
        "return a device",
        itops_ops.return_device,
        with_id=True,
        args=(arg("--returned-on", date_arg, required=True),),
    ),
    Verb(
        "software-licence",
        "register",
        "register a licence",
        itops_ops.register_licence,
        args=(
            arg("--product", required=True),
            arg("--seats-total", int, required=True),
            arg("--annual-cost-cents", int, required=True),
            arg("--renews-on", date_arg, required=True),
        ),
    ),
    Verb(
        "software-licence",
        "allocate",
        "allocate seats",
        itops_ops.allocate_seat,
        with_id=True,
        args=(arg("--seats", int, default=1),),
    ),
    period_verb("helpdesk-ticket", "report", "IT operations in a period", itops_ops.itops_report),
)
