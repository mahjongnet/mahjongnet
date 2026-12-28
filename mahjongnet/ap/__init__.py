"""ActivityPub. So far, other servers can look up who and what is here. Following and delivery come later."""

CONTENT_TYPE = "application/activity+json"


def wants_activitypub(accept: str | None) -> bool:
    accept = (accept or "").lower()
    return CONTENT_TYPE in accept or "application/ld+json" in accept
