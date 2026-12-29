"""Draws flower tiles: a plant, with a number in one corner and a character in another. flowers.npz: X, Y.

Y: 34 to 37 for the seasons, which are the red flowers 1 to 4, 38 to 41 for the plants, the black ones, and 42 for what isn't any of them."""
import math, random, sys
from PIL import Image, ImageDraw, ImageFont
from faces import W, H, Z, FD, near, style, text
def curve(p, n=16):                                                  # through four points, as a Bézier curve
    out = []
    for i in range(n + 1):
        t = i / n; k = ((1 - t) ** 3, 3 * t * (1 - t) ** 2, 3 * t * t * (1 - t), t ** 3); out.append((sum(a * q[0] for a, q in zip(k, p)), sum(a * q[1] for a, q in zip(k, p))))
    return out
def leaf(d, x, y, a, size, col, w, filled):
    c, s = math.cos(a), math.sin(a); P = lambda u, v: (x + (u * c - v * s) * size, y + (u * s + v * c) * size)
    p = curve([P(0, 0), P(.3, .35), P(.7, .3), P(1, 0)], 7) + curve([P(1, 0), P(.7, -.3), P(.3, -.35), P(0, 0)], 7)
    d.polygon(p, fill=col) if filled else d.line(p, fill=col, width=w, joint="curve")
def blossom(d, r, x, y, q, col, w, bg):
    n = r.randint(4, 8); full = r.random() < .35; a0 = r.uniform(0, 6)
    for i in range(n):
        a = a0 + i * 2 * math.pi / n; px, py, s = x + math.cos(a) * q * .6, y + math.sin(a) * q * .6, q * r.uniform(.35, .55); d.ellipse((px - s, py - s, px + s, py + s), fill=col if full else bg, outline=col, width=w)
    s = q * r.uniform(.2, .55); d.ellipse((x - s, y - s, x + s, y + s), fill=r.choice([bg, col]), outline=col if not full else bg, width=w)
    if r.random() < .4: s *= .5; d.ellipse((x - s, y - s, x + s, y + s), fill=col)
