"""Security CLI verbs: vulnerabilities and patch rollout."""

from __future__ import annotations

from voltline.cli_common import (
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
    today_verb,
)
from voltline.domain import security_ops
from voltline.specs_security import SEVERITIES

SECURITY_VERBS: tuple[Verb, ...] = (
    Verb(
        "vulnerability",
        "record",
        "record a disclosed vulnerability",
        security_ops.record_vulnerability,
        args=(
            arg("--cve-id", required=True),
            arg("--title", required=True),
            arg("--severity", required=True, choices=SEVERITIES),
            arg("--cvss-x10", int, required=True),
            arg("--affected-model", required=True),
            arg("--disclosed-on", date_arg, required=True),
        ),
    ),
    Verb(
        "vulnerability",
        "set-status",
        "mitigate or accept a vulnerability",
        security_ops.set_vuln_status,
        with_id=True,
        args=(arg("--status", required=True, choices=("mitigated", "accepted")), arg("--reason")),
    ),
    Verb(
        "vulnerability",
        "release-patch",
        "release a fixing patch",
        security_ops.release_patch,
        with_id=True,
        args=(
            arg("--version", required=True),
            arg("--released-on", date_arg, required=True),
            arg("--notes"),
        ),
    ),
    Verb(
        "patch-release",
        "schedule",
        "schedule a patch deployment",
        security_ops.schedule_deployment,
        with_id=True,
        args=(
            arg("--charge-point-id", int, required=True),
            arg("--scheduled-on", date_arg, required=True),
        ),
    ),
    Verb(
        "patch-deployment",
        "complete",
        "record a deployment outcome",
        security_ops.complete_deployment,
        with_id=True,
        args=(
            arg("--deployed-on", date_arg, required=True),
            arg("--success", bool_arg, default=True),
            arg("--failure-reason"),
        ),
    ),
    Verb(
        "patch-deployment",
        "verify",
        "verify a deployment and mark the vulnerability fixed",
        security_ops.verify_deployment,
        with_id=True,
    ),
    today_verb(
        "vulnerability",
        "summary",
        "SLA position and rollout for one vulnerability",
        security_ops.vuln_summary,
        with_id=True,
    ),
    today_verb(
        "vulnerability",
        "due",
        "open vulnerabilities due in the horizon",
        security_ops.vulns_due,
        extra=(arg("--within-days", int, default=14),),
    ),
    period_verb(
        "vulnerability",
        "report",
        "vulnerabilities and deployments in a period",
        security_ops.security_report,
    ),
)
