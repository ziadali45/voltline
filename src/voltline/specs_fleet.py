"""Fleet specs: accounts, drivers and vehicle assignments.

A fleet customer charges many vehicles under one billing account;
drivers hold monthly caps and vehicles are assigned for a window, so
spend and custody are explicit records rather than spreadsheet rows.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

BILLING_MODES = ("monthly", "prepaid", "credit")
FLEET_ACCOUNT_STATUSES = ("active", "suspended", "closed")
LICENCE_CLASSES = ("car", "van", "truck", "bus")
FLEET_DRIVER_STATUSES = ("active", "suspended", "left")
ASSIGNMENT_STATUSES = ("assigned", "returned", "cancelled")

FLEET_ACCOUNT = entity("fleet_account", "fleet_accounts",
    "A fleet billing account owned by one customer.",
    ref_to("customer"),
    text("code", required=True, unique=True, max_length=40),
    text("name", required=True, max_length=160),
    enum("billing_mode", BILLING_MODES, required=True, indexed=True),
    status(FLEET_ACCOUNT_STATUSES, "active"),
    cents("credit_limit_cents", required=True, minimum=0),
    text("cost_centre", max_length=80), domain_writes_only=True)

FLEET_DRIVER = entity("fleet_driver", "fleet_drivers",
    "A named driver charging under a fleet account cap.",
    ref_to("fleet_account"),
    text("driver_code", required=True, unique=True, max_length=40),
    text("name", required=True, max_length=160),
    enum("licence_class", LICENCE_CLASSES, required=True),
    status(FLEET_DRIVER_STATUSES, "active"),
    cents("monthly_cap_cents", required=True, minimum=0),
    text("phone", max_length=40), domain_writes_only=True)

FLEET_ASSIGNMENT = entity("fleet_assignment", "fleet_assignments",
    "Custody of one vehicle by one fleet driver for a window.",
    ref_to("fleet_driver"),
    ref_to("vehicle"),
    status(ASSIGNMENT_STATUSES, "assigned"),
    day("starts_on", required=True, indexed=True),
    day("ends_on"),
    integer("odometer_start_km", required=True, minimum=0),
    integer("odometer_end_km", minimum=0, protected=True),
    text("purpose", max_length=200), domain_writes_only=True)

FLEET_ENTITIES = (FLEET_ACCOUNT, FLEET_DRIVER, FLEET_ASSIGNMENT)
