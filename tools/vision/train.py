"""Trains the network that says which tile it is, on faces.npz. 0 to 33 as in scoring/tiles.py, 34 to 41 the flowers as in orama_tiles.py, 42 anything else."""
import csv, sys, time, math, numpy as np, torch, torch.nn as nn, torch.nn.functional as F
from PIL import Image
torch.manual_seed(1); torch.set_num_threads(12)
ELSE = 42
def net(c=(16, 32, 48, 64)):
    L, p = [], 3
    for i, k in enumerate(c):
        L += [nn.Conv2d(p, k, 3, 2 if i == 0 else 1, 1, bias=False), nn.BatchNorm2d(k), nn.ReLU()]
        if i: L += [nn.Conv2d(k, k, 3, 1, 1, bias=False), nn.BatchNorm2d(k), nn.ReLU()]
        if i: L += [nn.MaxPool2d(2)]
        p = k
    return nn.Sequential(*L, nn.Flatten(), nn.Dropout(.3), nn.Linear(p * 4 * 3, ELSE + 1))     # 64x48 -> 32x24 -> 16x12 -> 8x6 -> 4x3
def augment(x):                                                      # x: n,3,128,96 in 0..1 -> n,3,64,48
    n = len(x); R = lambda a, b, *s: torch.rand(n, *s) * (b - a) + a
    side = x[torch.randperm(n)]; bg = R(0, 1, 3, 1, 1) * .8
    big = bg.expand(n, 3, 192, 160).clone(); g = 32
    gap = int(torch.randint(0, 3, (1,)))
    if torch.rand(1) < .7: big[:, :, 32:160, :g - gap] = side[:, :, :, -(g - gap):]; big[:, :, 32:160, 128 + gap:] = side.roll(1, 0)[:, :, :, :32 - gap]
    big[:, :, 32:160, 32:128] = x
    edge = R(.3, 1, 1, 1, 1); big[:, :, 32:160, 32:33] *= edge; big[:, :, 32:160, 127:128] *= edge; big[:, :, 32:34, 32:128] *= edge
    t = R(-.14, .14) * R(0, 1); sx, sy = R(.88, 1.14), R(.88, 1.14); th = torch.zeros(n, 3, 3); c, s = torch.cos(t), torch.sin(t)
    fx, fy = 96 / 160, 128 / 192
    th[:, 0, 0] = c * sx * fx; th[:, 0, 1] = -s * sy * fy * 1.2 + R(-.08, .08); th[:, 1, 0] = s * sx * fx / 1.2 + R(-.05, .05); th[:, 1, 1] = c * sy * fy
    th[:, 0, 2] = R(-.07, .07); th[:, 1, 2] = R(-.07, .07); th[:, 2, 0] = R(-.1, .1); th[:, 2, 1] = R(-.12, .12); th[:, 2, 2] = 1
    yy, xx = torch.meshgrid(torch.linspace(-1, 1, 64), torch.linspace(-1, 1, 48), indexing="ij"); P = torch.stack([xx, yy, torch.ones_like(xx)], -1).view(1, -1, 3)
    q = P @ th.transpose(1, 2); q = (q[..., :2] / q[..., 2:]).view(n, 64, 48, 2)
    y = F.grid_sample(F.avg_pool2d(big, 2), q, align_corners=False, padding_mode="border")
    m = torch.rand(n) < .5
    k = int(torch.randint(1, 4, (1,)))
    if k > 1:
        lo = F.interpolate(F.interpolate(y, scale_factor=1 / (1 + .5 * k * float(torch.rand(1))), mode="area"), size=(64, 48), mode="bilinear"); y[m] = lo[m]
    if torch.rand(1) < .3: w = torch.full((3, 1, 1, 5), .2); y[m] = F.conv2d(y[m], w, padding=(0, 2), groups=3)
    y = y * R(.75, 1.2, 3, 1, 1) * R(.45, 1.15, 1, 1, 1); ramp = R(-.35, .35, 1, 1, 1) * xx + R(-.35, .35, 1, 1, 1) * yy; y = y * (1 + ramp)
    y = (y - .5) * R(.55, 1.25, 1, 1, 1) + .5 + R(-.08, .08, 1, 1, 1); gr = y.mean(1, keepdim=True); a = R(.4, 1.3, 1, 1, 1); a[torch.rand(n) < .06] = 0; y = gr + (y - gr) * a
    return (y + torch.randn_like(y) * R(0, .05, 1, 1, 1)).clamp(0, 1)
def norm(x):                                                         # the same light for every picture
    m = x.mean((1, 2, 3), keepdim=True); return (x - m) / (x.std((1, 2, 3), keepdim=True) + .05)
MAP = {**{i: 8 + i for i in range(1, 10)}, **{i: 8 + i for i in range(10, 19)}, **{i: i - 19 for i in range(19, 28)}, 28: 27, 29: 28, 30: 29, 31: 30, 32: 33, 33: 32, 34: 31, **{i: i - 1 for i in range(35, 43)}}
def camerash():
    X, Y, N = [], [], []
    for r in csv.DictReader(open("camerash/x/data.csv")):
        X.append(np.asarray(Image.open("camerash/x/images/" + r["image-name"]).convert("RGB").resize((48, 64), Image.BOX))); Y.append(MAP.get(int(r["label"]), ELSE)); N.append(r["image-name"])
    return torch.tensor(np.stack(X)).permute(0, 3, 1, 2) / 255., torch.tensor(Y), N
if __name__ == "__main__":
    z = np.load("faces.npz"); X = torch.tensor(z["X"]).permute(0, 3, 1, 2).contiguous(); Y = torch.tensor(z["Y"]).long(); Y[Y == 34] = ELSE; vx, vy, _ = camerash()
    m = net(); ema = net(); ema.load_state_dict(m.state_dict()); print(sum(p.numel() for p in m.parameters()))
    E, B = int(sys.argv[1]), 256; steps = E * (len(X) // B); o = torch.optim.AdamW(m.parameters(), 3e-3, weight_decay=.02); sch = torch.optim.lr_scheduler.OneCycleLR(o, 4e-3, steps, pct_start=.15); t0 = time.time()
    for e in range(E):
        m.train(); p = torch.randperm(len(X)); tot = 0
        for b in range(len(X) // B):
            i = p[b * B:(b + 1) * B]; l = F.cross_entropy(m(norm(augment(X[i] / 255.))), Y[i], label_smoothing=.05); o.zero_grad(); l.backward(); o.step(); sch.step(); tot += l.item()
            with torch.no_grad():
                for a, q in zip(ema.state_dict().values(), m.state_dict().values()): a.copy_(a * .995 + q * .005) if a.is_floating_point() else a.copy_(q)
        ema.eval()
        with torch.no_grad(): g = ema(norm(vx)).argmax(1)
        k = vy < 34; print(e, round(tot / (len(X) // B), 3), "real tiles", round((g[k] == vy[k]).float().mean().item(), 4), "others", round((g[~k] >= 34).float().mean().item(), 3), int(time.time() - t0), flush=True)
    torch.save(ema.state_dict(), "tile.pt")
