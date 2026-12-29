"""The languages of the interface.

English is in the code. Each other language is one file in the folder `lang`, in the format of gettext and its editors,
such as Poedit. What a file lacks is shown in English. Adapted from Fediwiki.
"""

from __future__ import annotations

import ast
import re
from datetime import date
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

FOLDER = Path(__file__).resolve().parent / "lang"
_now: ContextVar[str] = ContextVar("language", default="en")


@dataclass
class Catalog:
    code: str
    name: str = ""
    draft: bool = False                                              # nobody who speaks it has checked it yet
    texts: dict[str, str] = field(default_factory=dict)              # English: what it is here


def read_file(text: str) -> tuple[dict[str, str], dict[str, str]]:
    """The headers and the texts of a .po file."""
    texts: dict[str, str] = {}
    for entry in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        parts: dict[str, str] = {}
        key = ""
        for line in entry.split("\n"):
            if m := re.match(r'(msgid|msgstr)\s+(".*")\s*$', line):
                key = m[1]
                parts[key] = ast.literal_eval(m[2])
            elif key and line.startswith('"'):
                parts[key] += ast.literal_eval(line.strip())
        if "msgid" in parts:
            texts[parts["msgid"]] = parts.get("msgstr", "")
    headers = dict(line.split(": ", 1) for line in texts.pop("", "").split("\n") if ": " in line)
    return headers, texts


@cache
def catalogs() -> dict[str, Catalog]:
    """By code, English first."""
    found = {"en": Catalog("en", "English")}
    for path in sorted(FOLDER.glob("*.po")):
        headers, texts = read_file(path.read_text(encoding="utf-8"))
        found[path.stem] = Catalog(path.stem, headers.get("X-Language-Name", path.stem), headers.get("X-Draft") == "yes",
                                   {k: v for k, v in texts.items() if v})
    return found


@contextmanager
def using(code: str) -> Iterator[None]:
    """For what's written in between. A language without a file is English."""
    token = _now.set(code if code in catalogs() else "en")
    try:
        yield
    finally:
        _now.reset(token)


def tr(text: str, /, **values) -> str:
    """In the reader's language, with {name} replaced by the value of that name."""
    text = catalogs()[_now.get()].texts.get(text, text)
    return re.sub(r"\{(\w+)\}", lambda m: str(values.get(m[1], m[0])), text)


def many(one: str, more: str, n: int, /, **values) -> str:
    """Like `tr`, for a text that depends on a number, which is {n} in it. Each is a text of its own in the files, which
    is enough for languages with one or two forms."""
    return tr(one if n == 1 else more, n=n, **values)


def later(text: str) -> str:
    """Marks a text that `tr` is given later, so that the tests know it has to be translated."""
    return text


def current() -> str:
    return _now.get()


NEAR_INDONESIAN = {"in", "ms", "jv", "jw", "su", "min", "ban", "mad", "bug", "mak", "bjn", "ace", "btk", "bbc", "sas"}


def preferred(accept: str) -> str:
    """The best language for a browser's Accept-Language header."""
    wishes = []
    for i, part in enumerate(accept[:500].split(",")):
        code, _, weight = part.strip().partition(";")
        m = re.fullmatch(r"\s*q=([\d.]{1,5})\s*", weight)
        try:
            wishes.append((-float(m[1]) if m else -1.0, i, code.strip().lower().split("-")[0]))
        except ValueError:
            continue
    # Languages of Indonesia, and Malay: whoever reads them mostly reads Indonesian too. "in" is what old Android phones call it.
    codes = [(weight, i, "id" if code in NEAR_INDONESIAN else code) for weight, i, code in sorted(wishes)]
    return next((code for weight, _, code in codes if weight < 0 and code in catalogs()), "en")


def decimal(n: float, digits: int = 2) -> str:
    """A number with the language's decimal point."""
    return f"{n:.{digits}f}".replace(".", tr("."))


MONTHS = (later("January"), later("February"), later("March"), later("April"), later("May"), later("June"), later("July"),
          later("August"), later("September"), later("October"), later("November"), later("December"))


def day(text: str) -> str:
    """A date as people write it."""
    d = date.fromisoformat(text)
    return tr("{day} {month} {year}", day=d.day, month=tr(MONTHS[d.month - 1]), year=d.year)
