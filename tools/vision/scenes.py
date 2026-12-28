"""Made-up photos with rows of tiles, and where each tile is: cx, cy, w, h, tilt (radians)."""
import sys, random, math, numpy as np
from PIL import Image, ImageDraw, ImageFilter
SZ = 320
def noise(r, n, s):
    g = np.random.RandomState(r.randrange(2**31)); return np.asarray(Image.fromarray(g.randint(0, 255, (n, n), np.uint8)).resize((s, s), Image.BICUBIC), np.float32) / 255 - .5
def table(r):
    base = r.choice([(20, 90, 60), (30, 110, 70), (20, 60, 110), (110, 70, 40), (170, 130, 90), (230, 225, 215), (60, 60, 65), (120, 25, 35), tuple(r.randrange(256) for _ in range(3))])
    im = np.ones((SZ, SZ, 3), np.float32) * base; k = r.random()
    im += noise(r, r.choice([3, 5, 9]), SZ)[..., None] * r.uniform(10, 90) + noise(r, SZ // r.choice([1, 2, 3]), SZ)[..., None] * r.uniform(0, 50)
    if k < .3: im += (np.asarray(Image.fromarray((noise(r, 64, 64)[:, :2] * 255 + 127).astype(np.uint8)).resize((SZ, SZ), Image.BICUBIC), np.float32) / 255 - .5)[..., None] * r.uniform(20, 90)   # wood
    im = Image.fromarray(im.clip(0, 255).astype(np.uint8)); d = ImageDraw.Draw(im)
    for _ in range(r.choice([0, 0, 2, 6, 14])):
        x, y, q = r.uniform(-20, SZ), r.uniform(-20, SZ), r.uniform(4, 90); c = tuple(r.randrange(256) for _ in range(3)); z = r.randrange(4)
        if z == 0: d.ellipse((x, y, x + q, y + q * r.uniform(.4, 1)), fill=c)
        elif z == 1: d.rectangle((x, y, x + q, y + q * r.uniform(.1, 1.2)), fill=c)
        elif z == 2: d.line((x, y, x + r.uniform(-200, 200), y + r.uniform(-200, 200)), fill=c, width=r.randint(1, 8))
        else:
            for j in range(4): d.line((x, y + j * 6, x + q, y + j * 6), fill=c, width=2)
    return im
def coeffs(dst, src):
    A = [];
    for (x, y), (u, v) in zip(dst, src): A += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
    return np.linalg.solve(np.array(A, float), np.array(src, float).reshape(8))
def scene(r, X, Y):
    im = table(r); boxes = []; tw = math.exp(r.uniform(math.log(17), math.log(80))); y = r.uniform(-.3 * tw, SZ * .75); rows = 0
    back = r.choice([(240, 170, 30), (40, 130, 60), (40, 90, 190), (30, 30, 30), (230, 225, 210)]); tilt = r.uniform(-.3, .3) if r.random() < .5 else r.uniform(-.06, .06)
    if r.random() < .06: return im, np.zeros((0, 5), np.float32)
    ref = X[r.randrange(len(X))][3:6, 45:50].mean((0, 1)).clip(130) if r.random() < .8 else None
    soft = r.random() < .45; asp = r.uniform(.95, 1.5); shear = r.uniform(-.1, .1); shrink = r.uniform(0, .12)
    while y < SZ + 20 and rows < r.choice([1, 1, 2, 3, 6]):
        n = r.randint(1, 18); n = min(n, int(SZ / tw) + 3); w, h = 48, int(48 * asp); side = int(h * r.choice([0, r.uniform(.1, .7)] if not soft else [r.uniform(.15, .7)])); up = r.random() < .3
        gaps = [0 if r.random() < .8 else r.randint(1, 60) if r.random() < .4 else r.randint(1, 5) for _ in range(n)]; L = sum(gaps) + n * w + 8; T = h + side + 8
        S = Image.new("RGBA", (L, T)); d = ImageDraw.Draw(S); x = 4; pos = []; y0 = 4 + (side if up else 0)
        for g in gaps:
            x += g; jy = r.randint(-3, 3) if r.random() < .3 else 0; k = r.randrange(len(X)); face = Image.fromarray(X[k]).resize((w, h), Image.BILINEAR)
            if ref is not None:                                      # one set has one colour
                a = np.asarray(face, np.float32); a = a * (ref / np.maximum(X[k][3:6, 45:50].mean((0, 1)), 60)); face = Image.fromarray(a.clip(0, 255).astype(np.uint8))
            k2 = r.uniform(.9, 1.03) if soft else r.uniform(.6, .92); edge = tuple(min(255, int(v * k2)) for v in face.getpixel((24, 2)))
            if side:
                m = y0 + (h + side if not up else -side); mid = y0 + (h + side // 2 if not up else -side // 2)
                d.rounded_rectangle((x, min(y0, m), x + w - 1, max(y0 + h, m) - 1), 5, fill=(*back, 255)); d.rectangle((x, min(y0 + h // 2, mid), x + w - 1, max(y0 + h // 2, mid)), fill=(*edge, 255))
            mk = Image.new("L", (w, h)); ImageDraw.Draw(mk).rounded_rectangle((0, 0, w - 1, h - 1), r.randint(0, 2) if soft else r.randint(2, 8), fill=255); down = r.random() < .05
            S.paste(Image.new("RGB", (w, h), back) if down else face, (x, y0 + jy), mk); soft or d.rounded_rectangle((x, y0 + jy, x + w - 1, y0 + jy + h - 1), 5, outline=(*edge, 255), width=r.randint(1, 2)); soft and d.line((x, 4, x, T - 5), fill=(*(int(v * .82) for v in edge), 255), width=1)
            if not down and Y[k] < 36: pos.append((x, y0 + jy))
            x += w
        s = tw / w; cx, cy = (r.uniform(.2, .8) * SZ if L * s < SZ else SZ / 2 + r.uniform(-20, 20)), y + T * s / 2; c, q = math.cos(tilt), math.sin(tilt)
        def P(a, b, c=c, q=q, s=s, cx=cx, cy=cy, L=L, T=T):
            a = (a - L / 2) * s; b = (b - T / 2) * s; f = 1 + shrink * b / max(tw, 1) * .3; a = a * f + shear * b; return cx + a * c - b * q, cy + a * q + b * c
        dst = [P(0, 0), P(L, 0), P(L, T), P(0, T)]
        try: K = coeffs(dst, [(0, 0), (L, 0), (L, T), (0, T)])
        except np.linalg.LinAlgError: break
        a = S.getchannel("A").resize((L, T)); sh = a.transform((SZ, SZ), Image.PERSPECTIVE, K, Image.BILINEAR)
        o = Image.new("L", (SZ, SZ)); o.paste(sh, (r.randint(-3, 5), r.randint(1, 6))); o = o.filter(ImageFilter.GaussianBlur(r.uniform(1, 5))); im.paste((0, 0, 0), None, o.point(lambda v, z=r.uniform(.2, .7): int(v * z)))
        W = S.resize((L, T)).transform((SZ, SZ), Image.PERSPECTIVE, K, Image.BICUBIC); im.paste(W.convert("RGB"), (0, 0), W.getchannel("A"))
        M = np.linalg.inv(np.append(K, 1).reshape(3, 3))
        def Q(a, b, M=M): v = M @ (a, b, 1); return v[0] / v[2], v[1] / v[2]
        for px, py in pos:
            p = [Q(px, py), Q(px + w, py), Q(px + w, py + h), Q(px, py + h)]; mx, my = sum(a for a, _ in p) / 4, sum(b for _, b in p) / 4
            if 3 < mx < SZ - 3 and 3 < my < SZ - 3:
                boxes.append((mx, my, (math.dist(p[0], p[1]) + math.dist(p[3], p[2])) / 2, (math.dist(p[0], p[3]) + math.dist(p[1], p[2])) / 2, math.atan2(p[1][1] - p[0][1], p[1][0] - p[0][0])))
        y += T * s + (r.uniform(0, 4) if r.random() < .5 else r.uniform(5, 90)) + abs(tilt) * 0; rows += 1
        if abs(tilt) > .1 and r.random() < .7: break
    a = np.asarray(im, np.float32); yy, xx = np.mgrid[0:SZ, 0:SZ] / SZ - .5; a = a * (1 + (xx * r.uniform(-.7, .7) + yy * r.uniform(-.7, .7))[..., None]) * r.uniform(.5, 1.15) * np.array([r.uniform(.85, 1.12) for _ in range(3)])
    im = Image.fromarray(a.clip(0, 255).astype(np.uint8))
    if r.random() < .5: im = im.filter(ImageFilter.GaussianBlur(r.uniform(.2, 1.1)))
    return im, np.array(boxes, np.float32).reshape(-1, 5)
G = {}
def job(seed):
    if not G: z = np.load("faces.npz"); G["X"], G["Y"] = z["X"], z["Y"]
    r = random.Random(seed); return [(np.asarray(i), b) for i, b in (scene(r, G["X"], G["Y"]) for _ in range(50))]
if __name__ == "__main__":
    import multiprocessing as mp
    n = int(sys.argv[1]); out = []
    with mp.Pool(6) as p:
        for g in p.imap(job, range(n // 50)): out += g
    I = np.stack([a for a, _ in out]); np.savez("scenes.npz", I=I, B=np.concatenate([np.c_[np.full(len(b), i), b] for i, (_, b) in enumerate(out)])); print(I.shape)
    s = Image.new("RGB", (SZ * 5, SZ * 3))
    for i in range(15):
        t = Image.fromarray(I[i]); d = ImageDraw.Draw(t)
        for x, y, w, h, a in out[i][1]: c, q = math.cos(a), math.sin(a); d.polygon([(x + u * w / 2 * c - v * h / 2 * q, y + u * w / 2 * q + v * h / 2 * c) for u, v in ((-1, -1), (1, -1), (1, 1), (-1, 1))], outline=(255, 0, 255))
        s.paste(t, (i % 5 * SZ, i // 5 * SZ))
    s.save("scenes.jpg")
