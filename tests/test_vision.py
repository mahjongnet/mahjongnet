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


def test_a_photo():
    png = Path(__file__).with_name("hand.png").read_bytes()
    width, height = struct.unpack(">II", png[16:24])
    size = struct.unpack(">I", png[33:37])[0]
    raw, pixels = zlib.decompress(png[41:41 + size]), bytearray(b"\xff" * (4 * width * height))
    for c in range(3):
        pixels[c::4] = b"".join(raw[y * (3 * width + 1) + 1 + c:(y + 1) * (3 * width + 1):3] for y in range(height))
    found = photo(width, height, bytes(pixels))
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
