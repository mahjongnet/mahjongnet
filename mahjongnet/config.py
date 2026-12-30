"""Settings, read once at start from config.toml (see config.example.toml).

Each can also be given as an environment variable, MAHJONGNET_<KEY>, which wins over the file.
MAHJONGNET_CONFIG points at a different file.
"""

from __future__ import annotations

import ipaddress
import os
import re
import secrets
import tomllib
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

CONFIG_PATH = Path(os.environ.get("MAHJONGNET_CONFIG", "config.toml"))

HOME = "https://github.com/mahjongnet/mahjongnet"                    # the original project, which every version gives credit to

PRIVATE = ("localhost", "local", "lan", "home", "internal", "test", "arpa")                    # names that only work in one's own network

DEFAULTS: dict[str, Any] = {
    # the site
    "name": "MahjongNet",
    "contact": "",                # an address for questions and complaints
    "source_url": HOME,           # where the source code of what this server runs is
    "open_signups": False,        # otherwise people need an invitation from a club
    "open_invites": True,         # everyone with an account can invite others. Otherwise only admins and clubs' organizers
    "open_clubs": False,          # otherwise only admins, and the people they allow, can start clubs
    "federation": True,           # people here and on other servers can follow each other
    "clubs_per_day": 3,           # that one person can start
    "map_tiles": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",         # where the maps of venues come from. Empty: no maps
    # the server
    "base_url": "http://localhost:8000",
    "host": "127.0.0.1",
    "port": 8000,
    "db": "mahjongnet.db",
    "backups": "",                # the folder for the nightly copies of the database. Empty: one beside it
    "secret": "",
    "proxy_headers": False,
    "allow_private": False,       # only for trying out several servers on one computer: other servers can be anywhere, also without HTTPS
}


def _public(host: str) -> bool:
    """Whether it's a domain name that anyone can reach, on the usual port. Links there, and logins, need HTTPS."""
    host = host.lower().rstrip(".")
    try:
        ipaddress.ip_address(host)
        return False
    except ValueError:
        return bool(re.fullmatch(r"([a-z0-9-]+\.)+[a-z][a-z0-9-]*", host)) and host.rpartition(".")[2] not in PRIVATE


def _parse(key: str, value: Any, default: Any) -> Any:
    try:
        if isinstance(default, bool):
            if isinstance(value, bool):
                return value
            return {"1": True, "true": True, "yes": True, "on": True,
                    "0": False, "false": False, "no": False, "off": False}[str(value).strip().lower()]
        if isinstance(default, int):
            number = int(value)
            if number < 0:
                raise ValueError
            return number
    except (TypeError, ValueError, KeyError):
        raise SystemExit(f"mahjongnet: {key} has a value it can't use: {value!r}") from None
    text = str(value).strip()
    if key == "base_url":
        text = text.rstrip("/")
        if not re.fullmatch(r"https?://[^/\s]+", text):
            raise SystemExit("mahjongnet: base_url must be an address like https://mahjong.example.com")
        if text.startswith("http://") and _public(text[7:]):
            text = "https://" + text[7:]
    if key == "map_tiles" and text and not (re.fullmatch(r"https://[a-z0-9.:-]+/[^\s;,'\"]+", text) and all(part in text for part in ("{z}", "{x}", "{y}"))):
        raise SystemExit("mahjongnet: map_tiles must be an address like https://tile.openstreetmap.org/{z}/{x}/{y}.png, or empty")
    if key == "source_url" and not re.fullmatch(r"https?://\S+", text):
        raise SystemExit("mahjongnet: source_url must be an address like https://example.com/my-mahjongnet")
    return text


class Settings:
    name: str
    contact: str
    source_url: str
    open_signups: bool
    open_invites: bool
    open_clubs: bool
    federation: bool
    clubs_per_day: int
    map_tiles: str
    base_url: str
    host: str
    port: int
    db: str
    backups: str
    secret: str
    proxy_headers: bool
    allow_private: bool

    def __init__(self) -> None:
        try:
            with CONFIG_PATH.open("rb") as f:
                file = tomllib.load(f)
        except FileNotFoundError:
            file = {}
        except tomllib.TOMLDecodeError as e:
            raise SystemExit(f"mahjongnet: cannot read {CONFIG_PATH}: {e}") from None
        if unknown := set(file) - set(DEFAULTS):
            raise SystemExit(f"mahjongnet: {CONFIG_PATH} has settings it doesn't know: {', '.join(sorted(unknown))}")
        for key, default in DEFAULTS.items():
            setattr(self, key, _parse(key, os.environ.get("MAHJONGNET_" + key.upper()) or file.get(key, default), default))

    def make_secret(self) -> None:
        """If the settings have no secret, one is made up and kept in a file beside the database. Otherwise every restart would log
        everyone out. It isn't in the database, so that a copy of that isn't enough to log in as somebody else."""
        if self.secret:
            return
        path = Path(self.db).with_suffix(".secret")
        try:
            try:
                with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="ascii") as f:
                    f.write(secrets.token_hex(32))
            except FileExistsError:
                pass
            self.secret = path.read_text(encoding="ascii").strip()
        except (OSError, UnicodeDecodeError) as e:
            raise SystemExit(f"mahjongnet: can't keep a secret in {path}: {e}. Set `secret` in {CONFIG_PATH} instead.") from None
        if len(self.secret) < 32:
            raise SystemExit(f"mahjongnet: {path} is damaged. Delete it, and everyone has to log in again.")

    @property
    def domain(self) -> str:
        """The part of addresses after the @, with the port if it isn't the usual one."""
        return urlsplit(self.base_url).netloc.lower()

    @property
    def reachable(self) -> bool:
        """Whether other servers can find this one."""
        return self.allow_private or self.base_url.startswith("https://") and _public(self.domain)

    @property
    def federates(self) -> bool:
        return self.federation and self.reachable

    @property
    def secure_cookies(self) -> bool:
        return self.base_url.startswith("https://")


settings = Settings()
