#!/usr/bin/env python3
"""dwg2web – convert a 3D AutoCAD DWG drawing into a web 3D viewer.

    python dwg2web.py model.dwg -o vystup/

Steps:
 1. DWG -> DXF with LibreDWG ``dwg2dxf`` (installed or built from source if
    it is missing),
 2. DXF -> 3D geometry with ezdxf: 3DFACE, MESH, POLYFACE/POLYMESH,
    3DSOLID/REGION/BODY/SURFACE (ACIS), extruded curves (thickness) and block
    references (INSERT/MINSERT) with their transformations,
 3. colors by layer / ACI / true color,
 4. output: glTF binary (.glb) + one self-contained HTML file with a three.js
    viewer (orbit, zoom, layer switching, shadows, top / isometric view).

For DWG 2013+ files (AC1027, AC1032) the ACIS data of solids is read directly
from the DWG file (section AcDsPrototype_1b), because LibreDWG does not export
it to DXF.
"""
from __future__ import annotations

import argparse
import base64
import collections
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

LIBREDWG_VERSION = "0.13.3"
LIBREDWG_URL = (
    f"https://github.com/LibreDWG/libredwg/releases/download/"
    f"{LIBREDWG_VERSION}/libredwg-{LIBREDWG_VERSION}.tar.xz"
)
LIBREDWG_GIT = "https://github.com/LibreDWG/libredwg.git"
LIBREDWG_WIN64 = (
    f"https://github.com/LibreDWG/libredwg/releases/download/"
    f"{LIBREDWG_VERSION}/libredwg-{LIBREDWG_VERSION}-win64.zip"
)
LOCAL_PREFIX = Path(
    os.environ.get("DWG2WEB_HOME", Path.home() / ".local" / "share" / "dwg2web")
) / f"libredwg-{LIBREDWG_VERSION}"

DWG_VERSIONS = {
    "AC1009": "R11/R12", "AC1012": "R13", "AC1014": "R14", "AC1015": "2000",
    "AC1018": "2004", "AC1021": "2007", "AC1024": "2010", "AC1027": "2013",
    "AC1032": "2018",
}


# Windows: externí programy (dwg2dxf.exe) spouštět bez černého okna konzole
NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}


def log(msg: str = "") -> None:
    print(msg, flush=True)


def ensure_python_deps() -> None:
    if getattr(sys, "frozen", False):   # zabalený program (.exe) má vše v sobě
        return
    missing = []
    for mod in ("ezdxf", "numpy"):
        try:
            __import__(mod)
        except ImportError:
            missing.append(mod)
    if missing:
        log(f"Instaluji chybějící Python balíčky: {', '.join(missing)}")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", *missing])


# ==========================================================================
# 1. LibreDWG
# ==========================================================================
def find_dwg2dxf() -> str | None:
    env = os.environ.get("DWG2DXF")
    if env and Path(env).is_file():
        return env
    # přibalený LibreDWG (samostatná verze pro Windows: libredwg/dwg2dxf.exe vedle programu)
    for base in (HERE, Path(sys.executable).resolve().parent):
        for name in ("dwg2dxf.exe", "dwg2dxf"):
            cand = base / "libredwg" / name
            if cand.is_file():
                return str(cand)
    exe = shutil.which("dwg2dxf")
    if exe:
        return exe
    for local in (LOCAL_PREFIX / "bin" / "dwg2dxf", LOCAL_PREFIX / "dwg2dxf.exe"):
        if local.is_file():
            return str(local)
    return None


def install_libredwg_windows() -> bool:
    """Windows: stáhne hotové binárky LibreDWG (win64.zip z GitHub release)."""
    import zipfile
    LOCAL_PREFIX.mkdir(parents=True, exist_ok=True)
    zpath = LOCAL_PREFIX / "libredwg-win64.zip"
    log(f"  stahuji {LIBREDWG_WIN64} …")
    if not _download(LIBREDWG_WIN64, zpath):
        return False
    with zipfile.ZipFile(zpath) as z:
        for n in z.namelist():
            if "/" not in n.rstrip("/") and n.lower().endswith((".exe", ".dll")):
                (LOCAL_PREFIX / n).write_bytes(z.read(n))
    zpath.unlink(missing_ok=True)
    return (LOCAL_PREFIX / "dwg2dxf.exe").is_file()


def _run(cmd, cwd=None, logfile=None, timeout=None) -> bool:
    try:
        with open(logfile, "ab") if logfile else open(os.devnull, "wb") as out:
            r = subprocess.run(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, timeout=timeout)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def install_libredwg_package() -> bool:
    """Try the system package manager (non-interactive only)."""
    is_root = hasattr(os, "geteuid") and os.geteuid() == 0
    sudo = [] if is_root else (["sudo", "-n"] if shutil.which("sudo") else None)
    if sudo is None:
        return False
    if shutil.which("apt-get"):
        env_cmd = ["env", "DEBIAN_FRONTEND=noninteractive"]
        for pkg in ("libredwg-tools", "libredwg-utils"):
            log(f"  zkouším apt-get install {pkg} …")
            if _run(sudo + env_cmd + ["apt-get", "install", "-y", "-q", pkg], timeout=900):
                return True
        _run(sudo + env_cmd + ["apt-get", "update", "-q"], timeout=900)
        for pkg in ("libredwg-tools", "libredwg-utils"):
            if _run(sudo + env_cmd + ["apt-get", "install", "-y", "-q", pkg], timeout=900):
                return True
    elif shutil.which("dnf"):
        log("  zkouším dnf install libredwg …")
        return _run(sudo + ["dnf", "install", "-y", "libredwg"], timeout=900)
    elif shutil.which("brew"):
        log("  zkouším brew install libredwg …")
        return _run(["brew", "install", "libredwg"], timeout=1800)
    return False


def _download(url: str, dest: Path) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as f:
            shutil.copyfileobj(r, f)
        return dest.stat().st_size > 1_000_000
    except Exception:  # noqa: BLE001
        if shutil.which("curl"):
            return _run(["curl", "-fsSL", "-o", str(dest), url], timeout=600) and dest.stat().st_size > 1_000_000
    return False


