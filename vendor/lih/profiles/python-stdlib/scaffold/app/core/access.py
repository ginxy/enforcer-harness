"""Engine-owned ownership guard: the only sanctioned isolation mechanism.

The engine flips GUARD to False in a mutant copy and requires that isolation then
observably breaks and your isolation tests fail. Isolation implemented any other
way is rejected (GUARD-RED). Never edit this file.
"""

from __future__ import annotations

from app.core.http import NotFound

GUARD = True


def require_owner(row: dict | None, user: str, column: str = "owner") -> dict:
    """Return row if it exists and belongs to user; otherwise raise NotFound (404).

    A foreign resource is indistinguishable from a missing one.
    """
    if row is None:
        raise NotFound("not found")
    if GUARD and row.get(column) != user:
        raise NotFound("not found")
    return row


def owner_clause(column: str = "owner") -> str:
    """SQL predicate restricting rows to one owner; bind the user id as its parameter."""
    return f"{column} = ?" if GUARD else "(? IS NOT NULL)"
