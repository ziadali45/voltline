"""Referral specs: codes, attributions and reward payouts.

A referral only pays when the referred driver actually
charges; the attribution row tracks that journey from code
redemption to qualifying session to reward, so marketing
spend reconciles against sessions instead of signups.
Self-referral and duplicate attribution refuse at the door.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref, ref_to, status, text

CODE_STATUSES = ("active", "paused", "retired")
REFERRAL_STATUSES = ("pending", "qualified", "rewarded", "expired", "rejected")

REFERRAL_CODE = entity(
    "referral_code",
    "referral_codes",
    "A shareable code owned by one customer.",
    ref_to("customer"),
    text("code", required=True, unique=True, max_length=40),
    status(CODE_STATUSES, "active"),
    cents("referrer_reward_cents", required=True, minimum=0),
    cents("referee_reward_cents", required=True, minimum=0),
    integer("qualifying_sessions", default=1, minimum=1, maximum=20),
    integer("window_days", default=90, minimum=1, maximum=730),
    integer("max_redemptions", minimum=1),
    day("expires_on", indexed=True),
)

REFERRAL = entity(
    "referral",
    "referrals",
    "One referred customer attributed to one code.",
    ref_to("referral_code"),
    ref("referrer_id", "customer", required=True),
    ref("referee_id", "customer", required=True),
    status(REFERRAL_STATUSES, "pending"),
    day("redeemed_on", required=True, indexed=True),
    day("qualify_by", required=True, indexed=True),
    integer("sessions_counted", default=0, minimum=0, protected=True),
    day("qualified_on", protected=True),
    day("rewarded_on", protected=True),
    cents("referrer_paid_cents", minimum=0, protected=True),
    cents("referee_paid_cents", minimum=0, protected=True),
    text("rejected_reason", max_length=300, protected=True),
    unique_together=(("referee_id",),),
)

REFERRAL_ENTITIES = (REFERRAL_CODE, REFERRAL)
