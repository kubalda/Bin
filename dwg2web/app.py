#!/usr/bin/env python3
"""
dwg2web – aplikace: nahrajete výkres (DWG/DXF) a dostanete 3D model v prohlížeči.

Spuštění:  python app.py         (ve Windows verzi: dwg2web.exe)
Otevře se okno programu (pywebview / Edge WebView2); bez pywebview nebo s volbou
--browser se otevře stránka v prohlížeči (http://127.0.0.1:8765). Výkres se přetáhne do okna;
program sám pozná, jestli je výkres 3D (→ 3D model geometrie), nebo 2D trasa vedení
(→ 3D model projektovaného vedení). Výsledky (HTML, GLB, zpráva) se ukládají do složky
Dokumenty/dwg2web-vystupy/<název výkresu>/.

Vše běží jen na tomto počítači – výkres se nikam neodesílá.
"""
from __future__ import annotations

import contextlib
import io
import json
import mimetypes
import os
import re
import sys
import threading
import time
import traceback
import urllib.parse
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

APP_NAME = "dwg2web"
PORT = int(os.environ.get("DWG2WEB_PORT", "8765"))


def output_root() -> Path:
    docs = Path.home() / "Documents"
    if not docs.is_dir():
        docs = Path.home()
    root = Path(os.environ.get("DWG2WEB_OUT", docs / "dwg2web-vystupy"))
    root.mkdir(parents=True, exist_ok=True)
    return root


# --------------------------------------------------------------------------
# úlohy (převod běží v pozadí, stránka se ptá na stav)
# --------------------------------------------------------------------------
JOBS: dict[str, dict] = {}
RUN_LOCK = threading.Lock()   # převody jeden po druhém (přesměrování výpisu je globální)


class _LogStream(io.TextIOBase):
    def __init__(self, job):
        self.job = job

    def write(self, s):
        if s:
            self.job["log"] += s
            sys.__stdout__ and sys.__stdout__.write(s)
        return len(s)

    def flush(self):
        pass


def safe_name(name: str) -> str:
    stem = Path(name).name
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", stem).strip(" .") or "vykres.dwg"
    if not stem.lower().endswith((".dwg", ".dxf")):
        stem += ".dwg"
    return stem


