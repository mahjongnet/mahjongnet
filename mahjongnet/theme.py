"""Day and night mode, and the site in any colour somebody likes.

They choose one colour. Its hue goes into all the others, and it's made darker by day or lighter by night until texts in it can be read."""

from __future__ import annotations

import colorsys
import hashlib
import re
from pathlib import Path

MODES = ("light", "dark")                                            # anything else: as the device is set
USUAL = "#0b6b4f"
# The colours of static/style.css by day and by night, without those that warn.
PLAIN = {"page": ("#f3f5f1", "#101614"), "sheet": ("#ffffff", "#19211e"), "ink": ("#1a2320", "#e4ebe7"), "faint": ("#55635d", "#9daba4"),
         "rule": ("#d5dcd6", "#33403b"), "wash": ("#e6ede8", "#24302b")}
READABLE = 4.5                                                       # the contrast that WCAG asks for (level AA)
VERSION = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:10]


def clean_mode(text: str) -> str:
    return text if text in MODES else ""


def clean_color(text: str) -> str:
    """#rrggbb, or empty for the usual colour and anything that isn't one."""
    text = text.strip().lower()
    return text if re.fullmatch(r"#[0-9a-f]{6}", text) and text != USUAL else ""


def address(color: str) -> str:
    return f"/static/color/{color[1:]}.css?v={VERSION}"


def _hls(color: str) -> tuple[float, float, float]:
    return colorsys.rgb_to_hls(*(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)))


def _hex(h: float, l: float, s: float) -> str:
    return "#" + "".join(f"{round(c * 255):02x}" for c in colorsys.hls_to_rgb(h, l, s))


def _luminance(color: str) -> float:
    parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in parts)
    return .2126 * r + .7152 * g + .0722 * b


def contrast(one: str, other: str) -> float:
    a, b = sorted((_luminance(one), _luminance(other)))
    return (b + .05) / (a + .05)


def _until_readable(color: str, on: list[str], darker: bool) -> str:
    h, l, s = _hls(color)
    while min(contrast(_hex(h, l, s), back) for back in on) < READABLE and l != (0 if darker else 1):
        l = max(0, l - .01) if darker else min(1, l + .01)
    return _hex(h, l, s)


def palette(color: str) -> dict[str, tuple[str, str]]:
    """Each colour by day and by night."""
    hue, _, strength = _hls(color)
    found: dict[str, list[str]] = {name: [] for name in (*PLAIN, "link", "link-ink")}
    for night in (0, 1):
        for name, pair in PLAIN.items():
            _, l, s = _hls(pair[night])
            found[name].append(_hex(hue, l, min(s, strength)))
        backs = [found[name][night] for name in ("page", "sheet", "wash")]
        for name in ("ink", "faint"):
            found[name][night] = _until_readable(found[name][night], backs, darker=not night)
        link = _until_readable(color, backs, darker=not night)
        found["link"].append(link)
        found["link-ink"].append(max(("#ffffff", _hex(hue, .08, min(.7, strength))), key=lambda ink: contrast(ink, link)))
    return {name: (day, night) for name, (day, night) in found.items()}


def css(color: str) -> str:
    return ":root { " + " ".join(f"--{name}: light-dark({day}, {night});" for name, (day, night) in palette(color).items()) + " }\n"
