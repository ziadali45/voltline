"""People and access specs: customers, vehicles and API keys."""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, stamp, status, text
from voltline.specs_network import CONNECTOR_STANDARDS

CUSTOMER_STATUSES = ("active", "suspended", "closed")
API_KEY_STATUSES = ("active", "revoked", "expired")
API_KEY_SCOPES = ("read", "charge", "reserve", "admin")

CUSTOMER = entity(
    "customer",
    "customers",
    "A driver account with a credit limit and running balance.",
    text("name", required=True, max_length=160),
    text("email", required=True, unique=True, max_length=254),
    text("phone", max_length=40),
    status(CUSTOMER_STATUSES, "active"),
    cents("credit_limit_cents", default=0, minimum=0),
    # Balance is operation-owned: sessions add, payments subtract.
    cents("balance_cents", default=0, protected=True),
    text("tax_id", max_length=64),
    day("joined_on"),
    domain_writes_only=False,
)

VEHICLE = entity(
    "vehicle",
    "vehicles",
    "A vehicle registered to a customer account.",
    ref_to("customer"),
    text("plate", required=True, unique=True, max_length=32),
    text("make", max_length=80),
    text("model", max_length=80),
    integer("battery_capacity_kwh", minimum=1, maximum=1000),
    integer("max_charge_kw", minimum=1, maximum=2000),
    enum("connector_standard", CONNECTOR_STANDARDS),
    domain_writes_only=False,
)

API_KEY = entity(
    "api_key",
    "api_keys",
    "A hashed API key; the secret is shown once at issue time.",
    ref_to("customer", required=False),
    text("label", required=True, max_length=120),
    # Only the SHA-256 hash is stored; hidden fields are never
    # rendered, exported or written to the audit trail.
    text("key_hash", protected=True, hidden=True, max_length=128),
    text("key_prefix", protected=True, max_length=16),
    status(API_KEY_STATUSES, "active"),
    text("scopes", default="read", max_length=200),
    stamp("expires_at"),
    stamp("last_used_at", protected=True),
)

PEOPLE_ENTITIES = (CUSTOMER, VEHICLE, API_KEY)