def run_job(job_id: str, src: Path, mode: str, existing: bool, all_parts: bool):
    job = JOBS[job_id]
    out = src.parent
    stream = _LogStream(job)
    with RUN_LOCK, contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
        job["state"] = "running"
        t0 = time.time()
        try:
            import trasa3d
            import dwg2web
            rc = None
            used = None
            if mode in ("auto", "trasa"):
                args = [str(src), "-o", str(out)]
                if existing:
                    args.append("--stavajici")
                if all_parts:
                    args.append("--vse")
                print("=== 3D model vedení z 2D trasy ===")
                rc = trasa3d.main(args)
                used = "trasa"
                if rc == 1 and mode == "auto":
                    print("\nVe výkresu není trasa vedení – zkouším 3D geometrii výkresu …\n")
                    rc = None
            if rc is None and mode in ("auto", "model"):
                print("=== 3D model z geometrie výkresu ===")
                rc = dwg2web.main([str(src), "-o", str(out)])
                used = "model"
            files = sorted((p for p in out.iterdir() if p.suffix.lower() in (".html", ".glb", ".json", ".dxf")),
                           key=lambda p: p.stat().st_mtime, reverse=True)
            html = next((p for p in files if p.suffix == ".html"
                         and (p.stem.endswith("_vedeni3d") == (used == "trasa"))), None)
            job["files"] = [p.name for p in files if p.name != src.name]
            job["html"] = html.name if (html and rc == 0) else None
            job["state"] = "done" if rc == 0 and html else "error"
            if job["state"] == "error" and not job.get("message"):
                job["message"] = "Z výkresu se nepodařilo vytvořit 3D model – viz výpis."
        except SystemExit as ex:
            job["state"] = "error"
            job["message"] = str(ex)
        except Exception as ex:  # noqa: BLE001
            traceback.print_exc()
            job["state"] = "error"
            job["message"] = f"{type(ex).__name__}: {ex}"
        job["seconds"] = round(time.time() - t0, 1)
        print(f"\nHotovo za {job['seconds']} s." if job["state"] == "done" else "")


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------
class Handler(BaseHTTPRequestHandler):
    server_version = "dwg2web"

    def log_message(self, fmt, *args):  # tichý server
        pass

    def _send(self, code, body: bytes, ctype="text/html; charset=utf-8", extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):
        url = urllib.parse.urlparse(self.path)
        parts = [urllib.parse.unquote(p) for p in url.path.split("/") if p]
        if not parts:
            return self._send(200, PAGE.encode("utf-8"))
        if parts[0] == "status" and len(parts) == 2 and parts[1] in JOBS:
            j = JOBS[parts[1]]
            return self._json({k: j.get(k) for k in ("state", "log", "html", "files", "message", "name",
                                                     "folder", "seconds")})
        if parts[0] == "out" and len(parts) == 3 and parts[1] in JOBS:
            folder = Path(JOBS[parts[1]]["folder"])
            f = (folder / parts[2]).resolve()
            if f.parent != folder.resolve() or not f.is_file():
                return self._send(404, b"nenalezeno", "text/plain")
            ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            if f.suffix == ".html":
                ctype = "text/html; charset=utf-8"
            extra = {}
            if "download" in url.query:
                extra["Content-Disposition"] = "attachment; filename*=UTF-8''" + urllib.parse.quote(f.name)
            return self._send(200, f.read_bytes(), ctype, extra)
        if parts[0] == "browser" and len(parts) == 2 and parts[1] in JOBS:
            j = JOBS[parts[1]]
            if j.get("html"):
                webbrowser.open((Path(j["folder"]) / j["html"]).as_uri())
            return self._json({"ok": True})
        if parts[0] == "openfile" and len(parts) == 3 and parts[1] in JOBS:
            # 3D DXF otevře program, který má ve Windows přiřazené .dxf (ZWCAD, AutoCAD …)
            folder = Path(JOBS[parts[1]]["folder"])
            f = (folder / parts[2]).resolve()
            if f.parent != folder.resolve() or not f.is_file() or f.suffix.lower() != ".dxf":
                return self._send(404, b"nenalezeno", "text/plain")
            try:
                if os.name == "nt":
                    os.startfile(str(f))  # noqa: S606
                elif sys.platform == "darwin":
                    os.system(f'open "{f}"')
                else:
                    os.system(f'xdg-open "{f}" >/dev/null 2>&1 &')
            except OSError as e:
                return self._json({"ok": False, "error": str(e)})
            return self._json({"ok": True})
        if parts[0] == "open" and len(parts) == 2 and parts[1] in JOBS:
            folder = JOBS[parts[1]]["folder"]
            try:
                if os.name == "nt":
                    os.startfile(folder)  # noqa: S606
                elif sys.platform == "darwin":
                    os.system(f'open "{folder}"')
                else:
                    os.system(f'xdg-open "{folder}" >/dev/null 2>&1 &')
            except OSError:
                pass
            return self._json({"folder": folder})
        return self._send(404, b"nenalezeno", "text/plain")

    def do_POST(self):
        url = urllib.parse.urlparse(self.path)
        if url.path != "/convert":
            return self._send(404, b"nenalezeno", "text/plain")
        q = urllib.parse.parse_qs(url.query)
        name = safe_name(urllib.parse.unquote(self.headers.get("X-Filename", "vykres.dwg")))
        size = int(self.headers.get("Content-Length", "0"))
        if size <= 0 or size > 500 * 1024 * 1024:
            return self._json({"error": "prázdný nebo příliš velký soubor"}, 400)
        data = self.rfile.read(size)
        head = data[:6]
        if name.lower().endswith(".dwg") and not head.startswith(b"AC"):
            return self._json({"error": "soubor není výkres DWG"}, 400)
        folder = output_root() / Path(name).stem
        folder.mkdir(parents=True, exist_ok=True)
        src = folder / name
        src.write_bytes(data)
        job_id = uuid.uuid4().hex[:12]
        JOBS[job_id] = {"state": "queued", "log": "", "name": name, "folder": str(folder),
                        "files": [], "html": None, "message": None}
        mode = (q.get("mode") or ["auto"])[0]
        mode = mode if mode in ("auto", "trasa", "model") else "auto"
        threading.Thread(target=run_job, daemon=True,
                         args=(job_id, src, mode, (q.get("stavajici") or ["0"])[0] == "1",
                               (q.get("vse") or ["0"])[0] == "1")).start()
        return self._json({"job": job_id})


