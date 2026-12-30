"""Accounts on this server, and the names that they share with clubs."""

from __future__ import annotations

from urllib.parse import urlsplit

from itsdangerous import BadData, URLSafeTimedSerializer
from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.orm import Session

from . import urls, zones
from .config import settings
from .errors import ServiceError
from .lang import tr
from .models import CasualGame, CasualPlayer, Club, Entry, Invite, KeyValue, Role, Tournament, User
from .security import generate_keypair, hash_password, valid_name, verify_password

RESERVED = {"actor", "admin", "administrator", "inbox", "mahjongnet", "root", "support", "system"}
# Among the first that programs try, of those that are long enough.
COMMON = frozenset("""12345678 123456789 1234567890 11111111 00000000 87654321 123123123 1q2w3e4r 1qaz2wsx password password1
    password123 passw0rd qwerty123 qwertyuiop iloveyou sunshine football baseball princess superman trustno1 welcome1 letmein1
    admin123 abcd1234 mahjong1 mahjong123 sayangku indonesia bismillah rahasia123""".split())


def clean_line(text: str, most: int) -> str:
    return " ".join("".join(c if c.isprintable() else " " for c in text).split())[:most].strip()


def clean_text(text: str, most: int = 2000) -> str:
    """Several lines."""
    return "\n".join(clean_line(line, 500) for line in text[:most].splitlines()).strip()


def check_name(db: Session, name: str) -> str:
    """Whether someone new, or a new club, can have a name. The name as it's kept.

    They share one pool, because WebFinger doesn't tell @name from !name.
    """
    name = name.strip().lower()
    if not valid_name(name):
        raise ServiceError(tr("A name for an address is 2 to 32 characters: a-z, 0-9 and _."))
    if (name in RESERVED or db.scalar(select(User.id).where(User.local, User.username == name)) is not None
            or db.scalar(select(Club.id).where(Club.local, Club.name == name)) is not None or db.get(KeyValue, f"gone:{name}")):
        raise ServiceError(tr("The name {name} is taken.", name=name))
    return name


def check_password(password: str, name: str) -> None:
    if len(password) < 8:
        raise ServiceError(tr("The password needs at least 8 characters."))
    if len(password) > 1000:
        raise ServiceError(tr("That password is too long."))
    low = password.casefold()
    if low in COMMON or len(set(low)) < 3 or len(low.replace(name, "")) < 4:
        raise ServiceError(tr("That password is among the first that others would guess. Pick another one."))


def nobody_yet(db: Session) -> bool:
    """The first person can always sign up: they're the server's admin."""
    return not db.scalar(select(func.count()).select_from(User).where(User.local))


def register(db: Session, name: str, password: str, display_name: str = "", invite: Invite | None = None) -> User:
    first = nobody_yet(db)
    if not (settings.open_signups or first or invite):
        raise ServiceError(tr("Accounts on this server are by invitation. Ask your club for one."), 403)
    name = check_name(db, name.strip().removeprefix("@"))
    check_password(password, name)
    private, public = generate_keypair()
    user = User(username=name, domain=settings.domain, local=True, ap_id=urls.user(name), inbox=f"{urls.base()}/ap/u/{name}/inbox",
                display_name=clean_line(display_name, 80), private_key_pem=private, public_key_pem=public,
                password_hash=hash_password(password), is_admin=first)
    if invite:
        from . import invites                                        # which needs clubs, and that needs this file
        user.invited_by_id = invite.created_by_id
        invites.use(db, invite, user)
    db.add(user)
    db.commit()
    return user


def find(db: Session, name: str) -> User | None:
    """Someone here, by name or address."""
    name, _, domain = name.strip().lower().lstrip("@").partition("@")
    if domain not in ("", settings.domain):
        return None
    return db.scalar(select(User).where(User.local, User.username == name))


