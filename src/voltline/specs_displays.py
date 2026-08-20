"""Display specs: status displays and updates.

Status displays at site entrances show availability;
blank displays mislead drivers.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

DISPLAY_KINDS = ("entrance", "bay", "kiosk", "totem_screen")
DISPLAY_STATUSES = ("live", "blank", "fault", "off")

INFO_DISPLAY = entity(
    "info_display",
    "info_displays",
    "A site status display.",
    ref_to("site"),
    enum("kind", DISPLAY_KINDS, required=True, indexed=True),
    status(DISPLAY_STATUSES, "live"),
    text("location", required=True, max_length=200),
    day("installed_on", required=True),
    integer("brightness_pct", required=True, minimum=0, maximum=100),
)

DISPLAY_UPDATE = entity(
    "display_update",
    "display_updates",
    "A display content update.",
    ref_to("info_display"),
    enum("outcome", ("shown", "failed"), required=True),
    day("updated_on", required=True, indexed=True),
)

DISPLAYS_ENTITIES = (INFO_DISPLAY, DISPLAY_UPDATE)