PAGE = r"""<!DOCTYPE html>
<html lang="cs"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>dwg2web – 3D model z výkresu</title>
<style>
  :root { --bg:#1f2328; --panel:#262b31; --line:#3a4048; --text:#e6e8eb; --muted:#9aa3ad; --accent:#4c9aff; }
  * { box-sizing: border-box; }
  html, body { margin:0; height:100%; background:var(--bg); color:var(--text);
    font:14px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
  body { display:flex; flex-direction:column; }
  header { display:flex; align-items:center; gap:14px; padding:10px 16px; border-bottom:1px solid var(--line); }
  header h1 { font-size:16px; margin:0; font-weight:600; }
  header .muted { color:var(--muted); font-size:12px; }
  main { flex:1; display:flex; min-height:0; }
  #side { width:340px; flex:none; padding:14px; border-right:1px solid var(--line); overflow:auto;
    display:flex; flex-direction:column; gap:12px; }
  #drop { border:2px dashed var(--line); border-radius:12px; padding:28px 14px; text-align:center;
    cursor:pointer; transition:.15s; background:var(--panel); }
  #drop.over { border-color:var(--accent); background:#24313f; }
  #drop b { display:block; font-size:15px; margin-bottom:4px; }
  #drop span { color:var(--muted); font-size:12px; }
  fieldset { border:1px solid var(--line); border-radius:10px; padding:8px 12px 10px; margin:0; }
  legend { color:var(--muted); font-size:12px; padding:0 4px; }
  label { display:flex; gap:8px; align-items:flex-start; margin:5px 0; cursor:pointer; }
  input { accent-color: var(--accent); margin-top:3px; }
  .hint { color:var(--muted); font-size:12px; }
  #status { font-weight:600; }
  #status.err { color:#ff8b8b; } #status.ok { color:#7ddc8a; }
  #log { background:#15181c; border:1px solid var(--line); border-radius:8px; padding:8px; font:11px/1.4 ui-monospace,
    Consolas, monospace; white-space:pre-wrap; overflow:auto; max-height:40vh; min-height:60px; color:#c9d1d9; }
  .btns { display:flex; flex-wrap:wrap; gap:6px; }
  a.btn, button { background:#2c3239; color:var(--text); border:1px solid var(--line); border-radius:7px;
    padding:6px 10px; font:inherit; font-size:13px; text-decoration:none; cursor:pointer; }
  a.btn:hover, button:hover { border-color:var(--accent); }
  #view { flex:1; position:relative; }
  #view iframe { position:absolute; inset:0; width:100%; height:100%; border:0; }
  #empty { position:absolute; inset:0; display:grid; place-items:center; color:var(--muted); text-align:center; padding:20px; }
  .spin { display:inline-block; width:12px; height:12px; border:2px solid var(--muted); border-top-color:transparent;
    border-radius:50%; animation:s 1s linear infinite; vertical-align:-1px; margin-right:6px; }
  @keyframes s { to { transform: rotate(360deg); } }
  @media (max-width: 800px) { main { flex-direction:column; } #side { width:auto; border-right:0; } #view { min-height:60vh; } }
</style></head>
<body>
<header><h1>dwg2web</h1><span class="muted">3D model z výkresu DWG / DXF · vše běží jen na tomto počítači</span></header>
<main>
  <section id="side">
    <div id="drop" tabindex="0" role="button" aria-label="Vybrat výkres">
      <b>Přetáhněte sem výkres</b><span>nebo klikněte a vyberte soubor .dwg / .dxf</span>
      <input id="file" type="file" accept=".dwg,.dxf" hidden>
    </div>
    <fieldset><legend>Co z výkresu udělat</legend>
      <label><input type="radio" name="mode" value="auto" checked><span>Automaticky<br><span class="hint">2D trasa vedení → 3D vedení, jinak 3D geometrie výkresu</span></span></label>
      <label><input type="radio" name="mode" value="trasa"><span>3D vedení VN z 2D trasy</span></label>
      <label><input type="radio" name="mode" value="model"><span>3D model z 3D výkresu</span></label>
    </fieldset>
    <fieldset><legend>Vedení</legend>
      <label><input type="checkbox" id="stavajici"><span>i stávající síť<br><span class="hint">jinak jen projektované (nové) PB</span></span></label>
      <label><input type="checkbox" id="vse"><span>všechny části trasy ve výkresu</span></label>
    </fieldset>
    <div id="status" class="hint">Čekám na výkres.</div>
    <div class="btns" id="btns"></div>
    <div id="log" hidden></div>
  </section>
  <section id="view"><div id="empty">Tady se zobrazí 3D model.<br>Výsledky se ukládají do složky Dokumenty / dwg2web-vystupy.</div></section>
</main>
<script>
const $ = (id) => document.getElementById(id);
const DESKTOP = new URLSearchParams(location.search).has('desktop');
if (DESKTOP) document.querySelector('header').style.display = 'none';
const drop = $('drop'), file = $('file');
drop.onclick = () => file.click();
drop.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') file.click(); };
file.onchange = () => file.files[0] && upload(file.files[0]);
['dragenter', 'dragover'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.add('over'); }));
['dragleave', 'drop'].forEach(t => drop.addEventListener(t, e => { e.preventDefault(); drop.classList.remove('over'); }));
drop.addEventListener('drop', e => { const f = e.dataTransfer.files[0]; if (f) upload(f); });
document.addEventListener('dragover', e => e.preventDefault());
document.addEventListener('drop', e => { e.preventDefault(); const f = e.dataTransfer.files[0]; if (f) upload(f); });

let busy = false;
async function upload(f) {
  if (busy) return;
  if (!/\.(dwg|dxf)$/i.test(f.name)) { setStatus('Vyberte soubor .dwg nebo .dxf.', 'err'); return; }
  busy = true;
  $('btns').innerHTML = '';
  $('log').hidden = false; $('log').textContent = '';
  setStatus('<span class="spin"></span>Nahrávám ' + esc(f.name) + ' …');
  const mode = document.querySelector('input[name=mode]:checked').value;
  const q = `mode=${mode}&stavajici=${$('stavajici').checked ? 1 : 0}&vse=${$('vse').checked ? 1 : 0}`;
  try {
    const r = await fetch('/convert?' + q, { method: 'POST', body: f, headers: { 'X-Filename': encodeURIComponent(f.name) } });
    const j = await r.json();
    if (!r.ok) throw new Error(j.error || r.status);
    poll(j.job, f.name);
  } catch (e) { setStatus('Chyba: ' + esc(e.message), 'err'); busy = false; }
}
async function poll(id, name) {
  const r = await fetch('/status/' + id); const j = await r.json();
  const log = $('log'); const atEnd = log.scrollTop + log.clientHeight >= log.scrollHeight - 20;
  log.textContent = j.log || ''; if (atEnd) log.scrollTop = log.scrollHeight;
  if (j.state === 'queued' || j.state === 'running') {
    setStatus('<span class="spin"></span>Zpracovávám ' + esc(name) + ' …');
    setTimeout(() => poll(id, name), 700); return;
  }
  busy = false;
  if (j.state === 'done') {
    setStatus('Hotovo za ' + j.seconds + ' s – ' + esc(name), 'ok');
    $('view').innerHTML = `<iframe src="/out/${id}/${encodeURIComponent(j.html)}" title="3D model"></iframe>`;
  } else {
    setStatus(esc(j.message || 'Převod se nepodařil.'), 'err');
  }
  const b = [];
  b.push(`<button onclick="fetch('/open/${id}')">Otevřít složku s výsledky</button>`);
  if (j.html) b.push(DESKTOP
    ? `<button onclick="fetch('/browser/${id}')">Otevřít v prohlížeči</button>`
    : `<a class="btn" href="/out/${id}/${encodeURIComponent(j.html)}" target="_blank">Otevřít v novém okně</a>`);
  const dxf = (j.files || []).find((f) => /_(vedeni3d|3d)\.dxf$/i.test(f));
  if (dxf) b.push(DESKTOP
    ? `<button onclick="fetch('/openfile/${id}/${encodeURIComponent(dxf)}')" title="DXF v souřadnicích výkresu – v ZWCADu uložit jako DWG">Otevřít 3D v ZWCADu</button>`
    : `<a class="btn" href="/out/${id}/${encodeURIComponent(dxf)}?download" title="DXF v souřadnicích výkresu – v ZWCADu uložit jako DWG">Stáhnout 3D DXF (ZWCAD)</a>`);
  if (!DESKTOP) for (const f of j.files || []) if (/\.(html|glb)$/i.test(f)) b.push(`<a class="btn" href="/out/${id}/${encodeURIComponent(f)}?download">Stáhnout ${esc(f.split('.').pop().toUpperCase())}</a>`);
  $('btns').innerHTML = b.join('');
}
function setStatus(html, cls) { const s = $('status'); s.innerHTML = html; s.className = cls || ''; }
function esc(s) { return String(s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }
</script>
</body></html>
"""


