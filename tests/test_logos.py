"""Links in descriptions, and club logos."""

import re
import struct
import zlib

import pytest

from mahjongnet.links import linked
from mahjongnet.logos import clean


def chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png(width=2, height=2, extra=b"", rows=None, interlaced=0) -> bytes:
    rows = (b"\0" + b"\x0b\x6b\x4f\xff" * width) * height if rows is None else rows
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, interlaced)) + extra
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


@pytest.mark.parametrize("text, targets", [
    ("See https://mahyong.club/wiki/Orama_108.", ["https://mahyong.club/wiki/Orama_108"]),
    ("(www.example.com) or mahyong.club, and wa.me/62812", ["https://www.example.com", "https://mahyong.club", "https://wa.me/62812"]),
    ("https://en.wikipedia.org/wiki/Mahjong_(game) http://a.co.id/?a=1&b=2", ["https://en.wikipedia.org/wiki/Mahjong_(game)", "http://a.co.id/?a=1&amp;b=2"]),
    ("budi@gmail.com !jakarta@mahyong.club Jl.Sudirman 5.30 https:// www. javascript:alert(1) foo.com.au", []),
])
def test_links(text, targets):
    html = str(linked(text))
    assert re.findall(r'href="([^"]*)"', html) == targets
    assert re.sub(r"<[^>]+>", "", html) == text.replace("&", "&amp;")          # nothing else changes


def test_links_are_safe():
    html = str(linked('<script>x</script> https://a.com/"onclick="x <b>'))
    assert "<script" not in html and "<b>" not in html and re.findall(r"<a [^>]*>", html) == ['<a href="https://a.com/" rel="nofollow ugc noopener">']


def test_clean():
    assert clean(png()) == png()
    assert clean(png(extra=chunk(b"tEXt", b"GPS\0here"))) == png()
    for bad in (b"", b"GIF89a", b"<svg/>", png()[:-5], png(513, 1), png(rows=b"\0"), png(rows=bytes(10**6)), png(interlaced=1), png().replace(b"IDAT", b"IDAX"),
                png(extra=chunk(b"IHDR", b"")), b"\x89PNG\r\n\x1a\n" + chunk(b"IEND", b"")):
        assert clean(bad) is None


def test_logo(browser):
    budi, sari = browser("budi"), browser("sari")
    budi.submit("/new-club", title="Klub Bogor", name="bogor", description="Join: mahyong.club <b>")

    def send(who, data):
        csrf = re.search(r'name="csrf" value="([^"]+)"', who.get("/").text)[1]
        return who.post("/c/bogor/logo", data={"csrf": csrf}, files={"logo": ("x.png", data, "image/png")})
    assert '<a href="https://mahyong.club"' in budi.get("/c/bogor").text and "&lt;b&gt;" in budi.get("/c/bogor").text
    assert budi.get("/c/bogor/logo").status_code == 404 and 'class="logo"' not in budi.get("/").text
    assert send(sari, png()).status_code == 403 and send(budi, b"<svg/>").status_code == 400
    assert budi.post("/c/bogor/logo", files={"logo": ("x.png", png(), "image/png")}).status_code == 403
    assert send(budi, png()).status_code == 303
    address = re.search(r'class="logo" src="([^"]+)"', sari.get("/c/bogor").text)[1]
    assert address in sari.get("/").text and address in sari.get("/u/budi").text
    picture = browser().get(address)
    assert picture.content == png() and picture.headers["content-type"] == "image/png" and "immutable" in picture.headers["cache-control"]
    actor = budi.get("/c/bogor", headers={"accept": "application/activity+json"}).json()
    assert actor["icon"]["url"] == "http://testserver" + address and 'href="https://mahyong.club"' in actor["summary"]
    assert send(budi, png(3, 3)).status_code == 303
    assert address not in sari.get("/c/bogor").text and budi.get(address).headers["cache-control"] == "no-cache"
    assert budi.submit("/c/bogor/logo/remove").status_code == 303 and budi.get("/c/bogor/logo").status_code == 404
    send(budi, png())
    assert budi.submit("/c/bogor/delete", sure="1").status_code == 303 and budi.get("/c/bogor").status_code == 404