def suggest(db: Session, user: User, text: str, most: int = 8) -> list[User]:
    """People here whose username, or a word of whose name, starts with this. First those that `user` knows from clubs and games."""
    text = clean_line(text, 40).lstrip("@").lower()
    name = func.lower(User.display_name)
    played = select(CasualPlayer.user_id).join(CasualGame).where(CasualGame.owner_id == user.id, CasualPlayer.user_id.is_not(None))
    ours = select(Role.club_id).where(Role.user_id == user.id)
    signed_up = select(Entry.user_id).join(Tournament).where(Tournament.club_id.in_(ours), Entry.user_id.is_not(None))
    known = User.id.in_(played) | User.id.in_(signed_up) | User.id.in_(select(Role.user_id).where(Role.club_id.in_(ours)))
    starts: list[ColumnElement[bool]] = [User.username.startswith(text, autoescape=True), name.startswith(text, autoescape=True),
                                         name.contains(" " + text, autoescape=True)]
    return list(db.scalars(select(User).where(User.local, or_(*starts))
                           .order_by((User.username == text).desc(), known.desc(), starts[0].desc(), User.username).limit(most)))


def clean_link(text: str) -> str:
    """An address of a website, with https:// in front if nothing is, or ""."""
    text = text.strip()
    if not text:
        return ""
    if "://" not in text:
        text = f"https://{text}"
    try:
        parts = urlsplit(text)
        good = (parts.scheme.lower() in ("https", "http") and parts.hostname and "." in parts.hostname.strip(".") and "@" not in parts.netloc
                and parts.port is None and len(text) <= 300 and text.isprintable() and not any(c in text for c in " <>\"\\"))
    except ValueError:
        good = False
    if not good:
        raise ServiceError(tr("That isn't the address of a web page. Copy it from your browser or app, such as instagram.com/yourname."))
    return text


def change_profile(db: Session, user: User, display_name: str, about: str, link: str) -> None:
    link = clean_link(link)
    user.display_name, user.about, user.link = clean_line(display_name, 80), clean_text(about, 500), link
    db.commit()


def set_zone(db: Session, user: User, zone: str) -> None:
    """`zone`: "" for that of their device."""
    if zone and zone not in zones.known():
        raise ServiceError(tr("Pick one from the list."))
    user.zone = zone
    db.commit()


def use_https(db: Session) -> None:
    """Addresses from when the settings said http, which is no longer possible for a domain name."""
    old = f"http://{settings.domain}/"
    if settings.base_url.startswith("https://"):
        for kind in (User, Club):
            for one in db.scalars(select(kind).where(kind.local, kind.ap_id.startswith(old, autoescape=True) | kind.inbox.startswith(old, autoescape=True))):
                one.ap_id = one.ap_id.replace(old, f"{settings.base_url}/", 1)
                one.inbox = one.inbox and one.inbox.replace(old, f"{settings.base_url}/", 1)
        db.commit()


def log_in(db: Session, name: str, password: str) -> User | None:
    user = find(db, name)
    return user if verify_password(password, user.password_hash if user else None) else None


RESET_DAYS = 3                                                       # that a link to choose a new password works


def _resets() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.secret, salt="mahjongnet-reset")


def reset_password(db: Session, user: User) -> str:
    """The old password stops working, and they're logged out everywhere. The code of a link with which they choose a new one.

    It isn't kept anywhere. It's signed, and has the number of their session, which changes with each new password, link, suspension
    and so on: so it works once, and only the latest."""
    user.password_hash = None
    user.session_version += 1
    db.commit()
    return _resets().dumps([user.id, user.session_version])


def of_reset(db: Session, code: str) -> User | None:
    """Whose link it is, if it still works."""
    try:
        number, version = _resets().loads(code, max_age=RESET_DAYS * 86400)
    except (BadData, TypeError, ValueError):
        return None
    user = db.get(User, number)
    return user if user and user.local and user.session_version == version and not user.suspended else None


def set_password(db: Session, user: User, password: str) -> None:
    """Logs them out everywhere else too."""
    check_password(password, user.username)
    user.password_hash = hash_password(password)
    user.session_version += 1
    db.commit()


def instance_keys(db: Session) -> tuple[str, str]:
    """(private, public) key of the server itself."""
    private, public = db.get(KeyValue, "private_key"), db.get(KeyValue, "public_key")
    if private is None or public is None:
        a, b = generate_keypair()
        db.add_all([KeyValue(key="private_key", value=a), KeyValue(key="public_key", value=b)])
        db.commit()
        return a, b
    return private.value, public.value
