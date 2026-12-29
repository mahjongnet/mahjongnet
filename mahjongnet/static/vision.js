"use strict";
/* Reads mahjong tiles in a photo, on the phone: the photo is never sent anywhere. One small network finds the tiles, and
   another says what each of them is. tools/vision has how they were trained. This runs as a worker, and in Node.js for tests. */
const Vision = (() => {
  const TILES = [..."mps"].flatMap(suit => [1, 2, 3, 4, 5, 6, 7, 8, 9].map(n => n + suit)).concat([1, 2, 3, 4, 5, 6, 7].map(n => n + "z"));
  const FLOWERS = ["1r", "2r", "3r", "4r", "1b", "2b", "3b", "4b"], NAMES = [...TILES, ...FLOWERS];                // red are the seasons, and black the plants
  const SIDE = 640, WIDE = 48, HIGH = 64;                            // the longest side of what's searched, and one tile
  const BEST = 38;                                                   // how wide tiles are when they're found most easily

  /* vision.bin: the length of a description, the description, and then each layer's scales (float32), biases (float32) and weights (int8). */
  function load(buffer) {
    const size = new DataView(buffer).getUint32(0, true), layout = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, 4, size)));
    let at = 4 + size;
    const floats = n => { const found = new Float32Array(buffer.slice(at, at + 4 * n)); at += 4 * n; return found; };
    const read = layers => layers.map(layer => {
      if (layer.kind === "pool") return layer;
      const each = layer.kind === "conv" ? layer.from * layer.size ** 2 : layer.from, scales = floats(layer.to), bias = floats(layer.to);
      const small = new Int8Array(buffer, at, each * layer.to), weights = Float32Array.from(small, (w, i) => w * scales[Math.floor(i / each)]);
      at += small.length;
      return {...layer, bias, weights};
    });
    return {find: read(layout.find), name: read(layout.name)};
  }

  /* `x`: {c, h, w, data}, one channel after another. */
  function conv(x, {from, to, size, stride, spread, relu, bias, weights}) {
    const reach = spread * (size >> 1), w = Math.ceil(x.w / stride), h = Math.ceil(x.h / stride), data = new Float32Array(to * h * w);
    const wide = x.w + 2 * reach, padded = new Float32Array(from * x.h * wide);
    for (let c = 0; c < from; c++) for (let y = 0; y < x.h; y++) {
      const start = (c * x.h + y) * x.w;
      padded.set(x.data.subarray(start, start + x.w), (c * x.h + y) * wide + reach);
    }
    for (let o = 0; o < to; o++) for (let y = 0; y < h; y++) {
      const out = data.subarray((o * h + y) * w, (o * h + y + 1) * w).fill(bias[o]);
      for (let c = 0; c < from; c++) for (let k = 0; k < size; k++) {
        const row = y * stride + (k - (size >> 1)) * spread;
        if (row < 0 || row >= x.h) continue;
        let a = (c * x.h + row) * wide, i = ((o * from + c) * size + k) * size;
        if (size === 1) { const v = weights[i]; for (let n = 0; n < w; n++) out[n] += v * padded[a + n]; continue; }
        const p = weights[i], q = weights[i + 1], r = weights[i + 2], two = 2 * spread;
        for (let n = 0; n < w; n++, a += stride) out[n] += p * padded[a] + q * padded[a + spread] + r * padded[a + two];
      }
      if (relu) for (let n = 0; n < w; n++) if (out[n] < 0) out[n] = 0;
    }
    return {c: to, h, w, data};
  }
  function pool(x) {
    const h = x.h >> 1, w = x.w >> 1, data = new Float32Array(x.c * h * w);
    for (let c = 0, o = 0; c < x.c; c++) for (let j = 0; j < h; j++) for (let i = 0; i < w; i++, o++) {
      const a = (c * x.h + 2 * j) * x.w + 2 * i, b = a + x.w;
      data[o] = Math.max(x.data[a], x.data[a + 1], x.data[b], x.data[b + 1]);
    }
    return {c: x.c, h, w, data};
  }
  function dense(x, {from, to, bias, weights}) {
    const data = Float32Array.from(bias);
    for (let o = 0; o < to; o++) for (let i = 0; i < from; i++) data[o] += weights[o * from + i] * x.data[i];
    return {c: to, h: 1, w: 1, data};
  }
  function run(layers, x) {                                          // first evens out the light
    let sum = 0, squares = 0;
    for (const v of x.data) { sum += v; squares += v * v; }
    const n = x.data.length, mean = sum / n, spread = Math.sqrt(Math.max(0, squares - n * mean * mean) / (n - 1)) + .05;
    x = {...x, data: x.data.map(v => (v - mean) / spread)};
    for (const layer of layers) x = {conv, pool, dense}[layer.kind](x, layer);
    return x;
  }

  /* A part of a photo ({width, height, data}, as from a canvas) at another size. Each new pixel averages the old ones that it covers. */
  function resize(photo, {left, top, width, height}, scale) {
    const sw = Math.max(1, Math.round(width / scale)), sh = Math.max(1, Math.round(height / scale));
    const w = Math.ceil(sw / 8) * 8, h = Math.ceil(sh / 8) * 8, data = new Float32Array(3 * h * w), {floor, min, max} = Math;
    for (let y = 0; y < sh; y++) {
      const y0 = min(photo.height - 1, floor(top + y * scale)), y1 = max(y0 + 1, min(photo.height, floor(top + (y + 1) * scale)));
      for (let x = 0; x < sw; x++) {
        const x0 = min(photo.width - 1, floor(left + x * scale)), x1 = max(x0 + 1, min(photo.width, floor(left + (x + 1) * scale)));
        let r = 0, g = 0, b = 0;
        for (let j = y0; j < y1; j++) for (let i = x0, a = 4 * (j * photo.width + x0); i < x1; i++, a += 4) {
          r += photo.data[a]; g += photo.data[a + 1]; b += photo.data[a + 2];
        }
        const n = 255 * (y1 - y0) * (x1 - x0), o = y * w + x;
        data[o] = r / n; data[o + h * w] = g / n; data[o + 2 * h * w] = b / n;
      }
    }
    return {c: 3, h, w, data};
  }

  const LEAST = .25;                                                 // how sure it has to be that there's a tile
  function peaks({h, w, data}, scale) {
    const n = h * w, found = [], sure = i => 1 / (1 + Math.exp(-data[i]));
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const i = y * w + x;
      if (sure(i) < LEAST) continue;
      let top = true;
      for (let v = Math.max(0, y - 1); v <= Math.min(h - 1, y + 1); v++) for (let u = Math.max(0, x - 1); u <= Math.min(w - 1, x + 1); u++) if (data[v * w + u] > data[i]) top = false;
      if (top) found.push({x: (x + .5 + data[i + n]) * 8 * scale, y: (y + .5 + data[i + 2 * n]) * 8 * scale, w: Math.exp(data[i + 3 * n]) * 32 * scale,
                           h: Math.exp(data[i + 4 * n]) * 32 * scale, tilt: data[i + 5 * n], found: sure(i)});
    }
    const kept = [];
    for (const b of found.sort((p, q) => q.found - p.found))
      if (kept.every(k => Math.hypot(k.x - b.x, k.y - b.y) > .65 * Math.min(k.w, b.w))) kept.push(b);
    return kept.slice(0, 60);
  }

  /* One tile, upright. */
  function cut(photo, {x, y, w, h, tilt}) {
    const cos = Math.cos(tilt), sin = Math.sin(tilt), data = new Float32Array(3 * HIGH * WIDE), k = Math.max(1, Math.min(4, Math.round(w / WIDE)));
    const within = (v, most) => Math.max(0, Math.min(most, v));
    for (let j = 0; j < HIGH * k; j++) for (let i = 0; i < WIDE * k; i++) {
      const u = ((i + .5) / (WIDE * k) - .5) * w, v = ((j + .5) / (HIGH * k) - .5) * h;
      const px = within(x + u * cos - v * sin - .5, photo.width - 1), py = within(y + u * sin + v * cos - .5, photo.height - 1);
      const x0 = Math.floor(px), y0 = Math.floor(py), x1 = Math.min(x0 + 1, photo.width - 1), y1 = Math.min(y0 + 1, photo.height - 1), fx = px - x0, fy = py - y0;
      const a = 4 * (y0 * photo.width + x0), b = 4 * (y0 * photo.width + x1), c = 4 * (y1 * photo.width + x0), d = 4 * (y1 * photo.width + x1);
      const o = Math.floor(j / k) * WIDE + Math.floor(i / k);
      for (let q = 0; q < 3; q++)
        data[o + q * HIGH * WIDE] += ((photo.data[a + q] * (1 - fx) + photo.data[b + q] * fx) * (1 - fy) + (photo.data[c + q] * (1 - fx) + photo.data[d + q] * fx) * fy) / 255 / k / k;
    }
    return {c: 3, h: HIGH, w: WIDE, data};
  }

  const middle = numbers => [...numbers].sort((a, b) => a - b)[numbers.length >> 1];

  const isFlower = t => FLOWERS.includes(t.tile);
  const clearly = t => t.tile && t.sure > .5;
  const worth = tiles => tiles.reduce((sum, t) => sum + (clearly(t) ? t.sure * t.found : 0), 0);

  /* Where the tiles are. The first looks only show how big they are, and where: `best` is what they found. */
  function glance(model, photo) {
    const look = (area, scale) => peaks(run(model.find, resize(photo, area, scale)), scale).map(b => ({...b, x: b.x + area.left, y: b.y + area.top}));
    const all = {left: 0, top: 0, width: photo.width, height: photo.height}, longest = Math.max(photo.width, photo.height);
    let best = [], seen = 0;                                         // how many things look like tiles, whichever way up
    for (const side of [SIDE, 320, 176]) {
      const found = look(all, longest / side).map(place => name(model, photo, place));
      seen = Math.max(seen, found.length);
      if (worth(found) > worth(best)) best = found;                  // half a tile can't be read
    }
    return {best, look, seen};
  }
  function find(photo, {best, look}) {
    if (!best.length) return best;
    const clear = best.filter(clearly), w = middle(clear.map(b => b.w)), h = middle(clear.map(b => b.h)), near = best.filter(b => b.w > .6 * w && b.w < 1.7 * w);
    const left = Math.max(0, Math.min(...near.map(b => b.x)) - 2.5 * w), top = Math.max(0, Math.min(...near.map(b => b.y)) - 1.5 * h);
    const width = Math.min(photo.width, Math.max(...near.map(b => b.x)) + 2.5 * w) - left, height = Math.min(photo.height, Math.max(...near.map(b => b.y)) + 1.5 * h) - top;
    const again = look({left, top, width, height}, Math.max(w / BEST, Math.max(width, height) / 900));
    return again.length >= .7 * best.length ? again : best;
  }

  /* Rows from top to bottom, each from left to right. */
  function rows(tiles) {
    const found = [];
    for (const t of [...tiles].sort((a, b) => a.x - b.x)) {          // each tile follows one to its left that it's level with
      const row = found.find(r => { const last = r.at(-1); return Math.abs(t.y - last.y - (t.x - last.x) * Math.tan((last.tilt + t.tilt) / 2)) < .5 * last.h; });
      if (row) row.push(t); else found.push([t]);
    }
    return found.sort((a, b) => a[0].y - b[0].y);
  }

  function name(model, photo, place) {
    const scores = run(model.name, cut(photo, place)).data, most = Math.max(...scores), best = scores.indexOf(most);
    return {...place, tile: NAMES[best] || null, sure: 1 / scores.reduce((sum, v) => sum + Math.exp(v - most), 0)};
  }

  /* Tiles that touch, side by side or one row under another. */
  const apart = (a, b) => {                                          // how many tiles would fit between two
    const tilt = (a.tilt + b.tilt) / 2, x = b.x - a.x, y = b.y - a.y, cos = Math.cos(tilt), sin = Math.sin(tilt);
    return Math.max(Math.abs(x * cos + y * sin) / ((a.w + b.w) / 2), Math.abs(y * cos - x * sin) / ((a.h + b.h) / 2)) - 1;
  };
  function blocks(tiles) {
    const found = [];
    for (const t of tiles) {
      const near = found.filter(block => block.some(b => apart(b, t) < .4));
      for (const block of near) found.splice(found.indexOf(block), 1);
      found.push([t, ...near.flat()]);
    }
    return found;
  }

  /* The tiles of the hand, without the wall and what's been discarded: the largest block, and those near it until there are enough. */
  function together(tiles) {
    const others = blocks(tiles).filter(block => block.some(clearly)).sort((a, b) => worth(a) - worth(b)), hand = others.pop() || [];
    const jokers = hand.filter(t => !t.tile || isFlower(t)).length;  // flowers beside its tiles, which may be the jokers
    const enough = () => {                                           // 14, and one more for each kong
      const count = {};
      for (const {tile} of hand) if (tile && !FLOWERS.includes(tile)) count[tile] = (count[tile] || 0) + 1;
      return Object.values(count).reduce((sum, n) => sum + Math.min(n, 3), jokers) >= 14;
    };
    while (others.length && !enough()) {
      const far = others.map(block => Math.min(...block.flatMap(a => hand.map(b => apart(a, b))))), least = Math.min(...far);
      if (least > 2.5) break;
      hand.push(...others.splice(far.indexOf(least), 1)[0]);
    }
    for (const block of others) if (block.every(t => clearly(t) && isFlower(t)) && block.some(a => hand.some(b => apart(a, b) < 2.5))) hand.push(...block);                      // laid out beside it
    return hand;
  }

  /* The photo with its left side at the top, and a place in it as it was before. */
  function turned({width, height, data}) {
    const from = new Uint32Array(data.buffer.slice(data.byteOffset, data.byteOffset + 4 * width * height)), to = new Uint32Array(from.length);
    for (let y = 0; y < height; y++) for (let x = 0; x < width; x++) to[x * height + height - 1 - y] = from[y * width + x];
    return {width: height, height: width, data: new Uint8ClampedArray(to.buffer)};
  }
  const back = (t, {height}) => ({...t, x: t.y, y: height - t.x, tilt: t.tilt - Math.PI / 2, turn: (t.turn || 0) + 1});

  /* Every tile of the hand in the photo: where it is, what it is (null: something else), how sure that is, up to 1,
     and how many quarters the photo had to be turned to read it. */
  function read(model, photo) {
    let best = glance(model, photo), sides = [photo], turns = 0;
    const clear = best.best.filter(t => t.tile && t.sure > .6).length;
    if (best.seen && clear < 10 && (clear < 5 || clear < .6 * best.best.length)) for (let k = 1; k < 4; k++) {                 // from the side, or upside down?
      sides.push(turned(sides[k - 1]));
      const other = glance(model, sides[k]);
      if (worth(other.best) > 1.3 * worth(best.best)) { best = other; turns = k; }
    }
    let tiles = upright(model, sides[turns], best);
    for (let k = turns; k > 0; k--) tiles = tiles.map(t => back(t, sides[k - 1]));
    return tiles;
  }
  function upright(model, photo, best) {
    const tiles = find(photo, best).map(place => name(model, photo, place));
    for (const row of rows(tiles)) for (let i = 1; i < row.length; i++) {                    // a hole in a row may be a tile that was missed
      const [a, b] = [row[i - 1], row[i]], step = (a.w + b.w) / 2 * 1.03, holes = Math.round((b.x - a.x) / step) - 1;
      if (holes < 1 || holes > 3) continue;
      for (let k = 1; k <= holes; k++) {
        const place = {found: 0};
        for (const key of ["x", "y", "w", "h", "tilt"]) place[key] = a[key] + (b[key] - a[key]) * k / (holes + 1);
        const tile = name(model, photo, place);
        if (clearly(tile)) tiles.push(tile);
      }
    }
    return together(tiles);
  }

  function meld(group) {
    const all = group.map(t => TILES.indexOf(t.tile)).sort((a, b) => a - b), [first] = all;
    if (all.every(i => i === first)) return group.length === 3 ? "triplet" : group.length === 4 ? "kong" : null;
    return group.length === 3 && first < 27 && first % 9 < 7 && all[1] === first + 1 && all[2] === first + 2 ? "sequence" : null;
  }

  /* What the tile picker needs. Tiles that lie apart are an open set, or the winning tile if there's just one. When a whole
     hand lies in rows that touch, nobody can see which sets were open, so only kongs are. */
  function arrange(tiles) {
    const level = tiles.map(t => { let {x, y, tilt} = t; for (let k = t.turn || 0; k > 0; k--) [x, y, tilt] = [-y, x, tilt + Math.PI / 2]; return {...t, x, y, tilt}; });
    const known = level.filter(t => t.tile && !isFlower(t)), wide = middle(known.map(t => t.w));
    const groups = rows(known).flatMap(row => {
      const found = [[row[0]]];
      for (let i = 1; i < row.length; i++) (row[i].x - row[i - 1].x > 1.45 * wide ? found.push([row[i]]) : found.at(-1).push(row[i]));
      return found;
    });
    const main = groups.reduce((a, b) => b.length > a.length ? b : a, []), melds = [], hand = [];
    const block = blocks(known).find(b => b.includes(main[0])) || [];
    let win = null;
    for (const group of groups) {
      const kind = (group !== main || (group.length === 4 && groups.length > 1)) && meld(group), loose = !block.includes(group[0]);
      if (kind && (loose || kind === "kong")) melds.push({kind, tile: TILES[Math.min(...group.map(t => TILES.indexOf(t.tile)))], open: true});
      else hand.push(...group.map(t => t.tile));
      if (loose && group.length === 1) win = group[0].tile;
    }
    return {hand, melds, flowers: level.filter(isFlower).map(t => t.tile), win: win || hand.at(-1), unsure: [...new Set(level.filter(t => t.tile && t.sure < .6).map(t => t.tile))],
            unread: tiles.filter(t => !t.tile).length};
  }
  return {load, run, resize, read, together, arrange};
})();
if (typeof module !== "undefined") module.exports = Vision;
else if (typeof WorkerGlobalScope !== "undefined") {
  let model = null;
  self.onmessage = async ({data}) => {
    try {
      model ||= Vision.load(await (await fetch(data.model)).arrayBuffer());
      const tiles = Vision.read(model, data.photo);
      self.postMessage({tiles, ...Vision.arrange(tiles)});
    } catch (error) { self.postMessage({error: String(error)}); }
  };
}
