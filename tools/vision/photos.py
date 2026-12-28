"""Runs static/vision.js in Node.js on photos, and draws what it says."""
import sys, json, subprocess, struct, os; from PIL import Image, ImageOps, ImageDraw, ImageFont
R = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../../mahjongnet/static/")
JS = """const V=require(process.argv[1]+"vision.js"),fs=require("fs");const b=fs.readFileSync(process.argv[1]+"vision.bin");const m=V.load(b.buffer.slice(b.byteOffset,b.byteOffset+b.length));
const d=fs.readFileSync(process.argv[2]);const width=d.readUInt32LE(0),height=d.readUInt32LE(4);const t=Date.now();const r=V.read(m,{width,height,data:new Uint8ClampedArray(d.buffer,d.byteOffset+8,width*height*4)});console.log(JSON.stringify({ms:Date.now()-t,tiles:r,hand:r.length?V.arrange(r):null}))"""
def go(im):
    im = im.convert("RGBA"); im.thumbnail((2000, 2000)); open("p.raw", "wb").write(struct.pack("<II", *im.size) + im.tobytes())
    q = subprocess.run(["node", "-e", JS, R, "p.raw"], capture_output=True, text=True); assert q.returncode == 0, q.stderr[-1500:]
    return im, json.loads(q.stdout)
if __name__ == "__main__":
    for f in sys.argv[1:]:
        im, o = go(ImageOps.exif_transpose(Image.open(f))); im = im.convert("RGB"); d = ImageDraw.Draw(im); ft = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", im.width // 50)
        for t in o["tiles"]: x, y, w, h = t["x"], t["y"], t["w"], t["h"]; d.rectangle((x - w / 2, y - h / 2, x + w / 2, y + h / 2), outline=(255, 0, 255), width=3); d.text((x - w / 2, y - h / 2), t["tile"] or "?", (255, 0, 0) if t["sure"] > .6 else (255, 140, 0), font=ft, stroke_width=3, stroke_fill="white")
        im.thumbnail((1000, 1000)); n = "js_" + os.path.basename(f)[:2] + ".jpg"; im.save(n); print(n, o["ms"], "ms", len(o["tiles"]), json.dumps(o["hand"]))
