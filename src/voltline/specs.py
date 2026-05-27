"""The entity registry: every spec, in dependency order.

Order matters for DDL creation and transfer import: referenced entities
come before the records that reference them wherever the graph allows.
The two genuine cycles (session <-> reservation, session <-> invoice)
are handled by creating tables with foreign keys deferred to insert
time checks inside transactions; SQLite resolves FK targets by name at
write time, so creation order is not load-bearing there.
"""

from __future__ import annotations

from voltline.spec import Entity
from voltline.specs_access import ACCESS_ENTITIES
from voltline.specs_accessibility import ACCESSIBILITY_ENTITIES
from voltline.specs_adjustments import ADJUSTMENT_ENTITIES
from voltline.specs_apprentice import APPRENTICE_ENTITIES
from voltline.specs_archive import ARCHIVE_ENTITIES
from voltline.specs_asbestos import ASBESTOS_ENTITIES
from voltline.specs_asset import ASSET_ENTITIES
from voltline.specs_audit import AUDIT_ENTITIES
from voltline.specs_barrier import BARRIER_ENTITIES
from voltline.specs_battery import BATTERY_ENTITIES
from voltline.specs_billing_run import BILLING_RUN_ENTITIES
from voltline.specs_bollards import BOLLARDS_ENTITIES
from voltline.specs_brand import BRAND_ENTITIES
from voltline.specs_cables import CABLES_ENTITIES
from voltline.specs_calibration import CALIBRATION_ENTITIES
from voltline.specs_canopy import CANOPY_ENTITIES
from voltline.specs_carbon import CARBON_ENTITIES
from voltline.specs_cctv import CCTV_ENTITIES
from voltline.specs_charging import CHARGING_ENTITIES
from voltline.specs_cleaning import CLEANING_ENTITIES
from voltline.specs_coaching import COACHING_ENTITIES
from voltline.specs_commissioning import COMMISSIONING_ENTITIES
from voltline.specs_community import COMMUNITY_ENTITIES
from voltline.specs_competitor import COMPETITOR_ENTITIES
from voltline.specs_compliance import COMPLIANCE_ENTITIES
from voltline.specs_connectivity import CONNECTIVITY_ENTITIES
from voltline.specs_cooler import COOLER_ENTITIES
from voltline.specs_courier import COURIER_ENTITIES
from voltline.specs_cyclerack import CYCLERACK_ENTITIES
from voltline.specs_dataimport import DATAIMPORT_ENTITIES
from voltline.specs_debt import DEBT_ENTITIES
from voltline.specs_decommission import DECOMMISSION_ENTITIES
from voltline.specs_depot import DEPOT_ENTITIES
from voltline.specs_displays import DISPLAYS_ENTITIES
from voltline.specs_disputes import DISPUTE_ENTITIES
from voltline.specs_document import DOCUMENT_ENTITIES
from voltline.specs_doors import DOORS_ENTITIES
from voltline.specs_drainage import DRAINAGE_ENTITIES
from voltline.specs_drill import DRILL_ENTITIES
from voltline.specs_drivercheck import DRIVERCHECK_ENTITIES
from voltline.specs_electrical import ELECTRICAL_ENTITIES
from voltline.specs_energy import ENERGY_ENTITIES
from voltline.specs_energyaudit import ENERGYAUDIT_ENTITIES
from voltline.specs_environment import ENVIRONMENT_ENTITIES
from voltline.specs_expansion import EXPANSION_ENTITIES
from voltline.specs_expense import EXPENSE_ENTITIES
from voltline.specs_experiment import EXPERIMENT_ENTITIES
from voltline.specs_extinguisher import EXTINGUISHER_ENTITIES
from voltline.specs_facade import FACADE_ENTITIES
from voltline.specs_facilities import FACILITIES_ENTITIES
from voltline.specs_fences import FENCES_ENTITIES
from voltline.specs_finance import FINANCE_ENTITIES
from voltline.specs_firstaid import FIRSTAID_ENTITIES
from voltline.specs_flags import FLAGS_ENTITIES
from voltline.specs_fleet import FLEET_ENTITIES
from voltline.specs_forecast import FORECAST_ENTITIES
from voltline.specs_fraud import FRAUD_ENTITIES
from voltline.specs_fuelcard import FUELCARD_ENTITIES
from voltline.specs_furniture import FURNITURE_ENTITIES
from voltline.specs_giftcard import GIFTCARD_ENTITIES
from voltline.specs_grant import GRANT_ENTITIES
from voltline.specs_grid import GRID_ENTITIES
from voltline.specs_grounds import GROUNDS_ENTITIES
from voltline.specs_holsters import HOLSTERS_ENTITIES
from voltline.specs_host import HOST_ENTITIES
from voltline.specs_hvac import HVAC_ENTITIES
from voltline.specs_identity import IDENTITY_ENTITIES
from voltline.specs_install import INSTALL_ENTITIES
from voltline.specs_insurance import INSURANCE_ENTITIES
from voltline.specs_itops import ITOPS_ENTITIES
from voltline.specs_kerbs import KERBS_ENTITIES
from voltline.specs_land import LAND_ENTITIES
from voltline.specs_lease import LEASE_ENTITIES
from voltline.specs_legal import LEGAL_ENTITIES
from voltline.specs_lift import LIFT_ENTITIES
from voltline.specs_lighting import LIGHTING_ENTITIES
from voltline.specs_localisation import LOCALISATION_ENTITIES
from voltline.specs_lockers import LOCKERS_ENTITIES
from voltline.specs_lostproperty import LOSTPROPERTY_ENTITIES
from voltline.specs_mailroom import MAILROOM_ENTITIES
from voltline.specs_media import MEDIA_ENTITIES
from voltline.specs_mentoring import MENTORING_ENTITIES
from voltline.specs_network import NETWORK_ENTITIES
from voltline.specs_officemove import OFFICEMOVE_ENTITIES
from voltline.specs_onboarding import ONBOARDING_ENTITIES
from voltline.specs_operations import OPERATIONS_ENTITIES
from voltline.specs_parking import PARKING_ENTITIES
from voltline.specs_partner_services import PARTNER_SERVICES_ENTITIES
from voltline.specs_parts import PART_ENTITIES
from voltline.specs_patrol import PATROL_ENTITIES
from voltline.specs_people import PEOPLE_ENTITIES
from voltline.specs_pest import PEST_ENTITIES
from voltline.specs_plants import PLANTS_ENTITIES
from voltline.specs_platform import PLATFORM_ENTITIES
from voltline.specs_plumbing import PLUMBING_ENTITIES
from voltline.specs_pricing import PRICING_ENTITIES
from voltline.specs_printroom import PRINTROOM_ENTITIES
from voltline.specs_privacy import PRIVACY_ENTITIES
from voltline.specs_procurement import PROCUREMENT_ENTITIES
from voltline.specs_queue import QUEUE_ENTITIES
from voltline.specs_readers import READERS_ENTITIES
from voltline.specs_recruitment import RECRUITMENT_ENTITIES
from voltline.specs_referral import REFERRAL_ENTITIES
from voltline.specs_relocation import RELOCATION_ENTITIES
from voltline.specs_rental import RENTAL_ENTITIES
from voltline.specs_retention import RETENTION_ENTITIES
from voltline.specs_roadside import ROADSIDE_ENTITIES
from voltline.specs_roof import ROOF_ENTITIES
from voltline.specs_safety import SAFETY_ENTITIES
from voltline.specs_security import SECURITY_ENTITIES
from voltline.specs_service import SERVICE_ENTITIES
from voltline.specs_showers import SHOWERS_ENTITIES
from voltline.specs_signage import SIGNAGE_ENTITIES
from voltline.specs_solar import SOLAR_ENTITIES
from voltline.specs_staff import STAFF_ENTITIES
from voltline.specs_subscription import SUBSCRIPTION_ENTITIES
from voltline.specs_supply import SUPPLY_ENTITIES
from voltline.specs_support import SUPPORT_ENTITIES
from voltline.specs_surfacing import SURFACING_ENTITIES
from voltline.specs_survey import SURVEY_ENTITIES
from voltline.specs_swap import SWAP_ENTITIES
from voltline.specs_tax import TAX_ENTITIES
from voltline.specs_technician import TECHNICIAN_ENTITIES
from voltline.specs_tender import TENDER_ENTITIES
from voltline.specs_terminal import TERMINAL_ENTITIES
from voltline.specs_timesheet import TIMESHEET_ENTITIES
from voltline.specs_totem import TOTEM_ENTITIES
from voltline.specs_tours import TOUR_ENTITIES
from voltline.specs_training import TRAINING_ENTITIES
from voltline.specs_uniform import UNIFORM_ENTITIES
from voltline.specs_upkeep import UPKEEP_ENTITIES
from voltline.specs_v2g import V2G_ENTITIES
from voltline.specs_voucher import VOUCHER_ENTITIES
from voltline.specs_waste import WASTE_ENTITIES
from voltline.specs_weather import WEATHER_ENTITIES
from voltline.specs_webhook import WEBHOOK_ENTITIES
from voltline.specs_winter import WINTER_ENTITIES
from voltline.specs_workplace import WORKPLACE_ENTITIES

