"""Addresses. The ones marked (id) are ActivityPub ids and can never change."""

from __future__ import annotations

from .config import settings


def base() -> str:
    return settings.base_url


def user(name: str) -> str:              # (id)
    return f"{base()}/u/{name}"


def club(name: str) -> str:              # (id)
    return f"{base()}/c/{name}"


def tournament(number: int) -> str:      # (id)
    return f"{base()}/tournament/{number}"


def result(key: str, of: str) -> str:    # (id)
    """A game as somebody shares it. `of`: u/name or c/name."""
    return f"{base()}/ap/results/{key}/{of}"


def table_code(code: str) -> str:        # printed on QR codes
    return f"{base()}/t/{code}"


def check_in(code: str) -> str:          # the same, at the door
    return f"{base()}/here/{code}"


def casual(code: str) -> str:
    return f"{base()}/play/{code}"


def invitation(code: str) -> str:
    return f"{base()}/join/{code}"


def reset(code: str) -> str:             # to choose a new password
    return f"{base()}/reset/{code}"


def instance_actor() -> str:             # (id)
    return f"{base()}/actor"


def shared_inbox() -> str:
    return f"{base()}/inbox"
