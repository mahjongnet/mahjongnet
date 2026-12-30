"""What people paste to say where something is: coordinates, a link of a map site that has them, or a plus code. static/map.js does the same.

A plus code is the name of a small square, such as 6PH57VP3+PR. Its first pair of digits says in which 20 degrees it is, and each
pair after that divides this by 20. A short one, such as 7VP3+PR, lacks the first ones and only makes sense near a town: see https://plus.codes."""

from __future__ import annotations

import re
from math import floor

# Two numbers with a point, as in the links of map sites, or with a comma, as many countries write them.
_PAIRS = (re.compile(r"(-?[0-9]{1,2}\.[0-9]+)\s*[,;/\s]\s*(-?[0-9]{1,3}\.[0-9]+)"), re.compile(r"(?<![0-9.,])(-?[0-9]{1,2},[0-9]+)\s*[,;/\s]\s*(-?[0-9]{1,3},[0-9]+)"))
_DIGITS = "23456789CFGHJMPQRVWX"
_CODE = re.compile(rf"(?<![0-9A-Za-z+])((?:[{_DIGITS}]{{2}}){{1,4}})(?:\+|%2B)([{_DIGITS}]{{2,7}})(?![0-9A-Za-z+])", re.IGNORECASE)

Spot = tuple[float, float]


class NeedsTown(ValueError):
    """It's a short plus code, and nobody knows near where."""


def _decode(code: str) -> Spot | None:
    """The middle of a whole one."""
    digits = [_DIGITS.index(c) for c in code.upper()]
    if digits[0] > 8 or digits[1] > 17:                              # beyond the poles, or around the world again
        return None
    lat, lon, high, wide = -90.0, -180.0, 20.0, 20.0
    for n in range(0, 10, 2):
        high, wide = 20 / 20 ** (n // 2), 20 / 20 ** (n // 2)
        lat, lon = lat + digits[n] * high, lon + digits[n + 1] * wide
    for digit in digits[10:]:                                        # these divide it into 5 rows of 4
        high, wide = high / 5, wide / 4
        lat, lon = lat + digit // 4 * high, lon + digit % 4 * wide
    return lat + high / 2, lon + wide / 2


def _whole(code: str, missing: int, near: Spot) -> Spot | None:
    """The one that ends like this and is the closest."""
    values, start = (near[0] + 90, near[1] + 180), ""
    for n in range(missing // 2):
        start += "".join(_DIGITS[floor(value / 20 ** (1 - n)) % 20] for value in values)
    found, step = _decode(start + code), 20 / 20 ** (missing // 2 - 1)
    if found is None:
        return None
    lat, lon = (at - round((at - by) / step) * step for at, by in zip(found, near))
    return lat, (lon + 180) % 360 - 180


def read(text: str, near: Spot | None = None) -> Spot | None:
    """None if there's nothing in it. `near`: for a short plus code, somewhere up to some 25 km away from it."""
    text = text[:1000].replace("\u2212", "-")                        # a real minus sign
    if pair := _PAIRS[0].search(text) or _PAIRS[1].search(text):
        found = float(pair[1].replace(",", ".")), float(pair[2].replace(",", "."))
    elif code := _CODE.search(text):
        missing = 8 - len(code[1])
        if missing and near is None:
            raise NeedsTown
        found = _whole(code[1] + code[2], missing, near) if missing else _decode(code[1] + code[2])
    else:
        return None
    return (round(found[0], 5), round(found[1], 5)) if found and abs(found[0]) <= 85 and abs(found[1]) <= 180 else None
