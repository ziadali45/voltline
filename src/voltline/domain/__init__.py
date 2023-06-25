"""Domain rules: state machines, pricing and cross-entity invariants.

The CLI parses and formats; this package decides. Every function takes
an open connection plus an actor, runs its multi-row writes in one
immediate transaction, and raises typed errors instead of returning
sentinels.
"""
