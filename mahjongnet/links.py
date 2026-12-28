"""Making the addresses in what people write into links."""

from __future__ import annotations

import re

from markupsafe import Markup, escape

# Without https:// or www. in front, only with an ending that's unlikely to be anything else, such as in wa.me/62812 or mahyong.club.
ADDRESS = re.compile(r"""(?<![\w@./-])(?:
    (?:https?://|www\.)[^\s<>"“”]+
    |(?:[a-z0-9-]+\.)+(?:com|net|org|club|info|id|me|io)(?![\w@-]|\.\w)(?:/[^\s<>"“”]*)?)""", re.IGNORECASE | re.VERBOSE)


def linked(text: str) -> Markup:
    """The text as HTML. Everything but the links stays as it was written."""
    parts, at = [], 0
    for found in ADDRESS.finditer(text):
        address = found[0]
        while address and (address[-1] in ".,;:!?'*…’" or address[-1] in ")]" and address.count(address[-1]) > address.count({")": "(", "]": "["}[address[-1]])):
            address = address[:-1]                                   # the end of a sentence, or of what's in brackets
        if not re.search(r"\w", re.sub(r"^(https?://|www\.)", "", address, flags=re.IGNORECASE)):
            continue
        target = address if re.match("https?://", address, re.IGNORECASE) else f"https://{address}"
        parts += [escape(text[at:found.start()]), Markup('<a href="{}" rel="nofollow ugc noopener">{}</a>').format(target, address)]
        at = found.start() + len(address)
    return Markup("").join([*parts, escape(text[at:])])
