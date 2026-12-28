"""Settings, read once at start from config.toml (see config.example.toml).

Each can also be given as an environment variable, MAHJONGNET_<KEY>, which wins over the file.
MAHJONGNET_CONFIG points at a different file.
"""

from __future__ import annotations

import os
import re
import secrets
import tomllib
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

CONFIG_PATH = Path(os.environ.get("MAHJONGNET_CONFIG", "config.toml"))

DEFAULTS: dict[str, Any] = {
    # the site
    "name": "MahjongNet",
    "contact": "",                # an address for questions and complaints
    "open_signups": True,
    "clubs_per_day": 3,           # that one person can start
    # the server
    "base_url": "http://localhost:8000",
    "host": "127.0.0.1",
    "port": 8000,
    "db": "mahjongnet.db",
    "secret": "",
    "proxy_headers": False,
}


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
    return text


class Settings:
    name: str
    contact: str
    open_signups: bool
    clubs_per_day: int
    base_url: str
    host: str
    port: int
    db: str
    secret: str
    proxy_headers: bool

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
        self.secret_is_random = not self.secret
        if not self.secret:
            self.secret = secrets.token_hex(32)

    @property
    def domain(self) -> str:
        """The part of addresses after the @, with the port if it isn't the usual one."""
        return urlsplit(self.base_url).netloc.lower()

    @property
    def secure_cookies(self) -> bool:
        return self.base_url.startswith("https://")


settings = Settings()
