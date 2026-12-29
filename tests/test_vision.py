"""Reading tiles in a photo, as the phone does. hand.png is a drawing, made with tools/vision."""

import json
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

import pytest

import mahjongnet

STATIC = Path(mahjongnet.__file__).parent / "static"
START = """const V = require(process.argv[1] + "/vision.js"), fs = require("fs"), given = fs.readFileSync(0);
const model = () => { const b = fs.readFileSync(process.argv[1] + "/vision.bin"); return V.load(b.buffer.slice(b.byteOffset, b.byteOffset + b.length)); };
"""
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")


def node(code, given):
    done = subprocess.run([shutil.which("node"), "-e", START + code, str(STATIC)], input=given, capture_output=True)
    assert done.returncode == 0, done.stderr.decode()
    return json.loads(done.stdout)


def photo(width, height, pixels):
    code = """const width = given.readUInt32LE(0), height = given.readUInt32LE(4), tiles = V.read(model(), {width, height, data: given.subarray(8)});
              console.log(JSON.stringify({count: tiles.length, ...V.arrange(tiles)}));"""
    return node(code, struct.pack("<II", width, height) + pixels)


def drawing():
    """hand.png: its width, height and pixels, as from a canvas."""
    png = Path(__file__).with_name("hand.png").read_bytes()
    width, height = struct.unpack(">II", png[16:24])
    size = struct.unpack(">I", png[33:37])[0]
    raw, pixels = zlib.decompress(png[41:41 + size]), bytearray(b"\xff" * (4 * width * height))
    for c in range(3):
        pixels[c::4] = b"".join(raw[y * (3 * width + 1) + 1 + c:(y + 1) * (3 * width + 1):3] for y in range(height))
    return width, height, bytes(pixels)


@pytest.mark.parametrize("turns", range(4))
def test_a_photo(turns):
    """Also when it was taken from the side, or from across the table."""
    width, height, pixels = drawing()
    for _ in range(turns):
        spots = [pixels[i:i + 4] for i in range(0, len(pixels), 4)]
        pixels = b"".join(spots[y * width + x] for x in range(width - 1, -1, -1) for y in range(height))
        width, height = height, width
    found = photo(width, height, pixels)
    assert sorted(found["hand"]) == sorted("1m 2m 3m 5p 6p 7p 9s 9s 7z 7z 7z".split())
    assert found["melds"] == [{"kind": "sequence", "tile": "4s", "open": True}] and found["win"] == "7z" and found["unread"] == 0


@pytest.mark.parametrize("width, height", [(1, 1), (30, 2000), (640, 480)])
def test_nothing_in_the_photo(width, height):
    found = photo(width, height, b"\x20\x60\x40\xff" * (width * height))
    assert found["hand"] == [] and found["melds"] == []


def test_arranging():
    """Rows that aren't quite level, sets and a tile that lie apart, and something that isn't a tile."""
    def row(text, x, y, tilt=.1):
        return [{"tile": None if t == "-" else t, "x": x + 40 * i, "y": y + 40 * i * tilt, "w": 40, "h": 55, "tilt": tilt, "sure": .4 if t == "3m" else .9}
                for i, t in enumerate(text.split())]
    tiles = row("1m 2m 3m 4p 4p", 0, 0) + row("5z 5z 5z", 300, 30) + row("7s", 480, 48) + row("9p 9p 9p 9p", 0, 90) + row("6s 8s 7s", 260, 116) + row("-", 480, 138)
    found = node("console.log(JSON.stringify(V.arrange(JSON.parse(given))));", json.dumps(tiles[::-1]).encode())
    assert sorted(found["hand"]) == ["1m", "2m", "3m", "4p", "4p", "7s"] and found["win"] == "7s" and found["unsure"] == ["3m"] and found["unread"] == 1
    assert [(m["kind"], m["tile"]) for m in found["melds"]] == [("triplet", "5z"), ("kong", "9p"), ("sequence", "6s")]


def test_flowers():
    """They aren't part of the hand, whether they lie in its row or beside it. Somebody else's, further away, are left out."""
    def row(text, x, y):
        return [{"tile": None if t == "-" else t, "x": x + 40 * i, "y": y, "w": 40, "h": 55, "tilt": 0, "sure": .55 if t == "2b" else .9, "found": .9} for i, t in enumerate(text.split())]
    hand = row("1m 2m 3m 4m 5m 6m 7p 8p 9p 5s 5s 5s 1z 1z", 0, 200)
    code = "const all = V.together(JSON.parse(given)); console.log(JSON.stringify(V.arrange(all)));"
    for flowers in (row("4r 2b", 560, 200), row("4r 2b", 0, 310), row("4r 2b", 640, 200)):
        found = node(code, json.dumps(hand + flowers + row("1r 1b", 0, 700)).encode())
        assert sorted(found["flowers"]) == ["2b", "4r"] and len(found["hand"]) == 14 and found["melds"] == [] and found["unread"] == 0 and found["unsure"] == ["2b"]


def test_rows_that_touch_are_one_hand():
    """Sets laid out below each other: nobody can see which were open. Only a kong is a set for sure."""
    tiles = [{"tile": t, "x": 40 * i, "y": 56 * j, "w": 40, "h": 55, "tilt": 0, "sure": .9}
             for j, row in enumerate(["9s 9s", "1m 2m 3m", "5p 5p 5p", "2z 2z 2z 2z", "7s 8s 9s"]) for i, t in enumerate(row.split())]
    found = node("console.log(JSON.stringify(V.arrange(JSON.parse(given))));", json.dumps(tiles).encode())
    assert sorted(found["hand"]) == sorted("9s 9s 1m 2m 3m 5p 5p 5p 7s 8s 9s".split())
    assert [(m["kind"], m["tile"]) for m in found["melds"]] == [("kong", "2z")]


def test_tiles_outside_the_hand():
    """What's been discarded, further up on the table, isn't part of a hand that's complete. Without enough tiles, it may be."""
    def row(text, x, y):
        return [{"tile": t, "x": x + 40 * i, "y": y, "w": 40, "h": 55, "tilt": 0, "sure": .9, "found": .9} for i, t in enumerate(text.split())]
    code = "console.log(JSON.stringify(V.together(JSON.parse(given)).map(t => t.tile)));"
    away, hand = row("1z 3z 4z", 0, 0), row("1m 2m 3m 4m 5m 6m 7m", 0, 110) + row("7m 8m 9m 9m 9m", 0, 166)
    assert sorted(node(code, json.dumps(away + hand + row("5p 5p", 200, 166)).encode())) == sorted("1m 2m 3m 4m 5m 6m 7m 7m 8m 9m 9m 9m 5p 5p".split())
    assert len(node(code, json.dumps(away + hand).encode())) == 15
    assert node(code, b"[]") == []