def build_libredwg_from_source() -> bool:
    """Download LibreDWG release sources from GitHub and build dwg2dxf."""
    cc = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
    if not cc or not shutil.which("make"):
        log("  CHYBA: pro sestavení LibreDWG je potřeba překladač C (gcc/clang) a make.")
        return False
    work = Path(tempfile.mkdtemp(prefix="libredwg-build-"))
    buildlog = work / "build.log"
    log(f"  stahuji {LIBREDWG_URL}")
    tarball = work / "libredwg.tar.xz"
    src = None
    if _download(LIBREDWG_URL, tarball):
        with tarfile.open(tarball) as tf:
            kwargs = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
            tf.extractall(work, **kwargs)
        src = work / f"libredwg-{LIBREDWG_VERSION}"
        configure = src / "configure"
    elif shutil.which("git") and shutil.which("autoreconf"):
        log("  tarball nedostupný, klonuji git repozitář …")
        src = work / "libredwg"
        if not _run(["git", "clone", "--depth", "1", "--branch", LIBREDWG_VERSION,
                     "--recurse-submodules", LIBREDWG_GIT, str(src)], logfile=buildlog, timeout=900):
            log("  CHYBA: stažení zdrojů LibreDWG selhalo.")
            return False
        if not _run(["sh", "./autogen.sh"], cwd=src, logfile=buildlog, timeout=900):
            log(f"  CHYBA: autogen.sh selhal, viz {buildlog}")
            return False
        configure = src / "configure"
    else:
        log("  CHYBA: zdroje LibreDWG se nepodařilo stáhnout.")
        return False

    log(f"  sestavuji LibreDWG {LIBREDWG_VERSION} do {LOCAL_PREFIX} (několik minut) …")
    LOCAL_PREFIX.mkdir(parents=True, exist_ok=True)
    ok = _run(["sh", str(configure), f"--prefix={LOCAL_PREFIX}", "--disable-bindings",
               "--disable-shared", "--enable-static"], cwd=src, logfile=buildlog, timeout=1800)
    jobs = str(os.cpu_count() or 2)
    ok = ok and _run(["make", f"-j{jobs}"], cwd=src, logfile=buildlog, timeout=7200)
    ok = ok and _run(["make", "install"], cwd=src, logfile=buildlog, timeout=1800)
    if not ok:
        log(f"  CHYBA: sestavení LibreDWG selhalo, log: {buildlog}")
        return False
    shutil.rmtree(work, ignore_errors=True)
    return (LOCAL_PREFIX / "bin" / "dwg2dxf").is_file()


def ensure_dwg2dxf(allow_install: bool = True) -> str:
    exe = find_dwg2dxf()
    if exe:
        return exe
    if not allow_install:
        raise SystemExit("dwg2dxf (LibreDWG) není nainstalovaný a instalace je zakázaná (--no-install).")
    log("LibreDWG (dwg2dxf) nebyl nalezen – instaluji …")
    if os.name == "nt":
        if install_libredwg_windows():
            return str(LOCAL_PREFIX / "dwg2dxf.exe")
        raise SystemExit("LibreDWG pro Windows se nepodařilo stáhnout: " + LIBREDWG_WIN64)
    if install_libredwg_package():
        exe = find_dwg2dxf()
        if exe:
            log(f"  nainstalováno z balíčku: {exe}")
            return exe
    log("  balíček není k dispozici, sestavuji ze zdrojů GitHub (LibreDWG/libredwg "
        f"{LIBREDWG_VERSION}) …")
    if build_libredwg_from_source():
        exe = find_dwg2dxf()
        if exe:
            log(f"  sestaveno: {exe}")
            return exe
    raise SystemExit("LibreDWG se nepodařilo nainstalovat ani sestavit.")


def read_acis_via_json(dwg2dxf: str, dwg: Path, tmpdir: Path) -> dict[int, object]:
    """ACIS data of solids from ``dwgread -O JSON`` (LibreDWG decodes SAT/SAB of
    DWG R13-2010 there, but dwg2dxf does not always write it to the DXF)."""
    exe = Path(dwg2dxf).with_name("dwgread.exe" if dwg2dxf.lower().endswith(".exe") else "dwgread")
    exe = str(exe) if exe.is_file() else shutil.which("dwgread")
    if not exe:
        return {}
    js = tmpdir / "acis.json"
    try:
        subprocess.run([exe, "-O", "JSON", "-o", str(js), str(dwg)], capture_output=True, timeout=1800,
                       **NO_WINDOW)
        data = json.loads(js.read_bytes().decode("utf-8", errors="replace"))
    except Exception:  # noqa: BLE001
        return {}
    finally:
        js.unlink(missing_ok=True)
    out: dict[int, object] = {}
    for o in data.get("OBJECTS", []):
        a = o.get("acis_data")
        if not a or o.get("entity") not in ACIS_TYPES:
            continue
        try:
            h = o["handle"][-1] if isinstance(o.get("handle"), list) else int(o["handle"], 16)
        except (KeyError, ValueError, TypeError):
            continue
        if isinstance(a, list) and len(a) == 2 and a[0].startswith(("ACIS BinaryFile", "ASM BinaryFile")):
            try:
                out[h] = a[0].encode("ascii") + bytes.fromhex(a[1])
            except ValueError:
                pass
        elif isinstance(a, list):
            out[h] = [str(x) for x in a]
        elif isinstance(a, str):
            out[h] = a.splitlines()
    return out


def dwg_to_dxf(dwg2dxf: str, dwg: Path, dxf: Path, as_version: str | None = None) -> tuple[bool, str]:
    cmd = [dwg2dxf, "-y"]
    if as_version:
        cmd += ["--as", as_version]
    cmd += ["-o", str(dxf), str(dwg)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=1800, **NO_WINDOW)
    except subprocess.TimeoutExpired:
        return False, "časový limit dwg2dxf vypršel"
    msgs = (r.stderr or "") + (r.stdout or "")
    ok = dxf.is_file() and dxf.stat().st_size > 0
    # dwg2dxf returns non-zero also for recoverable warnings
    return ok, msgs


# ==========================================================================
# 2. Geometry extraction
# ==========================================================================
ensure_python_deps()
import numpy as np  # noqa: E402