def cli(argv) -> int:
    """Převod bez okna:  dwg2web.exe --cli VÝKRES [-o SLOŽKA] [--trasa|--model] [--stavajici] [--vse]"""
    import argparse
    ap = argparse.ArgumentParser(prog="dwg2web --cli")
    ap.add_argument("input")
    ap.add_argument("-o", "--output", default=None)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--trasa", action="store_true")
    g.add_argument("--model", action="store_true")
    ap.add_argument("--stavajici", action="store_true")
    ap.add_argument("--vse", action="store_true")
    a = ap.parse_args(argv)
    src = Path(a.input).resolve()
    out = Path(a.output).resolve() if a.output else output_root() / src.stem
    out.mkdir(parents=True, exist_ok=True)
    import shutil
    if src.parent != out:
        shutil.copy2(src, out / src.name)
    JOBS["cli"] = {"state": "queued", "log": "", "name": src.name, "folder": str(out), "files": [],
                   "html": None, "message": None}
    run_job("cli", out / src.name, "trasa" if a.trasa else "model" if a.model else "auto", a.stavajici, a.vse)
    j = JOBS["cli"]
    (out / "dwg2web.log").write_text(j["log"] + "\n" + str(j.get("message") or ""), encoding="utf-8")
    if j.get("message"):
        print(j["message"])
    print("výsledek:", j["state"], j.get("html"))
    return 0 if j["state"] == "done" else 1


