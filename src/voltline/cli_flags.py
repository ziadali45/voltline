"""Flag CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import flags_ops
from voltline.specs_flags import FLAG_KINDS, REPLACEMENT_REASONS

FLAGS_VERBS: tuple[Verb, ...] = (
    Verb(
        "flagpole",
        "register",
        "register a flagpole",
        flags_ops.register_pole,
        args=(
            SITE_ID_ARG,
            arg("--location", required=True),
            arg("--height-m", int, required=True),
            arg("--current-flag", required=True, choices=FLAG_KINDS),
        ),
    ),
    Verb(
        "flagpole",
        "replace-flag",
        "replace a flag",
        flags_ops.replace_flag,
        with_id=True,
        args=(
            arg("--reason", required=True, choices=REPLACEMENT_REASONS),
            arg("--new-flag", required=True, choices=FLAG_KINDS),
            arg("--replaced-on", date_arg, required=True),
            arg("--cost-cents", int, required=True),
        ),
    ),
    period_verb("flagpole", "report", "flag replacements in a period", flags_ops.flags_report),
    period_verb("flagpole", "trend", "flags trend vs previous period", flags_ops.flags_trend),
)
