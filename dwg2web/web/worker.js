// dwg2web – webová verze: převod běží celý v prohlížeči.
// DWG → DXF: LibreDWG zkompilovaná do WebAssembly (libredwg-web.js/.wasm).
// DXF → 3D:  stejný Python kód jako program pro Windows (trasa3d.py, dwg2web.py)
//            v Pyodide; ezdxf a zdrojáky jsou v pylib.json.
import createLibreDwg from './libredwg-web.js';

const PYODIDE = 'https://cdn.jsdelivr.net/pyodide/v0.28.3/full/';
const say = (m, t) => self.postMessage(m, t || []);
let py = null, lw = null, ready = null;

async function fetchJson(url, label) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(label + ': HTTP ' + res.status);
  return res.json();
}

async function init() {
  say({ stage: 'Stahuji LibreDWG a Python …', pct: 5 });
  const { loadPyodide } = await import(PYODIDE + 'pyodide.mjs');
  const pLw = createLibreDwg().then((m) => { lw = m; say({ stage: 'LibreDWG připraveno', pct: 30 }); });
  const pLib = fetchJson('./pylib.json', 'pylib.json');
  py = await loadPyodide({ indexURL: PYODIDE });
  say({ stage: 'Načítám numpy …', pct: 45 });
  await py.loadPackage(['numpy', 'pyparsing', 'typing-extensions', 'fonttools'], { messageCallback: () => {} });
  const lib = await pLib;
  say({ stage: 'Instaluji ezdxf a převodník …', pct: 75 });
  for (const [path, text] of Object.entries(lib.files)) {
    const dir = path.slice(0, path.lastIndexOf('/'));
    if (dir) py.FS.mkdirTree(dir);
    py.FS.writeFile(path, text);
  }
  await pLw;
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
