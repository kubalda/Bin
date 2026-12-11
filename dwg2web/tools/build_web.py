#!/usr/bin/env python3
"""Sestaví webovou verzi dwg2web (běží celá v prohlížeči, bez serveru).

    python tools/build_web.py VYSTUP [--libredwg DIR] [--ezdxf WHEEL]

VYSTUP dostane:
  index.html, worker.js        – stránka a převod na pozadí (z web/)
  viewer.html                  – 3D prohlížeč (viewer_template.html + viewer_bundle.js)
  libredwg-web.js/.wasm        – LibreDWG ve WebAssembly (npm @mlightcad/libredwg-web, složka wasm/)
  pylib.json                   – ezdxf + dwg2web.py + trasa3d.py jako texty pro Pyodide

Bez --libredwg/--ezdxf si skript balíčky stáhne (npm pack, pip download).
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIBREDWG_NPM = "@mlightcad/libredwg-web@0.9.11"
EZDXF = "ezdxf==1.4.5"
PYODIDE_CDN = "https://cdn.jsdelivr.net/pyodide/v0.28.3/full/"
PYODIDE_CORE = ["pyodide.mjs", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]
PYODIDE_PACKAGES = ["numpy", "pyparsing", "typing-extensions", "fonttools"]

BOOT = r'''
import json, os, shutil, sys, logging
sys.path.insert(0, "/app")
import dwg2web as w
import trasa3d
from js import convert_dwg

def _ensure_dwg2dxf(allow_install=True):
    return "LibreDWG (WebAssembly)"

def _dwg_to_dxf(exe, dwg, dxf, as_version=None):
    rc = convert_dwg(str(dwg), str(dxf))
    ok = os.path.isfile(dxf) and os.path.getsize(dxf) > 0
    return ok, "" if ok else f"LibreDWG vrátila kód {rc} a nevytvořila DXF"

w.ensure_dwg2dxf = _ensure_dwg2dxf
w.dwg_to_dxf = _dwg_to_dxf

def run_job(src, mode, maker, existing, all_parts):
    out = "/out"
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    rc, used = None, None
    try:
        if mode in ("auto", "trasa"):
            args = [src, "-o", out, "--no-install", "--vyrobce", maker]
            if existing:
                args.append("--stavajici")
            if all_parts:
                args.append("--vse")
            print("=== 3D model vedení z 2D trasy ===")
            rc, used = trasa3d.main(args), "trasa"
            if rc == 1 and mode == "auto":
                print("\nVe výkresu není trasa vedení – zkouším 3D geometrii výkresu …\n")
                rc = None
        if rc is None:
            print("=== 3D model z geometrie výkresu ===")
            rc, used = w.main([src, "-o", out, "--no-install"]), "model"
    except SystemExit as ex:
        rc = ex.code if isinstance(ex.code, int) else 2
    except Exception as ex:
        import traceback
        traceback.print_exc()
        return json.dumps({"rc": -1, "error": f"{type(ex).__name__}: {ex}"})
    finally:
        try:
            os.remove(src)
        except OSError:
            pass
    files = sorted(os.listdir(out))
    glb = next((f for f in files if f.endswith(".glb")), None)
    rep = next((f for f in files if f.endswith("_vedeni3d.json")), None)
    report = json.load(open(os.path.join(out, rep), encoding="utf-8")) if rep and used == "trasa" else None
    ok = rc == 0 and glb
    pick = lambda ext: next((os.path.join(out, f) for f in files if f.endswith(ext)), None) if ok else None
    dxf = pick(".dxf")
    if dxf:  # stránky v Claude smí stáhnout .zip, ne .dxf – a ZIP je navíc menší
        import zipfile
        zpath = dxf[:-4] + "_ZWCAD.zip"
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            z.write(dxf, os.path.basename(dxf))
        dxf = zpath
    return json.dumps({"rc": rc, "used": used, "glb": os.path.join(out, glb) if ok else None,
                       "html": pick(".html"), "dxf": dxf, "report": report})
'''


def libredwg_dir(arg: str | None, tmp: Path) -> Path:
    if arg:
        return Path(arg)
    subprocess.check_call(["npm", "pack", LIBREDWG_NPM, "--pack-destination", str(tmp)], cwd=tmp,
                          stdout=subprocess.DEVNULL)
    tgz = next(tmp.glob("*.tgz"))
    with tarfile.open(tgz) as t:
        t.extractall(tmp, filter="data")
    return tmp / "package" / "wasm"


def ezdxf_wheel(arg: str | None, tmp: Path) -> Path:
    if arg:
        return Path(arg)
    subprocess.check_call([sys.executable, "-m", "pip", "download", EZDXF, "--no-deps", "--only-binary=:all:",
                           "--platform", "any", "--python-version", "3.13", "-d", str(tmp), "-q"])
    return next(tmp.glob("ezdxf-*.whl"))


def copy_pyodide(src: str | None, dst: Path) -> None:
    """Pyodide + numpy & spol. do VYSTUP/pyodide/ – bez archivů ZIP/WHL, které stránky v Claude nepustí.

    Knihovna Pythonu (python_stdlib.zip) a balíčky (wheel) se rozbalí do JSON s texty souborů;
    binární rozšíření (.so = WebAssembly moduly) jdou jako samostatné .wasm soubory.
    worker.js z nich v prohlížeči složí archiv knihovny a zapíše balíčky do souborového systému."""
    import base64
    import io
    import urllib.request
    dst.mkdir(parents=True, exist_ok=True)

    def get(name: str) -> bytes:
        if src and (Path(src) / name).is_file():
            return (Path(src) / name).read_bytes()
        with urllib.request.urlopen(PYODIDE_CDN + name) as r:
            return r.read()

    for n in ("pyodide.mjs", "pyodide.asm.js", "pyodide.asm.wasm", "pyodide-lock.json"):
        (dst / n).write_bytes(get(n))

    def unpack(data: bytes, prefix: str, texts: dict, bins: dict, so: dict) -> None:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            for i in z.infolist():
                if i.is_dir() or i.filename.endswith((".pyi", ".h", ".c", ".pxd", ".pyx")):
                    continue
                raw = z.read(i)
                path = prefix + i.filename
                if i.filename.endswith(".so"):
                    name = f"so/{len(so):02d}.wasm"
                    (dst / name).parent.mkdir(exist_ok=True)
                    (dst / name).write_bytes(raw)
                    so[path] = name
                    continue
                try:
                    texts[path] = raw.decode("utf-8")
                except UnicodeDecodeError:
                    bins[path] = base64.b64encode(raw).decode("ascii")

    texts: dict = {}
    bins: dict = {}
    unpack(get("python_stdlib.zip"), "", texts, bins, {})
    (dst / "stdlib.json").write_text(json.dumps({"files": texts, "b64": bins}, ensure_ascii=False), encoding="utf-8")

    lock = json.loads((dst / "pyodide-lock.json").read_text(encoding="utf-8"))["packages"]
    need, todo = set(), list(PYODIDE_PACKAGES)
    while todo:
        n = todo.pop()
        if n not in need:
            need.add(n)
            todo += lock[n].get("depends", [])
    texts, bins, so = {}, {}, {}
    for n in sorted(need):
        unpack(get(lock[n]["file_name"]), "/lib/", texts, bins, so)
    (dst / "pkgs.json").write_text(json.dumps({"files": texts, "b64": bins, "so": so}, ensure_ascii=False),
                                   encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--libredwg", help="složka s libredwg-web.js a libredwg-web.wasm")
    ap.add_argument("--ezdxf", help="wheel ezdxf (py3-none-any)")
    ap.add_argument("--pyodide", help="složka se soubory Pyodide 0.28.3 (jinak stáhne z cdn.jsdelivr.net)")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(ROOT))
    import dwg2web as w

    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        lw = libredwg_dir(a.libredwg, tmp)
        for f in ("libredwg-web.js", "libredwg-web.wasm"):
            shutil.copy(lw / f, out / f)
        files: dict[str, str] = {}
        with zipfile.ZipFile(ezdxf_wheel(a.ezdxf, tmp)) as z:
            for n in z.namelist():
                # jen Python moduly; testy, zdrojáky Cythonu a obrázky Pyodide nepotřebuje
                if n.startswith("ezdxf/") and n.endswith((".py", ".typed")):
                    files["/lib/" + n] = z.read(n).decode("utf-8")
    for f in ("dwg2web.py", "trasa3d.py", "dwg_acds.py", "acis_tess.py", "viewer_template.html",
              "viewer_bundle.js"):
        if (ROOT / f).is_file():
            files["/app/" + f] = (ROOT / f).read_text(encoding="utf-8")
    boot = "import sys\nsys.path.insert(0, '/lib')\n" + BOOT
    version = subprocess.run(["git", "describe", "--always", "--dirty"], cwd=ROOT, capture_output=True,
                             text=True).stdout.strip() or "dev"
    (out / "pylib.json").write_text(json.dumps({"version": version, "boot": boot, "files": files},
                                               ensure_ascii=False), encoding="utf-8")
    w.write_html(Path(""), out / "viewer.html", "3D model", embed=False)
    copy_pyodide(a.pyodide, out / "pyodide")
    for f in ("index.html", "worker.js"):
        shutil.copy(ROOT / "web" / f, out / f)
    for p in sorted(out.rglob("*")):
        if p.is_dir():
            continue
        print(f"  {str(p.relative_to(out)):60s} {p.stat().st_size / 1024:8.0f} kB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
