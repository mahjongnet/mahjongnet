/* A small map of tiles from OpenStreetMap, or another server with the same kind of addresses: see `map_tiles` in config.py.
   Only the tiles that can be seen are asked for, and they're told which site asks, as OpenStreetMap wants it. */
"use strict";
(() => {
  const TILE = 256, LEAST = 1, MOST = 18, PAIR = /(-?\d{1,2}\.\d+)\s*[,/]\s*(-?\d{1,3}\.\d+)/;
  const svg = "http://www.w3.org/2000/svg";
  // Where things are as parts of the whole map, from 0 to 1.
  const flat = ([lat, lon]) => { const s = Math.sin(Math.max(-85, Math.min(85, lat)) * Math.PI / 180); return [(lon + 180) / 360, .5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)]; };
  const round = ([x, y]) => [Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) * 180 / Math.PI, x * 360 - 180];
  function read(text) {
    const found = PAIR.exec(text || ""), at = found && [Number(found[1]), Number(found[2])];
    return at && Math.abs(at[0]) <= 85 && Math.abs(at[1]) <= 180 ? at : null;
  }

  function start(box) {
    box.hidden = false;
    const view = box.querySelector(".view"), field = document.querySelector("[data-at]"), layer = document.createElement("div"), tiles = new Map();
    layer.className = "tiles";
    view.prepend(layer);
    let [x, y] = [.5, .5], zoom = 2, drawn = 0;
    const pins = JSON.parse(box.dataset.pins).map(pin => ({...pin, at: flat([pin.lat, pin.lon]), el: mark(pin)}));

    function mark(pin) {
      const {name, path} = pin;
      const el = document.createElement(path ? "a" : "span"), icon = document.createElementNS(svg, "svg"), shape = document.createElementNS(svg, "path"), hole = document.createElementNS(svg, "circle"), label = document.createElement("span");
      el.className = "pin";
      icon.setAttribute("viewBox", "0 0 24 32");
      shape.setAttribute("d", "M12 31S1.5 18.5 1.5 11.5a10.5 10.5 0 0 1 21 0C22.5 18.5 12 31 12 31z");
      for (const [key, value] of Object.entries({cx: 12, cy: 11.5, r: 4})) hole.setAttribute(key, value);
      icon.append(shape, hole);
      label.textContent = name || "";
      el.append(icon);
      if (name) el.append(label);
      if (path) {                                          // the first tap says which one it is, the second goes there
        el.href = path;
        el.draggable = false;
        el.addEventListener("focus", () => { if (el.matches(":focus-visible")) { [x, y] = flat([pin.lat, pin.lon]); soon(); } });
        const open = () => { for (const one of view.querySelectorAll(".pin")) one.classList.toggle("open", one === el); };
        el.addEventListener("pointerenter", event => { if (event.pointerType === "mouse") open(); });
        el.addEventListener("click", event => { if (!el.classList.contains("open")) { event.preventDefault(); open(); } });
      }
      view.append(el);
      return el;
    }

    function draw() {
      drawn = 0;
      const wide = view.clientWidth, high = view.clientHeight, z = Math.min(MOST, Math.max(0, Math.round(zoom))), n = 2 ** z, size = TILE * 2 ** (zoom - z), all = n * size;
      if (!wide) return;
      const edge = Math.min(.5, high / 2 / all);
      x -= Math.floor(x);
      y = Math.max(edge, Math.min(1 - edge, y));
      const left = x * all - wide / 2, top = y * all - high / 2, seen = new Set();
      for (let i = Math.floor(left / size); i * size < left + wide; i++)
        for (let j = Math.max(0, Math.floor(top / size)); j < n && j * size < top + high; j++) {
          const key = `${z}/${i}/${j}`;
          let img = tiles.get(key);
          seen.add(key);
          if (!img) {
            img = new Image();
            img.alt = "";
            img.draggable = false;
            img.referrerPolicy = "origin";
            img.onerror = () => { img.hidden = true; };
            img.src = box.dataset.tiles.replace("{z}", z).replace("{x}", ((i % n) + n) % n).replace("{y}", j);
            tiles.set(key, img);
            layer.append(img);
          }
          const from = Math.round(i * size - left), above = Math.round(j * size - top);
          img.style.left = `${from}px`; img.style.top = `${above}px`;
          img.style.width = `${Math.round((i + 1) * size - left) - from}px`; img.style.height = `${Math.round((j + 1) * size - top) - above}px`;
        }
      for (const [key, img] of tiles) if (!seen.has(key)) { img.src = ""; img.remove(); tiles.delete(key); }
      for (const {at, el} of pins) {
        const away = (at[0] - x + 1.5) % 1 - .5;             // the shorter way around the world
        el.style.left = `${away * all + wide / 2}px`; el.style.top = `${at[1] * all - top}px`;
      }
      box.querySelector("[data-in]").disabled = zoom >= MOST;
      box.querySelector("[data-out]").disabled = zoom <= LEAST;
    }
    const soon = () => { drawn ||= requestAnimationFrame(draw); };

    /** What's at (px, py) of the view stays there. */
    function scale(to, px = view.clientWidth / 2, py = view.clientHeight / 2) {
      to = Math.max(LEAST, Math.min(MOST, to));
      const by = 1 / (TILE * 2 ** zoom) - 1 / (TILE * 2 ** to);
      x += (px - view.clientWidth / 2) * by; y += (py - view.clientHeight / 2) * by;
      zoom = to;
      soon();
    }
    function show(points) {
      const xs = points.map(p => p[0]), ys = points.map(p => p[1]), [w, e, n, s] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
      [x, y] = [(w + e) / 2, (n + s) / 2];
      zoom = Math.max(LEAST, Math.min(16, Math.floor(Math.log2(Math.min((view.clientWidth - 60) / (e - w || 1e-9), (view.clientHeight - 90) / (s - n || 1e-9)) / TILE))));
      soon();
    }

    function put(at) {                                       // in the form of a venue
      for (const pin of pins.splice(0)) pin.el.remove();
      if (at) pins.push({at, el: mark({})});
      soon();
    }
    function write(at) {
      field.value = round(at).map(n => n.toFixed(5)).join(", ");
      put(at);
    }

    const fingers = new Map();
    let still = null;                                        // where a tap began, until it's a drag
    const place = event => { const r = view.getBoundingClientRect(); return [event.clientX - r.left - view.clientLeft, event.clientY - r.top - view.clientTop]; };
    view.addEventListener("pointerdown", event => {
      if (event.target.closest(".pin, .credit, button") || event.button) return;
      fingers.set(event.pointerId, place(event));
      still = fingers.size === 1 ? place(event) : null;
      view.setPointerCapture(event.pointerId);
    });
    view.addEventListener("pointermove", event => {
      const before = fingers.get(event.pointerId), now = place(event);
      if (!before) return;
      if (still && Math.hypot(now[0] - still[0], now[1] - still[1]) < 6) return;
      still = null;
      const other = [...fingers].find(([id]) => id !== event.pointerId)?.[1], all = TILE * 2 ** zoom, part = other ? 2 : 1;
      x -= (now[0] - before[0]) / part / all; y -= (now[1] - before[1]) / part / all;
      if (other) {
        const was = Math.hypot(before[0] - other[0], before[1] - other[1]), is = Math.hypot(now[0] - other[0], now[1] - other[1]);
        if (was > 0 && is > 0) scale(zoom + Math.log2(is / was), (now[0] + other[0]) / 2, (now[1] + other[1]) / 2);
      }
      fingers.set(event.pointerId, now);
      soon();
    });
    for (const kind of ["pointerup", "pointercancel"]) view.addEventListener(kind, event => {
      if (!fingers.delete(event.pointerId) || kind !== "pointerup" || !still) return;
      const all = TILE * 2 ** zoom, [px, py] = place(event), to = x + (px - view.clientWidth / 2) / all;
      still = null;
      if (field) write([to - Math.floor(to), y + (py - view.clientHeight / 2) / all]);
      else for (const pin of view.querySelectorAll(".pin.open")) pin.classList.remove("open");
    });
    view.addEventListener("wheel", event => { if (event.ctrlKey) { event.preventDefault(); scale(zoom - Math.max(-1, Math.min(1, event.deltaY / 100)), ...place(event)); } }, {passive: false});
    view.addEventListener("keydown", event => {
      const step = 80 / (TILE * 2 ** zoom), move = {ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step]}[event.key];
      if (event.target !== view || event.ctrlKey || event.metaKey || event.altKey) return;
      if (move) { x += move[0]; y += move[1]; soon(); }
      else if (event.key === "+" || event.key === "=") scale(zoom + 1);
      else if (event.key === "-") scale(zoom - 1);
      else if (event.key === "Enter" && field) write([x, y]);
      else return;
      event.preventDefault();
    });
    box.querySelector("[data-in]").addEventListener("click", () => scale(Math.floor(zoom) + 1));
    box.querySelector("[data-out]").addEventListener("click", () => scale(Math.ceil(zoom) - 1));
    new ResizeObserver(soon).observe(view);

    if (field) {
      const follow = () => { const at = read(field.value); if (at) { write(flat(at)); show([flat(at)]); } else put(null); };
      field.addEventListener("change", follow);
      follow();
      const here = box.querySelector("[data-here]"), failed = box.querySelector("[data-failed]");
      here.hidden = !navigator.geolocation;
      here.addEventListener("click", () => {
        here.disabled = true;
        failed.hidden = true;
        navigator.geolocation.getCurrentPosition(({coords}) => { const at = flat([coords.latitude, coords.longitude]); here.disabled = false; write(at); show([at]); },
          () => { here.disabled = false; failed.hidden = false; }, {enableHighAccuracy: true, timeout: 15000});
      });
      if (pins.length) return;
    }
    const near = pins.filter(pin => pin.near), start = box.dataset.start && JSON.parse(box.dataset.start);
    if (pins.length) show((near.length ? near : pins).map(pin => pin.at));
    else if (start) { [x, y] = flat(start); zoom = start[2]; soon(); }
    else { x = .5 - new Date().getTimezoneOffset() / 1440; soon(); }                  // the part of the world where it's the same time
  }
  for (const box of document.querySelectorAll("[data-pins]")) start(box);
})();
