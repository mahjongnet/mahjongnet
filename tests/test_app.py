"""Installing the site as an app."""

import re
import struct


def test_manifest(browser):
    b = browser()
    page = b.get("/")
    assert 'rel="manifest" href="/manifest.webmanifest"' in page.text and "manifest-src 'self'" in page.headers["content-security-policy"]
    r = b.get("/manifest.webmanifest")
    found = r.json()
    assert r.headers["content-type"].startswith("application/manifest+json")
    assert found["display"] == "standalone" and found["start_url"] == found["scope"] == "/" and found["lang"] == "en"
    assert {i["purpose"] for i in found["icons"]} == {"any", "maskable"}
    for icon in found["icons"]:
        picture = b.get(icon["src"])
        assert picture.headers["content-type"] == icon["type"] and "x".join(map(str, struct.unpack(">II", picture.content[16:24]))) == icon["sizes"]
    assert b.get(re.search(r'apple-touch-icon" href="([^"]+)"', page.text)[1]).content[16:24] == struct.pack(">II", 180, 180)
    assert b.get("/manifest.webmanifest", headers={"accept-language": "id"}).json()["shortcuts"][0]["name"] == "Buka meja"


def test_pages(browser):
    b = browser("budi")
    assert all('href="/tour"' in b.get(path).text for path in ("/", "/settings", "/log"))
    assert all('href="/install"' in b.get(path).text for path in ("/", "/settings", "/log"))
    assert "Add to Home Screen" in b.get("/install").text
    offline = b.get("/offline").text                                 # it stays on the phone, so it's the same for everybody
    assert "No connection" in offline and "budi" not in offline and "csrf" not in offline


def test_tour(browser):
    """Every picture is there, in the reader's language, and has the size that the page says."""
    b = browser()
    for code in ("en", "id"):
        b.submit("/language", code=code)
        page = b.get("/tour")
        assert page.status_code == 200 and "{what}" not in page.text
        pictures = re.findall(r'<img src="(/static/tour/[^"]+)" alt="([^"]+)" width="(\d+)" height="(\d+)"', page.text)
        assert len(pictures) == page.text.count("/static/tour/") - page.text.count('<a href="/static/tour/') > 20
        for address, _, width, height in pictures:
            assert ("-id.webp" in address) == (code == "id")
            data = b.get(address).content
            assert data[:4] == b"RIFF" and data[8:16] in (b"WEBPVP8 ", b"WEBPVP8X")
            if data[15:16] == b"X":
                real = [int.from_bytes(data[at:at + 3], "little") + 1 for at in (24, 27)]
            else:
                real = [int.from_bytes(data[at:at + 2], "little") & 0x3FFF for at in (26, 28)]
            assert abs(real[0] / real[1] - int(width) / int(height)) < .01, address
