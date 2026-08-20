"""Security specs: vulnerabilities, patch releases, deployments.

A vulnerability is triaged against a severity SLA; a patch
release fixes it, and deployments roll the patch to charge
points until every affected unit reports the fixed version.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

VULN_STATUSES = ("open", "mitigated", "accepted", "fixed")
PATCH_STATUSES = ("draft", "released", "withdrawn")
DEPLOYMENT_STATUSES = ("pending", "deployed", "failed", "verified")
SEVERITIES = ("low", "medium", "high", "critical")

VULNERABILITY = entity(
    "vulnerability",
    "vulnerabilities",
    "A disclosed vulnerability affecting a charger model.",
    status(VULN_STATUSES, "open"),
    text("cve_id", required=True, unique=True, max_length=30),
    text("title", required=True, max_length=200),
    enum("severity", SEVERITIES, required=True, indexed=True),
    integer("cvss_x10", required=True, minimum=0, maximum=100),
    text("affected_model", required=True, max_length=80),
    day("disclosed_on", required=True, indexed=True),
    day("due_on", required=True, indexed=True, protected=True),
    text("acceptance_reason", max_length=500, protected=True),
)

PATCH_RELEASE = entity(
    "patch_release",
    "patch_releases",
    "A firmware patch release fixing one vulnerability.",
    ref_to("vulnerability"),
    status(PATCH_STATUSES, "draft"),
    text("version", required=True, max_length=40),
    day("released_on", indexed=True),
    text("notes", max_length=1000),
    unique_together=(("vulnerability_id", "version"),),
)

PATCH_DEPLOYMENT = entity(
    "patch_deployment",
    "patch_deployments",
    "Deployment of a patch release to one charge point.",
    ref_to("patch_release"),
    ref_to("charge_point"),
    status(DEPLOYMENT_STATUSES, "pending"),
    day("scheduled_on", required=True, indexed=True),
    day("deployed_on", protected=True),
    text("failure_reason", max_length=500, protected=True),
    unique_together=(("patch_release_id", "charge_point_id"),),
)

SECURITY_ENTITIES = (VULNERABILITY, PATCH_RELEASE, PATCH_DEPLOYMENT)
