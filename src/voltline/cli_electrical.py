"""Electrical CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import electrical_ops
from voltline.specs_electrical import APPLIANCE_KINDS, TEST_RESULTS

ELECTRICAL_VERBS: tuple[Verb, ...] = (
    Verb(
        "appliance",
        "register",
        "register an appliance",
        electrical_ops.register_appliance,
        args=(
            SITE_ID_ARG,
            arg("--label", required=True),
            arg("--kind", required=True, choices=APPLIANCE_KINDS),
            arg("--next-test-on", date_arg, required=True),
        ),
    ),
    Verb(
        "appliance",
        "test",
        "test an appliance",
        electrical_ops.test_appliance,
        with_id=True,
        args=(
            arg("--result", required=True, choices=TEST_RESULTS),
            arg("--tester", required=True),
            arg("--tested-on", date_arg, required=True),
        ),
    ),
    period_verb(
        "appliance", "report", "appliance testing in a period", electrical_ops.electrical_report
    ),
    period_verb(
        "appliance", "trend", "electrical trend vs previous period", electrical_ops.electrical_trend
    ),
)