def main() -> int:
    if len(sys.argv) > 1 and sys.argv[1] == "--cli":
        return cli(sys.argv[2:])
    port = PORT
    server = None
    for p in range(port, port + 20):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", p), Handler)
            port = p
            break
        except OSError:
            continue
    if server is None:
        print("Nelze spustit server (porty obsazené).")
        return 1
    url = f"http://127.0.0.1:{port}/"
    print(f"{APP_NAME} běží na {url}")
    print(f"Výsledky: {output_root()}")
    # samostatné okno programu (pywebview: ve Windows Edge WebView2), jinak prohlížeč
    if "--browser" not in sys.argv and not os.environ.get("DWG2WEB_NO_BROWSER"):
        try:
            import webview
        except ImportError:
            webview = None
        if webview is not None:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                webview.settings["ALLOW_DOWNLOADS"] = True
            except Exception:  # noqa: BLE001
                pass
            webview.create_window("dwg2web – 3D model z výkresu", url + "?desktop=1",
                                  width=1440, height=900, min_size=(900, 600))
            try:
                webview.start()
                return 0
            except Exception as ex:  # noqa: BLE001 – např. chybí WebView2 → prohlížeč
                print(f"Okno programu nelze otevřít ({ex}) – otevírám prohlížeč.")
    print("Okno nezavírejte, dokud s programem pracujete (Ctrl+C = konec).")
    if not os.environ.get("DWG2WEB_NO_BROWSER"):
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
