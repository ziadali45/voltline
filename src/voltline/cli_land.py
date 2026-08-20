"""Land CLI verbs: parcels, offers and due diligence."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, bool_arg, date_arg, period_verb
from voltline.domain import land_ops
from voltline.specs_land import CHECK_KINDS

LAND_VERBS: tuple[Verb, ...] = (
    Verb(
        "land-parcel",
        "identify",
        "record a parcel",
        land_ops.identify_parcel,
        args=(
            arg("--address", required=True),
            arg("--region", required=True),
            arg("--area-sqm", int, required=True),
            arg("--identified-on", date_arg, required=True),
            arg("--asking-cents", int, default=0),
        ),
    ),
    Verb(
        "land-parcel",
        "set-status",
        "move a parcel",
        land_ops.set_parcel_status,
        with_id=True,
        args=(arg("--status", required=True, choices=("evaluating", "offered", "rejected")),),
    ),
    Verb(
        "land-parcel",
        "add-check",
        "add a diligence check",
        land_ops.add_check,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=CHECK_KINDS),
            arg("--owner", required=True),
            arg("--due-on", date_arg, required=True),
        ),
    ),
    Verb(
        "due-diligence-item",
        "complete",
        "complete a check",
        land_ops.complete_check,
        with_id=True,
        args=(
            arg("--passed", bool_arg, required=True),
            arg("--completed-on", date_arg, required=True),
            arg("--finding", required=True),
        ),
    ),
    Verb(
        "land-parcel",
        "make-offer",
        "draft an offer",
        land_ops.make_offer,
        with_id=True,
        args=(
            arg("--offer-cents", int, required=True),
            arg("--expires-on", date_arg, required=True),
            arg("--conditions"),
        ),
    ),
    Verb(
        "acquisition-offer",
        "submit",
        "submit an offer",
        land_ops.submit_offer,
        with_id=True,
        args=(arg("--submitted-on", date_arg, required=True),),
    ),
    Verb(
        "acquisition-offer",
        "decide",
        "record seller decision",
        land_ops.decide_offer,
        with_id=True,
        args=(arg("--accepted", bool_arg, required=True),),
    ),
    Verb("land-parcel", "acquire", "acquire a parcel", land_ops.acquire_parcel, with_id=True),
    period_verb("land-parcel", "report", "parcels and checks in a period", land_ops.land_report),
)
