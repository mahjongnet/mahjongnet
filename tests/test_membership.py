"""Who can put whom into a club."""

from sqlalchemy import select

from mahjongnet.config import settings
from mahjongnet.db import SessionLocal
from mahjongnet.models import AdminNote, Role, User

from test_web import a_club


def roles():
    with SessionLocal() as db:
        return {db.get_one(User, r.user_id).username: r.role for r in db.scalars(select(Role))}


def test_members_add_people(browser, monkeypatch):
    browser("admin1")
    b, sari, rina, _ = browser("budi"), browser("sari"), browser("rina"), browser("tono")
    a_club(b)
    assert sari.submit("/c/jakarta/add", username="rina").status_code == 403 and browser().submit("/c/jakarta/add", username="rina").status_code == 303
    b.submit("/c/jakarta/add", username="@sari")
    assert roles() == {"budi": "organizer", "sari": "member"}
    monkeypatch.setattr(settings, "open_invites", False)             # that's only about people without an account
    page = sari.get("/c/jakarta/invitations").text
    assert 'action="/c/jakarta/add"' in page and 'action="/c/jakarta/invitations"' not in page and "/c/jakarta/invitations" in sari.get("/c/jakarta").text
    assert sari.submit("/c/jakarta/invitations").status_code == 403
    sari.submit("/c/jakarta/add", username="rina", role="organizer")
    assert roles()["rina"] == "member"
    for wrong in ("nobody", "budi", ""):                             # a member can't change what an organizer is
        assert sari.submit("/c/jakarta/add", username=wrong).status_code == 400
    assert roles()["budi"] == "organizer" and sari.submit("/c/jakarta/people", username="rina", role="").status_code == 403
    with SessionLocal() as db:
        db.scalar(select(User).where(User.username == "tono")).suspended = True
        db.commit()
    assert sari.submit("/c/jakarta/add", username="tono").status_code == 400
    assert "Leave the club" in rina.get("/c/jakarta").text


def test_leaving(browser):
    browser("admin1")
    b, sari = browser("budi"), browser("sari")
    a_club(b)
    b.submit("/c/jakarta/add", username="sari")
    sari.submit("/c/jakarta/leave")
    assert "sari" in roles()
    sari.submit("/c/jakarta/leave", sure="1")
    assert "sari" not in roles() and "Leave the club" not in sari.get("/c/jakarta").text
    assert b.submit("/c/jakarta/leave", sure="1").status_code == 400                         # the last organizer


def test_admins(browser):
    admin, b, sari = browser("admin1"), browser("budi"), browser("sari")
    a_club(b)
    assert sari.submit("/admin/people/sari/club", club="jakarta", role="organizer").status_code == 403
    admin.submit("/admin/people/sari/club", club="jakarta", role="organizer")
    assert "sari" not in roles()                                     # they haven't turned on their powers
    admin.submit("/admin", next="/admin/overview")
    page = admin.get("/admin/people/sari").text
    assert "Add them to a club" in page
    admin.submit("/admin/people/sari/club", club="jakarta", role="member")
    assert roles()["sari"] == "member" and "Remove from the club" in admin.get("/admin/people/sari").text
    admin.submit("/admin/people/sari/club", club="jakarta", role="referee")
    admin.submit("/c/jakarta/people", username="sari", role="")      # also in the club's settings
    assert roles() == {"budi": "organizer"}
    assert admin.submit("/admin/people/budi/club", club="jakarta", role="").status_code == 400
    assert admin.submit("/admin/people/sari/club", club="nowhere", role="member").status_code == 404
    assert admin.submit("/admin/people/sari/club", club="jakarta", role="king").status_code == 400
    with SessionLocal() as db:
        assert [n.what for n in db.scalars(select(AdminNote)) if n.what.startswith("club-")] == ["club-added", "club-role", "club-removed"]
    assert "added sari (!jakarta) to a club" in admin.get("/admin/log").text
