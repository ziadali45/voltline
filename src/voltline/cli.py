"""Command-line interface: parse, dispatch, format. Nothing else.

Entity record commands are generated from the specs (one table-driven
scaffolding for every entity); operational commands live in
``cli_ops``, ``cli_finance``, ``cli_platform`` and ``cli_insights``
and call the domain layer. Handlers
return ``(payload, exit_code)``; rendering and error mapping happen
once, here, so the exit-code contract cannot drift per handler.
"""

from __future__ import annotations

import argparse
import os
import sys

from voltline import __version__
from voltline.cli_access import ACCESS_VERBS
from voltline.cli_accessibility import ACCESSIBILITY_VERBS
from voltline.cli_apprentice import APPRENTICE_VERBS
from voltline.cli_archive import ARCHIVE_VERBS
from voltline.cli_asbestos import ASBESTOS_VERBS
from voltline.cli_asset import ASSET_VERBS
from voltline.cli_audit import AUDIT_VERBS
from voltline.cli_barrier import BARRIER_VERBS
from voltline.cli_battery import BATTERY_VERBS
from voltline.cli_billing_run import BILLING_RUN_VERBS
from voltline.cli_bollards import BOLLARDS_VERBS
from voltline.cli_brand import BRAND_VERBS
from voltline.cli_cables import CABLES_VERBS
from voltline.cli_calibration import CALIBRATION_VERBS
from voltline.cli_canopy import CANOPY_VERBS
from voltline.cli_carbon import CARBON_VERBS
from voltline.cli_cctv import CCTV_VERBS
from voltline.cli_cleaning import CLEANING_VERBS
from voltline.cli_coaching import COACHING_VERBS
from voltline.cli_commissioning import COMMISSIONING_VERBS
from voltline.cli_common import Context, Handler, Verb, register_verbs
from voltline.cli_community import COMMUNITY_VERBS
from voltline.cli_competitor import COMPETITOR_VERBS
from voltline.cli_compliance import COMPLIANCE_VERBS
from voltline.cli_connectivity import CONNECTIVITY_VERBS
from voltline.cli_cooler import COOLER_VERBS
from voltline.cli_courier import COURIER_VERBS
from voltline.cli_cyclerack import CYCLERACK_VERBS
from voltline.cli_dataimport import DATAIMPORT_VERBS
from voltline.cli_debt import DEBT_VERBS
from voltline.cli_decommission import DECOMMISSION_VERBS
from voltline.cli_depot import DEPOT_VERBS
from voltline.cli_displays import DISPLAYS_VERBS
from voltline.cli_disputes import DISPUTE_VERBS
from voltline.cli_document import DOCUMENT_VERBS
from voltline.cli_doors import DOORS_VERBS
from voltline.cli_drainage import DRAINAGE_VERBS
from voltline.cli_drill import DRILL_VERBS
from voltline.cli_drivercheck import DRIVERCHECK_VERBS
from voltline.cli_electrical import ELECTRICAL_VERBS
from voltline.cli_energyaudit import ENERGYAUDIT_VERBS
from voltline.cli_entities import register_entity_commands
from voltline.cli_environment import ENVIRONMENT_VERBS
from voltline.cli_expansion import EXPANSION_VERBS
from voltline.cli_expense import EXPENSE_VERBS
from voltline.cli_experiment import EXPERIMENT_VERBS
from voltline.cli_extinguisher import EXTINGUISHER_VERBS
from voltline.cli_facade import FACADE_VERBS
from voltline.cli_facilities import FACILITIES_VERBS
from voltline.cli_fences import FENCES_VERBS
from voltline.cli_finance import FINANCE_VERBS
from voltline.cli_firstaid import FIRSTAID_VERBS
from voltline.cli_flags import FLAGS_VERBS
from voltline.cli_fleet import FLEET_VERBS
from voltline.cli_forecast import FORECAST_VERBS
from voltline.cli_fraud import FRAUD_VERBS
from voltline.cli_fuelcard import FUELCARD_VERBS
from voltline.cli_furniture import FURNITURE_VERBS
from voltline.cli_giftcard import GIFTCARD_VERBS
from voltline.cli_grant import GRANT_VERBS
from voltline.cli_grid import GRID_VERBS
from voltline.cli_grounds import GROUNDS_VERBS
from voltline.cli_holsters import HOLSTERS_VERBS
from voltline.cli_host import HOST_VERBS
from voltline.cli_hvac import HVAC_VERBS
from voltline.cli_identity import IDENTITY_VERBS
from voltline.cli_insights import INSIGHT_VERBS
from voltline.cli_install import INSTALL_VERBS
from voltline.cli_insurance import INSURANCE_VERBS
from voltline.cli_itops import ITOPS_VERBS
from voltline.cli_kerbs import KERBS_VERBS
from voltline.cli_land import LAND_VERBS
from voltline.cli_lease import LEASE_VERBS
from voltline.cli_legal import LEGAL_VERBS
from voltline.cli_lift import LIFT_VERBS
from voltline.cli_lighting import LIGHTING_VERBS
from voltline.cli_localisation import LOCALISATION_VERBS
from voltline.cli_lockers import LOCKERS_VERBS
from voltline.cli_lostproperty import LOSTPROPERTY_VERBS
from voltline.cli_mailroom import MAILROOM_VERBS
from voltline.cli_media import MEDIA_VERBS
from voltline.cli_mentoring import MENTORING_VERBS
from voltline.cli_officemove import OFFICEMOVE_VERBS
from voltline.cli_onboarding import ONBOARDING_VERBS
from voltline.cli_ops import OPS_VERBS
from voltline.cli_parking import PARKING_VERBS
from voltline.cli_partner import PARTNER_VERBS
from voltline.cli_parts import PART_VERBS
from voltline.cli_patrol import PATROL_VERBS
from voltline.cli_pest import PEST_VERBS
from voltline.cli_plants import PLANTS_VERBS
from voltline.cli_platform import register_platform_commands
from voltline.cli_plumbing import PLUMBING_VERBS
from voltline.cli_printroom import PRINTROOM_VERBS
from voltline.cli_privacy import PRIVACY_VERBS
from voltline.cli_procurement import PROCUREMENT_VERBS
from voltline.cli_queue import QUEUE_VERBS
from voltline.cli_readers import READERS_VERBS
from voltline.cli_recruitment import RECRUITMENT_VERBS
from voltline.cli_referral import REFERRAL_VERBS
from voltline.cli_relocation import RELOCATION_VERBS
from voltline.cli_rental import RENTAL_VERBS
from voltline.cli_retention import RETENTION_VERBS
from voltline.cli_roadside import ROADSIDE_VERBS
from voltline.cli_roof import ROOF_VERBS
from voltline.cli_safety import SAFETY_VERBS
from voltline.cli_security import SECURITY_VERBS
from voltline.cli_showers import SHOWERS_VERBS
from voltline.cli_signage import SIGNAGE_VERBS
from voltline.cli_solar import SOLAR_VERBS
from voltline.cli_splits import CLI_SPLITS_VERBS
from voltline.cli_staff import STAFF_VERBS
from voltline.cli_subscription import SUBSCRIPTION_VERBS
from voltline.cli_supply import SUPPLY_VERBS
from voltline.cli_support import SUPPORT_VERBS
from voltline.cli_surfacing import SURFACING_VERBS
from voltline.cli_survey import SURVEY_VERBS
from voltline.cli_swap import SWAP_VERBS
from voltline.cli_tax import TAX_VERBS
from voltline.cli_technician import TECHNICIAN_VERBS
from voltline.cli_tender import TENDER_VERBS
from voltline.cli_terminal import TERMINAL_VERBS
from voltline.cli_timesheet import TIMESHEET_VERBS
from voltline.cli_totem import TOTEM_VERBS
from voltline.cli_tours import TOUR_VERBS
from voltline.cli_training import TRAINING_VERBS
from voltline.cli_uniform import UNIFORM_VERBS
from voltline.cli_upkeep import UPKEEP_VERBS
from voltline.cli_v2g import V2G_VERBS
from voltline.cli_voucher import VOUCHER_VERBS
from voltline.cli_waste import WASTE_VERBS
from voltline.cli_weather import WEATHER_VERBS
from voltline.cli_webhook import WEBHOOK_VERBS
from voltline.cli_winter import WINTER_VERBS
from voltline.cli_workflows import WORKFLOW_VERBS
from voltline.cli_workplace import WORKPLACE_VERBS
from voltline.errors import PartialError, VoltlineError
from voltline.observability import (
    capture_exception,
    configure_logging,
    get_logger,
    init_error_tracking,
)
from voltline.render import render_json, render_payload
from voltline.store import connect, initialise

