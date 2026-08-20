"""Technician specs: people, certifications and shift assignments.

High-voltage work is not interchangeable labour. A technician
carries dated certifications, a shift may require one of them,
and scheduling refuses when the certificate does not cover the
shift date — discovered at roster time, not at the cabinet
door. Shifts are rows with outcomes, so no-shows and coverage
gaps are measurable instead of anecdotal.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, ref_to, stamp, status, text

TECHNICIAN_STATUSES = ("active", "on_leave", "left")
CERTIFICATION_KINDS = ("electrical", "high_voltage", "metering", "working_at_height", "first_aid")
CERTIFICATION_STATUSES = ("valid", "expired", "revoked")
SHIFT_ROLES = ("lead", "technician", "apprentice")
SHIFT_STATUSES = ("scheduled", "completed", "cancelled", "no_show")

TECHNICIAN = entity(
    "technician",
    "technicians",
    "A field technician who can be rostered to sites.",
    ref_to("site", required=False),
    text("name", required=True, max_length=160),
    text("employee_code", required=True, unique=True, max_length=40),
    status(TECHNICIAN_STATUSES, "active"),
    text("phone", max_length=40),
    day("joined_on"),
)

TECHNICIAN_CERTIFICATION = entity(
    "technician_certification",
    "technician_certifications",
    "One dated certification held by a technician.",
    ref_to("technician"),
    enum("kind", CERTIFICATION_KINDS, required=True, indexed=True),
    status(CERTIFICATION_STATUSES, "valid"),
    day("issued_on", required=True),
    day("expires_on", required=True, indexed=True),
    text("issuer", required=True, max_length=160),
    text("certificate_reference", required=True, max_length=80),
    text("revoked_reason", max_length=500, protected=True),
)

SHIFT_ASSIGNMENT = entity(
    "shift_assignment",
    "shift_assignments",
    "One technician rostered to one site for one window.",
    ref_to("technician"),
    ref_to("site"),
    enum("role", SHIFT_ROLES, required=True, indexed=True),
    status(SHIFT_STATUSES, "scheduled"),
    stamp("starts_at", required=True, indexed=True),
    stamp("ends_at", required=True),
    enum("required_certification", CERTIFICATION_KINDS),
    text("notes", max_length=500),
    stamp("completed_at", protected=True),
)

TECHNICIAN_ENTITIES = (TECHNICIAN, TECHNICIAN_CERTIFICATION, SHIFT_ASSIGNMENT)
