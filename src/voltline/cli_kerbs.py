"""Kerb CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import kerbs_ops
from voltline.specs_kerbs import KERB_KINDS, REPAIR_KINDS

KERBS_VERBS: tuple[Verb, ...] = (
    Verb(
        "kerb-section",
        "register",
        "register a kerb section",
        kerbs_ops.register_section,
        args=(
            SITE_ID_ARG,
            arg("--location", required=True),
            arg("--kind", required=True, choices=KERB_KINDS),
            arg("--length-m", int, required=True),
        ),
    ),
    Verb(
        "kerb-section", "report-damage", "report kerb damage", kerbs_ops.report_damage, with_id=True
    ),
    Verb(
        "kerb-section",
        "repair",
        "repair a kerb section",
        kerbs_ops.repair_section,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=REPAIR_KINDS),
            arg("--repaired-on", date_arg, required=True),
            arg("--cost-cents", int, required=True),
        ),
    ),
    period_verb("kerb-section", "report", "kerb repairs in a period", kerbs_ops.kerbs_report),
)
