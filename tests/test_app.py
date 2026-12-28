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
    assert all('href="/install"' in b.get(path).text for path in ("/", "/settings", "/log"))
    assert "Add to Home Screen" in b.get("/install").text
    offline = b.get("/offline").text                                 # it stays on the phone, so it's the same for everybody
    assert "No connection" in offline and "budi" not in offline and "csrf" not in offline
