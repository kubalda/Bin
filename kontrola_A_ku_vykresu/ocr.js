// OCR čísel pozemků z výkresu, kde je text převedený na křivky (např. tisk do PDF z CADu).
// Postup: vykreslit stránku -> nechat jen černou barvu -> najít malé souvislé útvary (znaky)
// -> seskupit je do popisků -> u každého popisku zjistit natočení, srovnat ho vodorovně
// -> všechny popisky poskládat pod sebe do jednoho obrázku a přečíst Tesseractem.
// Vystavuje window.DrawingOCR.
(function () {
  const TESSERACT = 'https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js';

  function loadScript(url) {
    return new Promise((res, rej) => {
      if (document.querySelector(`script[src="${url}"]`) && window.Tesseract) return res();
      const s = document.createElement('script'); s.src = url; s.onload = res;
      s.onerror = () => rej(new Error('Nepodařilo se načíst OCR knihovnu')); document.head.appendChild(s);
    });
  }

  // Černá maska: tmavé a nebarevné pixely.
  function blackMask(img) {
    const { data, width, height } = img;
    const m = new Uint8Array(width * height);
    for (let i = 0, p = 0; p < m.length; i += 4, p++) {
      const r = data[i], g = data[i + 1], b = data[i + 2], a = data[i + 3];
      if (a < 128) continue;
      const mx = Math.max(r, g, b), mn = Math.min(r, g, b);
      if (mx < 190 && mx - mn < 50) m[p] = 1;
    }
    return m;
  }

  // Rozšíření masky o 1 px – spojí tenké tahy CAD písma, které se při vykreslení rozpadají.
  function dilate(m, w, h) {
    const o = new Uint8Array(m.length);
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      if (!m[y * w + x]) continue;
      for (let dy = -1; dy <= 1; dy++) { const yy = y + dy; if (yy < 0 || yy >= h) continue;
        for (let dx = -1; dx <= 1; dx++) { const xx = x + dx; if (xx >= 0 && xx < w) o[yy * w + xx] = 1; } }
    }
    return o;
  }

  // Souvislé oblasti (8-sousedství).
  function components(mask, w, h) {
    const lab = new Int32Array(w * h);
    const stack = new Int32Array(w * h);
    const comps = [];
    let id = 0;
    for (let start = 0; start < mask.length; start++) {
      if (!mask[start] || lab[start]) continue;
      id++;
      let sp = 0; stack[sp++] = start; lab[start] = id;
      let x0 = w, y0 = h, x1 = 0, y1 = 0, n = 0;
      while (sp) {
        const p = stack[--sp], x = p % w, y = (p - x) / w;
        n++;
        if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y;
        for (let dy = -1; dy <= 1; dy++) {
          const yy = y + dy; if (yy < 0 || yy >= h) continue;
          for (let dx = -1; dx <= 1; dx++) {
            const xx = x + dx; if (xx < 0 || xx >= w) continue;
            const q = yy * w + xx;
            if (mask[q] && !lab[q]) { lab[q] = id; stack[sp++] = q; }
          }
        }
      }
      comps.push({ id, x0, y0, x1, y1, n, cx: (x0 + x1) / 2, cy: (y0 + y1) / 2 });
    }
    return { lab, comps };
  }

  // Seskupení znaků do popisků (union-find podle vzdálenosti obdélníků).
  function cluster(chars, gapFactor) {
    const parent = chars.map((_, i) => i);
    const find = i => (parent[i] === i ? i : (parent[i] = find(parent[i])));
    const cell = 64, grid = new Map();
    chars.forEach((c, i) => {
      const k = Math.floor(c.cx / cell) + ',' + Math.floor(c.cy / cell);
      (grid.get(k) || grid.set(k, []).get(k)).push(i);
    });
    chars.forEach((a, i) => {
      const gx = Math.floor(a.cx / cell), gy = Math.floor(a.cy / cell);
      for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
        for (const j of grid.get(gx + dx + ',' + (gy + dy)) || []) {
          if (j <= i) continue;
          const b = chars[j];
          const gap = Math.max(0, Math.max(a.x0, b.x0) - Math.min(a.x1, b.x1), Math.max(a.y0, b.y0) - Math.min(a.y1, b.y1));
          const size = Math.max(a.x1 - a.x0, a.y1 - a.y0, b.x1 - b.x0, b.y1 - b.y0);
          if (gap <= size * gapFactor) parent[find(i)] = find(j);
        }
      }
    });
    const groups = new Map();
    chars.forEach((c, i) => { const r = find(i); (groups.get(r) || groups.set(r, []).get(r)).push(c); });
    return [...groups.values()];
  }

  // Úhel řádku textu z poloh znaků (hlavní osa).
  function lineAngle(g) {
    if (g.length < 2) return 0;
    let mx = 0, my = 0; g.forEach(c => { mx += c.cx; my += c.cy; }); mx /= g.length; my /= g.length;
    let sxx = 0, syy = 0, sxy = 0;
    g.forEach(c => { const dx = c.cx - mx, dy = c.cy - my; sxx += dx * dx; syy += dy * dy; sxy += dx * dy; });
    return 0.5 * Math.atan2(2 * sxy, sxx - syy);
  }

  // Vykreslí znaky jednoho popisku do malého plátna, otočené do vodorovné polohy.
  function renderLabel(g, lab, w, angle, targetH) {
    const ids = new Set(g.map(c => c.id));
    const x0 = Math.min(...g.map(c => c.x0)), y0 = Math.min(...g.map(c => c.y0));
    const x1 = Math.max(...g.map(c => c.x1)), y1 = Math.max(...g.map(c => c.y1));
    const bw = x1 - x0 + 1, bh = y1 - y0 + 1;
    const src = document.createElement('canvas'); src.width = bw; src.height = bh;
    const sctx = src.getContext('2d'); const id = sctx.createImageData(bw, bh);
    for (let y = 0; y < bh; y++) for (let x = 0; x < bw; x++) {
      const on = ids.has(lab[(y0 + y) * w + x0 + x]);
      const o = (y * bw + x) * 4; const v = on ? 0 : 255;
      id.data[o] = id.data[o + 1] = id.data[o + 2] = v; id.data[o + 3] = 255;
    }
    sctx.putImageData(id, 0, 0);
    // Výška znaku kolmo na řádek ≈ průměrná velikost znaku.
    const charH = g.reduce((s, c) => s + Math.max(c.x1 - c.x0, c.y1 - c.y0), 0) / g.length || bh;
    const scale = targetH / Math.max(charH, 1);
    const cos = Math.abs(Math.cos(angle)), sin = Math.abs(Math.sin(angle));
    const ow = Math.ceil((bw * cos + bh * sin) * scale) + 20, oh = Math.ceil((bw * sin + bh * cos) * scale) + 20;
    const out = document.createElement('canvas'); out.width = ow; out.height = oh;
    const ctx = out.getContext('2d');
    ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, ow, oh);
    ctx.translate(ow / 2, oh / 2); ctx.rotate(-angle); ctx.scale(scale, scale);
    ctx.drawImage(src, -bw / 2, -bh / 2);
    return out;
  }

  const PARCEL = /^[1-9]\d{0,4}(\/[1-9]\d{0,3})?$/;

  // Každý popisek čteme zvlášť jako jeden řádek textu.
  async function recognizeEach(worker, canvases, onProgress = () => {}) {
    const results = [];
    for (let i = 0; i < canvases.length; i++) {
      if (i % 20 === 0) onProgress(`Čtu popisky: ${Math.round(100 * i / canvases.length)} %`);
      const { data } = await worker.recognize(canvases[i]);
      results.push({ text: data.text.replace(/\s+/g, ''), conf: data.confidence });
    }
    return results;
  }

  // Kolik dalších znaků podobné velikosti leží těsně kolem popisku (do 1,2 výšky znaku)?
  function isolated(g, chars, size) {
    const inG = new Set(g); const ch = Math.max(...g.map(size));
    const x0 = Math.min(...g.map(c => c.x0)), x1 = Math.max(...g.map(c => c.x1));
    const y0 = Math.min(...g.map(c => c.y0)), y1 = Math.max(...g.map(c => c.y1));
    const r = ch * 1.2;
    let n = 0;
    for (const c of chars) {
      if (inG.has(c) || c.x1 < x0 - r || c.x0 > x1 + r || c.y1 < y0 - r || c.y0 > y1 + r) continue;
      const s = size(c); if (s < ch * 0.55 || s > ch * 1.8) continue;
      if (++n >= 3) return false;
    }
    return true;
  }

  // CAD písmo kreslí "1" téměř jako "/". Vrátí možná čtení, kde se "1" a "/" zamění, a nechá jen platná čísla pozemků.
  function alternatives(text) {
    const pos = [...text].map((ch, i) => (ch === '1' || ch === '/' ? i : -1)).filter(i => i >= 0).slice(0, 8);
    const out = [];
    for (let mask = 0; mask < 1 << pos.length; mask++) {
      const a = [...text];
      let changes = 0;
      pos.forEach((p, k) => { if (mask & (1 << k)) { a[p] = a[p] === '1' ? '/' : '1'; changes++; } });
      const t = a.join('');
      if (PARCEL.test(t)) out.push({ t, changes });
    }
    return out.sort((x, y) => x.changes - y.changes).map(x => x.t);
  }

  // Hlavní funkce. imageData = vykreslená stránka. Vrací [{text, alts, conf, box:{x0,y0,x1,y1}}] v pixelech imageData.
  // pxPerPt = kolik pixelů obrázku připadá na 1 bod (1/72 palce) výkresu.
  async function findParcelLabels(imageData, { onProgress = () => {}, pxPerPt = 2.78 } = {}) {
    const { width: w, height: h } = imageData;
    const minChar = Math.round(2.5 * pxPerPt), maxChar = Math.round(34 * pxPerPt);
    onProgress('Hledám znaky ve výkresu…');
    const mask = dilate(blackMask(imageData), w, h);
    const { lab, comps } = components(mask, w, h);
    const size = c => Math.max(c.x1 - c.x0, c.y1 - c.y0) + 1;
    const chars = comps.filter(c => size(c) >= minChar && size(c) <= maxChar && c.n >= minChar * 1.5);
    const groups = cluster(chars, 0.35)
      // Odstranit tečky a drobné značky, které jsou výrazně menší než znaky popisku.
      .map(g => { const big = Math.max(...g.map(size)); return g.filter(c => size(c) >= big * 0.55); })
      .filter(g => {
        if (g.length < 2 || g.length > 8) return false;
        const x0 = Math.min(...g.map(c => c.x0)), x1 = Math.max(...g.map(c => c.x1));
        const y0 = Math.min(...g.map(c => c.y0)), y1 = Math.max(...g.map(c => c.y1));
        return Math.max(x1 - x0, y1 - y0) <= maxChar * 6;
      })
      // Popisek pozemku stojí samostatně; čísla uprostřed vět (poznámky, tabulky) mají kolem sebe další písmena.
      .filter(g => isolated(g, chars, size));
    onProgress(`Nalezeno ${groups.length} možných popisků, načítám OCR…`);
    await loadScript(TESSERACT);
    const worker = await window.Tesseract.createWorker('eng');
    await worker.setParameters({ tessedit_char_whitelist: '0123456789/', tessedit_pageseg_mode: '7' });

    // Každý popisek ve dvou orientacích (text může být i „vzhůru nohama“).
    const variants = [];
    const ROT = [0, Math.PI];
    groups.forEach(g => { const a = lineAngle(g); ROT.forEach(r => variants.push(renderLabel(g, lab, w, a + r, 40))); });
    onProgress(`Čtu ${groups.length} popisků…`);
    const res = await recognizeEach(worker, variants, onProgress);
    await worker.terminate();

    const out = [];
    groups.forEach((g, i) => {
      const cands = res.slice(ROT.length * i, ROT.length * (i + 1))
        .map(r => ({ ...r, alts: alternatives(r.text) }))
        .filter(r => r.alts.length && r.text.length >= 2 && r.conf >= 40)
        .sort((a, b) => b.conf - a.conf);
      if (!cands.length) return;
      const best = cands[0];
      const alts = [...new Set(cands.flatMap(c => c.alts))];
      const box = {
        x0: Math.min(...g.map(c => c.x0)), y0: Math.min(...g.map(c => c.y0)),
        x1: Math.max(...g.map(c => c.x1)), y1: Math.max(...g.map(c => c.y1)),
      };
      out.push({ text: alts[0], alts, raw: best.text, conf: Math.round(best.conf), box });
    });
    return out;
  }

  window.DrawingOCR = { findParcelLabels };
})();
