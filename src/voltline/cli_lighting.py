"""Lighting CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import lighting_ops
from voltline.specs_lighting import LAMP_KINDS, REPLACEMENT_REASONS

LIGHTING_VERBS: tuple[Verb, ...] = (
    Verb(
        "luminaire",
        "register",
        "register a light fitting",
        lighting_ops.register_luminaire,
        args=(
            SITE_ID_ARG,
            arg("--label", required=True),
            arg("--lamp", required=True, choices=LAMP_KINDS),
            arg("--watts", int, required=True),
            arg("--installed-on", date_arg, required=True),
        ),
    ),
    Verb(
        "luminaire",
        "report-failure",
        "mark a fitting failed",
        lighting_ops.report_failure,
        with_id=True,
    ),
    Verb(
        "luminaire",
        "replace-lamp",
        "replace a lamp",
        lighting_ops.replace_lamp,
        with_id=True,
        args=(
            arg("--reason", required=True, choices=REPLACEMENT_REASONS),
            arg("--new-lamp", required=True, choices=LAMP_KINDS),
            arg("--replaced-on", date_arg, required=True),
        ),
    ),
    period_verb("luminaire", "report", "lighting in a period", lighting_ops.lighting_report),
)