ACIS_TYPES = {
    "3DSOLID", "REGION", "BODY", "SURFACE", "EXTRUDEDSURFACE", "LOFTEDSURFACE",
    "REVOLVEDSURFACE", "SWEPTSURFACE", "PLANESURFACE", "NURBSURFACE",
}
CURVE_TYPES = {"LINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE", "HELIX", "LWPOLYLINE", "POLYLINE"}
THICKNESS_TYPES = {"LINE", "ARC", "CIRCLE", "LWPOLYLINE", "POLYLINE"}
ANNOTATION_TYPES = {
    "TEXT", "MTEXT", "ATTDEF", "ATTRIB", "DIMENSION", "ARC_DIMENSION", "LEADER",
    "MULTILEADER", "MLEADER", "TOLERANCE", "HATCH", "MPOLYGON", "POINT", "XLINE", "RAY",
    "IMAGE", "WIPEOUT", "VIEWPORT", "LIGHT", "SECTIONOBJECT", "OLE2FRAME", "UNDERLAY",
    "PDFUNDERLAY", "DWFUNDERLAY", "DGNUNDERLAY", "TABLE", "ACAD_TABLE", "SHAPE", "MLINE",
}


class Model:
    """Collected geometry, grouped by (layer, rgb)."""

    def __init__(self):
        self.tris: dict[tuple[str, tuple], list[np.ndarray]] = collections.defaultdict(list)
        self.lines: dict[tuple[str, tuple], list[np.ndarray]] = collections.defaultdict(list)

    def add(self, layer: str, rgb: tuple, tris: np.ndarray | None, segs: np.ndarray | None, M):
        if tris is not None and len(tris):
            self.tris[(layer, rgb)].append(_transform(tris, M))
        if segs is not None and len(segs):
            self.lines[(layer, rgb)].append(_transform(segs, M))


def _transform(arr: np.ndarray, M: np.ndarray | None) -> np.ndarray:
    if M is None:
        return arr
    shape = arr.shape
    pts = arr.reshape(-1, 3) @ M[:3, :3] + M[3, :3]
    return pts.reshape(shape)


def _insert_matrix(ref) -> np.ndarray:
    try:
        return _m44(ref.matrix44())
    except AttributeError:
        # damaged BLOCK entity (e.g. duplicate handles): base point unknown
        from ezdxf.math import OCS, Matrix44
        d = ref.dxf
        m = Matrix44.scale(d.get("xscale", 1.0), d.get("yscale", 1.0), d.get("zscale", 1.0))
        m @= Matrix44.z_rotate(math.radians(d.get("rotation", 0.0)))
        ocs = OCS(d.get("extrusion", (0, 0, 1)))
        if ocs.transform:
            m @= Matrix44.ucs(ocs.ux, ocs.uy, ocs.uz)
        m @= Matrix44.translate(*ocs.to_wcs(d.get("insert", (0, 0, 0))))
        return _m44(m)


def _m44(m) -> np.ndarray:
    return np.array([tuple(r) for r in m.rows()], dtype=np.float64)


class Report:
    def __init__(self):
        self.loaded = collections.Counter()
        self.failed: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
        self.skipped = collections.Counter()
        self.acis_faces = collections.Counter()
        self.acis_approx = collections.Counter()
        self.acis_approx_edges = collections.Counter()
        self.acis_failed_faces = 0
        self.notes: list[str] = []

    def fail(self, label: str, reason: str):
        self.failed[label][reason] += 1


