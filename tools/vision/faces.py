"""Draws tile faces in random styles. index: 0-33 as in scoring/tiles.py, 34 = something else (flowers, backs, table)."""
import glob, math, random, sys
from PIL import Image, ImageDraw, ImageFont, ImageFilter
W, H, Z = 96, 128, 2
FD = "C:/Windows/Fonts/"
def usable():
    out = []
    for p in sorted(glob.glob(FD + "*.tt[cf]") + glob.glob(FD + "*.otf")) + sorted(glob.glob("fonts/*.ttf")):
        try: f = ImageFont.truetype(p, 40)
        except Exception: continue
        try:
            miss = f.getmask("\uffff").getbbox(), bytes(f.getmask("\uffff"))
            ok = [c for c in "一二三四五伍六七八九萬万東南西北中發発春夏秋冬梅蘭兰菊竹" if f.getmask(c).getbbox() and bytes(f.getmask(c)) != miss[1]]
        except Exception: continue
        if len(ok) >= (12 if p.startswith("fonts") else 20): out.append((p, set(ok)))
    return out
FONTS = usable()
BRUSH = [f for f in FONTS if f[0].startswith("fonts")]
FL = {}
for i, n in enumerate([f"Man{k}" for k in range(1, 10)] + [f"Pin{k}" for k in range(1, 10)] + [f"Sou{k}" for k in range(1, 10)] + ["Ton", "Nan", "Shaa", "Pei", "Haku", "Hatsu", "Chun"]):
    FL[i] = Image.open(glob.glob(f"fluffy/x/*/Export/Regular/{n}.png")[0]).convert("RGBA")
def near(c, r, a=28): return tuple(max(0, min(255, v + r.randint(-a, a))) for v in c)
def style(r):
    red, green, blue, dark = near((195, 35, 35), r), near((25, 105, 55), r), near((35, 60, 160), r), near((30, 32, 38), r, 20)
    if r.random() < .3: green = near((30, 70, 45), r)
    main = r.choice([blue, dark, dark, blue, green])
    return dict(red=red, green=green, blue=r.choice([blue, blue, dark, green]), main=main, dark=dark, ring=r.randrange(6), stick=r.randrange(5), font=r.choice(BRUSH if r.random() < .75 else FONTS), w=r.uniform(.8, 1.3), scale=r.uniform(.82, 1.08), index=r.random() < .4, icol=r.choice([red, dark, blue]), iright=r.random() < .5)
