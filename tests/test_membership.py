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


def joining(b, joining="added", adding="members", approving="organizers"):
    return b.submit("/c/jakarta/joining", joining=joining, adding=adding, approving=approving)


def test_open_club(browser):
    browser("admin1")
    b, sari = browser("budi"), browser("sari")
    a_club(b)
    assert sari.submit("/c/jakarta/join").status_code == 403 and "Join the club" not in sari.get("/c/jakarta").text              # as clubs are at first
    assert joining(sari, "open").status_code == 403 and joining(b, "wide").status_code == 400 and joining(b, "open").status_code == 303
    assert "Join the club" in sari.get("/c/jakarta").text and "Log in to join" in browser().get("/c/jakarta").text
    assert browser().submit("/c/jakarta/join").headers["location"].startswith("/login")
    sari.submit("/c/jakarta/join")
    sari.submit("/c/jakarta/join")
    b.submit("/c/jakarta/join")                                      # doesn't change what they are
    assert roles() == {"budi": "organizer", "sari": "member"} and "Join the club" not in sari.get("/c/jakarta").text


def test_asking_to_join(browser):
    browser("admin1")
    b, sari, rina, tono = browser("budi"), browser("sari"), browser("rina"), browser("tono")
    a_club(b)
    joining(b, "apply")
    b.submit("/c/jakarta/add", username="tono")
    for _ in range(2):
        sari.submit("/c/jakarta/join", text="Rekan <b>Ani</b>")
    rina.submit("/c/jakarta/join")
    assert roles() == {"budi": "organizer", "tono": "member"}
    page = b.get("/c/jakarta").text
    assert "2 people want to join" in page and "Rekan &lt;b&gt;Ani" in page and "2 people want to join" in b.get("/").text
    for other in (tono, sari, browser()):
        assert "Rekan" not in other.get("/c/jakarta").text and "want to join" not in other.get("/").text
    assert "Somebody in the club will answer" in sari.get("/c/jakarta").text
    for other in (tono, sari):
        assert other.submit("/c/jakarta/applications", username="sari", yes="1").status_code == 403
    joining(b, "apply", approving="members")
    assert "Rekan" in tono.get("/c/jakarta").text
    tono.submit("/c/jakarta/applications", username="sari", yes="1")
    b.submit("/c/jakarta/applications", username="sari", yes="")     # too late: it's answered
    b.submit("/c/jakarta/applications", username="rina", yes="")
    b.submit("/c/jakarta/applications", username="budi", yes="1")    # never asked
    assert roles() == {"budi": "organizer", "tono": "member", "sari": "member"} and "Ask to join" in rina.get("/c/jakarta").text
    rina.submit("/c/jakarta/join")
    rina.submit("/c/jakarta/join/withdraw")
    assert "want" not in b.get("/").text
    rina.submit("/c/jakarta/join")
    b.submit("/c/jakarta/add", username="rina")                      # that answers it too
    rina.submit("/c/jakarta/leave", sure="1")
    assert "wants to join" not in b.get("/c/jakarta").text


def test_who_adds(browser):
    browser("admin1")
    b, sari, rina, _ = browser("budi"), browser("sari"), browser("rina"), browser("tono")
    a_club(b)
    b.submit("/c/jakarta/people", username="sari", role="member")
    b.submit("/c/jakarta/people", username="rina", role="referee")
    link = sari.submit("/c/jakarta/invitations") and "/join/" + sari.get("/c/jakarta/invitations").text.split("/join/")[1].split('"')[0]
    assert browser().get(link).status_code == 200
    joining(b, adding="officials")
    assert browser().get(link).status_code == 404                    # links stop with the right to make them
    assert sari.submit("/c/jakarta/add", username="tono").status_code == sari.submit("/c/jakarta/invitations").status_code == 403
    assert "/c/jakarta/invitations" not in sari.get("/c/jakarta").text and "/c/jakarta/invitations" in rina.get("/c/jakarta").text
    joining(b, adding="organizers")
    assert rina.submit("/c/jakarta/add", username="tono").status_code == 403
    b.submit("/c/jakarta/add", username="tono")
    assert roles()["tono"] == "member"


def test_admins_answer(browser):
    admin, b, sari = browser("admin1"), browser("budi"), browser("sari")
    a_club(b)
    joining(b, "apply")
    sari.submit("/c/jakarta/join")
    assert admin.submit("/c/jakarta/applications", username="sari", yes="1").status_code == 403
    admin.submit("/admin", next="/")
    admin.submit("/c/jakarta/applications", username="sari", yes="1")
    assert roles()["sari"] == "member" and "added sari (!jakarta) to a club" in admin.get("/admin/log").text
