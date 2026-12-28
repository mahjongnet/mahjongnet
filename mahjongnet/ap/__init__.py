"""ActivityPub: how this server talks with others. docs/federation.md describes what's sent.

net.py makes the requests, signatures.py proves who sent something, serialize.py writes what's here for others, remote.py reads what's
elsewhere, inbox.py takes what others send, and worker.py sends. Who follows whom is in ../following.py.
"""

CONTENT_TYPE = "application/activity+json"
ACCEPT = f'{CONTENT_TYPE}, application/ld+json; profile="https://www.w3.org/ns/activitystreams"'
PUBLIC = "https://www.w3.org/ns/activitystreams#Public"


def wants_activitypub(accept: str | None) -> bool:
    accept = (accept or "").lower()
    return CONTENT_TYPE in accept or "application/ld+json" in accept


def id_of(value) -> str:
    """Of something that's given in full or only by its id."""
    if isinstance(value, dict):
        value = value.get("id")
    return value if isinstance(value, str) and len(value) <= 1000 else ""
