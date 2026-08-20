"""Calibration CLI verbs: schedule, readings, verdicts, certificates."""

from __future__ import annotations

from voltline.cli_common import (
    CHARGE_POINT_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    reason_verb,
    sweep_verb,
    today_verb,
)
from voltline.domain import calibration_ops

CALIBRATION_VERBS: tuple[Verb, ...] = (
    Verb(
        "meter-calibration",
        "schedule",
        "schedule a meter calibration for a charge point",
        calibration_ops.schedule_calibration,
        args=(
            CHARGE_POINT_ID_ARG,
            arg("--scheduled-on", date_arg, required=True),
            arg("--tolerance-bps", int, default=200),
            arg("--interval-months", int, default=12),
            arg("--technician"),
            arg("--reference-standard"),
        ),
    ),
    Verb(
        "meter-calibration",
        "start",
        "begin a scheduled calibration",
        calibration_ops.start_calibration,
        with_id=True,
        args=(arg("--technician"),),
    ),
    Verb(
        "meter-calibration",
        "record-reading",
        "record one load point against the reference",
        calibration_ops.record_reading,
        with_id=True,
        args=(
            arg("--load-percent", int, required=True),
            arg("--reference-mwh", int, required=True),
            arg("--indicated-mwh", int, required=True),
        ),
    ),
    Verb(
        "meter-calibration",
        "complete",
        "verdict a calibration from its load-band evidence",
        calibration_ops.complete_calibration,
        with_id=True,
        args=(arg("--performed-on", date_arg, required=True),),
    ),
    Verb(
        "meter-calibration",
        "issue-certificate",
        "issue the certificate a passed calibration earned",
        calibration_ops.issue_certificate,
        with_id=True,
        args=(
            arg("--certificate-number", required=True),
            arg("--issuer", required=True),
            arg("--issued-on", date_arg, required=True),
        ),
    ),
    reason_verb(
        "calibration-certificate",
        "revoke",
        "revoke a certificate with grounds recorded",
        calibration_ops.revoke_certificate,
    ),
    reason_verb(
        "meter-calibration",
        "cancel",
        "cancel a calibration before its verdict",
        calibration_ops.cancel_calibration,
    ),
    sweep_verb(
        "meter-calibration",
        "sweep",
        "mark missed calibrations and expired certificates",
        calibration_ops.sweep_calibrations,
    ),
    today_verb(
        "charge-point",
        "calibration-status",
        "calibration compliance and due date for one unit",
        calibration_ops.calibration_status,
        with_id=True,
    ),
    today_verb(
        "meter-calibration",
        "due",
        "units whose calibration expires soon or has",
        calibration_ops.calibrations_due,
        extra=(arg("--within-days", int, default=60),),
    ),
    period_verb(
        "meter-calibration",
        "report",
        "calibration verdicts and error burden for a period",
        calibration_ops.calibration_report,
    ),
    period_verb(
        "meter-calibration",
        "trend",
        "calibration trend vs previous period",
        calibration_ops.calibration_trend,
    ),
)
