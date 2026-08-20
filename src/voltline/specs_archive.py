"""Archive specs: boxes, retrievals and destructions.

Paper records are boxed offsite, retrieved on request and
destroyed when retention expires.
"""

from __future__ import annotations

from voltline.spec import day, entity, ref_to, status, text

BOX_STATUSES = ("stored", "retrieved", "destroyed")
RETRIEVAL_STATUSES = ("requested", "delivered", "returned")

ARCHIVE_BOX = entity(
    "archive_box",
    "archive_boxes",
    "A boxed paper archive.",
    text("box_code", required=True, max_length=50, indexed=True),
    text("contents", required=True, max_length=300),
    text("location", required=True, max_length=200),
    status(BOX_STATUSES, "stored"),
    day("stored_on", required=True, indexed=True),
    day("destroy_after", required=True, indexed=True),
)

BOX_RETRIEVAL = entity(
    "box_retrieval",
    "box_retrievals",
    "A retrieval of an archive box.",
    ref_to("archive_box"),
    text("requester", required=True, max_length=200),
    status(RETRIEVAL_STATUSES, "requested"),
    day("requested_on", required=True, indexed=True),
    day("returned_on", protected=True),
)

ARCHIVE_ENTITIES = (ARCHIVE_BOX, BOX_RETRIEVAL)
