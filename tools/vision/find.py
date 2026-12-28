"""Trains the network that finds the tiles, on scenes.npz."""
import sys, math, time, numpy as np, torch, torch.nn as nn, torch.nn.functional as F
from PIL import Image, ImageDraw, ImageOps
torch.manual_seed(2); torch.set_num_threads(14)
def finder():
    L, p = [], 3
    for k, s, d in ((8, 2, 1), (16, 2, 1), (24, 1, 1), (32, 2, 1), (32, 1, 1), (32, 1, 2), (32, 1, 4), (32, 1, 1), (32, 1, 1)): L += [nn.Conv2d(p, k, 3, s, d, d, bias=False), nn.BatchNorm2d(k), nn.ReLU()]; p = k
    m = nn.Sequential(*L, nn.Conv2d(p, 6, 1)); m[-1].bias.data[0] = -3; return m
def look(m, x):                                                      # x: n,3,h,w in 0..1
    a = x.mean((1, 2, 3), keepdim=True); return m((x - a) / (x.std((1, 2, 3), keepdim=True) + .05))
def boxes(o, t=.35):                                                 # o: 6,h,w -> x, y, w, h, tilt, score
    s = o[0].sigmoid(); top = F.max_pool2d(s[None, None], 3, 1, 1)[0, 0]; ys, xs = ((s == top) & (s > t)).nonzero(as_tuple=True)
    B = torch.stack([(xs + .5 + o[1, ys, xs]) * 8, (ys + .5 + o[2, ys, xs]) * 8, o[3, ys, xs].exp() * 32, o[4, ys, xs].exp() * 32, o[5, ys, xs], s[ys, xs]], 1)
    keep = []
    for i in B[:, 5].argsort(descending=True).tolist():
        if all(math.hypot(B[i, 0] - B[j, 0], B[i, 1] - B[j, 1]) > .5 * min(B[j, 2], B[i, 2]) for j in keep): keep.append(i)
    return B[keep]
def cut(im, b, sc):                                                  # the tile, upright, from the full photo
    x, y, w, h, a, _ = [float(v) for v in b]; x, y, w, h = x * sc, y * sc, w * sc, h * sc; c, s = math.cos(a), math.sin(a)
    P = [(x + u * w / 2 * c - v * h / 2 * s, y + u * w / 2 * s + v * h / 2 * c) for u, v in ((-1, -1), (-1, 1), (1, 1), (1, -1))]
    k = max(1, min(4, round(w / 48))); return im.transform((48 * k, 64 * k), Image.QUAD, [v for p in P for v in p], Image.BILINEAR).resize((48, 64), Image.BOX)
def targets(B, n, g):
    T = torch.zeros(n, 6, g, g); M = torch.zeros(n, g, g); yy, xx = torch.meshgrid(torch.arange(g) + .5, torch.arange(g) + .5, indexing="ij")
    for i, x, y, w, h, a in B.tolist():
        i = int(i); u, v = x / 8, y / 8; s = max(.6, .16 * w / 8); e = torch.exp(-((xx - u) ** 2 + (yy - v) ** 2) / 2 / s ** 2); T[i, 0] = torch.maximum(T[i, 0], e)
        cx, cy = min(g - 1, int(u)), min(g - 1, int(v)); T[i, 0, cy, cx] = 1
        for qy in range(max(0, cy - 1), min(g, cy + 2)):
            for qx in range(max(0, cx - 1), min(g, cx + 2)):
                if abs(qx + .5 - u) < w / 20 + .3 and abs(qy + .5 - v) < h / 20 + .3: T[i, 1:, qy, qx] = torch.tensor([u - qx - .5, v - qy - .5, math.log(w / 32), math.log(h / 32), a]); M[i, qy, qx] = 1
    return T, M
if __name__ == "__main__":
    z = np.load("scenes.npz"); I = torch.tensor(z["I"]).permute(0, 3, 1, 2).contiguous(); B = torch.tensor(z["B"]).float(); n = len(I); T, M = targets(B, n, 40)
    m, ema = finder(), finder(); ema.load_state_dict(m.state_dict()); print(sum(p.numel() for p in m.parameters()), n, len(B)); E, b = int(sys.argv[1]), 32; tr = n - 200
    o = torch.optim.AdamW(m.parameters(), 3e-3, weight_decay=.01); sch = torch.optim.lr_scheduler.OneCycleLR(o, 3e-3, E * (tr // b)); t0 = time.time()
    for e in range(E):
        p = torch.randperm(tr); m.train(); tot = 0
        for k in range(tr // b):
            i = p[k * b:(k + 1) * b]; x = I[i] / 255.; q = len(i); x = x * (torch.rand(q, 3, 1, 1) * .3 + .85); g = x.mean(1, keepdim=True); x = g + (x - g) * torch.rand(q, 1, 1, 1) * 1.3; x = (x + torch.randn_like(x) * torch.rand(q, 1, 1, 1) * .05).clamp(0, 1)
            y = look(m, x); t, w = T[i], M[i][:, None]; s = y[:, :1].sigmoid().clamp(1e-4, 1 - 1e-4); h = t[:, :1]; pos = h == 1
            heat = -(torch.where(pos, (1 - s) ** 2 * s.log(), (1 - h) ** 4 * s ** 2 * (1 - s).log())).sum() / pos.sum().clamp(1); box = ((y[:, 1:] - t[:, 1:]).abs() * w * torch.tensor([1, 1, 2, 2, 4.]).view(1, 5, 1, 1)).sum() / w.sum().clamp(1)
            l = heat + box; o.zero_grad(); l.backward(); o.step(); sch.step(); tot += l.item()
            with torch.no_grad():
                for a, c in zip(ema.state_dict().values(), m.state_dict().values()): a.copy_(a * .995 + c * .005) if a.is_floating_point() else a.copy_(c)
        ema.eval(); hit = got = 0; need = 0
        with torch.no_grad(): y = look(ema, I[tr:] / 255.)
        for j in range(200):
            f = boxes(y[j]); w = B[B[:, 0] == tr + j][:, 1:]; need += len(w); got += len(f)
            if len(f) and len(w): hit += (torch.cdist(w[:, :2], f[:, :2]).min(1).values < w[:, 2] * .3).sum().item()
        print(e, round(tot / (tr // b), 3), "found", round(hit / need, 4), "right", round(hit / max(got, 1), 4), int(time.time() - t0), flush=True)
        torch.save(ema.state_dict(), "find.pt")