ENTITIES: tuple[Entity, ...] = (
    *NETWORK_ENTITIES,
    *PEOPLE_ENTITIES,
    *PRICING_ENTITIES,
    *OPERATIONS_ENTITIES,
    *CHARGING_ENTITIES,
    *FINANCE_ENTITIES,
    *PLATFORM_ENTITIES,
    *SERVICE_ENTITIES,
    *ENERGY_ENTITIES,
    *ADJUSTMENT_ENTITIES,
    *FLEET_ENTITIES,
    *ACCESS_ENTITIES,
    *GRID_ENTITIES,
    *PART_ENTITIES,
    *QUEUE_ENTITIES,
    *DISPUTE_ENTITIES,
    *SUPPORT_ENTITIES,
    *SUBSCRIPTION_ENTITIES,
    *PRIVACY_ENTITIES,
    *COMMISSIONING_ENTITIES,
    *PROCUREMENT_ENTITIES,
    *SUPPLY_ENTITIES,
    *EXPERIMENT_ENTITIES,
    *BILLING_RUN_ENTITIES,
    *TECHNICIAN_ENTITIES,
    *LEASE_ENTITIES,
    *REFERRAL_ENTITIES,
    *SAFETY_ENTITIES,
    *EXPANSION_ENTITIES,
    *INSURANCE_ENTITIES,
    *CONNECTIVITY_ENTITIES,
    *CALIBRATION_ENTITIES,
    *HOST_ENTITIES,
    *TAX_ENTITIES,
    *CARBON_ENTITIES,
    *V2G_ENTITIES,
    *WEBHOOK_ENTITIES,
    *FRAUD_ENTITIES,
    *INSTALL_ENTITIES,
    *WORKPLACE_ENTITIES,
    *PARKING_ENTITIES,
    *SOLAR_ENTITIES,
    *DEBT_ENTITIES,
    *TRAINING_ENTITIES,
    *LEGAL_ENTITIES,
    *EXPENSE_ENTITIES,
    *SURVEY_ENTITIES,
    *COMPETITOR_ENTITIES,
    *LAND_ENTITIES,
    *SIGNAGE_ENTITIES,
    *WASTE_ENTITIES,
    *WEATHER_ENTITIES,
    *RENTAL_ENTITIES,
    *DOCUMENT_ENTITIES,
    *BRAND_ENTITIES,
    *DRILL_ENTITIES,
    *COMMUNITY_ENTITIES,
    *FORECAST_ENTITIES,
    *RETENTION_ENTITIES,
    *DECOMMISSION_ENTITIES,
    *ACCESSIBILITY_ENTITIES,
    *TIMESHEET_ENTITIES,
    *GIFTCARD_ENTITIES,
    *LOCALISATION_ENTITIES,
    *RECRUITMENT_ENTITIES,
    *DATAIMPORT_ENTITIES,
    *ONBOARDING_ENTITIES,
    *MEDIA_ENTITIES,
    *RELOCATION_ENTITIES,
    *MENTORING_ENTITIES,
    *FACILITIES_ENTITIES,
    *COACHING_ENTITIES,
    *LOSTPROPERTY_ENTITIES,
    *TOUR_ENTITIES,
    *UNIFORM_ENTITIES,
    *ROADSIDE_ENTITIES,
    *ITOPS_ENTITIES,
    *STAFF_ENTITIES,
    *DEPOT_ENTITIES,
    *ENVIRONMENT_ENTITIES,
    *SWAP_ENTITIES,
    *PARTNER_SERVICES_ENTITIES,
    *APPRENTICE_ENTITIES,
    *DRIVERCHECK_ENTITIES,
    *OFFICEMOVE_ENTITIES,
    *COURIER_ENTITIES,
    *ARCHIVE_ENTITIES,
    *CLEANING_ENTITIES,
    *PATROL_ENTITIES,
    *GROUNDS_ENTITIES,
    *FUELCARD_ENTITIES,
    *PRINTROOM_ENTITIES,
    *MAILROOM_ENTITIES,
    *PEST_ENTITIES,
    *WINTER_ENTITIES,
    *COMPLIANCE_ENTITIES,
    *ENERGYAUDIT_ENTITIES,
    *ASBESTOS_ENTITIES,
    *FACADE_ENTITIES,
    *HVAC_ENTITIES,
    *FIRSTAID_ENTITIES,
    *BARRIER_ENTITIES,
    *CCTV_ENTITIES,
    *LIGHTING_ENTITIES,
    *PLUMBING_ENTITIES,
    *ELECTRICAL_ENTITIES,
    *EXTINGUISHER_ENTITIES,
    *ROOF_ENTITIES,
    *LIFT_ENTITIES,
    *DOORS_ENTITIES,
    *COOLER_ENTITIES,
    *PLANTS_ENTITIES,
    *CYCLERACK_ENTITIES,
    *SHOWERS_ENTITIES,
    *LOCKERS_ENTITIES,
    *DRAINAGE_ENTITIES,
    *SURFACING_ENTITIES,
    *CANOPY_ENTITIES,
    *BOLLARDS_ENTITIES,
    *KERBS_ENTITIES,
    *FENCES_ENTITIES,
    *FURNITURE_ENTITIES,
    *FLAGS_ENTITIES,
    *TOTEM_ENTITIES,
    *CABLES_ENTITIES,
    *HOLSTERS_ENTITIES,
    *DISPLAYS_ENTITIES,
    *READERS_ENTITIES,
    *VOUCHER_ENTITIES,
    *TERMINAL_ENTITIES,
    *AUDIT_ENTITIES,
    *ASSET_ENTITIES,
    *GRANT_ENTITIES,
    *SECURITY_ENTITIES,
    *UPKEEP_ENTITIES,
    *BATTERY_ENTITIES,
    *IDENTITY_ENTITIES,
    *TENDER_ENTITIES,
)

