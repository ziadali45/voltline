"""Fleet CLI verbs: accounts, drivers and vehicle custody."""

from __future__ import annotations

from voltline.cli_common import CUSTOMER_ID_ARG, STARTS_ON_ARG, TODAY_DATE_ARG, Verb, arg, date_arg
from voltline.domain import fleet_ops
from voltline.specs_fleet import BILLING_MODES, LICENCE_CLASSES

FLEET_VERBS: tuple[Verb, ...] = (
    Verb(
        "fleet-account",
        "open",
        "open a fleet billing account",
        fleet_ops.open_fleet_account,
        args=(
            CUSTOMER_ID_ARG,
            arg("--code", required=True),
            arg("--name", required=True),
            arg("--billing-mode", required=True, choices=BILLING_MODES),
            arg("--credit-limit-cents", int, required=True),
            arg("--cost-centre"),
        ),
    ),
    Verb(
        "fleet-account",
        "suspend",
        "suspend a fleet account with no vehicles out",
        fleet_ops.suspend_fleet_account,
        with_id=True,
    ),
    Verb(
        "fleet-account",
        "reactivate",
        "reactivate a suspended fleet account",
        fleet_ops.reactivate_fleet_account,
        with_id=True,
    ),
    Verb(
        "fleet-account",
        "close",
        "close a fleet account with no active drivers",
        fleet_ops.close_fleet_account,
        with_id=True,
    ),
    Verb(
        "fleet-account",
        "summary",
        "driver, custody and cap totals for a fleet",
        fleet_ops.fleet_summary,
        with_id=True,
        actor=False,
    ),
    Verb(
        "fleet-driver",
        "enrol",
        "enrol a driver under a fleet account cap",
        fleet_ops.enrol_fleet_driver,
        args=(
            arg("--fleet-account-id", int, required=True),
            arg("--driver-code", required=True),
            arg("--name", required=True),
            arg("--licence-class", required=True, choices=LICENCE_CLASSES),
            arg("--monthly-cap-cents", int, required=True),
            arg("--phone"),
        ),
    ),
    Verb(
        "fleet-driver",
        "suspend",
        "suspend a fleet driver with no vehicle out",
        fleet_ops.suspend_fleet_driver,
        with_id=True,
    ),
    Verb(
        "fleet-driver",
        "reinstate",
        "reinstate a suspended fleet driver",
        fleet_ops.reinstate_fleet_driver,
        with_id=True,
    ),
    Verb(
        "fleet-driver",
        "leave",
        "record a fleet driver leaving",
        fleet_ops.mark_fleet_driver_left,
        with_id=True,
    ),
    Verb(
        "fleet-driver",
        "spend-check",
        "check a charge against the monthly cap",
        fleet_ops.driver_spend_check,
        with_id=True,
        actor=False,
        args=(arg("--amount-cents", int, required=True), arg("--spent-cents", int, required=True)),
    ),
    Verb(
        "fleet-assignment",
        "assign",
        "assign a vehicle to a fleet driver",
        fleet_ops.assign_fleet_vehicle,
        args=(
            arg("--fleet-driver-id", int, required=True),
            arg("--vehicle-id", int, required=True),
            STARTS_ON_ARG,
            arg("--ends-on", date_arg),
            arg("--odometer-start-km", int, default=0),
            arg("--purpose"),
        ),
    ),
    Verb(
        "fleet-assignment",
        "return",
        "hand an assigned vehicle back",
        fleet_ops.return_fleet_vehicle,
        with_id=True,
        args=(
            arg("--returned-on", date_arg, required=True),
            arg("--odometer-end-km", int, required=True),
        ),
    ),
    Verb(
        "fleet-assignment",
        "cancel",
        "cancel a fleet assignment before it starts",
        fleet_ops.cancel_fleet_assignment,
        with_id=True,
        args=(TODAY_DATE_ARG,),
    ),
)
