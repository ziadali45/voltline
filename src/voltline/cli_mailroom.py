"""Mail room CLI verbs."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import mailroom_ops
from voltline.specs_mailroom import MAIL_KINDS

MAILROOM_VERBS: tuple[Verb, ...] = (
    Verb(
        "inbound-mail",
        "receive",
        "log inbound mail",
        mailroom_ops.receive_mail,
        args=(
            arg("--recipient", required=True),
            arg("--kind", required=True, choices=MAIL_KINDS),
            arg("--received-on", date_arg, required=True),
        ),
    ),
    Verb(
        "inbound-mail",
        "distribute",
        "distribute mail",
        mailroom_ops.distribute_mail,
        with_id=True,
        args=(arg("--distributed-on", date_arg, required=True),),
    ),
    Verb(
        "franking",
        "frank",
        "frank outbound post",
        mailroom_ops.frank_post,
        args=(
            arg("--department", required=True),
            arg("--items", int, required=True),
            arg("--cost-cents", int, required=True),
            arg("--franked-on", date_arg, required=True),
        ),
    ),
    period_verb("inbound-mail", "report", "mail in a period", mailroom_ops.mailroom_report),
)