BY_NAME: dict[str, Entity] = {entity.name: entity for entity in ENTITIES}
BY_CLI_NAME: dict[str, Entity] = {entity.cli_name: entity for entity in ENTITIES}
BY_TABLE: dict[str, Entity] = {entity.table: entity for entity in ENTITIES}


def _check_registry() -> None:
    if len(BY_NAME) != len(ENTITIES):
        raise RuntimeError("duplicate entity name in registry")
    if len(BY_TABLE) != len(ENTITIES):
        raise RuntimeError("duplicate table name in registry")
    for entity in ENTITIES:
        seen: set[str] = set()
        for field in entity.fields:
            if field.name in seen or field.name in {"id", "created_at", "updated_at"}:
                raise RuntimeError(f"{entity.name}: duplicate/reserved field {field.name}")
            seen.add(field.name)
            if field.kind == "ref" and field.ref not in BY_NAME:
                raise RuntimeError(f"{entity.name}.{field.name}: unknown ref {field.ref}")
        for group in entity.unique_together:
            for name in group:
                if entity.field(name) is None:
                    raise RuntimeError(f"{entity.name}: unique_together names unknown {name}")


_check_registry()


def get_entity(name: str) -> Entity:
    """Look up by internal name or CLI name; KeyError is a caller bug."""
    entity = BY_NAME.get(name) or BY_CLI_NAME.get(name)
    if entity is None:
        raise KeyError(f"unknown entity {name!r}")
    return entity