# Every operational verb table, in registration order. Entity
# groups and platform commands register first: verb tables
# attach to the groups the entity scaffolding creates.
_VERB_TABLES: tuple[tuple[Verb, ...], ...] = (
    OPS_VERBS,
    FINANCE_VERBS,
    INSIGHT_VERBS,
    CLI_SPLITS_VERBS,
    FLEET_VERBS,
    ACCESS_VERBS,
    GRID_VERBS,
    PART_VERBS,
    QUEUE_VERBS,
    DISPUTE_VERBS,
    SUPPORT_VERBS,
    SUBSCRIPTION_VERBS,
    WORKFLOW_VERBS,
    PRIVACY_VERBS,
    COMMISSIONING_VERBS,
    PROCUREMENT_VERBS,
    SUPPLY_VERBS,
    EXPERIMENT_VERBS,
    BILLING_RUN_VERBS,
    TECHNICIAN_VERBS,
    LEASE_VERBS,
    REFERRAL_VERBS,
    SAFETY_VERBS,
    EXPANSION_VERBS,
    INSURANCE_VERBS,
    CONNECTIVITY_VERBS,
    CALIBRATION_VERBS,
    HOST_VERBS,
    TAX_VERBS,
    CARBON_VERBS,
    V2G_VERBS,
    WEBHOOK_VERBS,
    FRAUD_VERBS,
    INSTALL_VERBS,
    WORKPLACE_VERBS,
    VOUCHER_VERBS,
    TERMINAL_VERBS,
    AUDIT_VERBS,
    ASSET_VERBS,
    GRANT_VERBS,
    SECURITY_VERBS,
    UPKEEP_VERBS,
    BATTERY_VERBS,
    PARKING_VERBS,
    SOLAR_VERBS,
    DEBT_VERBS,
    TRAINING_VERBS,
    LEGAL_VERBS,
    EXPENSE_VERBS,
    SURVEY_VERBS,
    COMPETITOR_VERBS,
    LAND_VERBS,
    SIGNAGE_VERBS,
    WASTE_VERBS,
    WEATHER_VERBS,
    RENTAL_VERBS,
    DOCUMENT_VERBS,
    BRAND_VERBS,
    DRILL_VERBS,
    COMMUNITY_VERBS,
    FORECAST_VERBS,
    RETENTION_VERBS,
    DECOMMISSION_VERBS,
    ACCESSIBILITY_VERBS,
    TIMESHEET_VERBS,
    GIFTCARD_VERBS,
    LOCALISATION_VERBS,
    RECRUITMENT_VERBS,
    DATAIMPORT_VERBS,
    ONBOARDING_VERBS,
    MEDIA_VERBS,
    RELOCATION_VERBS,
    MENTORING_VERBS,
    FACILITIES_VERBS,
    COACHING_VERBS,
    LOSTPROPERTY_VERBS,
    TOUR_VERBS,
    UNIFORM_VERBS,
    ROADSIDE_VERBS,
    ITOPS_VERBS,
    STAFF_VERBS,
    DEPOT_VERBS,
    ENVIRONMENT_VERBS,
    SWAP_VERBS,
    PARTNER_VERBS,
    APPRENTICE_VERBS,
    DRIVERCHECK_VERBS,
    OFFICEMOVE_VERBS,
    COURIER_VERBS,
    ARCHIVE_VERBS,
    CLEANING_VERBS,
    PATROL_VERBS,
    GROUNDS_VERBS,
    FUELCARD_VERBS,
    PRINTROOM_VERBS,
    MAILROOM_VERBS,
    PEST_VERBS,
    WINTER_VERBS,
    COMPLIANCE_VERBS,
    ENERGYAUDIT_VERBS,
    ASBESTOS_VERBS,
    FACADE_VERBS,
    HVAC_VERBS,
    FIRSTAID_VERBS,
    BARRIER_VERBS,
    CCTV_VERBS,
    LIGHTING_VERBS,
    PLUMBING_VERBS,
    ELECTRICAL_VERBS,
    EXTINGUISHER_VERBS,
    ROOF_VERBS,
    LIFT_VERBS,
    DOORS_VERBS,
    COOLER_VERBS,
    PLANTS_VERBS,
    CYCLERACK_VERBS,
    SHOWERS_VERBS,
    LOCKERS_VERBS,
    DRAINAGE_VERBS,
    SURFACING_VERBS,
    CANOPY_VERBS,
    BOLLARDS_VERBS,
    KERBS_VERBS,
    FENCES_VERBS,
    FURNITURE_VERBS,
    FLAGS_VERBS,
    TOTEM_VERBS,
    CABLES_VERBS,
    DISPLAYS_VERBS,
    HOLSTERS_VERBS,
    READERS_VERBS,
    IDENTITY_VERBS,
    TENDER_VERBS,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="voltline",
        description="EV charging network operations: sites, sessions, tariffs,"
        " roaming, faults, settlement and load management.",
    )
    parser.add_argument("--version", action="version", version=f"voltline {__version__}")
    parser.add_argument(
        "--db",
        default=os.environ.get("VOLTLINE_DB", "voltline.db"),
        help="SQLite database path (default: $VOLTLINE_DB or voltline.db)",
    )
    parser.add_argument(
        "--actor",
        default=os.environ.get("VOLTLINE_ACTOR"),
        help="who is performing mutations; required for writes (or $VOLTLINE_ACTOR)",
    )
    parser.add_argument("--json", action="store_true", help="machine-readable JSON output")
    parser.add_argument(
        "--log-json", action="store_true", help="structured JSON logs on stderr"
    )
    subparsers = parser.add_subparsers(dest="command_group", required=True)

    init = subparsers.add_parser("init", help="create/initialise the database")
    init.set_defaults(handler=_cmd_init, command="init")
    version = subparsers.add_parser("version", help="print the Voltline version")
    version.set_defaults(handler=_cmd_version, command="version")

    register_entity_commands(subparsers)
    register_platform_commands(subparsers)
    for verbs in _VERB_TABLES:
        register_verbs(subparsers, verbs)
    return parser