def text(im, ch, box, col, st, r, bold=0):
    if ch not in st["font"][1]: st = dict(st, font=r.choice([f for f in FONTS if ch in f[1]]))
    f = ImageFont.truetype(st["font"][0], 150)
    b = f.getbbox(ch); m = Image.new("L", (b[2] - b[0] + 12, b[3] - b[1] + 12)); ImageDraw.Draw(m).text((6 - b[0], 6 - b[1]), ch, 255, font=f, stroke_width=bold)
    if r.random() < .8:                                              # as if carved by hand
        w, h = m.size; k = r.uniform(-.28, .1); v = r.uniform(-.22, .12); g = 4; mesh = []; J = lambda: r.gauss(0, 5)
        P = {(a, b): (a * w / g + J(), b * h / g + J()) for a in range(g + 1) for b in range(g + 1)}
        for a in range(g):
            for b in range(g): mesh.append(((a * w // g, b * h // g, (a + 1) * w // g, (b + 1) * h // g), (*P[a, b], *P[a, b + 1], *P[a + 1, b + 1], *P[a + 1, b])))
        m = m.transform((w, h), Image.MESH, mesh, Image.BILINEAR)
        e = Image.new("L", (w * 2, h * 2)); e.paste(m, (w // 2, h // 2)); e = e.transform(e.size, Image.AFFINE, (1, k, -k * h, -v, 1, v * w), Image.BILINEAR); m = e.crop(e.getbbox() or (0, 0, w, h))
    m = m.resize((max(4, int(box[2] - box[0])), max(4, int(box[3] - box[1]))), Image.LANCZOS)
    im.paste(Image.new("RGB", m.size, col), (int(box[0]), int(box[1])), m)
def dot(d, x, y, rad, col, st, r, bg):
    c = lambda q, fill=None, out=None, w=1: d.ellipse((x - q, y - q, x + q, y + q), fill=fill, outline=out, width=max(1, int(w)))
    k = st["ring"]
    if k == 0: c(rad, col); c(rad * .5, bg); c(rad * .25, col)
    elif k == 1: c(rad, None, col, rad * .28); c(rad * .45, None, col, rad * .22)
    elif k == 2:
        c(rad, col)
        for a in range(4 + r.randrange(1)):
            t = a * math.pi / 2 + .78; px, py = x + math.cos(t) * rad * .5, y + math.sin(t) * rad * .5; q = rad * .2; d.ellipse((px - q, py - q, px + q, py + q), fill=bg)
    elif k == 3:
        c(rad, None, col, rad * .22)
        for a in range(8):
            t = a * math.pi / 4; d.line((x, y, x + math.cos(t) * rad * .9, y + math.sin(t) * rad * .9), fill=col, width=max(1, int(rad * .16)))
        c(rad * .3, col)
    elif k == 4: c(rad, col); c(rad * .72, bg); c(rad * .5, col)
    else: c(rad, None, col, rad * .2); c(rad * .62, None, col, rad * .15); c(rad * .25, col)
def bigdot(d, st, r, bg):
    x, y, R = W * Z / 2, H * Z / 2 + r.uniform(-6, 6), W * Z * r.uniform(.3, .43)
    cols = [st["green"], st["red"], st["main"]]; r.shuffle(cols); q = R
    for i in range(r.randint(3, 5)):
        d.ellipse((x - q, y - q, x + q, y + q), fill=cols[i % 3] if i % 2 == 0 or r.random() < .3 else bg); q *= r.uniform(.66, .85)
    n = r.choice([0, 8, 10, 12, 16])
    for a in range(n):
        t = a * 2 * math.pi / n; px, py, s = x + math.cos(t) * R * .72, y + math.sin(t) * R * .72, R * .13
        d.ellipse((px - s, py - s, px + s, py + s), fill=r.choice([bg, cols[1]]) if a == 0 else bg)
def stick(d, x0, y0, x1, y1, w, col, st, bg):
    k = st["stick"]; L = math.hypot(x1 - x0, y1 - y0); ux, uy = (x1 - x0) / L, (y1 - y0) / L
    pt = lambda t: (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
    def ball(t, q, c): a, b = pt(t); d.ellipse((a - q, b - q, a + q, b + q), fill=c)
    if k in (0, 1, 3):
        d.line((x0, y0, x1, y1), fill=col, width=max(2, int(w * (.75 if k else 1))))
        for t in ((.04, .5, .96) if k != 1 else (.05, .35, .65, .95)): ball(t, w * .62, col)
        if k == 3:
            for t in (.27, .73): a, b = pt(t); d.line((a - ux * L * .12, b - uy * L * .12, a + ux * L * .12, b + uy * L * .12), fill=bg, width=max(1, int(w * .3)))
    elif k == 2:
        for t in (.12, .37, .63, .88): ball(t, w * .66, col)
        for t in (.12, .37, .63, .88): ball(t, w * .25, bg)
    else:
        d.line((x0, y0, x1, y1), fill=col, width=max(2, int(w)))
        a, b = pt(.5); d.line((a - uy * w, b + ux * w, a + uy * w, b - ux * w), fill=bg, width=max(1, int(w * .3)))
PD = {2: [(.5, .27), (.5, .73)], 3: [(.24, .2), (.5, .5), (.76, .8)], 4: [(.28, .27), (.72, .27), (.28, .73), (.72, .73)], 5: [(.25, .22), (.75, .22), (.5, .5), (.25, .78), (.75, .78)],
      6: [(.3, .2), (.7, .2), (.3, .55), (.7, .55), (.3, .82), (.7, .82)], 7: [(.2, .13), (.5, .23), (.8, .33), (.3, .6), (.7, .6), (.3, .84), (.7, .84)],
      8: [(x, y) for y in (.14, .38, .62, .86) for x in (.3, .7)], 9: [(x, y) for y in (.18, .5, .82) for x in (.2, .5, .8)]}
def bird(d, st, r):
    P = lambda x, y: (x * W * Z, y * H * Z); c = [st["green"], st["red"], st["main"]]; r.shuffle(c); f = r.random() < .5
    X = lambda x: 1 - x if f else x
    bx, by = r.uniform(.4, .6), r.uniform(.4, .55); hx, hy = bx + r.uniform(-.2, .2), by - r.uniform(.17, .27)
    for i in range(r.randint(3, 9)):
        a = math.radians(r.uniform(-60, 110)); L = r.uniform(.2, .42)
        ex, ey = min(.93, max(.07, bx + math.cos(a) * L)), min(.93, by + math.sin(a) * L)
        d.line([P(X(bx), by), P(X((bx + ex) / 2 + r.uniform(-.06, .06)), (by + ey) / 2), P(X(ex), ey)], fill=r.choice(c), width=r.randint(4, 13))
        if r.random() < .4: q = r.uniform(.02, .05); d.ellipse((*P(X(ex) - q, ey - q), *P(X(ex) + q, ey + q)), fill=r.choice(c))
    rx, ry = r.uniform(.12, .2), r.uniform(.1, .17); d.ellipse((*P(X(bx) - rx, by - ry), *P(X(bx) + rx, by + ry)), fill=c[0])
    for i in range(r.randint(0, 5)): y = by + r.uniform(-ry, ry) * .7; d.arc((*P(X(bx) - rx * .7, y - .04), *P(X(bx) + rx * .7, y + .04)), 0, 180, fill=r.choice([c[1], (240, 238, 230)]), width=4)
    d.line([P(X(bx), by), P(X(hx), hy)], fill=c[0], width=r.randint(10, 24)); q = r.uniform(.06, .1); d.ellipse((*P(X(hx) - q, hy - q * .75), *P(X(hx) + q, hy + q * .75)), fill=c[r.randrange(2)])
    d.ellipse((*P(X(hx) - .02, hy - .015), *P(X(hx) + .02, hy + .015)), fill=(240, 238, 230))
    s = 1 if hx < bx else -1; d.polygon([P(X(hx - s * q * .7), hy - .03), P(X(hx - s * (q + r.uniform(.05, .13))), hy + r.uniform(-.02, .04)), P(X(hx - s * q * .7), hy + .03)], fill=st["red"])
    for i in range(r.randint(0, 4)): d.line([P(X(hx), hy - q * .5), P(X(hx + r.uniform(-.1, .1)), hy - r.uniform(.08, .15))], fill=c[1], width=5)
    for i in range(2): x = bx + (i - .5) * .1; d.line([P(X(x), by + ry * .8), P(X(x), min(.95, by + ry + r.uniform(.1, .25))), P(X(x - s * .06), min(.95, by + ry + .25))], fill=c[2], width=5)
def face(i, r):
    bg = tuple(int(v) for v in (r.uniform(205, 255), r.uniform(200, 252), r.uniform(170, 248)))
    im = Image.new("RGB", (W * Z, H * Z), bg); d = ImageDraw.Draw(im); st = style(r)
    if i < 34 and r.random() < (.35 if i == 18 else .08):
        f = FL[i].resize((W * Z, H * Z), Image.LANCZOS); im.paste(f, (0, 0), f)
    elif i < 9:
        n = i + 1; ch = r.choice("五伍伍") if n == 5 else "一二三四五六七八九"[i]
        mid = r.uniform(.4, .47); hw = r.uniform(.2, .34); wide = n == 1
        text(im, ch, ((.5 - hw) * W * Z, (.2 if wide else r.uniform(.07, .12)) * H * Z, (.5 + hw) * W * Z, (.29 if wide else mid) * H * Z), st["main"], st, r, r.randint(0, 6))
        hw = r.uniform(.22, .38); text(im, r.choice("萬萬萬万"), ((.5 - hw) * W * Z, (mid + .04) * H * Z, (.5 + hw) * W * Z, r.uniform(.8, .94) * H * Z), r.choice([st["red"]] * 5 + [st["main"]]), st, r, r.randint(0, 6))
    elif i == 9: bigdot(d, st, r, bg)
    elif i < 18:
        n = i - 8; rad = W * Z * {2: .19, 3: .145, 4: .155, 5: .14, 6: .15, 7: .125, 8: .125, 9: .125}[n] * r.uniform(.85, 1.08)
        sx, sy = r.uniform(.78, .92), r.uniform(.78, .9); mono = r.random() < .12
        for j, (x, y) in enumerate(PD[n]):
            g, e, b = st["green"], st["red"], st["blue"]
            col = {2: [g, b], 3: [b, e, g], 4: [b, g, g, b], 5: [b, g, e, g, b], 6: [g, g, e, e, e, e], 7: [g] * 3 + [e] * 4, 8: [b] * 8, 9: [g] * 3 + [e] * 3 + [b] * 3}[n][j]
            if n == 9 and st["ring"] % 2: col = [b] * 3 + [e] * 3 + [g] * 3; col = col[j]
            if mono: col = st["main"]
            dot(d, (.5 + (x - .5) * sx) * W * Z, (.5 + (y - .5) * sy) * H * Z, rad, col, st, r, bg)
    elif i == 18: bird(d, st, r)
    elif i < 27:
        n = i - 17; w = W * Z * r.uniform(.055, .085); g, e, b = st["green"], st["red"], r.choice([st["blue"], st["green"]]); hh = r.uniform(.27, .34); t, m = .5 - hh / 2 - .04, .5 + hh / 2 + .04
        if r.random() < .15: g = st["main"]
        V = lambda x, y, c, h=hh: stick(d, x * W * Z, (y - h / 2) * H * Z, x * W * Z, (y + h / 2) * H * Z, w, c, st, bg)
        a = r.uniform(.2, .3); z = 1 - a
        if n == 2: V(.5, t, g); V(.5, m, r.choice([g, b]))
        if n == 3: V(.5, t, g); V(a, m, g); V(z, m, g)
        if n == 4: V(a, t, g); V(z, t, b); V(a, m, b); V(z, m, g)
        if n == 5: V(a, t, g); V(z, t, b); V(a, m, b); V(z, m, g); V(.5, .5, e)
        if n == 6: [V(x, y, c) for y, c in ((t, g), (m, b)) for x in (a, .5, z)]
        if n in (7, 9):
            h = r.uniform(.2, .25); vert = r.random() < .8
            for k, y in enumerate((.19, .5, .81)):
                for q, x in enumerate((a, .5, z)):
                    if n == 7 and k == 0 and q != 1: continue
                    c = e if (n == 7 and k == 0) or (n == 9 and (q == 1 if vert else k == 0)) else (b if (q == 1 and n == 7) or (n == 9 and k == 1 and not vert) else g)
                    V(x, y, c, h)
        if n == 8:
            P = lambda x, y: (x * W * Z, y * H * Z); w *= .9         # a W above an M
            for s, c in ((1, g), (-1, b)):
                y0, y1 = .5 - s * .07, .5 - s * .38
                for x0, x1, p, q in ((a - .02,) * 2 + (y0, y1), (z + .02,) * 2 + (y0, y1), (a + .05, .49, y0, .5 - s * .27), (z - .05, .51, y0, .5 - s * .27)): stick(d, *P(x0, p), *P(x1, q), w, c, st, bg)
    elif i in (27, 28, 29, 30, 32, 33):
        ch = {27: "東", 28: "南", 29: "西", 30: "北", 32: r.choice("發發発"), 33: "中"}[i]; hw, hh = r.uniform(.24, .4), r.uniform(.2, .36); cy = .5 + r.uniform(-.03, .06)
        text(im, ch, ((.5 - hw) * W * Z, (cy - hh) * H * Z, (.5 + hw) * W * Z, (cy + hh) * H * Z), st["green"] if i == 32 else st["red"] if i == 33 else st["main"], st, r, r.randint(0, 6))
    elif i == 31:
        if r.random() < .8:
            c = r.choice([st["main"], st["blue"], st["red"], st["green"]]); q = r.uniform(.08, .2)
            for k in range(r.randint(1, 3)):
                b = (q * W * Z, q * .9 * H * Z, (1 - q) * W * Z, (1 - q * .9) * H * Z); d.rounded_rectangle(b, r.randint(0, 24), outline=c, width=r.randint(3, 14)); q += r.uniform(.05, .1)
            if r.random() < .3:
                for x in (b[0], b[2]):
                    for y in (b[1], b[3]): d.ellipse((x - 12, y - 12, x + 12, y + 12), fill=c)
            if r.random() < .12: text(im, r.choice("春夏秋冬梅"), (.36 * W * Z, .38 * H * Z, .64 * W * Z, .62 * H * Z), st["red"], st, r)
    else:
        k = r.random()
        if k < .25: d.rectangle((0, 0, W * Z, H * Z), fill=tuple(r.randrange(256) for _ in range(3)))
        else:
            for _ in range(r.randint(5, 25)):
                x, y = r.uniform(.1, .9) * W * Z, r.uniform(.3, .95) * H * Z; c = r.choice([st["green"], st["red"], st["main"]])
                if r.random() < .5: d.line((x, y, x + r.uniform(-50, 50), y + r.uniform(-60, 60)), fill=c, width=r.randint(3, 9))
                else: q = r.uniform(4, 22); d.ellipse((x - q, y - q * .7, x + q, y + q * .7), fill=c)
            for x in r.sample([.08, .62], r.randint(0, 2)): text(im, r.choice("春夏秋冬梅蘭菊竹"), (x * W * Z, .05 * H * Z, (x + .3) * W * Z, .3 * H * Z), r.choice([st["red"], st["main"]]), st, r)
    if st["index"] and (i < 27 or 27 <= i < 34 or r.random() < .5):
        t = str(i % 9 + 1) if i < 27 else r.choice({27: "E", 28: "S", 29: "W", 30: "N", 31: "BPW", 32: "FG", 33: "CR"}.get(i, "1234"))
        f = ImageFont.truetype(FD + r.choice(["arial.ttf", "arialbd.ttf", "times.ttf", "georgia.ttf"]), r.randint(26, 44)); d.text((W * Z * (.8 if st["iright"] else .05), H * Z * .02), t, st["icol"], font=f)
    s = st["scale"] if i < 31 or i > 31 else 1
    if s < 1: b = Image.new("RGB", im.size, bg); q = im.resize((int(W * Z * s), int(H * Z * s)), Image.LANCZOS); b.paste(q, ((b.width - q.width) // 2, (b.height - q.height) // 2)); im = b
    return im.resize((W, H), Image.LANCZOS)
def job(a):
    import numpy as np
    i, seed, n = a; r = random.Random(seed * 100 + i); return i, np.stack([np.asarray(face(i, r)) for _ in range(n)])
if __name__ == "__main__":
    import numpy as np, multiprocessing as mp
    n = int(sys.argv[1]); print(len(FONTS), [f[0].split("/")[-1] for f in FONTS])
    with mp.Pool(14) as p: got = p.map(job, [(i, s, 50) for s in range(n // 50) for i in range(35)], chunksize=4)
    X = np.concatenate([g[1] for g in got]); Y = np.concatenate([np.full(len(g[1]), g[0]) for g in got]); np.savez("faces.npz", X=X, Y=Y); print(X.shape)
    s = Image.new("RGB", (35 * 48, 10 * 64))
    for i in range(35):
        for j, k in enumerate(np.flatnonzero(Y == i)[:10]): s.paste(Image.fromarray(X[k]).resize((48, 64)), (i * 48, j * 64))
    s.save("faces.jpg")
