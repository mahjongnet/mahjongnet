"use strict";
/* Draws a game's results as a picture, to share it or keep it. What's in it comes from web/sharing.py. */
document.addEventListener("DOMContentLoaded", () => {
  const box = document.getElementById("share"), W = 1080, EDGE = 72, GREEN = "#0b6b4f", INK = "#1a2320", FAINT = "#55635d", RULE = "#d5dcd6";
  const MEDALS = {1: ["#e0b23c", INK], 2: ["#b4bfc4", INK], 3: ["#b9753f", "#ffffff"]};
  let file = null;
  if (!box) return;
  const part = name => box.querySelector(`[data-${name}]`);

  function image(address) {
    return new Promise(done => {
      const found = new Image();
      found.onload = () => done(found);
      found.onerror = () => done(null);                               // it's only decoration
      found.src = address;
    });
  }
  async function draw(what) {
    const canvas = document.createElement("canvas"), pen = canvas.getContext("2d"), logo = what.logo && await image(what.logo);
    const H = what.rows.length > 5 ? 1350 : 1080;
    canvas.width = W; canvas.height = H;
    /* A line of text, as much of it as fits into `width`. */
    function write(text, x, y, size, {color = INK, bold = false, width = W - 2 * EDGE, align = "left"} = {}) {
      pen.font = `${bold ? 700 : 400} ${size}px system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`;
      pen.fillStyle = color;
      pen.textAlign = align;
      const letters = [...text];
      while (letters.length > 1 && pen.measureText(letters.length < [...text].length ? `${letters.join("")}…` : text).width > width) letters.pop();
      const shown = letters.length < [...text].length ? `${letters.join("").trimEnd()}…` : text;
      pen.fillText(shown, x, y);
      return pen.measureText(shown).width;
    }
    pen.fillStyle = "#f3f5f1"; pen.fillRect(0, 0, W, H);
    pen.fillStyle = GREEN; pen.fillRect(0, 0, W, 300);
    const room = W - 2 * EDGE - (logo ? 190 : 0);
    write(what.title, EDGE, what.about.length > 1 ? 130 : 150, 68, {color: "#ffffff", bold: true, width: room});
    what.about.forEach((line, i) => write(line, EDGE, (what.about.length > 1 ? 190 : 215) + i * 50, 34, {color: "#d9ebe4", width: room}));
    if (logo) {
      const side = 150, x = W - EDGE - side, scale = Math.min(side / logo.width, side / logo.height) * .9;
      pen.fillStyle = "#ffffff"; pen.beginPath(); pen.roundRect(x, 75, side, side, 24); pen.fill();
      pen.drawImage(logo, x + (side - logo.width * scale) / 2, 75 + (side - logo.height * scale) / 2, logo.width * scale, logo.height * scale);
    }
    write(what.headline, EDGE, 385, 46, {bold: true});
    const top = 420, high = Math.min(130, (H - 115 - top) / (what.rows.length + (what.more ? .7 : 0))), size = Math.min(48, high * .5);
    what.rows.forEach(([rank, name, points], i) => {
      const y = top + i * high, middle = y + high / 2, [fill, ink] = MEDALS[rank] || ["#e6ede8", INK], radius = Math.min(38, high * .38);
      if (i) { pen.fillStyle = RULE; pen.fillRect(EDGE, y, W - 2 * EDGE, 2); }
      pen.fillStyle = fill; pen.beginPath(); pen.arc(EDGE + 40, middle, radius, 0, 2 * Math.PI); pen.fill();
      write(String(rank), EDGE + 40, middle + radius * .36, radius, {color: ink, bold: true, align: "center", width: 80});
      const wide = write(points, W - EDGE, middle + size * .35, size, {bold: true, align: "right", width: 400});
      write(name, EDGE + 110, middle + size * .35, size, {bold: rank === 1, width: W - 2 * EDGE - 110 - wide - 40});
    });
    if (what.more) write(what.more, EDGE + 110, top + what.rows.length * high + 45, 32, {color: FAINT});
    write(`${what.site} · ${what.address}`, W / 2, H - 45, 32, {color: FAINT, align: "center"});
    return canvas;
  }

  part("make").addEventListener("click", async () => {
    const what = JSON.parse(document.querySelector("[data-picture]").dataset.picture), canvas = await draw(what);
    const blob = await new Promise(done => canvas.toBlob(done, "image/png"));
    const name = `${what.title} ${what.headline}`.normalize("NFD").replace(/[^A-Za-z0-9]+/g, "-").replace(/^-+|-+$/g, "").toLowerCase() || "mahjong";
    file = new File([blob], `${name}.png`, {type: "image/png"});
    const shown = part("shown"), save = part("save");
    shown.src = canvas.toDataURL("image/png");
    shown.alt = [what.title, what.headline, ...what.rows.map(row => row.join(" "))].join(", ");
    if (save.href.startsWith("blob:")) URL.revokeObjectURL(save.href);
    save.href = URL.createObjectURL(file);
    save.download = file.name;
    part("send").hidden = !navigator.canShare?.({files: [file]});
    part("ready").hidden = false;
    part("make").hidden = true;
  });
  part("send").addEventListener("click", () => navigator.share({files: [file]}).catch(() => {}));             // they changed their mind
});
