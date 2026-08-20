"""Locker specs: staff lockers and audits.

Staff lockers are allocated by team; audits clear
lockers left by leavers.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, ref_to, status, text

LOCKER_STATUSES = ("free", "allocated", "overdue", "damaged")
AUDIT_RESULTS = ("in_use", "cleared", "damaged")

STAFF_LOCKER = entity(
    "staff_locker",
    "staff_lockers",
    "A staff locker.",
    ref_to("site"),
    text("label", required=True, max_length=100),
    text("team", max_length=100),
    status(LOCKER_STATUSES, "free"),
    text("holder", max_length=200),
    day("allocated_on", protected=True),
)

LOCKER_AUDIT = entity(
    "locker_audit",
    "locker_audits",
    "A locker audit.",
    ref_to("staff_locker"),
    enum("result", AUDIT_RESULTS, required=True),
    text("auditor", required=True, max_length=200),
    day("audited_on", required=True, indexed=True),
)

LOCKERS_ENTITIES = (STAFF_LOCKER, LOCKER_AUDIT)
