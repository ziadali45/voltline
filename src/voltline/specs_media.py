"""Media specs: press enquiries, media assets and campaigns.

Press interest is logged with deadlines; photography and video
assets carry usage rights and expiry.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, ref_to, status, text

ENQUIRY_STATUSES = ("open", "responded", "declined", "expired")
ASSET_KINDS = ("photo", "video", "graphic", "document")
ASSET_STATUSES = ("active", "expired", "withdrawn")

PRESS_ENQUIRY = entity(
    "press_enquiry",
    "press_enquiries",
    "A journalist enquiry with a deadline.",
    status(ENQUIRY_STATUSES, "open"),
    text("outlet", required=True, max_length=200),
    text("journalist", required=True, max_length=160),
    text("topic", required=True, max_length=500),
    day("received_on", required=True, indexed=True),
    day("deadline_on", required=True, indexed=True),
    day("responded_on", protected=True),
)

MEDIA_ASSET = entity(
    "media_asset",
    "media_assets",
    "A photo or video with usage rights.",
    ref_to("site", required=False),
    status(ASSET_STATUSES, "active"),
    enum("kind", ASSET_KINDS, required=True, indexed=True),
    text("title", required=True, max_length=300),
    text("storage_ref", required=True, max_length=500),
    day("rights_expire_on", required=True, indexed=True),
)

MEDIA_ENTITIES = (PRESS_ENQUIRY, MEDIA_ASSET)
