"""Install CLI verbs: surveys, quotes, visits, due list."""

from __future__ import annotations

from voltline.cli_common import (
    CUSTOMER_ID_ARG,
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
    reason_verb,
    sweep_verb,
    today_verb,
)
from voltline.domain import install_ops
from voltline.specs_install import SUPPLY_TYPES, VISIT_KINDS

INSTALL_VERBS: tuple[Verb, ...] = (
    Verb(
        "installation-survey",
        "book",
        "book a home survey",
        install_ops.book_survey,
        args=(
            CUSTOMER_ID_ARG,
            arg("--address", required=True),
            arg("--survey-on", date_arg, required=True),
        ),
    ),
    Verb(
        "installation-survey",
        "record",
        "record survey findings",
        install_ops.record_survey,
        with_id=True,
        args=(
            arg("--supply-type", required=True, choices=SUPPLY_TYPES),
            arg("--supply-amps", int, required=True),
            arg("--cable-run-m", int, required=True),
            arg("--findings", required=True),
            arg("--consumer-unit-upgrade", bool_arg, default=False),
        ),
    ),
    Verb(
        "installation-survey",
        "cancel",
        "cancel a booked survey",
        install_ops.cancel_survey,
        with_id=True,
    ),
    Verb(
        "installation-survey",
        "draft-quote",
        "draft a quote against a passed survey",
        install_ops.draft_quote,
        with_id=True,
        args=(
            arg("--charger-cents", int, required=True),
            arg("--labour-cents", int, required=True),
            arg("--issued-on", date_arg, required=True),
            arg("--expires-on", date_arg, required=True),
            arg("--materials-cents", int, default=0),
            arg("--grant-cents", int, default=0),
        ),
    ),
    Verb(
        "installation-quote", "send", "send a drafted quote", install_ops.send_quote, with_id=True
    ),
    Verb(
        "installation-quote",
        "accept",
        "accept a sent quote",
        install_ops.accept_quote,
        with_id=True,
        args=(arg("--accepted-on", date_arg, required=True),),
    ),
    Verb(
        "installation-quote",
        "decline",
        "decline a sent quote",
        install_ops.decline_quote,
        with_id=True,
    ),
    sweep_verb(
        "installation-quote",
        "sweep",
        "expire sent quotes past their expiry",
        install_ops.sweep_quotes,
    ),
    Verb(
        "installation-quote",
        "schedule-visit",
        "schedule a visit against a quote",
        install_ops.schedule_visit,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=VISIT_KINDS),
            arg("--visit-on", date_arg, required=True),
            arg("--engineer"),
        ),
    ),
    Verb(
        "installation-visit",
        "complete",
        "complete a visit",
        install_ops.complete_visit,
        with_id=True,
        args=(
            arg("--outcome-note", required=True),
            arg("--charger-serial"),
            arg("--commissioned-kw", int),
        ),
    ),
    reason_verb(
        "installation-visit", "fail", "fail a scheduled visit with grounds", install_ops.fail_visit
    ),
    Verb(
        "installation-visit",
        "cancel",
        "cancel a scheduled visit",
        install_ops.cancel_visit,
        with_id=True,
    ),
    today_verb(
        "customer",
        "installations",
        "surveys, quotes and visits for a customer",
        install_ops.customer_installations,
        with_id=True,
    ),
    today_verb(
        "installation-visit",
        "due",
        "scheduled visits inside the horizon",
        install_ops.visits_due,
        extra=(arg("--within-days", int, default=14),),
    ),
    period_verb(
        "installation-survey",
        "report",
        "survey pass rate and quote conversion",
        install_ops.install_report,
    ),
)
