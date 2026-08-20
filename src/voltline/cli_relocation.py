"""Relocation CLI verbs: plan, transport, install."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
)
from voltline.domain import relocation_ops

RELOCATION_VERBS: tuple[Verb, ...] = (
    Verb(
        "charger-relocation",
        "plan",
        "plan a charger move",
        relocation_ops.plan_relocation,
        args=(
            arg("--charge-point-id", int, required=True),
            SITE_ID_ARG,
            arg("--reason", required=True),
            arg("--planned-on", date_arg, required=True),
            arg("--cost-cents", int, default=0),
        ),
    ),
    Verb(
        "charger-relocation",
        "book-transport",
        "book transport",
        relocation_ops.book_transport,
        with_id=True,
        args=(
            arg("--carrier", required=True),
            arg("--collect-on", date_arg, required=True),
            arg("--deliver-on", date_arg, required=True),
        ),
    ),
    Verb(
        "charger-relocation",
        "collect",
        "mark in transit",
        relocation_ops.collect_charger,
        with_id=True,
    ),
    Verb(
        "charger-relocation",
        "install",
        "install at destination",
        relocation_ops.install_charger,
        with_id=True,
        args=(arg("--installed-on", date_arg, required=True),),
    ),
    period_verb(
        "charger-relocation", "report", "relocations in a period", relocation_ops.relocation_report
    ),
)