WORDS = [["春"], ["夏"], ["秋"], ["冬"], ["梅"], ["蘭", "蘭", "兰"], ["菊"], ["竹"]]
def flower(r, k):
    """`k`: 0 to 7 as above. 8: something else, such as a flower without anything written on it."""
    st = style(r); bg = (lambda v: (v, v - r.randint(0, 14), v - r.randint(0, 45)))(r.randint(205, 255)); im = Image.new("RGB", (W * Z, H * Z), bg); d = ImageDraw.Draw(im); w, h = W * Z, H * Z
    stem = r.choice([st["green"], st["green"], st["dark"]]); bloom = r.choice([st["red"], st["red"], st["red"], stem, st["blue"]]); th = r.randint(3, 8); kind = r.uniform(0, .25) if k == 7 and r.random() < .8 else r.uniform(.25, 1) if k < 7 else r.random(); top = r.uniform(.24, .4) * h; low = r.uniform(.84, .96) * h
    if kind < .25:                                                   # bamboo: jointed canes
        for _ in range(r.randint(1, 4)):
            x, lean, wide = r.uniform(.2, .7) * w, r.uniform(-.1, .45) * w, r.randint(8, 24); n = r.randint(3, 6); y0, y1 = low, top + r.uniform(0, .25) * h
            for i in range(n):
                a, b = i / n, (i + .9) / n; p = [(x + lean * a - wide / 2, y0 + (y1 - y0) * a), (x + lean * a + wide / 2, y0 + (y1 - y0) * a), (x + lean * b + wide / 2, y0 + (y1 - y0) * b), (x + lean * b - wide / 2, y0 + (y1 - y0) * b)]
                d.polygon(p, fill=stem) if r.random() < .3 else d.line(p + p[:1], fill=stem, width=th)
        for _ in range(r.randint(4, 16)): leaf(d, r.uniform(.12, .88) * w, r.uniform(top, low), r.uniform(0, 6.3), r.uniform(14, 40), r.choice([stem, stem, bloom]), th, r.random() < .6)
    else:
        root = (r.uniform(.25, .7) * w, low); ends = []
        for _ in range(r.randint(1, 3) if kind < .75 else r.randint(4, 8)):    # one stem with leaves, or a tuft of long blades
            e = (r.uniform(.12, .88) * w, r.uniform(top, .75 * h)); p = curve([root, (r.uniform(.1, .9) * w, r.uniform(.6, .9) * h), (r.uniform(.05, .95) * w, r.uniform(top, .7 * h)), e]); d.line(p, fill=stem, width=th + r.randint(0, 4), joint="curve"); ends.append((e, p))
            if kind < .75:
                for _ in range(r.randint(1, 5)): q = r.choice(p); leaf(d, *q, r.uniform(0, 6.3), r.uniform(18, 60), stem, th, r.random() < .3)
        for _ in range(r.randint(1, 3)): e, p = r.choice(ends); q = r.choice([e, e, r.choice(p)]); blossom(d, r, *q, r.uniform(14, 48), bloom, max(2, th - 1), bg)
        for _ in range(r.randint(0, 8)): x, y, q = r.uniform(.15, .85) * w, r.uniform(top, low), r.uniform(3, 9); d.ellipse((x - q, y - q, x + q, y + q), outline=r.choice([stem, bloom]), width=3)
    if k == 8 and r.random() < .3: im = Image.new("RGB", im.size, tuple(r.randrange(256) for _ in range(3))); d = ImageDraw.Draw(im)
    if k == 8: return im.resize((W, H), Image.LANCZOS)
    left = r.random() < (.25 if k < 4 else .75); others = [st["red"], st["dark"], st["blue"], st["green"]]    # which corner the character is in
    ink = r.choice([st["red"]] * 7 + others if k < 4 else [st["dark"]] * 7 + others + [st["blue"]]); ink2 = ink if r.random() < .6 else r.choice(others)
    if True:
        x = r.uniform(.05, .12) if left else r.uniform(.62, .7); y = r.uniform(.03, .08); s = r.uniform(.2, .3); text(im, r.choice(WORDS[k]), (x * w, y * h, (x + s) * w, (y + s * .85) * h), ink, st, r)
    n = k % 4; q = r.random()
    if q < .12: x = r.uniform(.66, .74) if left else r.uniform(.05, .1); y = r.uniform(.03, .08); s = r.uniform(.16, .24); text(im, "一二三四"[n], (x * w, (y + (.05 if n == 0 else 0)) * h, (x + s) * w, (y + (.08 if n == 0 else s * .7)) * h), ink2, st, r)
    elif q < .93:
        f = ImageFont.truetype(FD + r.choice(["arial.ttf", "arialbd.ttf", "times.ttf", "georgia.ttf", "comic.ttf"]), r.randint(34, 62)); d.text((w * (r.uniform(.7, .8) if left else r.uniform(.06, .14)), h * r.uniform(.01, .06)), "1234"[n], ink2, font=f)
    return im.resize((W, H), Image.LANCZOS)
def job(a):
    import numpy as np
    k, seed = a; r = random.Random(seed * 100 + k); return np.stack([np.asarray(flower(r, k)) for _ in range(50)])
if __name__ == "__main__":
    import numpy as np, multiprocessing as mp
    with mp.Pool(12) as p: todo = [(k, s) for s in range(int(sys.argv[1]) // 50) for k in range(9)]; X = np.concatenate(p.map(job, todo))
    Y = np.repeat([34 + k for k, _ in todo], 50); np.savez("flowers.npz", X=X, Y=Y); s = Image.new("RGB", (24 * 60, 9 * 80))
    for i in range(216): s.paste(Image.fromarray(X[np.flatnonzero(Y == 34 + i // 24)[i % 24]]).resize((59, 79)), (i % 24 * 60, i // 24 * 80))
    s.save("flowers.jpg"); print(X.shape)
