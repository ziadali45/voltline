"""First aid CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import firstaid_ops
from voltline.specs_firstaid import CHECK_RESULTS, DEVICE_KINDS

FIRSTAID_VERBS: tuple[Verb, ...] = (
    Verb(
        "firstaid-device",
        "register",
        "register a device",
        firstaid_ops.register_device,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=DEVICE_KINDS),
            arg("--location", required=True),
            arg("--pads-expire-on", date_arg),
        ),
    ),
    Verb(
        "firstaid-device",
        "check",
        "check a device",
        firstaid_ops.check_device,
        with_id=True,
        args=(
            arg("--result", required=True, choices=CHECK_RESULTS),
            arg("--checker", required=True),
            arg("--checked-on", date_arg, required=True),
        ),
    ),
    period_verb(
        "firstaid-device", "report", "first aid readiness in a period", firstaid_ops.firstaid_report
    ),
    period_verb(
        "firstaid-device", "trend", "firstaid trend vs previous period", firstaid_ops.firstaid_trend
    ),
)
