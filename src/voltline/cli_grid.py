"""Grid CLI verbs: constraints, flexibility offers and curtailment."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, ts_arg
from voltline.domain import grid_ops
from voltline.specs_grid import (
    CONSTRAINT_KINDS,
    CONSTRAINT_SOURCES,
    OFFER_DIRECTIONS,
)

GRID_VERBS: tuple[Verb, ...] = (
    Verb(
        "grid-constraint",
        "announce",
        "announce a grid constraint for a site",
        grid_ops.announce_constraint,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=CONSTRAINT_KINDS),
            arg("--limit-kw", int, required=True),
            arg("--starts-at", ts_arg, required=True),
            arg("--ends-at", ts_arg, required=True),
            arg("--source", required=True, choices=CONSTRAINT_SOURCES),
            arg("--reference"),
        ),
    ),
    Verb(
        "grid-constraint",
        "activate",
        "activate a constraint in its window",
        grid_ops.activate_constraint,
        with_id=True,
        args=(arg("--moment", ts_arg, required=True),),
    ),
    Verb(
        "grid-constraint",
        "lift",
        "lift an announced or active constraint",
        grid_ops.lift_constraint,
        with_id=True,
    ),
    Verb(
        "grid-constraint",
        "sweep-expired",
        "expire constraints past their window",
        grid_ops.sweep_expired_constraints,
        args=(arg("--moment", ts_arg, required=True),),
    ),
    Verb(
        "grid-constraint",
        "summary",
        "grid totals for one site",
        grid_ops.grid_summary,
        actor=False,
        args=(SITE_ID_ARG,),
    ),
    Verb(
        "flexibility-offer",
        "offer",
        "offer site flexibility for a price",
        grid_ops.offer_flexibility,
        args=(
            SITE_ID_ARG,
            arg("--direction", required=True, choices=OFFER_DIRECTIONS),
            arg("--offered-kw", int, required=True),
            arg("--price-cents-per-kw", int, required=True),
            arg("--starts-at", ts_arg, required=True),
            arg("--ends-at", ts_arg, required=True),
            arg("--grid-constraint-id", int),
        ),
    ),
    Verb(
        "flexibility-offer",
        "accept",
        "accept part or all of an offer",
        grid_ops.accept_offer,
        with_id=True,
        args=(arg("--accepted-kw", int, required=True),),
    ),
    Verb(
        "flexibility-offer",
        "reject",
        "reject an offered flexibility bid",
        grid_ops.reject_offer,
        with_id=True,
    ),
    Verb(
        "flexibility-offer",
        "cancel",
        "cancel an offered or accepted bid",
        grid_ops.cancel_offer,
        with_id=True,
    ),
    Verb(
        "flexibility-offer",
        "dispatch",
        "dispatch an accepted offer in window",
        grid_ops.dispatch_offer,
        with_id=True,
        args=(arg("--moment", ts_arg, required=True),),
    ),
    Verb(
        "flexibility-offer",
        "settle",
        "settle a dispatched offer as delivered",
        grid_ops.settle_offer,
        with_id=True,
        args=(arg("--delivered-kw", int, required=True),),
    ),
    Verb(
        "curtailment-event",
        "schedule",
        "schedule curtailment under a constraint",
        grid_ops.schedule_curtailment,
        args=(
            arg("--grid-constraint-id", int, required=True),
            arg("--starts-at", ts_arg, required=True),
            arg("--ends-at", ts_arg, required=True),
            arg("--target-kw", int, required=True),
            arg("--notes"),
        ),
    ),
    Verb(
        "curtailment-event",
        "start",
        "start a scheduled curtailment in window",
        grid_ops.start_curtailment,
        with_id=True,
        args=(arg("--moment", ts_arg, required=True),),
    ),
    Verb(
        "curtailment-event",
        "complete",
        "complete curtailment as achieved",
        grid_ops.complete_curtailment,
        with_id=True,
        args=(
            arg("--achieved-kw", int, required=True),
            arg("--rate-cents-per-kw", int, required=True),
        ),
    ),
    Verb(
        "curtailment-event",
        "cancel",
        "cancel a scheduled curtailment",
        grid_ops.cancel_curtailment,
        with_id=True,
    ),
)
