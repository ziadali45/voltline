"""Technician CLI verbs: registration, certifications, rostering."""

from __future__ import annotations

from voltline.cli_common import (
    AT_ARG,
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    reason_verb,
    today_verb,
    ts_arg,
)
from voltline.domain import technician_ops
from voltline.specs_technician import CERTIFICATION_KINDS, SHIFT_ROLES, TECHNICIAN_STATUSES

TECHNICIAN_VERBS: tuple[Verb, ...] = (
    Verb(
        "technician",
        "register",
        "register a field technician",
        technician_ops.register_technician,
        args=(
            arg("--name", required=True),
            arg("--employee-code", required=True),
            arg("--base-site-id", int),
            arg("--phone"),
            arg("--joined-on", date_arg),
        ),
    ),
    Verb(
        "technician",
        "set-status",
        "move between active, on leave and left",
        technician_ops.set_technician_status,
        with_id=True,
        args=(arg("--status", required=True, choices=TECHNICIAN_STATUSES),),
    ),
    Verb(
        "technician",
        "add-certification",
        "record a dated certification for a technician",
        technician_ops.add_certification,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=CERTIFICATION_KINDS),
            arg("--issued-on", date_arg, required=True),
            arg("--expires-on", date_arg, required=True),
            arg("--issuer", required=True),
            arg("--certificate-reference", required=True),
        ),
    ),
    reason_verb(
        "technician-certification",
        "revoke",
        "revoke a certification with its grounds",
        technician_ops.revoke_certification,
    ),
    Verb(
        "technician-certification",
        "expiring",
        "valid certifications expiring soon and shifts they endanger",
        technician_ops.expiring_certifications,
        actor=False,
        args=(
            arg("--today", date_arg, required=True, positional=True),
            arg("--within-days", int, default=60),
        ),
    ),
    Verb(
        "shift-assignment",
        "schedule",
        "roster a technician, checking overlap and certification",
        technician_ops.schedule_shift,
        args=(
            arg("--technician-id", int, required=True),
            SITE_ID_ARG,
            arg("--role", required=True, choices=SHIFT_ROLES),
            arg("--starts-at", ts_arg, required=True),
            arg("--ends-at", ts_arg, required=True),
            arg("--required-certification", choices=CERTIFICATION_KINDS),
            arg("--notes"),
        ),
    ),
    Verb(
        "shift-assignment",
        "complete",
        "mark a scheduled shift worked",
        technician_ops.complete_shift,
        with_id=True,
        args=(AT_ARG,),
    ),
    Verb(
        "shift-assignment",
        "cancel",
        "cancel a scheduled shift",
        technician_ops.cancel_shift,
        with_id=True,
    ),
    Verb(
        "shift-assignment",
        "no-show",
        "record a technician not turning up",
        technician_ops.mark_no_show,
        with_id=True,
    ),
    Verb(
        "site",
        "roster",
        "who is rostered at a site, with lead coverage",
        technician_ops.site_roster,
        actor=False,
        with_id=True,
        args=(
            arg("--from", date_arg, required=True, dest="start", positional=True),
            arg("--to", date_arg, required=True, dest="end", positional=True),
        ),
    ),
    today_verb(
        "technician",
        "summary",
        "certifications, shift record and next shift for one technician",
        technician_ops.technician_summary,
        with_id=True,
    ),
    period_verb(
        "shift-assignment",
        "coverage-report",
        "lead gaps, no-shows and role mix across sites",
        technician_ops.coverage_report,
    ),
)