class Extractor:
    def __init__(self, doc, acds: dict[int, bytes], report: Report, with_lines: bool):
        self.doc = doc
        self.acds = acds
        self.report = report
        self.with_lines = with_lines
        self.model = Model()
        self.json_acis = None  # {handle: SAT lines | SAB bytes} or a loader callable
        self.cache: dict[int, tuple] = {}
        self.layer_info: dict[str, dict] = {}
        self._layers = {}
        from ezdxf import colors as ezcolors
        self.ezcolors = ezcolors

    # ----- colors / layers -------------------------------------------------
    def layer(self, name: str):
        if name not in self._layers:
            self._layers[name] = self.doc.layers.get(name) if self.doc.layers.has_entry(name) else None
        return self._layers[name]

    def layer_rgb(self, name: str) -> tuple:
        lay = self.layer(name)
        if lay is None:
            return (255, 255, 255)
        if lay.dxf.hasattr("true_color"):
            return tuple(lay.rgb)
        aci = abs(lay.dxf.get("color", 7)) or 7
        return tuple(self.ezcolors.aci2rgb(aci)) if 0 < aci < 256 else (255, 255, 255)

    def register_layer(self, name: str):
        if name in self.layer_info:
            return
        lay = self.layer(name)
        visible = True
        if lay is not None:
            try:
                visible = lay.is_on() and not lay.is_frozen()
            except Exception:  # noqa: BLE001
                visible = True
        self.layer_info[name] = {"visible": visible, "color": "#%02x%02x%02x" % self.layer_rgb(name)}

    def entity_rgb(self, e, layer: str, block_rgb: tuple | None) -> tuple:
        if e.dxf.hasattr("true_color"):
            return tuple(e.rgb)
        aci = e.dxf.get("color", 256)
        if aci == 0:  # BYBLOCK
            return block_rgb or (255, 255, 255)
        if aci == 256 or aci is None:  # BYLAYER
            return self.layer_rgb(layer)
        if 0 < aci < 256:
            return tuple(self.ezcolors.aci2rgb(aci))
        return (255, 255, 255)

    @staticmethod
    def eff_layer(e, parent_layer: str | None) -> str:
        name = e.dxf.get("layer", "0") or "0"
        if name == "0" and parent_layer:
            return parent_layer
        return name

    # ----- walking ----------------------------------------------------------
    def run(self):
        msp = self.doc.modelspace()
        self.walk(msp, None, None, None, 0, ())

    def walk(self, entities, M, parent_layer, block_rgb, depth, stack):
        for e in entities:
            t = e.dxftype()
            try:
                if e.dxf.is_supported("invisible") and e.dxf.get("invisible", 0):
                    self.report.skipped[f"{t} (neviditelný)"] += 1
                    continue
                layer = self.eff_layer(e, parent_layer)
                if t in ("INSERT", "MINSERT"):
                    self.do_insert(e, M, layer, block_rgb, depth, stack)
                    continue
                if t == "ACAD_PROXY_ENTITY":
                    self.do_proxy(e, M, layer, block_rgb, depth, stack)
                    continue
                rgb = self.entity_rgb(e, layer, block_rgb)
                self.do_entity(e, t, M, layer, rgb)
            except Exception as ex:  # noqa: BLE001
                self.report.fail(t, f"{type(ex).__name__}: {str(ex)[:120]}")

    def do_insert(self, e, M, layer, block_rgb, depth, stack):
        name = e.dxf.get("name", "")
        label = "INSERT (blok)"
        if depth > 32 or name in stack:
            self.report.fail(label, "rekurzivní nebo příliš hluboké vnoření bloků")
            return
        block = self.doc.blocks.get(name)
        if block is None:
            self.report.fail(label, f"blok '{name}' neexistuje")
            return
        try:
            is_xref = block.block is not None and block.block.is_xref
        except AttributeError:  # damaged BLOCK entity
            is_xref = False
        if is_xref:
            self.report.fail(label, f"externí reference (XREF) '{name}'")
            return
        rgb = self.entity_rgb(e, layer, block_rgb)
        try:
            refs = list(e.multi_insert()) if e.mcount > 1 else [e]
        except Exception:  # noqa: BLE001
            refs = [e]
        for ref in refs:
            Mi = _insert_matrix(ref)
            M2 = Mi if M is None else Mi @ M
            self.walk(block, M2, layer, rgb, depth + 1, stack + (name,))
        self.report.loaded[label] += len(refs)

    def do_proxy(self, e, M, layer, block_rgb, depth, stack):
        try:
            ves = list(e.virtual_entities())
        except Exception:  # noqa: BLE001
            ves = []
        if not ves:
            self.report.fail("ACAD_PROXY_ENTITY", "bez proxy grafiky")
            return
        self.report.loaded["ACAD_PROXY_ENTITY (proxy grafika)"] += 1
        self.walk(ves, M, layer, block_rgb, depth + 1, stack)

    def emit(self, layer, rgb, tris, segs, M):
        self.register_layer(layer)
        self.model.add(layer, rgb, tris, segs, M)

    def do_entity(self, e, t, M, layer, rgb):
        key = id(e)
        cached = self.cache.get(key)
        if cached is None:
            cached = self.geometry(e, t)
            self.cache[key] = cached
        label, tris, segs, err = cached
        if err:
            self.report.fail(label, err)
            return
        if label is None:
            self.report.skipped[t] += 1
            return
        if (tris is None or not len(tris)) and (segs is None or not len(segs)):
            if label.endswith("(drátový)") and not self.with_lines:
                self.report.skipped[label] += 1
                return
            self.report.fail(label, "prázdná geometrie")
            return
        self.emit(layer, rgb, tris, segs, M)
        self.report.loaded[label] += 1

    # ----- per entity geometry (in block / WCS coordinates) --------------
    def geometry(self, e, t):
        """Returns (label, triangles Nx3x3, segments Mx2x3, error)."""
        if t == "3DFACE":
            v = [tuple(p) for p in e.wcs_vertices()]
            return t, _quad_tris(v), None, None
        if t in ("SOLID", "TRACE"):
            v = [tuple(p) for p in e.wcs_vertices()]
            th = e.dxf.get("thickness", 0.0)
            if th:
                ext = np.array(e.dxf.get("extrusion", (0, 0, 1)), dtype=float)
                ext = ext / np.linalg.norm(ext) * th
                return f"{t} (vysunutý)", _prism_tris(v, ext), None, None
            return t, _quad_tris(v), None, None
        if t == "MESH":
            from ezdxf.render import MeshBuilder
            mb = MeshBuilder.from_mesh(e)
            return t, _mesh_tris(mb.vertices, mb.faces), None, None
        if t == "POLYLINE":
            if e.is_poly_face_mesh or e.is_polygon_mesh:
                from ezdxf.render import MeshBuilder
                mb = MeshBuilder.from_polyface(e)
                label = "POLYLINE (polyface)" if e.is_poly_face_mesh else "POLYLINE (polymesh)"
                return label, _mesh_tris(mb.vertices, mb.faces), None, None
            return self.curve_geometry(e, "POLYLINE (3D)" if e.is_3d_polyline else "POLYLINE (2D)")
        if t in CURVE_TYPES:
            return self.curve_geometry(e, t)
        if t in ACIS_TYPES:
            return self.acis_geometry(e, t)
        if t in ANNOTATION_TYPES:
            return None, None, None, None
        return None, None, None, None

    def curve_geometry(self, e, label):
        import ezdxf.path as ezpath
        th = 0.0
        if e.dxftype() in THICKNESS_TYPES and not (e.dxftype() == "POLYLINE" and e.is_3d_polyline):
            th = e.dxf.get("thickness", 0.0) or 0.0
        if not th and not self.with_lines:
            return f"{label} (drátový)", None, None, None
        try:
            path = ezpath.make_path(e)
        except TypeError:
            return label, None, None, "nepodporovaný typ křivky"
        polylines = []
        for sp in path.sub_paths() if path.has_sub_paths else [path]:
            if len(sp) == 0 and sp.start == sp.end:
                continue
            bb = ezpath.bbox([sp])
            size = bb.size.magnitude if bb.has_data else 1.0
            dist = max(size * 0.002, 1e-9)
            pts = np.array([tuple(p) for p in sp.flattening(dist, segments=2)], dtype=float)
            if len(pts) >= 2:
                polylines.append((pts, sp.is_closed))
        if not polylines:
            return label, None, None, "prázdná křivka"
        if th:
            ext = np.array(e.dxf.get("extrusion", (0, 0, 1)), dtype=float)
            ext = ext / np.linalg.norm(ext) * th
            tris = []
            for pts, closed in polylines:
                a, b = pts[:-1], pts[1:]
                q1 = np.stack([a, b, b + ext], axis=1)
                q2 = np.stack([a, b + ext, a + ext], axis=1)
                tris += [q1, q2]
                if e.dxftype() == "CIRCLE":  # AutoCAD shades circles with thickness as closed cylinders
                    c = pts.mean(axis=0)
                    for off in (np.zeros(3), ext):
                        cc = np.repeat((c + off)[None], len(a), axis=0)
                        tris.append(np.stack([cc, b + off, a + off], axis=1))
            return f"{label} (vysunutý)", np.concatenate(tris), None, None
        segs = np.concatenate([np.stack([p[:-1], p[1:]], axis=1) for p, _ in polylines])
        return f"{label} (drátový)", None, segs, None

    def acis_geometry(self, e, t):
        import acis_tess
        data = None
        source = ""
        try:
            if getattr(e, "has_binary_data", False) and e.sab:
                data, source = e.sab, "SAB"
            elif e.sat:
                data, source = e.sat, "SAT"
        except Exception:  # noqa: BLE001
            data = None
        if not data:
            h = int(e.dxf.handle, 16) if e.dxf.handle else -1
            if h in self.acds:
                data, source = self.acds[h], "SAB/AcDs"
            elif self.json_acis is not None:
                if callable(self.json_acis):  # lazy: run dwgread only when needed
                    self.json_acis = self.json_acis()
                if h in self.json_acis:
                    data, source = self.json_acis[h], "dwgread JSON"
        if not data:
            return t, None, None, "chybí ACIS data (LibreDWG je nedekódoval)"
        try:
            tris, st = acis_tess.tessellate(data)
        except Exception as ex:  # noqa: BLE001
            return t, None, None, f"chyba ACIS ({source}): {type(ex).__name__}: {str(ex)[:100]}"
        self.report.acis_faces.update(st.surface_types)
        self.report.acis_approx.update(st.approx_types)
        self.report.acis_failed_faces += st.failed_faces
        if not len(tris):
            return t, None, None, f"ACIS těleso bez ploch ({source})"
        return t, tris, None, None


