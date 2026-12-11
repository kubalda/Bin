// dwg2web – webová verze: převod běží celý v prohlížeči.
// DWG → DXF: LibreDWG zkompilovaná do WebAssembly (libredwg-web.js/.wasm).
// DXF → 3D:  stejný Python kód jako program pro Windows (trasa3d.py, dwg2web.py)
//            v Pyodide; ezdxf a zdrojáky jsou v pylib.json.
import createLibreDwg from './libredwg-web.js';

// Pyodide je přibalený ve složce pyodide/ – nic se nestahuje z cizích serverů
const PYODIDE = new URL('./pyodide/', import.meta.url).href;

// ---- stored ZIP (bez komprese) z textových souborů: knihovna Pythonu pro Pyodide ----
const CRC = new Uint32Array(256).map((_, n) => { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; return c >>> 0; });
const crc32 = (b) => { let c = 0xffffffff; for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 255] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
function storedZip(entries) {             // entries: [[name, Uint8Array]]
  const enc = new TextEncoder(), parts = [], central = [];
  let off = 0;
  for (const [name, data] of entries) {
    const nb = enc.encode(name), crc = crc32(data);
    const h = new DataView(new ArrayBuffer(30));
    h.setUint32(0, 0x04034b50, true); h.setUint16(4, 20, true); h.setUint16(6, 0x800, true);
    h.setUint32(14, crc, true); h.setUint32(18, data.length, true); h.setUint32(22, data.length, true); h.setUint16(26, nb.length, true);
    parts.push(h.buffer, nb, data);
    const c = new DataView(new ArrayBuffer(46));
    c.setUint32(0, 0x02014b50, true); c.setUint16(4, 20, true); c.setUint16(6, 20, true); c.setUint16(8, 0x800, true);
    c.setUint32(16, crc, true); c.setUint32(20, data.length, true); c.setUint32(24, data.length, true); c.setUint16(28, nb.length, true);
    c.setUint32(42, off, true);
    central.push(c.buffer, nb);
    off += 30 + nb.length + data.length;
  }
  const size = central.reduce((s, x) => s + x.byteLength, 0);
  const e = new DataView(new ArrayBuffer(22));
  e.setUint32(0, 0x06054b50, true); e.setUint16(8, entries.length, true); e.setUint16(10, entries.length, true);
  e.setUint32(12, size, true); e.setUint32(16, off, true);
  return new Blob([...parts, ...central, e.buffer], { type: 'application/zip' });
}
const b64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
async function fetchBytes(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(url.split('/').pop() + ': HTTP ' + res.status);
  return new Uint8Array(await res.arrayBuffer());
}
const say = (m, t) => self.postMessage(m, t || []);
let py = null, lw = null, ready = null;

async function fetchJson(url, label) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(label + ': HTTP ' + res.status);
  return res.json();
}

async function init() {
  say({ stage: 'Načítám převodník DWG (LibreDWG) …', pct: 5 });
  const pLw = createLibreDwg().then((m) => { lw = m; say({ step: 'LibreDWG načteno' }); });
  const pLib = fetchJson('./pylib.json', 'pylib.json');
  say({ stage: 'Načítám Python (Pyodide) …', pct: 15 });
  const pPkgs = fetchJson(PYODIDE + 'pkgs.json', 'pkgs.json');
  const std = await fetchJson(PYODIDE + 'stdlib.json', 'stdlib.json');
  const enc = new TextEncoder();
  const stdZip = storedZip([...Object.entries(std.files).map(([n, t]) => [n, enc.encode(t)]),
    ...Object.entries(std.b64).map(([n, t]) => [n, b64(t)])]);
  const stdUrl = URL.createObjectURL(stdZip);
  const { loadPyodide } = await import(PYODIDE + 'pyodide.mjs');
  py = await loadPyodide({ indexURL: PYODIDE, lockFileURL: PYODIDE + 'pyodide-lock.json', stdLibURL: stdUrl });
  URL.revokeObjectURL(stdUrl);
  say({ stage: 'Načítám numpy …', pct: 45 });
  const pkgs = await pPkgs;
  const put = (path, data) => { py.FS.mkdirTree(path.slice(0, path.lastIndexOf('/'))); py.FS.writeFile(path, data); };
  for (const [p, t] of Object.entries(pkgs.files)) put(p, t);
  for (const [p, t] of Object.entries(pkgs.b64)) put(p, b64(t));
  const libs = await Promise.all(Object.entries(pkgs.so).map(async ([p, f]) => [p, await fetchBytes(PYODIDE + f)]));
  for (const [p, data] of libs) put(p, data);
  for (const [p] of libs) await py._api.loadDynlib(p, false);
  say({ stage: 'Čekám na převodník DWG …', pct: 65 });
  await pLw;
  const lib = await pLib;
  say({ stage: 'Instaluji ezdxf a převodník …', pct: 75 });
  for (const [path, text] of Object.entries(lib.files)) {
    const dir = path.slice(0, path.lastIndexOf('/'));
    if (dir) py.FS.mkdirTree(dir);
    py.FS.writeFile(path, text);
  }
  py.setStdout({ batched: (line) => say({ log: line }) });
  py.setStderr({ batched: (line) => say({ log: line }) });
  await py.runPythonAsync(lib.boot);
  say({ ready: true, version: lib.version, pct: 100 });
}

// Volá Python místo programu dwg2dxf: soubor z FS Pythonu → FS LibreDWG → zpět.
self.convert_dwg = (src, dst) => {
  lw.FS.writeFile('/in.dwg', py.FS.readFile(src));
  let rc = -1;
  try {
    rc = lw.dwg_write_dxf('/in.dwg', '/out.dxf');
    if (lw.FS.analyzePath('/out.dxf', false).exists) py.FS.writeFile(dst, lw.FS.readFile('/out.dxf'));
  } finally {
    for (const f of ['/in.dwg', '/out.dxf']) if (lw.FS.analyzePath(f, false).exists) lw.FS.unlink(f);
  }
  return rc;
};

self.onmessage = async (e) => {
  const job = e.data;
  try {
    await ready;
    const safe = job.name.replace(/[^\w.\-]+/g, '_') || 'vykres.dwg';
    py.FS.mkdirTree('/in');
    py.FS.writeFile('/in/' + safe, new Uint8Array(job.data));
    const run = py.globals.get('run_job');
    const res = JSON.parse(run('/in/' + safe, job.mode, job.maker, !!job.existing, !!job.all));
    run.destroy();
    const read = (f) => (f ? py.FS.readFile(f).slice().buffer : null);
    const glb = read(res.glb), html = read(res.html), dxf = read(res.dxf);
    const name = (f) => (f ? f.slice(f.lastIndexOf('/') + 1) : null);
    say({ done: true, res, glb, html, dxf, names: { html: name(res.html), dxf: name(res.dxf) } },
      [glb, html, dxf].filter(Boolean));
  } catch (err) {
    say({ done: true, res: { rc: -1, error: String(err && err.message || err) } });
  }
};

ready = init().catch((err) => say({ fatal: String(err && err.message || err) }));
