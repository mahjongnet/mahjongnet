"""HTTP signatures (draft-cavage-http-signatures-12), with which servers in the fediverse prove who sent something."""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from email.utils import format_datetime, parsedate_to_datetime
from urllib.parse import urlsplit

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from .net import host_of

SKEW = 12 * 3600                                                     # seconds that a message may be old: some servers try again without a new date


class SignatureError(Exception):
    pass


def digest(body: bytes) -> str:
    return "SHA-256=" + base64.b64encode(hashlib.sha256(body).digest()).decode()


def sign(method: str, url: str, key_id: str, private_pem: str, body: bytes | None = None) -> dict[str, str]:
    """The headers for a request."""
    parts = urlsplit(url)
    headers = {"Host": host_of(url), "Date": format_datetime(datetime.now(timezone.utc), usegmt=True)}
    if body is not None:
        headers["Digest"] = digest(body)
    lines = [f"(request-target): {method.lower()} {parts.path or '/'}" + (f"?{parts.query}" if parts.query else ""), *(f"{key.lower()}: {value}" for key, value in headers.items())]
    key = serialization.load_pem_private_key(private_pem.encode(), None)
    assert isinstance(key, rsa.RSAPrivateKey)
    made = base64.b64encode(key.sign("\n".join(lines).encode(), padding.PKCS1v15(), hashes.SHA256())).decode()
    return headers | {"Signature": f'keyId="{key_id}",algorithm="rsa-sha256",headers="{" ".join(line.partition(": ")[0] for line in lines)}",signature="{made}"'}


def _seconds(text: str | None) -> float:
    try:
        return float(text or "")
    except ValueError:
        raise SignatureError("a time in the signature can't be read") from None


def verify(method: str, target: str, headers: Mapping[str, str], body: bytes, domain: str, get_key: Callable[[str, bool], str | None]) -> str:
    """The id of the key that a request was signed with, if it was, for this server.

    `domain`: this server's. It's used instead of the Host header, which a web server in front may have changed.
    `get_key(id, again)`: a public key. It's asked again if the signature doesn't fit, as the key may have changed.
    """
    given = dict(re.findall(r'(\w+)="?([^",]*)"?', headers.get("signature", "")))
    if not given.get("keyId") or not given.get("signature"):
        raise SignatureError("it isn't signed")
    signed = given.get("headers", "").lower().split()
    if not {"(request-target)", "host", "digest"} <= set(signed) or not {"date", "(created)"} & set(signed):
        raise SignatureError("the signature leaves something out")
    if digest(body) not in [part.strip() for part in headers.get("digest", "").split(",")]:
        raise SignatureError("the digest doesn't fit")

    now, lines = datetime.now(timezone.utc).timestamp(), []
    for name in signed:
        if name == "(request-target)":
            value = f"{method.lower()} {target}"
        elif name == "host":
            value = domain
        elif name in ("(created)", "(expires)"):
            value = given.get(name[1:-1], "")
            if name == "(created)" and not abs(now - _seconds(value)) < SKEW or name == "(expires)" and not _seconds(value) > now:
                raise SignatureError("the signature is too old")
        else:
            value = headers.get(name, "")
            if name == "date":
                try:
                    sent = parsedate_to_datetime(value).timestamp()
                except (TypeError, ValueError, OverflowError):
                    raise SignatureError("the date can't be read") from None
                if abs(now - sent) > SKEW:
                    raise SignatureError("the signature is too old")
        lines.append(f"{name}: {value}")
    try:
        signature = base64.b64decode(given["signature"], validate=True)
    except (binascii.Error, ValueError):
        raise SignatureError("the signature can't be read") from None
    for again in (False, True):
        if pem := get_key(given["keyId"], again):
            try:
                key = serialization.load_pem_public_key(pem.encode())
                if isinstance(key, rsa.RSAPublicKey) and key.key_size >= 1024:
                    key.verify(signature, "\n".join(lines).encode(), padding.PKCS1v15(), hashes.SHA256())
                    return given["keyId"]
            except (InvalidSignature, UnsupportedAlgorithm, ValueError):
                pass
    raise SignatureError("the signature doesn't fit")