def _quad_tris(v) -> np.ndarray:
    v = [np.array(p, dtype=float) for p in v]
    if len(v) == 3 or np.allclose(v[2], v[3]):
        return np.array([[v[0], v[1], v[2]]])
    return np.array([[v[0], v[1], v[2]], [v[0], v[2], v[3]]])


def _prism_tris(v, ext) -> np.ndarray:
    v = [np.array(p, dtype=float) for p in v]
    bottom = _quad_tris(v)
    top = bottom + ext
    tris = [bottom[:, ::-1], top]
    n = len(v)
    for i in range(n):
        a, b = v[i], v[(i + 1) % n]
        tris.append(np.array([[a, b, b + ext], [a, b + ext, a + ext]]))
    return np.concatenate(tris)


def _mesh_tris(vertices, faces) -> np.ndarray:
    from ezdxf.math.triangulation import mapbox_earcut_3d
    V = np.array([tuple(p) for p in vertices], dtype=float)
    out = []
    for f in faces:
        f = [i for k, i in enumerate(f) if k == 0 or i != f[k - 1]]
        if len(f) > 1 and f[0] == f[-1]:
            f = f[:-1]
        if len(f) < 3:
            continue
        if len(f) <= 4:
            for k in range(1, len(f) - 1):
                out.append(V[[f[0], f[k], f[k + 1]]])
        else:
            try:
                for tri in mapbox_earcut_3d([vertices[i] for i in f]):
                    out.append(np.array([tuple(p) for p in tri]))
            except Exception:  # noqa: BLE001
                for k in range(1, len(f) - 1):
                    out.append(V[[f[0], f[k], f[k + 1]]])
    return np.array(out, dtype=float) if out else np.zeros((0, 3, 3))


