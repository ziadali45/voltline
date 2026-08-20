"""CCTV specs: cameras and footage requests.

Site cameras record continuously; footage is retained
for a fixed period and disclosed on request.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

CAMERA_STATUSES = ("recording", "fault", "offline")
REQUEST_STATUSES = ("requested", "disclosed", "refused", "expired")
REQUESTER_KINDS = ("police", "insurer", "customer", "internal")

CCTV_CAMERA = entity(
    "cctv_camera",
    "cctv_cameras",
    "A site security camera.",
    ref_to("site"),
    text("label", required=True, max_length=200),
    status(CAMERA_STATUSES, "recording"),
    integer("retention_days", required=True, minimum=1),
    day("installed_on", required=True),
)

FOOTAGE_REQUEST = entity(
    "footage_request",
    "footage_requests",
    "A request for CCTV footage.",
    ref_to("cctv_camera"),
    enum("requester", REQUESTER_KINDS, required=True),
    status(REQUEST_STATUSES, "requested"),
    day("incident_on", required=True, indexed=True),
    day("requested_on", required=True, indexed=True),
)

CCTV_ENTITIES = (CCTV_CAMERA, FOOTAGE_REQUEST)