def _cmd_init(ctx: Context, _args: argparse.Namespace) -> tuple[object, int]:
    initialise(ctx.conn)
    return {"database": ctx.db_path, "initialised": True, "version": __version__}, 0


def _cmd_version(_ctx: Context, _args: argparse.Namespace) -> tuple[object, int]:
    return {"version": __version__}, 0


def leaf_commands(parser: argparse.ArgumentParser) -> list[str]:
    """All leaf command paths, for docs/count pinning tests."""
    found: list[str] = []

    def walk(current: argparse.ArgumentParser, prefix: str) -> None:
        actions = [
            action
            for action in current._actions
            if isinstance(action, argparse._SubParsersAction)
        ]
        if not actions:
            if prefix:
                found.append(prefix)
            return
        for action in actions:
            for name, sub in action.choices.items():
                walk(sub, f"{prefix} {name}".strip())

    walk(parser, "")
    return sorted(found)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(json_logs=bool(args.log_json))
    init_error_tracking()
    logger = get_logger()
    command = str(getattr(args, "command", "unknown"))
    conn = None
    try:
        conn = connect(args.db)
        initialise(conn)
        ctx = Context(
            conn=conn, actor=args.actor, json_output=bool(args.json), db_path=str(args.db)
        )
        handler: Handler = args.handler
        payload, exit_code = handler(ctx, args)
    except PartialError as exc:
        result = getattr(exc, "result", None)
        if result is not None:
            print(render_json(result) if args.json else render_payload(result))
        print(
            render_json(exc.as_dict()) if args.json else f"error[{exc.code}]: {exc.message}",
            file=sys.stderr,
        )
        return exc.exit_code
    except VoltlineError as exc:
        print(
            render_json(exc.as_dict()) if args.json else f"error[{exc.code}]: {exc.message}",
            file=sys.stderr,
        )
        # Expected, typed failures are answers, not log-worthy events;
        # debug keeps --json stderr a single parseable error object.
        logger.debug("command_failed", command=command, code=exc.code)
        return exc.exit_code
    except BrokenPipeError:
        return 1
    except Exception as exc:  # top-level guard: bugs are exit 2, never tracebacks
        capture_exception(exc)
        logger.exception("command_crashed", command=command)
        if os.environ.get("VOLTLINE_DEBUG") == "1":
            raise
        message = {"error": "internal_error", "message": f"{type(exc).__name__}: {exc}"}
        print(render_json(message) if args.json else f"error[internal_error]: {exc}",
              file=sys.stderr)
        return 2
    finally:
        if conn is not None:
            conn.close()
    if isinstance(payload, str):
        print(payload)
    else:
        print(render_json(payload) if args.json else render_payload(payload))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