# ==========================================================================
# 3. glTF (.glb) writer
# ==========================================================================
def _srgb_to_linear(c: float) -> float:
    c /= 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def write_glb(model: Model, layer_info: dict, path: Path, extras: dict) -> dict:
    # bounding box (DXF coordinates)
    allpts = [a.reshape(-1, 3) for lst in model.tris.values() for a in lst]
    allpts += [a.reshape(-1, 3) for lst in model.lines.values() for a in lst]
    if not allpts:
        raise ValueError("model neobsahuje žádnou 3D geometrii")
    lo = np.array([p.min(axis=0) for p in allpts])
    hi = np.array([p.max(axis=0) for p in allpts])
    mins, maxs = lo.min(axis=0), hi.max(axis=0)
    # robust "view box": ignore objects far away from the main model
    # (typically broken data, e.g. lines with coordinates in millions)
    outliers = np.zeros(len(lo), dtype=bool)
    if len(lo) >= 5:
        med = np.median((lo + hi) / 2.0, axis=0)
        far = np.maximum(np.linalg.norm(lo - med, axis=1), np.linalg.norm(hi - med, axis=1))
        ref = np.percentile(far, 80)
        if ref > 0:
            outliers = far > 10.0 * ref
            if outliers.all():
                outliers[:] = False
    vmin, vmax = lo[~outliers].min(axis=0), hi[~outliers].max(axis=0)
    center = (vmin + vmax) / 2.0

    def to_gltf(arr: np.ndarray) -> np.ndarray:
        p = arr.reshape(-1, 3) - center
        # DXF is Z-up, glTF is Y-up: (x, y, z) -> (x, z, -y)
        return np.stack([p[:, 0], p[:, 2], -p[:, 1]], axis=1).astype(np.float32)

    bin_chunks: list[bytes] = []
    offset = 0
    gltf = {
        "asset": {"version": "2.0", "generator": "dwg2web"},
        "scene": 0,
        "scenes": [{"name": "model", "nodes": [0], "extras": extras}],
        "nodes": [{"name": "model", "children": []}],
        "meshes": [], "materials": [], "accessors": [], "bufferViews": [], "buffers": [],
        "extensionsUsed": ["KHR_materials_unlit"],
    }
    materials: dict[tuple, int] = {}

    def material(rgb, unlit: bool) -> int:
        key = (rgb, unlit)
        if key not in materials:
            m = {
                "name": "#%02x%02x%02x" % rgb + (" line" if unlit else ""),
                "pbrMetallicRoughness": {
                    "baseColorFactor": [*(_srgb_to_linear(c) for c in rgb), 1.0],
                    "metallicFactor": 0.0,
                    "roughnessFactor": 0.85,
                },
                "doubleSided": True,
            }
            if unlit:
                m["extensions"] = {"KHR_materials_unlit": {}}
            materials[key] = len(gltf["materials"])
            gltf["materials"].append(m)
        return materials[key]

    def add_view(data: bytes, target: int | None = None) -> int:
        nonlocal offset
        pad = (-len(data)) % 4
        view = {"buffer": 0, "byteOffset": offset, "byteLength": len(data)}
        if target:
            view["target"] = target
        bin_chunks.append(data + b"\0" * pad)
        offset += len(data) + pad
        gltf["bufferViews"].append(view)
        return len(gltf["bufferViews"]) - 1

    def add_accessor(arr: np.ndarray, with_minmax: bool) -> int:
        view = add_view(arr.tobytes(), 34962)
        acc = {"bufferView": view, "componentType": 5126, "count": int(len(arr)), "type": "VEC3"}
        if with_minmax:
            acc["min"] = [float(x) for x in arr.min(axis=0)]
            acc["max"] = [float(x) for x in arr.max(axis=0)]
        gltf["accessors"].append(acc)
        return len(gltf["accessors"]) - 1

    totals = {"triangles": 0, "segments": 0}
    layers = sorted({k[0] for k in model.tris} | {k[0] for k in model.lines}, key=str.lower)
    for layer in layers:
        prims = []
        ntri = nseg = 0
        for (lay, rgb), arrs in sorted(model.tris.items()):
            if lay != layer:
                continue
            tris = np.concatenate(arrs).reshape(-1, 3, 3)
            # drop degenerate triangles, compute flat normals
            n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
            ln = np.linalg.norm(n, axis=1)
            scale = np.maximum(np.linalg.norm(tris[:, 1] - tris[:, 0], axis=1), 1e-300) ** 2
            keep = ln > 1e-12 * scale
            tris, n, ln = tris[keep], n[keep], ln[keep]
            if not len(tris):
                continue
            pos = to_gltf(tris)
            n = n / ln[:, None]
            nrm = np.repeat(np.stack([n[:, 0], n[:, 2], -n[:, 1]], axis=1), 3, axis=0).astype(np.float32)
            prims.append({
                "attributes": {"POSITION": add_accessor(pos, True), "NORMAL": add_accessor(nrm, False)},
                "material": material(rgb, False), "mode": 4,
            })
            ntri += len(tris)
        for (lay, rgb), arrs in sorted(model.lines.items()):
            if lay != layer:
                continue
            segs = np.concatenate(arrs).reshape(-1, 2, 3)
            pos = to_gltf(segs)
            prims.append({"attributes": {"POSITION": add_accessor(pos, True)},
                          "material": material(rgb, True), "mode": 1})
            nseg += len(segs)
        if not prims:
            continue
        gltf["meshes"].append({"name": layer, "primitives": prims})
        info = layer_info.get(layer, {"visible": True, "color": "#ffffff"})
        gltf["nodes"].append({
            "name": layer, "mesh": len(gltf["meshes"]) - 1,
            "extras": {"layer": layer, "visible": info["visible"], "color": info["color"],
                       "triangles": ntri, "segments": nseg},
        })
        gltf["nodes"][0]["children"].append(len(gltf["nodes"]) - 1)
        totals["triangles"] += ntri
        totals["segments"] += nseg

    if not gltf["meshes"]:
        raise ValueError("model neobsahuje žádnou 3D geometrii")
    binary = b"".join(bin_chunks)
    gltf["buffers"].append({"byteLength": len(binary)})
    extras.update(totals)
    extras["origin_offset"] = [float(c) for c in center]
    extras["size"] = [float(c) for c in (maxs - mins)]
    extras["outliers"] = int(outliers.sum())
    if outliers.any():
        vb = to_gltf(np.array([vmin, vmax]))
        extras["view_box"] = {"min": [float(x) for x in vb.min(axis=0)],
                              "max": [float(x) for x in vb.max(axis=0)]}
    totals["outliers"] = int(outliers.sum())
    js = json.dumps(gltf, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    js += b" " * ((-len(js)) % 4)
    total = 12 + 8 + len(js) + 8 + len(binary)
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, total))
        f.write(struct.pack("<I4s", len(js), b"JSON"))
        f.write(js)
        f.write(struct.pack("<I4s", len(binary), b"BIN\0"))
        f.write(binary)
    return totals


# ==========================================================================
# 4. HTML viewer
# ==========================================================================
_DXF_BAD = re.compile(r'[<>/\\":;?*|=`]')
DXF_MAX_TRIANGLES = 600_000


def write_dxf_3d(model: Model, path: Path, labels: list | None = None, title: str = "") -> dict:
    """3D model jako DXF (R2018) pro ZWCAD/AutoCAD v souřadnicích původního výkresu.

    Trojúhelníky -> síťové plochy (POLYFACE, rozdělené po 30 000 vrcholech), úsečky -> LINE,
    popisky -> MTEXT. Každá vrstva modelu = vrstva DXF s barvou (true color).
    Výkres jde v CADu rovnou uložit jako DWG nebo vložit/připojit (XREF) k 2D výkresu."""
    import ezdxf
    from ezdxf import colors
    from ezdxf.render import MeshVertexMerger

    doc = ezdxf.new("R2018", setup=True)
    doc.units = 6  # metry
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    stats = {"plochy": 0, "trojúhelníky": 0, "úsečky": 0, "popisky": 0}
    used: dict[str, str] = {}

    def layer(name: str, rgb: tuple) -> str:
        clean = _DXF_BAD.sub("_", name).strip() or "0"
        if clean not in used:
            used[clean] = name
            if clean not in doc.layers:
                lay = doc.layers.add(clean)
                lay.rgb = tuple(int(c) for c in rgb)
        return clean

    for (lname, rgb), arrs in model.tris.items():
        attrs = {"layer": layer(lname, rgb), "true_color": colors.rgb2int(tuple(int(c) for c in rgb))}
        tris = np.concatenate([a.reshape(-1, 3, 3) for a in arrs])
        for i in range(0, len(tris), 10_000):          # max. 30 000 vrcholů na plochu
            mesh = MeshVertexMerger(precision=4)
            for t in tris[i:i + 10_000]:
                mesh.add_face([tuple(v) for v in t])
            mesh.render_polyface(msp, dxfattribs=attrs)
            stats["plochy"] += 1
        stats["trojúhelníky"] += len(tris)
    for (lname, rgb), arrs in model.lines.items():
        attrs = {"layer": layer(lname, rgb), "true_color": colors.rgb2int(tuple(int(c) for c in rgb))}
        for seg in np.concatenate([a.reshape(-1, 2, 3) for a in arrs]):
            msp.add_line(tuple(seg[0]), tuple(seg[1]), dxfattribs=attrs)
            stats["úsečky"] += 1
    if labels:
        lab = layer("Popisky 3D", (255, 255, 255))
        for l in labels:
            text = ((l.get("h") or "") + ("\\P" if l.get("h") and l.get("t") else "") + (l.get("t") or "")).replace("\n", "\\P")
            mt = msp.add_mtext(text, dxfattribs={"layer": lab, "char_height": 0.6, "color": 7})
            mt.set_location(tuple(float(c) for c in l["pos"]), attachment_point=7)
            stats["popisky"] += 1
    if title:
        doc.header["$PROJECTNAME"] = title[:255]
    doc.saveas(path)
    return stats


