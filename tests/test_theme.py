"""Day and night mode, and the colour of the site."""

import re
from pathlib import Path

import pytest

from mahjongnet import theme

STATIC = Path(theme.__file__).parent / "static"


def test_the_usual_colours_are_those_of_the_stylesheet():
    text = (STATIC / "style.css").read_text(encoding="utf-8")
    for name, (day, night) in theme.PLAIN.items():
        assert f"--{name}: light-dark({day}, {night})" in text
    assert f"--link: light-dark({theme.USUAL}, " in text


@pytest.mark.parametrize("color", ["#000000", "#ffffff", "#ffff00", "#00ff00", "#0000ff", "#ff0000", "#808080", "#00ffff", "#ff00ff", "#123456", "#fff8dc"])
def test_every_colour_can_be_read(color):
    found = theme.palette(color)
    for n in (0, 1):
        for back in ("page", "sheet", "wash"):
            for text in ("ink", "faint", "link"):
                assert theme.contrast(found[text][n], found[back][n]) >= 4.5, (n, text, back)
        assert theme.contrast(found["link"][n], found["link-ink"][n]) >= 4.5


def test_a_visitor_and_an_account(browser):
    b = browser()
    assert "data-mode" not in b.get("/").text.split(">")[1] and "data-color" not in b.get("/").text
    assert b.submit("/look", mode="dark", back="/log").headers["location"] == "/log"
    b.submit("/look", color="#AA3377")
    page = b.get("/").text
    assert 'data-mode="dark"' in page and "/static/color/aa3377.css" in page
    assert b.submit("/register", username="sari", password="correct horse 1").status_code == 303
    assert 'data-mode="dark"' in b.get("/").text                     # goes along into the new account
    b.submit("/look", preset="#1c5fb8", color="#aa3377", mode="light")
    b.submit("/logout")
    assert "data-color" not in b.get("/").text                       # it's the account's, and not the browser's any more
    other = browser()
    other.submit("/login", username="sari", password="correct horse 1")
    page = other.get("/").text
    assert 'data-mode="light"' in page and "/static/color/1c5fb8.css" in page
    other.submit("/look", mode="auto", preset=theme.USUAL)
    page = other.get("/").text
    assert "data-mode" not in page.split("<head>")[0] and "data-color" not in page


def test_only_colours_and_modes(browser):
    b = browser("budi")
    b.submit("/look", mode="purple", color="red; } body { display: none")
    assert "<html lang=\"en\">" in b.get("/").text and "data-color" not in b.get("/").text
    csrf = re.search(r'name="csrf" value="([^"]+)"', b.get("/").text)[1]
    assert b.post("/look", data={"mode": "dark"}).status_code == 403
    assert b.post("/look", data={"mode": "dark", "csrf": csrf}, headers={"X-Quiet": "1"}).status_code == 204
    assert 'data-mode="dark"' in b.get("/").text


def test_the_stylesheet_of_a_colour(browser):
    b = browser()
    answer = b.get(theme.address("#1c5fb8"))
    assert answer.headers["content-type"].startswith("text/css") and "--link: light-dark(#1c5fb8, " in answer.text and "immutable" in answer.headers["cache-control"]
    assert b.get("/static/color/nothing.css").status_code == b.get("/static/color/12345.css").status_code == 404
    assert b.get("/static/style.css").status_code == 200


def test_where_the_mode_is_changed(browser):
    """In the menu behind somebody's name, and for everyone on the page of the main menu."""
    visitor, budi = browser(), browser("budi")
    def places(b, path):
        return b.get(path).text.count('class="modes"')
    assert (places(visitor, "/"), places(visitor, "/more"), places(budi, "/"), places(budi, "/more")) == (0, 1, 1, 2)
    assert budi.get("/").text.index('class="modes"') > budi.get("/").text.index('class="menu"')
