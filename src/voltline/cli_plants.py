"""Plant CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import plants_ops
from voltline.specs_plants import PLANT_KINDS, VISIT_RESULTS

PLANTS_VERBS: tuple[Verb, ...] = (
    Verb(
        "indoor-plant",
        "register",
        "register a plant",
        plants_ops.register_plant,
        args=(
            SITE_ID_ARG,
            arg("--location", required=True),
            arg("--kind", required=True, choices=PLANT_KINDS),
            arg("--installed-on", date_arg, required=True),
        ),
    ),
    Verb(
        "indoor-plant",
        "visit",
        "maintain a plant",
        plants_ops.visit_plant,
        with_id=True,
        args=(
            arg("--result", required=True, choices=VISIT_RESULTS),
            arg("--visited-on", date_arg, required=True),
        ),
    ),
    period_verb("indoor-plant", "report", "plant visits in a period", plants_ops.plants_report),
)