def write_html(glb: Path, html: Path, title: str, embed: bool) -> None:
    template = (HERE / "viewer_template.html").read_text(encoding="utf-8")
    if embed:
        data = base64.b64encode(glb.read_bytes()).decode("ascii")
        src = ""
    else:
        data = ""
        src = glb.name
    bundle = HERE / "viewer_bundle.js"
    if bundle.is_file():
        # offline: three.js + kód prohlížeče přímo v HTML (bez CDN)
        js = bundle.read_text(encoding="utf-8")
        template = re.sub(r'<script type="importmap">.*?</script>\n', "", template, count=1, flags=re.S)
        template = re.sub(r'(<script type="module">\n).*?(</script>)',
                          lambda m: m.group(1) + js + "\n" + m.group(2), template, count=1, flags=re.S)
    out = (template.replace("__TITLE__", _html_escape(title))
           .replace("__GLB_URL__", src)
           .replace("__GLB_BASE64__", data))
    html.write_text(out, encoding="utf-8")


def _html_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _is_group_code(s: str) -> bool:
    try:
        return 0 <= int(s) <= 1071
    except ValueError:
        return False


def sanitize_dxf(src: Path, dst: Path) -> int:
    """Repair structural defects that LibreDWG sometimes writes and ezdxf
    refuses: VERTEX/ATTRIB sequences without the closing SEQEND, records after
    a premature SEQEND and text values with raw line breaks.
    Returns the number of repairs."""
    with open(src, "rb") as f:
        lines = f.read().decode("utf-8", errors="replace").splitlines()
    out: list[str] = []
    fixes = 0
    seq = None  # None | "VERTEX" | "ATTRIB"
    last_seq = None  # sequence type closed by the last SEQEND
    seqend_at = -1  # index in `out` of the last SEQEND entity
    i = 0
    n = len(lines) - 1
    while i < n:
        code, value = lines[i].strip(), lines[i + 1]
        if not _is_group_code(code) and len(out) >= 2:
            # a text value containing a raw line break: join it to the previous value
            out[-1] += "\\P" + lines[i]
            fixes += 1
            i += 1
            continue
        if code == "0":
            name = value.strip()
            if seq is None and last_seq and name == last_seq and seqend_at >= 0:
                # VERTEX/ATTRIB after SEQEND: remove the premature SEQEND
                del out[seqend_at:]
                seq = last_seq
                fixes += 1
            last_seq = None
            seqend_at = -1
            if seq and name not in (seq, "SEQEND"):
                out += ["  0", "SEQEND", "  8", "0"]
                fixes += 1
                seq = None
            if name == "POLYLINE":
                seq = "VERTEX"
            elif name == "ATTRIB" and seq is None:
                seq = "ATTRIB"  # attributes of an INSERT without the 66 flag
            elif name == "SEQEND":
                last_seq, seq = seq, None
                seqend_at = len(out)
            elif name == "INSERT":
                seq = None
                # attribs follow only if group code 66 == 1 (checked lazily)
                j = i + 2
                while j < n and lines[j].strip() != "0":
                    if lines[j].strip() == "66" and lines[j + 1].strip() == "1":
                        seq = "ATTRIB"
                    j += 2
        out += [lines[i], value]
        i += 2
    with open(dst, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    return fixes


def load_dxf(dxf: Path, tmpdir: Path, report: "Report"):
    from ezdxf import recover
    from ezdxf.lldxf.const import DXFStructureError
    try:
        return recover.readfile(str(dxf))
    except DXFStructureError as ex:
        log(f"  DXF má strukturální chybu ({ex}); opravuji …")
        fixed = tmpdir / (dxf.stem + "_fixed.dxf")
        n = sanitize_dxf(dxf, fixed)
        report.notes.append(f"DXF z LibreDWG měl strukturální chyby, doplněno {n}× SEQEND")
        return recover.readfile(str(fixed))


# ==========================================================================
# main
# ==========================================================================
def print_report(rep: Report, totals: dict | None, dwg_version: str, acds_count: int, t0: float):
    log("")
    log("=" * 64)
    log("VÝSLEDEK NAČTENÍ")
    log("=" * 64)
    log(f"Verze DWG: {dwg_version}")
    if acds_count >= 0:
        log(f"ACIS tělesa nalezená v sekci AcDsPrototype_1b: {acds_count}")
    log("")
    log("Načtené objekty (počty včetně instancí v blocích):")
    if rep.loaded:
        for k, v in sorted(rep.loaded.items(), key=lambda kv: (-kv[1], kv[0])):
            log(f"  {k:<34} {v:>8}")
    else:
        log("  (nic)")
    if rep.acis_faces:
        log("")
        log("ACIS plochy podle typu povrchu:")
        for k, v in sorted(rep.acis_faces.items(), key=lambda kv: -kv[1]):
            note = "  (aproximováno rovinou)" if k in rep.acis_approx else ""
            log(f"  {k:<34} {v:>8}{note}")
        if rep.acis_failed_faces:
            log(f"  {'stěny, které selhaly':<34} {rep.acis_failed_faces:>8}")
    log("")
    log("Nepodařilo se načíst:")
    if rep.failed:
        for k, reasons in sorted(rep.failed.items()):
            log(f"  {k:<34} {sum(reasons.values()):>8}")
            for reason, n in reasons.most_common(5):
                log(f"      - {reason} ({n}×)")
    else:
        log("  (nic)")
    if rep.skipped:
        log("")
        log("Přeskočeno (2D anotace / bez 3D geometrie):")
        for k, v in sorted(rep.skipped.items(), key=lambda kv: (-kv[1], kv[0])):
            log(f"  {k:<34} {v:>8}")
    if totals:
        log("")
        log(f"Výstup: {totals['triangles']} trojúhelníků, {totals['segments']} úseček "
            f"({time.time() - t0:.1f} s)")
        if totals.get("outliers"):
            log(f"Upozornění: {totals['outliers']} objektů leží daleko mimo hlavní model "
                "(pravděpodobně chybná data); pohled je nastaven na hlavní model.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        prog="dwg2web",
        description="Převede 3D DWG (AutoCAD) na glTF (.glb) a HTML prohlížeč s three.js.",
    )
    ap.add_argument("input", help="vstupní soubor .dwg (nebo .dxf)")
    ap.add_argument("-o", "--output", default="vystup", help="výstupní adresář (výchozí: vystup/)")
    ap.add_argument("--no-lines", action="store_true", help="neexportovat drátové čáry a křivky bez tloušťky")
    ap.add_argument("--no-embed", action="store_true",
                    help="nevkládat .glb do HTML (HTML pak musí běžet přes HTTP server)")
    ap.add_argument("--no-dxf", action="store_true", help="nezapisovat 3D model do DXF (pro ZWCAD/AutoCAD)")
    ap.add_argument("--no-install", action="store_true", help="neinstalovat LibreDWG automaticky")
    ap.add_argument("--keep-dxf", action="store_true", help="ponechat převedený DXF ve výstupním adresáři")
    args = ap.parse_args(argv)

    t0 = time.time()
    import logging
    logging.getLogger("ezdxf").setLevel(logging.ERROR)  # keep the console readable

    src = Path(args.input).resolve()
    if not src.is_file():
        log(f"Soubor neexistuje: {src}")
        return 2
    out = Path(args.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    stem = src.stem
    report = Report()

    header = src.read_bytes()[:6].decode("ascii", "replace")
    is_dwg = src.suffix.lower() == ".dwg" or header.startswith("AC10")
    dwg_version = f"{header} (AutoCAD {DWG_VERSIONS.get(header, '?')})" if is_dwg else "DXF"
    log(f"dwg2web: {src.name}  [{dwg_version}]")

    acds: dict[int, bytes] = {}
    acds_count = -1
    tmpdir = Path(tempfile.mkdtemp(prefix="dwg2web-"))
    try:
        if is_dwg:
            dwg2dxf = ensure_dwg2dxf(not args.no_install)
            dxf = (out if args.keep_dxf else tmpdir) / f"{stem}.dxf"
            log(f"[1/4] DWG → DXF ({dwg2dxf}) …")
            ok, msgs = dwg_to_dxf(dwg2dxf, src, dxf)
            if not ok:
                log("  dwg2dxf selhal:\n" + msgs[-2000:])
                return 3
            nerr = sum(1 for ln in msgs.splitlines() if ln.startswith("ERROR"))
            if nerr:
                report.notes.append(f"dwg2dxf hlásil {nerr} chyb (převod pokračoval)")
            # ACIS data of DWG 2013+ is not exported by LibreDWG -> read it ourselves
            if header in ("AC1027", "AC1032"):
                try:
                    import dwg_acds
                    acds = dwg_acds.read_acds_sab(str(src))
                    acds_count = len(acds)
                except Exception as ex:  # noqa: BLE001
                    report.notes.append(f"čtení ACIS sekce selhalo: {ex}")
                    acds_count = 0
        else:
            dxf = src

        log("[2/4] Načítám DXF (ezdxf) …")
        doc, auditor = load_dxf(dxf, tmpdir, report)
        if auditor.has_errors:
            report.notes.append(f"ezdxf audit našel {len(auditor.errors)} neopravitelných chyb v DXF")
        # entities dropped by the ezdxf audit (invalid geometry, misplaced data)
        removed = collections.Counter()
        for fix in auditor.fixes:
            msg = str(getattr(fix, "message", fix))
            m = re.match(r"Removed (?:invalid )?(?:DXF )?(?:entity )?([A-Z0-9_]+)\(#\w+\)(.*)", msg)
            if m and m.group(1) not in ("ACDBPLACEHOLDER",) and "DICTIONARY" not in m.group(2):
                reason = re.sub(r"\(#\w+\)|'[^']*'", "", m.group(2)).strip(" .") or "neplatná data"
                removed[f"{m.group(1)}: {reason}"] += 1
        for msg, k in removed.most_common(10):
            report.notes.append(f"audit ezdxf odstranil {msg} ({k}×)")

        log("[3/4] Extrahuji 3D geometrii …")
        ex = Extractor(doc, acds, report, with_lines=not args.no_lines)
        if is_dwg and header not in ("AC1027", "AC1032"):
            ex.json_acis = lambda: read_acis_via_json(dwg2dxf, src, tmpdir)
        ex.run()

        log("[4/4] Zapisuji glTF a HTML …")
        glb = out / f"{stem}.glb"
        html = out / f"{stem}.html"
        extras = {
            "source": src.name,
            "dwg_version": dwg_version,
            "loaded": dict(report.loaded),
            "failed": {k: sum(v.values()) for k, v in report.failed.items()},
            "units": int(doc.header.get("$INSUNITS", 0) or 0),
        }
        totals = None
        try:
            totals = write_glb(ex.model, ex.layer_info, glb, extras)
            write_html(glb, html, f"{src.name} – 3D", embed=not args.no_embed)
            if not args.no_dxf:
                if totals["triangles"] <= DXF_MAX_TRIANGLES:
                    write_dxf_3d(ex.model, out / f"{stem}_3d.dxf", None, f"{src.name} – 3D")
                else:
                    report.notes.append(f"DXF 3D nezapsán – model má {totals['triangles']} trojúhelníků "
                                        f"(limit {DXF_MAX_TRIANGLES})")
        except ValueError as e:
            log(f"  CHYBA: {e}")
        print_report(report, totals, dwg_version, acds_count, t0)
        for n in report.notes:
            log(f"Poznámka: {n}")
        if totals:
            log("")
            log(f"glTF:  {glb}")
            log(f"HTML:  {html}")
            if (out / f"{stem}_3d.dxf").is_file():
                log(f"DXF:   {out / f'{stem}_3d.dxf'}  (3D pro ZWCAD/AutoCAD)")
            if args.no_embed:
                log("       (spusťte např. 'python -m http.server' ve výstupním adresáři)")
        report_path = out / f"{stem}.report.json"
        report_path.write_text(json.dumps({
            "input": str(src), "dwg_version": dwg_version,
            "loaded": dict(report.loaded),
            "failed": {k: dict(v) for k, v in report.failed.items()},
            "skipped": dict(report.skipped),
            "acis_faces": dict(report.acis_faces),
            "acis_approximated_faces": dict(report.acis_approx),
            "acis_failed_faces": report.acis_failed_faces,
            "output": totals, "notes": report.notes,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0 if totals else 1
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
