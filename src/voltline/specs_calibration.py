"""Calibration specs: meter accuracy checks and certificates.

A charger bills by its meter, so the meter's error against a
reference standard is a legal-metrology fact, not a vibe.
Calibrations record readings at several load points, pass only
when every point sits inside tolerance, and issue a certificate
whose expiry is the next due date; an overdue unit is visible
before a regulator or a driver finds it.
"""

from __future__ import annotations

from voltline.spec import (
    boolean,
    day,
    entity,
    integer,
    mwh,
    ref_to,
    status,
    text,
)

CALIBRATION_STATUSES = ("scheduled", "in_progress", "passed", "failed",
                        "missed", "cancelled")
CERTIFICATE_STATUSES = ("issued", "revoked", "expired")

METER_CALIBRATION = entity(
    "meter_calibration", "meter_calibrations",
    "One accuracy check of a charge point meter against a reference.",
    ref_to("charge_point"), status(CALIBRATION_STATUSES, "scheduled"),
    day("scheduled_on", required=True, indexed=True),
    day("performed_on", protected=True),
    day("due_on", indexed=True, protected=True),
    integer("tolerance_bps", default=200, minimum=1, maximum=5000),
    integer("interval_months", default=12, minimum=1, maximum=60),
    integer("max_error_bps", minimum=0, protected=True),
    text("technician", max_length=120),
    text("reference_standard", max_length=120),
    text("cancelled_reason", max_length=500, protected=True))

CALIBRATION_READING = entity(
    "calibration_reading", "calibration_readings",
    "One load point: reference energy against what the meter showed.",
    ref_to("meter_calibration"),
    integer("load_percent", required=True, minimum=1, maximum=100),
    mwh("reference_mwh", required=True, minimum=1),
    mwh("indicated_mwh", required=True, minimum=0),
    integer("error_bps", protected=True),
    boolean("within_tolerance", protected=True),
    unique_together=(("meter_calibration_id", "load_percent"),))

CALIBRATION_CERTIFICATE = entity(
    "calibration_certificate", "calibration_certificates",
    "The certificate a passed calibration issues until its due date.",
    ref_to("meter_calibration"), status(CERTIFICATE_STATUSES, "issued"),
    text("certificate_number", required=True, unique=True, max_length=80),
    day("issued_on", required=True, indexed=True),
    day("expires_on", required=True, indexed=True),
    text("issuer", required=True, max_length=160),
    text("revoked_reason", max_length=500, protected=True))

CALIBRATION_ENTITIES = (METER_CALIBRATION, CALIBRATION_READING,
                        CALIBRATION_CERTIFICATE)
