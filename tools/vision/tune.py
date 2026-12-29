"""Goes on training tile.pt with drawn flowers and tiles from real photos: python tune.py none|first|second|all epochs out.pt"""
import sys, time, numpy as np, torch, torch.nn.functional as F
from train import net, augment, norm, camerash, ELSE
torch.manual_seed(3); torch.set_num_threads(12); which, E, name = sys.argv[1], int(sys.argv[2]), sys.argv[3]
z = np.load("faces.npz"); fl = np.load("flowers.npz"); own = z["Y"] < 34; X = torch.tensor(np.concatenate([z["X"][own], fl["X"]]))    # flowers.py also has what isn't a tile
X = X.permute(0, 3, 1, 2).contiguous(); Y = torch.tensor(np.concatenate([z["Y"][own], fl["Y"]])).long(); del z
q = np.load("real/real.npz"); RX = torch.tensor(q["X"]).permute(0, 3, 1, 2).contiguous(); RY = torch.tensor(q["Y"]).long(); first = torch.tensor(q["P"] <= 9); junk = torch.tensor(q["K"] == "J")
use = {"none": first & ~first, "first": first, "second": ~first, "all": first | ~first}[which].nonzero()[:, 0]; vx, vy, _ = camerash()
small = F.avg_pool2d(RX / 255., 2)
def score(m):
    m.eval(); out = []
    with torch.no_grad():
        g = m(norm(vx)).argmax(1); k = vy < 34; out.append(f"public tiles {(g[k] == vy[k]).float().mean():.4f} flowers {(g[~k] == vy[~k]).float().mean():.3f} or some flower {(g[~k] >= 34).float().mean():.3f}")
        g = m(norm(small)).argmax(1)
        for n, s in (("first", first), ("second", ~first)):
            a, b = s & (RY < 34), s & (RY >= 34) & ~junk; out.append(f"{n} {(g[a] == RY[a]).sum()}/{a.sum()} flowers {(g[b] == RY[b]).sum()}/{b.sum()}")
    return " | ".join(out)
m, ema = net(), net(); m.load_state_dict(torch.load("tile.pt")); ema.load_state_dict(m.state_dict()); print(which, "before", score(ema), flush=True); t0 = time.time()
B = 256; steps = E * (len(X) // B); o = torch.optim.AdamW(m.parameters(), 1e-3, weight_decay=.02); sch = torch.optim.lr_scheduler.OneCycleLR(o, 1.2e-3, steps, pct_start=.1)
w = 1 / torch.bincount(RY[use], minlength=ELSE + 1)[RY[use]].float().clamp(3) if len(use) else None
for e in range(E):
    m.train(); p = torch.randperm(len(X))
    for b in range(len(X) // B):
        i = p[b * B:(b + 1) * B]; x, y = X[i], Y[i]
        if len(use): j = use[torch.multinomial(w, 40, True)]; x, y = torch.cat([x, RX[j]]), torch.cat([y, RY[j]])
        x = augment(x / 255.); k = torch.rand(len(x)) < .06; x[k] = x[k].flip(2, 3)
        l = F.cross_entropy(m(norm(x)), y, label_smoothing=.05); o.zero_grad(); l.backward(); o.step(); sch.step()
        with torch.no_grad():
            for a, c in zip(ema.state_dict().values(), m.state_dict().values()): a.copy_(a * .995 + c * .005) if a.is_floating_point() else a.copy_(c)
    print(which, e, score(ema), int(time.time() - t0), flush=True)
torch.save(ema.state_dict(), name)
