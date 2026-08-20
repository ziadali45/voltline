"""Cable CLI verbs."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import cables_ops
from voltline.specs_cables import CONNECTOR_KINDS, INSPECTION_RESULTS

CABLES_VERBS: tuple[Verb, ...] = (
    Verb(
        "charging-cable",
        "register",
        "register a cable",
        cables_ops.register_cable,
        args=(
            arg("--charge-point-id", int, required=True),
            arg("--connector", required=True, choices=CONNECTOR_KINDS),
            arg("--length-m", int, required=True),
            arg("--installed-on", date_arg, required=True),
            arg("--next-inspection-on", date_arg, required=True),
        ),
    ),
    Verb(
        "charging-cable",
        "inspect",
        "inspect a cable",
        cables_ops.inspect_cable,
        with_id=True,
        args=(
            arg("--result", required=True, choices=INSPECTION_RESULTS),
            arg("--inspector", required=True),
            arg("--inspected-on", date_arg, required=True),
        ),
    ),
    period_verb(
        "charging-cable", "report", "cable inspections in a period", cables_ops.cables_report
    ),
    period_verb(
        "charging-cable", "trend", "cables trend vs previous period", cables_ops.cables_trend
    ),
)
