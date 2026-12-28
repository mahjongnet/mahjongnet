"""Requests to other servers. Their addresses come from strangers, so nothing in this server's own network can be reached with them,
and no answer can be too long or take too long."""

from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

from .. import __version__
from ..config import settings

LONGEST = 1_000_000                                                  # bytes of an answer
SECONDS, WAIT = 25, 8                                                # for all of it, and for each part
REDIRECTS = 3
RESTS = 60                                                           # seconds in which a server that wasn't reached isn't asked again


class NetError(Exception):
    """`gone`: the other server said that there's no such thing. `final`: asking again won't help."""

    def __init__(self, message: str, gone: bool = False, final: bool = False):
        super().__init__(message)
        self.gone, self.final = gone, final


@dataclass(frozen=True)
class Answer:
    status: int
    body: bytes
    url: str                                                         # after redirects
    location: str = ""


_down: dict[str, float] = {}                                         # by host, until when


def host_of(url: str) -> str:
    """With the port, if it isn't the usual one. "" if it isn't an address that can be used."""
    try:
        parts = urlsplit(url)
        if parts.scheme not in ("https", "http") or not parts.hostname or "@" in parts.netloc or not url.isascii() or not url.isprintable() or " " in url:
            return ""
        usual = parts.port in (None, 443 if parts.scheme == "https" else 80)
        host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
        return host if usual else f"{host}:{parts.port}"
    except ValueError:
        return ""


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_global and not ip.is_multicast


def _connect(host: str, port: int) -> socket.socket:
    """To the address that was checked, not to the name, which could lead somewhere else a moment later."""
    try:
        found = [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except (OSError, UnicodeError):
        raise NetError(f"{host} can't be found") from None
    if not settings.allow_private and not all(_is_public(address) for address in found):
        raise NetError(f"{host} is in a private network", final=True)
    error: OSError | None = None
    for address in found[:4]:
        try:
            return socket.create_connection((address, port), WAIT)
        except OSError as e:
            error = e
    raise error or OSError("no address")


def _once(method: str, url: str, headers: Mapping[str, str], body: bytes | None) -> Answer:
    parts = urlsplit(url)
    secure = parts.scheme == "https"
    if not host_of(url) or not (secure or settings.allow_private):
        raise NetError("it isn't an https address", final=True)
    host, port = parts.hostname or "", parts.port or (443 if secure else 80)
    conn = http.client.HTTPConnection(host, port, timeout=WAIT)
    sock = _connect(host, port)

    def stop() -> None:                                              # also for one that sends a byte now and then
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
    timer = threading.Timer(SECONDS, stop)
    timer.daemon = True
    timer.start()
    try:
        if secure:
            sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host, do_handshake_on_connect=False)
            sock.do_handshake()
        conn.sock = sock
        conn.request(method, (parts.path or "/") + (f"?{parts.query}" if parts.query else ""), body,
                     {"User-Agent": f"mahjongnet/{__version__} (+{settings.base_url})", "Host": host_of(url), "Connection": "close", **headers})
        answer = conn.getresponse()
        data = answer.read(LONGEST + 1)
        if len(data) > LONGEST:
            raise NetError(f"{host} sent too much", final=True)
        return Answer(answer.status, data, url, answer.headers.get("Location", ""))
    finally:
        timer.cancel()
        sock.close()


def request(method: str, url: str, headers: Mapping[str, str], body: bytes | None = None) -> Answer:
    """GET follows redirects, without the signature, which is only for the first address."""
    host = host_of(url)
    if method == "GET" and _down.get(host, 0) > time.monotonic():
        raise NetError(f"{host} couldn't be reached a moment ago")
    try:
        answer = _once(method, url, headers, body)
        for _ in range(REDIRECTS):
            if method != "GET" or answer.status not in (301, 302, 303, 307, 308) or not answer.location:
                break
            answer = _once("GET", urljoin(answer.url, answer.location), {k: v for k, v in headers.items() if k == "Accept"}, None)
    except (OSError, http.client.HTTPException, ValueError) as e:
        if len(_down) > 5000:
            _down.clear()
        _down[host] = time.monotonic() + RESTS
        raise NetError(f"{host} couldn't be reached ({type(e).__name__})") from None
    _down.pop(host, None)
    return answer


def get(url: str, headers: Mapping[str, str]) -> Answer:
    answer = request("GET", url, headers)
    if answer.status != 200:
        raise NetError(f"{host_of(url)} answered {answer.status}", gone=answer.status in (404, 410))
    return answer
