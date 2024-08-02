"""Access specs: credentials, site grants and authorization attempts.

Drivers present RFID cards, app tokens, NFC phones or number plates;
a credential only charges where a live grant covers the site, and
every attempt is recorded with the reason it was granted or denied.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, ref_to, stamp, status, text

CREDENTIAL_KINDS = ("rfid", "app", "nfc", "plate")
CREDENTIAL_STATUSES = ("active", "blocked", "expired", "revoked")
GRANT_STATUSES = ("granted", "suspended", "revoked")
ATTEMPT_OUTCOMES = ("granted", "denied")
ATTEMPT_REASONS = ("ok", "blocked", "expired", "revoked", "no_grant",
                   "site_closed")

ACCESS_CREDENTIAL = entity("access_credential", "access_credentials",
    "A driver credential presented to start charging.",
    ref_to("customer"),
    text("identifier", required=True, unique=True, max_length=80),
    enum("kind", CREDENTIAL_KINDS, required=True, indexed=True),
    status(CREDENTIAL_STATUSES, "active"),
    day("expires_on", required=True, indexed=True),
    text("label", max_length=120), domain_writes_only=True)

ACCESS_GRANT = entity("access_grant", "access_grants",
    "Permission for one credential to charge at one site in a window.",
    ref_to("access_credential"),
    ref_to("site"),
    status(GRANT_STATUSES, "granted"),
    day("starts_on", required=True, indexed=True),
    day("ends_on"),
    text("granted_by", max_length=120), domain_writes_only=True)

ACCESS_ATTEMPT = entity("access_attempt", "access_attempts",
    "One authorization attempt at a charge point, with its reason.",
    ref_to("access_credential"),
    ref_to("charge_point"),
    stamp("attempted_at", required=True, indexed=True),
    enum("outcome", ATTEMPT_OUTCOMES, required=True, indexed=True),
    enum("reason", ATTEMPT_REASONS, required=True),
    domain_writes_only=True)

ACCESS_ENTITIES = (ACCESS_CREDENTIAL, ACCESS_GRANT, ACCESS_ATTEMPT)
