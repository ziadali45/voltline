"""Driver check CLI verbs."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb, today_verb
from voltline.domain import drivercheck_ops
from voltline.specs_drivercheck import CHECK_KINDS, CHECK_RESULTS

DRIVERCHECK_VERBS: tuple[Verb, ...] = (
    Verb(
        "driver-check",
        "record",
        "record a driver check",
        drivercheck_ops.record_check,
        args=(
            arg("--driver-name", required=True),
            arg("--kind", required=True, choices=CHECK_KINDS),
            arg("--result", required=True, choices=CHECK_RESULTS),
            arg("--checked-on", date_arg, required=True),
            arg("--points", int, default=0),
        ),
    ),
    today_verb("driver-check", "expiring", "checks expiring soon", drivercheck_ops.expiring_checks),
    period_verb("driver-check", "report", "checks in a period", drivercheck_ops.drivercheck_report),
    period_verb(
        "driver-check",
        "trend",
        "drivercheck trend vs previous period",
        drivercheck_ops.drivercheck_trend,
    ),
)
