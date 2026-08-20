"""Waste CLI verbs: contracts and collections."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    sweep_verb,
)
from voltline.domain import waste_ops
from voltline.specs_waste import WASTE_STREAMS

WASTE_VERBS: tuple[Verb, ...] = (
    Verb(
        "waste-contract",
        "create-contract",
        "create a contract",
        waste_ops.create_contract,
        args=(
            SITE_ID_ARG,
            arg("--contractor", required=True),
            arg("--cadence-days", int, required=True),
            arg("--starts-on", date_arg, required=True),
            arg("--fee-cents", int, default=0),
        ),
    ),
    Verb(
        "waste-contract",
        "schedule",
        "schedule a collection",
        waste_ops.schedule_collection,
        with_id=True,
        args=(arg("--stream", required=True, choices=WASTE_STREAMS),),
    ),
    Verb(
        "waste-collection",
        "record",
        "record a collection",
        waste_ops.record_collection,
        with_id=True,
        args=(
            arg("--collected-on", date_arg, required=True),
            arg("--weight-kg", int, required=True),
        ),
    ),
    sweep_verb(
        "waste-collection", "sweep-missed", "mark missed collections", waste_ops.sweep_missed
    ),
    period_verb(
        "waste-collection",
        "report",
        "weights and recycling rate in a period",
        waste_ops.waste_report,
    ),
)
