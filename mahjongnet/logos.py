"""Club logos, and pictures of people. The browser makes a small PNG of whatever picture is chosen; here only such a PNG is accepted."""

from __future__ import annotations

import hashlib
import struct
import zlib

from sqlalchemy.orm import Session

from .errors import ServiceError
from .lang import tr
from .models import Club, ClubLogo, User, UserAvatar

SIDE, BYTES = 512, 800_000                                           # nginx refuses more than 1 MB unless it's told otherwise
START = b"\x89PNG\r\n\x1a\n"
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}                            # by colour type
DEPTHS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}


def clean(data: bytes) -> bytes | None:
    """The picture without anything else that was in the file, such as where a photo was taken. None if it isn't a small PNG."""
    if len(data) > BYTES or not data.startswith(START):
        return None
    kept, pixels, at, kind = [], [], len(START), b""
    try:
        while kind != b"IEND":
            size, kind = struct.unpack_from(">I4s", data, at)
            body = data[at + 8:at + 8 + size]
            if len(body) != size or struct.unpack_from(">I", data, at + 8 + size)[0] != zlib.crc32(kind + body):
                return None
            if (kind == b"IHDR") != (at == len(START)):
                return None
            if kind == b"IDAT":
                pixels.append(body)
            if kind in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"):
                kept.append(data[at:at + 12 + size])
            at += 12 + size
        width, height, depth, color, packing, filtering, interlaced = struct.unpack(">IIBBBBB", kept[0][8:-4])
        if not (0 < width <= SIDE and 0 < height <= SIDE) or depth not in DEPTHS.get(color, ()) or packing or filtering or interlaced:
            return None
        expected = height * (1 + (width * depth * CHANNELS[color] + 7) // 8)
        unpacking = zlib.decompressobj()
        if len(unpacking.decompress(b"".join(pixels), expected + 1)) != expected or color == 3 and not any(c[4:8] == b"PLTE" for c in kept):
            return None
    except (struct.error, zlib.error):
        return None
    return START + b"".join(kept)


def _checked(data: bytes) -> tuple[bytes, str]:
    """The picture, and what tells it from others in its address."""
    picture = clean(data)
    if picture is None:
        raise ServiceError(tr("This picture can't be used. Try another one, such as a PNG or JPEG."))
    return picture, hashlib.sha256(picture).hexdigest()[:12]


def save(db: Session, club: Club, data: bytes) -> None:
    picture, club.logo = _checked(data)
    if club.picture:
        club.picture.data = picture
    else:
        club.picture = ClubLogo(data=picture)
    db.commit()


def save_avatar(db: Session, user: User, data: bytes) -> None:
    picture, user.avatar = _checked(data)
    if user.picture:
        user.picture.data = picture
    else:
        user.picture = UserAvatar(data=picture)
    db.commit()


def remove(db: Session, club: Club) -> None:
    club.logo, club.picture = "", None
    db.commit()


def remove_avatar(db: Session, user: User) -> None:
    user.avatar, user.picture = "", None
    db.commit()
