"""Battery passport CLI verbs: health tests and second life."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import battery_ops
from voltline.specs_battery import CHEMISTRIES, DESTINATIONS

BATTERY_VERBS: tuple[Verb, ...] = (
    Verb(
        "battery-passport",
        "register",
        "register a battery passport",
        battery_ops.register_passport,
        args=(
            arg("--serial", required=True),
            arg("--chemistry", required=True, choices=CHEMISTRIES),
            arg("--capacity-mwh", int, required=True),
            arg("--manufactured-on", date_arg, required=True),
            arg("--vehicle-id", int),
        ),
    ),
    Verb(
        "battery-passport",
        "health-test",
        "record a health test",
        battery_ops.record_health_test,
        with_id=True,
        args=(
            arg("--tested-on", date_arg, required=True),
            arg("--soh-permille", int, required=True),
            arg("--cycle-count", int, required=True),
            arg("--tester", required=True),
        ),
    ),
    Verb(
        "battery-passport",
        "remove",
        "remove a battery from its vehicle",
        battery_ops.remove_battery,
        with_id=True,
    ),
    Verb(
        "battery-passport",
        "repurpose",
        "assign a removed battery to its next use",
        battery_ops.repurpose_battery,
        with_id=True,
        args=(
            arg("--destination", required=True, choices=DESTINATIONS),
            arg("--recipient", required=True),
            arg("--assigned-on", date_arg, required=True),
        ),
    ),
    Verb(
        "battery-repurpose",
        "complete",
        "complete a repurposing",
        battery_ops.complete_repurpose,
        with_id=True,
        args=(arg("--completed-on", date_arg, required=True),),
    ),
    Verb(
        "battery-passport",
        "summary",
        "grade and usable capacity",
        battery_ops.passport_summary,
        with_id=True,
        actor=False,
    ),
    Verb(
        "battery-passport",
        "fleet-health",
        "passports by status, chemistry and grade",
        battery_ops.fleet_health,
        actor=False,
    ),
    period_verb(
        "battery-health-test",
        "report",
        "health tests and assignments in a period",
        battery_ops.battery_report,
    ),
    period_verb(
        "battery-health-test",
        "trend",
        "battery trend vs previous period",
        battery_ops.battery_trend,
    ),
)
