"""Puts both networks into one file for static/vision.js, with weights of 8 bits."""
import json, struct, sys
import numpy as np, torch, torch.nn as nn
from find import finder; from train import net
def pack(m):
    L, blob = [], b""; mods = list(m);
    for i, q in enumerate(mods):
        if isinstance(q, nn.MaxPool2d): L.append({"kind": "pool"})
        if not isinstance(q, (nn.Conv2d, nn.Linear)): continue
        w = q.weight.detach().double(); b = q.bias.detach().double() if q.bias is not None else torch.zeros(len(w)).double()
        bn = mods[i + 1] if i + 1 < len(mods) and isinstance(mods[i + 1], nn.BatchNorm2d) else None
        if bn: s = bn.weight.detach().double() / (bn.running_var.double() + bn.eps).sqrt(); w = w * s.view(-1, 1, 1, 1); b = bn.bias.detach().double() - bn.running_mean.double() * s
        f = w.flatten(1); sc = f.abs().max(1).values.clamp(min=1e-9) / 127; z = (f / sc[:, None]).round().numpy().astype(np.int8)
        L.append({"kind": "dense", "from": q.in_features, "to": q.out_features} if isinstance(q, nn.Linear) else {"kind": "conv", "from": q.in_channels, "to": q.out_channels, "size": q.kernel_size[0], "stride": q.stride[0], "spread": q.dilation[0], "relu": bool(bn)})
        blob += sc.numpy().astype("<f4").tobytes() + b.numpy().astype("<f4").tobytes() + z.tobytes()
    return L, blob
f, t = finder(), net(); f.load_state_dict(torch.load("find.pt")); t.load_state_dict(torch.load("tile.pt")); a, b = pack(f), pack(t)
j = json.dumps({"find": a[0], "name": b[0]}, separators=(",", ":")).encode(); out = struct.pack("<I", len(j)) + j + a[1] + b[1]; open(sys.argv[1], "wb").write(out); print(len(out))
