"""Reader specs: RFID readers and firmware checks.

RFID readers on charge points authenticate cards;
reader faults block roaming sessions.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

READER_KINDS = ("rfid", "nfc", "qr_scanner", "pin_pad")
READER_STATUSES = ("working", "fault", "disabled")
CHECK_RESULTS = ("pass", "intermittent", "fail")

CARD_READER = entity(
    "card_reader",
    "card_readers",
    "A charge point card reader.",
    ref_to("charge_point"),
    enum("kind", READER_KINDS, required=True, indexed=True),
    status(READER_STATUSES, "working"),
    text("firmware", required=True, max_length=50),
    day("installed_on", required=True),
    day("next_check_on", required=True, indexed=True),
)

READER_CHECK = entity(
    "reader_check",
    "reader_checks",
    "A reader health check.",
    ref_to("card_reader"),
    enum("result", CHECK_RESULTS, required=True),
    integer("reads_tested", required=True, minimum=0),
    integer("reads_failed", required=True, minimum=0),
    day("checked_on", required=True, indexed=True),
)

READERS_ENTITIES = (CARD_READER, READER_CHECK)
