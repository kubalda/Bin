#!/usr/bin/env python3
"""
trasa3d – 3D model venkovního vedení VN z 2D výkresu trasy (DWG/DXF).

Z půdorysného výkresu (koordinační situace ČEZ Distribuce) přečte:
  * podpěrné body – bloky na vrstvách „PB 22 kV“, „PB 35 kV“, „Stanice vn“,
  * popisky – číslo (SJZ), „10,5 m/3 kN“, typ konzoly, vodič,
  * projektové texty – „Nový PB č. 16 / 10,5 m/15 kN“, „Souřadnice nového PB č. N X= Y=“,
    vybavení PB (Pařát III kotevní, rovinná odbočná, ONZ, úsekový odpínač, trafostanice),
  * rozpětí – polylinie na vrstvách „Vedení … kV venkovní“ a čáry z PB do PB
    (např. nově kreslená odbočka),
a postaví 3D model POUZE vedení a jeho součástí: betonové sloupy JB, konzoly,
izolátory/řetězce, vodiče s průvěsem, úsekové odpínače, omezovače a sloupové
trafostanice BTS. Výstup jde do stejného prohlížeče jako dwg2web (glTF + HTML).

Rozměry podle katalogových listů ČEZ Distribuce:
  A0201.201A betonové sloupy (d1/d2, hloubka uložení), A202.023J konzoly rovinné,
  A202.022I konzoly Pařát, B500.001F sloupová trafostanice BTS, A206.001N vodiče AlFe.
Terén je rovný (výška 0,00), pokud výkres nemá výšky.

Spuštění:  python trasa3d.py Test.dwg -o vystup/
"""
from __future__ import annotations

import argparse
import json
import math
import re
import shutil
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import dwg2web as w  # noqa: E402
import numpy as np  # noqa: E402

# --------------------------------------------------------------------------
# katalogové hodnoty
# --------------------------------------------------------------------------
# betonové sloupy JB (A0201.201A, str. 9): typ (l, F) -> výrobce -> (l skutečná, h založení, d1, d2) [m]
#   M = Sloupárna Majdalena (region Východ), E = ELV Produkt (Morava)
POLE_TABLE = {
    (9.0, 3): {"M": (9.0, 1.6, .180, .302), "E": (9.1, 1.6, .180, .309)},
    (9.0, 6): {"M": (9.0, 1.6, .222, .332), "E": (9.1, 1.6, .220, .349)},
    (9.0, 10): {"M": (9.0, 1.8, .222, .332), "E": (9.1, 1.8, .220, .349)},
    (9.0, 12): {"M": (9.0, 1.8, .222, .332), "E": (9.1, 2.0, .220, .349)},
    (9.0, 15): {"M": (9.0, 1.8, .222, .332), "E": (9.1, 2.0, .220, .349)},
    (9.0, 20): {"M": (9.0, 2.0, .222, .332), "E": (9.1, 2.0, .220, .349)},
    (10.5, 3): {"M": (10.5, 1.8, .180, .317), "E": (10.6, 1.8, .180, .330)},
    (10.5, 6): {"M": (10.5, 1.8, .222, .347), "E": (10.6, 2.0, .220, .370)},
    (10.5, 10): {"M": (10.5, 2.0, .222, .347), "E": (10.6, 2.0, .220, .370)},
    (10.5, 12): {"M": (10.5, 2.0, .222, .347), "E": (10.6, 2.0, .220, .370)},
    (10.5, 15): {"M": (10.5, 2.0, .222, .347), "E": (10.6, 2.0, .220, .370)},
    (10.5, 20): {"M": (10.5, 2.0, .222, .347), "E": (10.6, 2.0, .220, .370)},
    (10.5, 25): {"M": (10.5, 2.0, .244, .378), "E": (10.6, 2.0, .250, .408)},
    (12.0, 3): {"M": (12.0, 2.0, .180, .332), "E": (12.1, 2.0, .180, .352)},
    (12.0, 6): {"M": (12.0, 2.0, .222, .363), "E": (12.1, 2.0, .220, .392)},
    (12.0, 10): {"M": (12.0, 2.0, .222, .363), "E": (12.1, 2.0, .220, .392)},
    (12.0, 12): {"M": (12.0, 2.0, .222, .363), "E": (12.1, 2.0, .220, .392)},
    (12.0, 15): {"M": (12.0, 2.0, .222, .363), "E": (12.1, 2.0, .220, .392)},
    (12.0, 20): {"M": (12.0, 2.0, .222, .363), "E": (12.1, 2.0, .220, .392)},
    (13.5, 6): {"M": (13.5, 2.0, .222, .378), "E": (13.6, 2.0, .220, .413)},
    (13.5, 10): {"M": (13.5, 2.0, .222, .378), "E": (13.6, 2.0, .220, .413)},
}
# barevné značení čela vrcholu sloupu podle jmenovité vrcholové síly (A0201.201A, pozn. 1)
FORCE_COLORS = {3: [(20, 20, 20)], 6: [(0, 160, 70)], 10: [(230, 20, 20)], 12: [(255, 230, 0)],
                15: [(20, 60, 220)], 20: [(235, 40, 140)], 25: [(255, 230, 0), (230, 20, 20)]}
FORCE_COLOR_NAMES = {3: "černá", 6: "zelená", 10: "červená", 12: "žlutá", 15: "modrá", 20: "růžová",
                     25: "žlutá/červená"}
LABEL_FROM_FOOT = 4.0   # m – vzdálenost štítku (označení) od paty sloupu
C_CAP = (25, 25, 28)    # krycí hlavice (plast)


def pole_spec(length: float, force: int, maker: str):
    """Rozměry sloupu z tabulky KL; nepřesný typ -> nejbližší (a poznámka)."""
    key = min(POLE_TABLE, key=lambda k: (abs(k[0] - length) * 10 + abs(k[1] - force)))
    return key, POLE_TABLE[key][maker]


# vodiče AlFe: jmenovitý průřez Al -> (průřez celkem mm2, hmotnost kg/m, průměr m)  (A206.001N)
CONDUCTORS = {25: (28.0, 0.098, 0.0068), 35: (40.1, 0.140, 0.0081), 42: (49.5, 0.172, 0.0090),
              50: (56.3, 0.196, 0.0096), 66: (77.0, 0.267, 0.0113), 70: (81.3, 0.284, 0.0117),
              95: (109.7, 0.380, 0.0136), 110: (131.0, 0.433, 0.0149)}
SAG_STRESS = 25.0      # MPa – vodorovné napětí vodiče pro výpočet průvěsu (cca +40 °C)
COND_RADIUS = 0.02     # m – poloměr vodiče v modelu (zvětšeno kvůli viditelnosti)

C_CONCRETE = (170, 170, 164)
C_CONCRETE_PAINT = (126, 146, 120)
C_STEEL = (128, 133, 140)
C_INSUL = (226, 224, 214)
C_STRING = (150, 68, 52)
C_COND_OLD = (196, 198, 204)
C_COND_NEW = (235, 120, 60)
C_TRAFO = (86, 104, 92)
C_BOX = (205, 207, 210)
C_FUSE = (180, 60, 50)

L_POLE_OLD, L_POLE_NEW = "VN – sloupy stávající", "VN – sloupy nové"
L_KONZ, L_INS = "VN – konzoly", "VN – izolátory a řetězce"
L_COND_OLD, L_COND_NEW = "VN – vodiče stávající", "VN – vodiče nové"
L_US, L_TS, L_CABLE = "VN – úsekové odpínače", "VN – trafostanice BTS", "VN – kabelové svody"
L_MARK = "VN – značení sloupů (čelo, hlavice, štítek)"
L_NN, L_BOX, L_GND = "NN – kabelové vedení", "NN – skříně v pilíři", "Uzemnění (FeZn 30x4)"
C_NN = (30, 30, 32)
C_FEZN = (150, 156, 162)
C_PILLAR = (196, 198, 194)
NN_DEPTH = 0.70          # m – uložení kabelu NN (chodník/zeleň dle ČSN 73 6005)
GND_DEPTHS = (0.5, 1.0)  # m – hloubka ekvipotenciálních kruhů (vnitřní ro / vnější rp)
TEST_CLAMP_Z = 1.8       # m – zkušební svorka zemnícího svodu nad terénem
# smyčkové / přípojkové skříně v pilíři (KL A411.003F): typ -> (šířka, hloubka, celkem, nad terénem, výška skříně) [m]
PILLARS = {"SS100": (0.32, 0.22, 1.815, 1.200, 0.600), "SS200": (0.32, 0.22, 1.815, 1.200, 0.600),
           "SS101": (0.32, 0.22, 1.815, 1.200, 0.600), "SS102": (0.32, 0.22, 1.815, 1.200, 0.600),
           "SS300": (0.47, 0.22, 1.815, 1.200, 0.600)}


# --------------------------------------------------------------------------
# geometrie
# --------------------------------------------------------------------------
class Geo:
    def __init__(self):
        self.model = w.Model()
        self.layer_info: dict[str, dict] = {}

    def add(self, layer, rgb, tris):
        if layer not in self.layer_info:
            self.layer_info[layer] = {"visible": True, "color": "#%02x%02x%02x" % rgb}
        self.model.add(layer, rgb, np.asarray(tris, dtype=float).reshape(-1, 3, 3), None, None)

    # válec / komolý kužel mezi body p0 a p1
    def cyl(self, layer, rgb, p0, p1, r0, r1=None, n=12, caps=True):
        r1 = r0 if r1 is None else r1
        p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
        ax = p1 - p0
        ln = np.linalg.norm(ax)
        if ln < 1e-9:
            return
        ax /= ln
        ref = np.array([0, 0, 1.0]) if abs(ax[2]) < 0.9 else np.array([1.0, 0, 0])
        u = np.cross(ax, ref)
        u /= np.linalg.norm(u)
        v = np.cross(ax, u)
        a = np.linspace(0, 2 * math.pi, n + 1)[:-1]
        ring = np.cos(a)[:, None] * u + np.sin(a)[:, None] * v
        b, t = p0 + r0 * ring, p1 + r1 * ring
        tris = []
        for i in range(n):
            j = (i + 1) % n
            tris += [(b[i], b[j], t[j]), (b[i], t[j], t[i])]
            if caps:
                tris += [(p0, b[j], b[i]), (p1, t[i], t[j])]
        self.add(layer, rgb, tris)

    # kvádr: střed, osy (e1, e2, e3) jednotkové, rozměry
    def box(self, layer, rgb, c, e1, e2, e3, s1, s2, s3):
        c = np.asarray(c, float)
        e = [np.asarray(x, float) * s / 2 for x, s in zip((e1, e2, e3), (s1, s2, s3))]
        P = [c + i * e[0] + j * e[1] + k * e[2] for i in (-1, 1) for j in (-1, 1) for k in (-1, 1)]
        faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
        tris = []
        for a, b, cc, d in faces:
            tris += [(P[a], P[b], P[cc]), (P[a], P[cc], P[d])]
        self.add(layer, rgb, tris)

    # nosník (profil s x s) mezi dvěma body
    def beam(self, layer, rgb, p0, p1, s=0.08):
        p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
        ax = p1 - p0
        ln = np.linalg.norm(ax)
        if ln < 1e-9:
            return
        ax /= ln
        ref = np.array([0, 0, 1.0]) if abs(ax[2]) < 0.9 else np.array([1.0, 0, 0])
        u = np.cross(ref, ax)
        u /= np.linalg.norm(u)
        v = np.cross(ax, u)
        self.box(layer, rgb, (p0 + p1) / 2, ax, u, v, ln, s, s)

    def tube(self, layer, rgb, pts, r, n=6):
        pts = [np.asarray(p, float) for p in pts]
        for a, b in zip(pts, pts[1:]):
            self.cyl(layer, rgb, a, b, r, n=n, caps=False)


# --------------------------------------------------------------------------
# data výkresu
# --------------------------------------------------------------------------
@dataclass
class Pole:
    idx: int
    xy: np.ndarray
    sources: set = field(default_factory=set)
    num: str | None = None
    length: float | None = None
    force: int | None = None
    new: bool = False
    painted: bool = False
    konz: list = field(default_factory=list)       # texty konzol
    us: bool = False
    ts: bool = False
    ts_name: str = ""
    cable: bool = False
    spans: list = field(default_factory=list)      # indexy rozpětí
    notes: list = field(default_factory=list)
    # odvozené
    z_top: float = 0.0
    frame: tuple = None
    attach: dict = field(default_factory=dict)     # span idx -> [3 body]


@dataclass
class Span:
    a: int
    b: int
    src: str
    new: bool = False
    cond: str = ""
    sag: float = 0.0
    stub: bool = False


def _txt(e) -> str:
    try:
        return e.plain_text() if e.dxftype() == "MTEXT" else e.dxf.text
    except Exception:  # noqa: BLE001
        return ""


def _num(s: str) -> float:
    return float(s.replace(",", ".").replace(" ", ""))


HEIGHT_RE = re.compile(r"(\d{1,2}[,.]\d)\s*m\s*/\s*(\d{1,2})\s*kN")


def read_drawing(doc, report: list[str]):
    msp = doc.modelspace()
    cand = []          # (xy, source)
    texts = []         # (layer, xy, text, type)
    routes = []        # (layer, [xy...])
    lines = []         # libovolné čáry (pro odbočky)
    inserts_us, inserts_ts, cables = [], [], []
    for e in msp:
        t = e.dxftype()
        lay = e.dxf.get("layer", "0")
        try:
            if t == "INSERT":
                p = np.array([e.dxf.insert.x, e.dxf.insert.y])
                if re.match(r"^PB\s*\d+\s*kV", lay):
                    cand.append((p, lay))
                elif lay.startswith("Stanice vn"):
                    cand.append((p, lay))
                    inserts_ts.append(p)
                elif lay.startswith("Úsečník"):
                    inserts_us.append(p)
            elif t in ("TEXT", "MTEXT"):
                p = np.array([e.dxf.insert.x, e.dxf.insert.y])
                texts.append((lay, p, _txt(e), t))
            elif t in ("LWPOLYLINE", "POLYLINE", "LINE"):
                if t == "LINE":
                    pts = [np.array([e.dxf.start.x, e.dxf.start.y]), np.array([e.dxf.end.x, e.dxf.end.y])]
                elif t == "LWPOLYLINE":
                    pts = [np.array(p[:2], float) for p in e.get_points()]
                else:
                    pts = [np.array([v.dxf.location.x, v.dxf.location.y]) for v in e.vertices]
                if len(pts) < 2:
                    continue
                if re.search(r"Vedení .*kV venkovní", lay):
                    routes.append((lay, pts))
                elif re.search(r"Vedení .*kV kabelové", lay):
                    cables.append(pts)
                else:
                    lines.append((lay, pts))
        except Exception:  # noqa: BLE001
            continue

    # sloučit kandidáty do podpěrných bodů (bloky PB + stanice na stejném místě)
    poles: list[Pole] = []
    for p, src in cand:
        for q in poles:
            if np.linalg.norm(q.xy - p) < 1.0:
                q.sources.add(src)
                break
        else:
            poles.append(Pole(len(poles), p.copy(), {src}))

    def nearest(p, maxd):
        best, bd = None, maxd
        for q in poles:
            d = float(np.linalg.norm(q.xy - p))
            if d < bd:
                best, bd = q, d
        return best

    # rozpětí z polylinií tras a z čar PB–PB
    spans: list[Span] = []
    seen = set()

    def add_span(a, b, src):
        key = (min(a.idx, b.idx), max(a.idx, b.idx))
        if a is b or key in seen:
            return
        seen.add(key)
        spans.append(Span(a.idx, b.idx, src))

    for lay, pts in routes:
        chain = []
        for p in pts:
            q = nearest(p, 2.5)
            if q is not None and (not chain or chain[-1] is not q):
                chain.append(q)
        for a, b in zip(chain, chain[1:]):
            add_span(a, b, lay)
    for lay, pts in lines:
        a, b = nearest(pts[0], 1.5), nearest(pts[-1], 1.5)
        if a and b and a is not b and np.linalg.norm(a.xy - b.xy) > 10:
            add_span(a, b, f"čára ({lay})")
    for i, s in enumerate(spans):
        poles[s.a].spans.append(i)
        poles[s.b].spans.append(i)

    # ---- popisky u sloupů -------------------------------------------------
    for lay, p, txt, t in texts:
        if not lay.startswith("Popiskový text - PB vn") and not lay.startswith("Popiskový text - Konzole"):
            continue
        q = nearest(p, 15.0)
        if q is None:
            continue
        txt = txt.strip()
        if "SJZ" in lay and txt:
            q.num = q.num or txt
        elif "Výška" in lay:
            m = HEIGHT_RE.search(txt)
            if m and q.length is None:
                q.length, q.force = _num(m.group(1)), int(m.group(2))
            elif "Nezji" in txt:
                q.notes.append("výška a síla ve výkresu „Nezjištěno“")
        elif "Konzole" in lay and txt:
            q.konz.append(txt)
        if "natírané" in lay and "nenatírané" not in lay:
            q.painted = True

    # ---- projektové texty (MTEXT): souřadnice, nové PB, vybavení -----------
    def pole_by_num(num, p):
        cands = [q for q in poles if q.num == num]
        return min(cands, key=lambda q: float(np.linalg.norm(q.xy - p)), default=None)

    for lay, p, txt, t in texts:
        for m in re.finditer(r"(?:PB|sloup)\s*č\.\s*(\w+)\s*X\s*=\s*(-?[\d.]+)\s*Y\s*=\s*(-?[\d.]+)", txt):
            q = nearest(np.array([float(m.group(2)), float(m.group(3))]), 2.0)
            if q is not None:
                q.num, q.new = m.group(1), True
        m = re.search(r"Podpěrný bod:.*?č\.\s*(\w+).*?X\s*=\s*(-?[\d.]+)\s*;?\s*Y\s*=\s*(-?[\d.]+)", txt, re.S)
        if m:
            q = nearest(np.array([float(m.group(2)), float(m.group(3))]), 2.0)
            if q is not None:
                q.num, q.new = m.group(1), True
    for lay, p, txt, t in texts:
        nums = set(re.findall(r"(?:PB|sloup(?: \(JB\))?|bod:[^č]*)\s*č\.\s*(\w+)", txt))
        if len(nums) != 1:
            continue
        q = pole_by_num(nums.pop(), p)
        if q is None or np.linalg.norm(q.xy - p) > 120:
            continue
        m = re.search(r"Nov\w*\s+(?:PB|betonový sloup(?: \(JB\))?|Podpěrný bod)[^\n]*?(?:JB\s*|typ\s*|\n)?(\d{1,2}[,.]\d)\s*m\s*/\s*(\d{1,2})\s*kN", txt)
        m2 = re.search(r"Podpěrný bod:\s*JB\s*(\d{1,2}[,.]\d)\s*m\s*/\s*(\d{1,2})\s*kN", txt)
        m = m or m2
        if m:
            q.length, q.force, q.new = _num(m.group(1)), int(m.group(2)), True
        for km in re.finditer(r"(Konzola[^:\n]*|ONZ\.PARAT[^:\n]*)", txt):
            k = km.group(1).strip()
            if k not in q.konz:
                q.konz.append(k)
        if re.search(r"trafostanice", txt, re.I):
            q.ts = True
            m = re.search(r"Název:\s*([^\n]+)", txt)
            if m:
                q.ts_name = m.group(1).strip()
            m = re.search(r"transformátor 22/0,4 kV - (\d+) kVA", txt)
            if m:
                q.ts_name += f" ({m.group(1)} kVA)"
        if re.search(r"ODPÍNAČ|odpínač", txt):
            q.us = True

    # ---- vodiče: každý popis k nejbližšímu rozpětí ------------------------
    def seg_dist(p, a, b):
        ab = b - a
        t = np.clip(np.dot(p - a, ab) / max(np.dot(ab, ab), 1e-9), 0, 1)
        return float(np.linalg.norm(p - (a + t * ab)))

    def nearest_span(p, maxd):
        best, bd = None, maxd
        for s in spans:
            d = seg_dist(p, poles[s.a].xy, poles[s.b].xy)
            if d < bd:
                best, bd = s, d
        return best

    region_cond = []
    for lay, p, txt, t in texts:
        if "AlFe" not in txt:
            continue
        m = re.search(r"AlFe\s*6?\s*(?:3\s*x\s*)?(\d+)", txt.replace("AlFe 3x", "AlFe 3x"))
        if not m:
            continue
        cond = f"AlFe {m.group(1)}"
        if lay.startswith("Popiskový text - Vedení vn venkovní") or "venkovní vedení" in txt:
            s = nearest_span(p, 20.0)
            if s is not None:
                s.cond = cond
                if re.search(r"Nové venkovní vedení", txt):
                    s.new = True
            region_cond.append((p, cond))
        elif "Stávající vodiče" in txt:
            region_cond.append((p, cond))

    # stanice, úsečníky, kabely
    for p in inserts_ts:
        q = nearest(p, 3.0)
        if q:
            q.ts = True
    for p in inserts_us:
        q = nearest(p, 3.0)
        if q:
            q.us = True
    for pts in cables:
        for p in (pts[0], pts[-1]):
            q = nearest(p, 3.0)
            if q:
                q.cable = True
    for lay, p, txt, t in texts:
        if lay.startswith("Popiskový text - Distribuční stanice - Název Bližší"):
            q = nearest(p, 8.0)
            if q and q.ts and not q.ts_name:
                q.ts_name = txt.strip()
    return poles, spans, region_cond


def pick_component(poles, spans, all_parts: bool):
    """Vybere souvislou část vedení (výkres může obsahovat více kopií trasy)."""
    parent = list(range(len(poles)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for s in spans:
        parent[find(s.a)] = find(s.b)
    comps: dict[int, list[int]] = {}
    for q in poles:
        if q.spans:
            comps.setdefault(find(q.idx), []).append(q.idx)
    if not comps:
        return [], comps
    if all_parts:
        return sorted(i for c in comps.values() for i in c), comps

    def score(c):
        return (sum(poles[i].new for i in c), sum(spans[k].new for i in c for k in poles[i].spans), len(c))

    best = max(comps.values(), key=score)
    return sorted(best), comps


# --------------------------------------------------------------------------
# stavba modelu
# --------------------------------------------------------------------------
def unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


STUB_LENGTH = 12.0   # m – kus vodiče směrem do stávající sítě (jen naznačení pokračování)


def build(poles, spans, sel, geo: Geo, region_cond, maker: str = "M", projected=None):
    """sel = celá souvislá část vedení (kvůli směrům rozpětí a natočení konzol),
    projected = PB, které se modelují (None = všechny v sel)."""
    selset = set(sel)
    proj = set(sel) if projected is None else set(projected)
    spans_all = [i for i, s in enumerate(spans) if s.a in selset and s.b in selset]
    spans_sel = [i for i in spans_all if spans[i].a in proj or spans[i].b in proj]
    labels = []

    # výchozí vodič pro rozpětí bez popisu
    default_cond = "AlFe 35"
    if region_cond:
        cx = np.mean([poles[i].xy for i in sel], axis=0)
        default_cond = min(region_cond, key=lambda c: np.linalg.norm(c[0] - cx))[1]
    for i in spans_sel:
        if not spans[i].cond:
            spans[i].cond = default_cond

    for pi in sorted(proj):
        q = poles[pi]
        if q.length is None:
            q.length, q.force = 10.5, (20 if q.ts else 10)
            q.notes.append("výška neuvedena – použito JB 10,5 m/%d kN" % q.force)
        key, (l_real, emb, d1, d2) = pole_spec(q.length, q.force or 10, maker)
        if key != (q.length, q.force):
            q.notes.append(f"typ {q.length}/{q.force} není v KL – použit {key[0]}/{key[1]}")
        q.z_top = l_real - emb
        r_at = lambda z: (d2 + (d1 - d2) * (z + emb) / l_real) / 2   # noqa: E731
        xy = q.xy
        P3 = lambda z: np.array([xy[0], xy[1], z])                   # noqa: E731
        rgb = C_CONCRETE_PAINT if q.painted else C_CONCRETE
        lay = L_POLE_NEW if q.new else L_POLE_OLD
        # dřík; čelo vrcholu (horních 0,25 m) v barvě podle vrcholové síly
        band = 0.25
        geo.cyl(lay, rgb, P3(0.0), P3(q.z_top - band), r_at(0.0), r_at(q.z_top - band), n=16)
        cols = FORCE_COLORS.get(key[1], [rgb])
        for k, col in enumerate(cols):
            z0 = q.z_top - band + band * k / len(cols)
            z1 = q.z_top - band + band * (k + 1) / len(cols)
            geo.cyl(L_MARK, col, P3(z0), P3(z1), r_at(z0) + 0.002, r_at(z1) + 0.002, n=16)
        # krycí hlavice (Ø D = d1 + 3 mm, V ≈ 60 mm)
        geo.cyl(L_MARK, C_CAP, P3(q.z_top), P3(q.z_top + 0.06), d1 / 2 + 0.003, n=16)
        # štítek s označením 4,0 m od paty (typ, výrobce, výrobní číslo)
        zl = LABEL_FROM_FOOT - emb
        rl = r_at(zl)
        q.label_z = zl
        q.r_top = d1 / 2
        q.spec = (key, l_real, emb, d1, d2)

        # směry rozpětí
        dirs = {}
        for si in q.spans:
            if si not in spans_all:
                continue
            s = spans[si]
            other = poles[s.b if s.a == pi else s.a]
            dirs[si] = unit(other.xy - xy)
        q.dirs = dirs
        keys = list(dirs)
        main = keys
        if len(keys) > 2:   # odbočný sloup: hlavní dvojice = nejvíc protilehlá
            best = min(((a, b) for ia, a in enumerate(keys) for b in keys[ia + 1:]),
                       key=lambda ab: float(np.dot(dirs[ab[0]], dirs[ab[1]])))
            main = list(best)
        q.main = main
        q.branch = [k for k in keys if k not in main]
        if len(main) == 2:
            a, b = dirs[main[0]], dirs[main[1]]
            along = unit(b - a) if np.linalg.norm(b - a) > 1e-6 else unit(np.array([-a[1], a[0]]))
            angle = math.degrees(math.acos(max(-1.0, min(1.0, float(np.dot(-a, b))))))
        elif len(main) == 1:
            along, angle = -dirs[main[0]], 0.0
        else:
            along, angle = np.array([1.0, 0.0]), 0.0
        q.angle = angle
        lat = np.array([-along[1], along[0]])
        q.frame = (np.append(along, 0.0), np.append(lat, 0.0))
        build_pole_equipment(q, geo)

        geo.box(L_MARK, (235, 235, 230), P3(zl) + np.append(-lat, 0.0) * (rl + 0.004),
                np.append(-lat, 0.0), np.append(along, 0.0), np.array([0, 0, 1.0]), 0.006, 0.12, 0.08)
        head = f"PB č. {q.num}" if q.num else "PB"
        sub = [f"JB {key[0]:g}/{key[1]} – čelo {FORCE_COLOR_NAMES.get(key[1], '?')}".replace(".", ",")]
        if q.new:
            sub.append("NOVÝ")
        if q.ts:
            sub.append("TS " + q.ts_name if q.ts_name else "TS")
        if q.us:
            sub.append("úsekový odpínač")
        labels.append({"pos": [xy[0], xy[1], q.z_top + 3.0], "h": head, "t": "\n".join(sub)})

    # vodiče
    for si in spans_sel:
        s = spans[si]
        A, B = poles[s.a], poles[s.b]
        stub = None
        if s.a not in proj or s.b not in proj:      # rozpětí do stávající sítě: jen začátek
            if s.a not in proj:
                A, B = B, A
            pa = A.attach.get(si)
            if not pa:
                continue
            shift = np.append(B.xy - A.xy, 0.0)
            pb = [np.asarray(p) + shift for p in pa]  # stejné uspořádání a výška na druhém konci
        else:
            pa, pb = A.attach.get(si), B.attach.get(si)
        if not pa or not pb:
            continue
        d = unit(B.xy - A.xy)

        def lat_of(p, ref=A.xy, d=d):
            v = np.asarray(p[:2]) - ref
            return d[0] * v[1] - d[1] * v[0]

        pa = sorted(pa, key=lat_of)
        pb = sorted(pb, key=lat_of)
        m = re.search(r"(\d+)", s.cond)
        sec = int(m.group(1)) if m else 35
        key = min(CONDUCTORS, key=lambda k: abs(k - sec))
        area, mass, _diam = CONDUCTORS[key]
        H = SAG_STRESS * area   # N
        L = float(np.linalg.norm(B.xy - A.xy))
        s.sag = 9.81 * mass * L * L / (8 * H)
        layer, rgb = (L_COND_NEW, C_COND_NEW) if s.new else (L_COND_OLD, C_COND_OLD)
        if s.a not in proj or s.b not in proj:
            stub = min(1.0, STUB_LENGTH / max(L, 1e-6))
            s.stub = True
        t_end = stub or 1.0
        n = max(4, int(L * t_end / 3))
        for p0, p1 in zip(pa, pb):
            p0, p1 = np.asarray(p0), np.asarray(p1)
            pts = []
            for k in range(n + 1):
                t = t_end * k / n
                p = p0 + (p1 - p0) * t
                p[2] -= 4 * s.sag * t * (1 - t)
                pts.append(p)
            geo.tube(layer, rgb, pts, COND_RADIUS, n=6)
    return spans_sel, labels


def build_pole_equipment(q: Pole, geo: Geo):
    """Konzoly, izolátory, odpínače, trafostanice; plní q.attach (body uchycení vodičů)."""
    along, lat = q.frame
    Z = np.array([0, 0, 1.0])
    c = np.array([q.xy[0], q.xy[1], 0.0])
    zt = q.z_top
    kz = " ".join(q.konz).lower()

    def P(u, z, a=0.0, lat_=lat, along_=along):
        return c + u * lat_ + a * along_ + z * Z

    anchor_all = ("kotev" in kz or "těžká" in kz or "tezka" in kz or q.ts
                  or len(q.dirs) == 1 or q.angle > 25)

    # --- hlavní konzola ------------------------------------------------------
    if q.ts:
        kind = "bts"
    elif "pařát" in kz or "parat" in kz:
        kind = "parat"
    elif "rovinná" in kz or "rovinna" in kz:
        kind = "rov_tezka" if "těžká" in kz else "rov_lehka"
    else:
        kind = "rov_tezka" if anchor_all else "rov_lehka"
        q.notes.append("typ konzoly neuveden – zvolena konzola rovinná " + ("těžká" if anchor_all else "lehká"))
    q.kind = kind

    phases = []   # (bod na konzole, podpěrný izolátor?)
    if kind in ("rov_lehka", "rov_tezka"):
        # A202.023J: nosník 3000 mm, 670 mm nad objímkou, izolátory ±1440 mm a uprostřed
        zb = zt + 0.55
        s = 0.10 if kind == "rov_tezka" else 0.08
        geo.beam(L_KONZ, C_STEEL, P(-1.5, zb), P(1.5, zb), s)
        for sg in (-1, 1):
            geo.beam(L_KONZ, C_STEEL, P(sg * 0.13, zt - 0.30), P(sg * 0.63, zb - 0.04), 0.06)
        geo.box(L_KONZ, C_STEEL, P(0, zt - 0.25), along, lat, Z, 0.30, 0.30, 0.35)
        phases = [P(u, zb + s / 2) for u in (-1.44, 0.0, 1.44)]
    elif kind == "parat":
        # A202.022I Pařát III: sloupek 1500 mm, ramena ±820 mm (590 mm nad objímkou), vrchol 2090 mm
        z0 = zt - 0.45
        geo.beam(L_KONZ, C_STEEL, P(0, z0), P(0, z0 + 2.09), 0.09)
        for sg in (-1, 1):
            geo.beam(L_KONZ, C_STEEL, P(0, z0 + 0.18), P(sg * 0.45, z0 + 0.05), 0.07)
            geo.beam(L_KONZ, C_STEEL, P(sg * 0.45, z0 + 0.05), P(sg * 0.82, z0 + 0.59), 0.07)
            geo.beam(L_KONZ, C_STEEL, P(sg * 0.25, z0 + 1.5), P(0, z0 + 2.0), 0.04)
        geo.box(L_KONZ, C_STEEL, P(0, z0 + 0.6), along, lat, Z, 0.32, 0.32, 0.30)
        phases = [P(-0.82, z0 + 0.62), P(0, z0 + 2.12), P(0.82, z0 + 0.62)]
    elif kind == "bts":
        # B500.001F: rovinná konzola VN 2100 mm 10 cm pod vrcholem, uchycení ±1000 mm
        zb = zt - 0.10
        geo.beam(L_KONZ, C_STEEL, P(-1.05, zb), P(1.05, zb), 0.09)
        geo.box(L_KONZ, C_STEEL, P(0, zb), along, lat, Z, 0.32, 0.32, 0.16)
        phases = [P(u, zb) for u in (-1.0, 0.0, 1.0)]
        # ochranné zakončení vrcholu

    def hang(points, span_ids, anchor, layer=L_INS):
        """Izolátory: podpěrné (vodič nahoře) nebo kotevní řetězce ve směru rozpětí."""
        for si in span_ids:
            d3 = np.append(q.dirs[si], 0.0)
            res = []
            for p in points:
                if anchor:
                    start = p + d3 * 0.12
                    end = start + d3 * 0.62
                    geo.cyl(layer, C_STRING, start, end, 0.045, n=10)
                    for k in range(4):   # talíře kompozitu
                        geo.cyl(layer, C_STRING, start + d3 * (0.12 + 0.12 * k),
                                start + d3 * (0.14 + 0.12 * k), 0.07, n=10)
                    res.append(end)
                else:
                    res.append(p + Z * 0.30)
            q.attach[si] = res
        if not anchor:
            for p in points:
                geo.cyl(layer, C_INSUL, p, p + Z * 0.27, 0.055, 0.04, n=12)
                geo.cyl(layer, C_INSUL, p + Z * 0.06, p + Z * 0.08, 0.09, n=12)
                geo.cyl(layer, C_INSUL, p + Z * 0.15, p + Z * 0.17, 0.08, n=12)

    hang(phases, q.main, anchor_all)

    # --- odbočná konzola (A202.023J rovinná odbočná 1000 mm) ---------------------
    for si in q.branch:
        d3 = np.append(q.dirs[si], 0.0)
        bl = np.array([-d3[1], d3[0], 0.0])
        zb = zt - 1.0
        geo.beam(L_KONZ, C_STEEL, P(0, zb) + d3 * 0.25 - bl * 1.0, P(0, zb) + d3 * 0.25 + bl * 1.0, 0.09)
        geo.beam(L_KONZ, C_STEEL, P(0, zb), P(0, zb) + d3 * 0.25, 0.09)
        pts = [P(0, zb) + d3 * 0.25 + bl * u for u in (-0.9, 0.0, 0.9)]
        hang(pts, [si], True)
        q.konz.append("(odbočná konzola pro odbočku)") if not any("odbočn" in k.lower() for k in q.konz) else None

    # --- konzola pro koncovky / omezovače -------------------------------------
    if "koncov" in kz or "omezova" in kz:
        zb = zt - 1.0
        geo.beam(L_KONZ, C_STEEL, P(-0.8, zb), P(0.8, zb), 0.07)
        for u in (-0.6, 0.0, 0.6):
            geo.cyl(L_INS, C_INSUL, P(u, zb + 0.035), P(u, zb + 0.33), 0.04, n=10)

    # --- úsekový odpínač (FLC / KBE) ----------------------------------------------
    if q.us:
        zb = zt - (1.9 if "koncov" in kz else 1.3)
        side = -along * 0.0
        geo.beam(L_US, C_STEEL, P(-1.0, zb) + side, P(1.0, zb) + side, 0.10)
        geo.box(L_US, C_STEEL, P(0, zb), along, lat, Z, 0.30, 0.30, 0.25)
        for u in (-0.75, 0.0, 0.75):
            for a in (-0.22, 0.22):
                geo.cyl(L_US, C_INSUL, P(u, zb + 0.05, a), P(u, zb + 0.40, a), 0.045, n=10)
            geo.beam(L_US, (210, 210, 215), P(u, zb + 0.42, -0.28), P(u, zb + 0.42, 0.28), 0.03)
        # táhlo pohonu a pohon
        geo.cyl(L_US, C_STEEL, P(0, 1.2, -(q.r_top + 0.12)), P(0, zb - 0.1, -(q.r_top + 0.12)), 0.02, n=8)
        geo.box(L_US, C_STEEL, P(0, 1.1, -(q.r_top + 0.12)), along, lat, Z, 0.14, 0.22, 0.30)

    # --- kabelový svod -------------------------------------------------------------
    if q.cable and not q.ts:
        off = along * (q.r_top + 0.10)
        geo.cyl(L_CABLE, (40, 40, 42), P(0, 0.0) + off, P(0, zt - 1.2) + off, 0.045, n=10)
        for u in (-0.3, 0.0, 0.3):
            geo.cyl(L_CABLE, (60, 60, 62), P(u, zt - 1.25) + off, P(u, zt - 0.85) + off, 0.035, n=8)

    # --- sloupová trafostanice BTS (B500.001F) ------------------------------------------
    if q.ts:
        # transformátor na straně přívodu (proti směru „along“ = k přicházejícímu vedení)
        t_dir = -along if q.main else along
        t_lat = np.array([-t_dir[1], t_dir[0], 0.0])
        zf = zt - 0.10 - 1.60       # konzola pojistek VN (1600 mm pod konzolou VN)
        for sg in (-1, 1):          # pár konzol pojistek (2 ks), nosník 1300 mm
            geo.beam(L_TS, C_STEEL, c + t_lat * -0.65 + t_dir * sg * 0.2 + Z * zf,
                     c + t_lat * 0.65 + t_dir * sg * 0.2 + Z * zf, 0.065)
        fuse_tops = []
        for u in (-0.55, 0.0, 0.55):
            base = c + t_lat * u + t_dir * 0.32 + Z * (zf + 0.04)
            geo.box(L_TS, C_STEEL, base + Z * 0.02, t_dir, t_lat, Z, 0.10, 0.08, 0.04)
            geo.cyl(L_TS, C_INSUL, base + Z * 0.04, base + Z * 0.20, 0.04, n=10)
            geo.cyl(L_TS, C_FUSE, base + Z * 0.20, base + Z * 0.52, 0.03, n=10)
            geo.cyl(L_TS, C_INSUL, base + Z * 0.52, base + Z * 0.66, 0.04, n=10)
            fuse_tops.append(base + Z * 0.66)
        # transformátor: vývody VN min. 5,0 m nad terénem (B500.001F)
        z_bush = max(5.0, zf - 1.6)
        tb_h, tb_w, tb_d = 1.05, 1.15, 0.75   # 160–400 kVA
        z_plat = z_bush - 0.30 - tb_h
        tc = c + t_dir * 0.85
        # konzola pod transformátor 1280 x 1000 mm, vzpěry
        for sg in (-0.5, 0.5):
            geo.beam(L_TS, C_STEEL, c + t_lat * sg + Z * (z_plat - 0.05),
                     c + t_lat * sg + t_dir * 1.33 + Z * (z_plat - 0.05), 0.10)
            geo.beam(L_TS, C_STEEL, c + t_lat * sg + t_dir * 0.2 + Z * (z_plat - 1.0),
                     c + t_lat * sg + t_dir * 1.0 + Z * (z_plat - 0.08), 0.06)
        face = c + t_dir * (q.r_top + 0.03)
        for sg in (-0.19, 0.19):    # svislé nosníky XJA03 (1130 mm) a třmeny
            geo.beam(L_TS, C_STEEL, face + t_lat * sg + Z * (z_plat - 1.13), face + t_lat * sg + Z * (z_plat - 0.05), 0.06)
        for zz in (z_plat - 1.10, z_plat - 0.58, z_plat - 0.08):
            geo.beam(L_TS, C_STEEL, face - t_lat * 0.30 + Z * zz, face + t_lat * 0.30 + Z * zz, 0.05)
        geo.box(L_TS, C_TRAFO, tc + Z * (z_plat + tb_h / 2), t_dir, t_lat, Z, tb_d, tb_w, tb_h)
        for k in range(-3, 4):      # žebra chladiče
            geo.box(L_TS, C_TRAFO, tc + t_lat * (k * 0.15) + t_dir * (tb_d / 2 + 0.07) + Z * (z_plat + tb_h * 0.45),
                    t_dir, t_lat, Z, 0.14, 0.02, tb_h * 0.75)
        geo.box(L_TS, C_TRAFO, tc + Z * (z_plat + tb_h + 0.12) - t_dir * 0.05, t_dir, t_lat, Z, 0.30, 0.55, 0.24)
        bush = []
        for u in (-0.32, 0.0, 0.32):
            b0 = tc + t_lat * u + t_dir * 0.18 + Z * (z_plat + tb_h)
            geo.cyl(L_TS, C_INSUL, b0, b0 + Z * 0.30, 0.045, 0.03, n=10)
            bush.append(b0 + Z * 0.30)
        for u in (-0.2, -0.07, 0.07, 0.2):
            b0 = tc + t_lat * u - t_dir * 0.22 + Z * (z_plat + tb_h)
            geo.cyl(L_TS, C_INSUL, b0, b0 + Z * 0.16, 0.03, n=8)
        # propojení: konzola VN -> pojistky (AlFe), pojistky -> vývody (pás Al)
        ph = sorted(phases, key=lambda p: float(np.dot(p - c, t_lat)))
        ft = sorted(fuse_tops, key=lambda p: float(np.dot(p - c, t_lat)))
        bs = sorted(bush, key=lambda p: float(np.dot(p - c, t_lat)))
        for a, b, cc in zip(ph, ft, bs):
            mid = (a + b) / 2 + t_dir * 0.15
            geo.tube(L_TS, C_COND_OLD, [a, mid, b], 0.012)
            fb = b - Z * 0.66
            geo.tube(L_TS, (200, 200, 205), [fb, fb - Z * 0.3 + t_dir * 0.1, cc + Z * 0.15, cc], 0.012)
        # rozváděč NN SVS-B na praporcové konzole + ochranná trubka Js 90
        r_dir = -t_dir
        rc = c + r_dir * 0.55 + Z * 1.25
        q.nn_point = c + r_dir * 0.55
        geo.box(L_TS, C_BOX, rc, r_dir, np.cross(Z, r_dir), Z, 0.40, 1.00, 1.30)
        geo.beam(L_TS, C_STEEL, c + Z * 0.45, c + r_dir * 0.75 + Z * 0.45, 0.06)
        geo.beam(L_TS, C_STEEL, c + Z * 1.2, c + r_dir * 0.35 + Z * 0.55, 0.05)
        pipe_off = np.cross(Z, t_dir) * (q.r_top + 0.12)
        geo.cyl(L_TS, (60, 62, 66), c + pipe_off + Z * 1.9, c + pipe_off + Z * (z_plat - 0.1), 0.045, n=10)
        geo.tube(L_TS, (60, 62, 66), [c + pipe_off + Z * (z_plat - 0.1), tc - t_dir * 0.2 + Z * (z_plat + tb_h + 0.1)], 0.03)


# --------------------------------------------------------------------------
def read_nn_ground(doc):
    """Kabely NN (vrstva „Vedení nn kabelové“ nebo typ čáry Silnop*), skříně v pilíři,
    kruhy uzemnění (CIRCLE/ARC) a texty k uzemnění."""
    msp = doc.modelspace()
    cables, boxes, circles, texts = [], [], [], []
    for e in msp:
        t = e.dxftype()
        lay = e.dxf.get("layer", "0")
        try:
            if t == "LWPOLYLINE":
                lt = str(e.dxf.get("linetype", "") or "")
                if re.search(r"Vedení nn kabelové", lay) or lt.lower().startswith("silnop"):
                    pts = [np.array(p[:2], float) for p in e.get_points()]
                    if len(pts) >= 2:
                        cables.append({"pts": pts, "layer": lay, "new": not lay.startswith("Vedení nn")})
            elif t == "INSERT":
                name = e.dxf.name
                if lay.startswith("Skříň") or re.match(r"CEZ002B", name):
                    boxes.append({"xy": np.array([e.dxf.insert.x, e.dxf.insert.y]), "rot": e.dxf.rotation,
                                  "layer": lay, "type": None, "label": ""})
            elif t in ("CIRCLE", "ARC"):
                c = e.dxf.center
                circles.append((np.array([c.x, c.y]), float(e.dxf.radius)))
            elif t in ("TEXT", "MTEXT"):
                texts.append((lay, np.array([e.dxf.insert.x, e.dxf.insert.y]), _txt(e)))
        except Exception:  # noqa: BLE001
            continue
    for lay, p, txt in texts:
        m = re.search(r"\b(SS\s?\d{3})\s*/\s*([A-Z0-9-]+)", txt)
        if m:
            b = min(boxes, key=lambda b: float(np.linalg.norm(b["xy"] - p)), default=None)
            if b is not None and np.linalg.norm(b["xy"] - p) < 12:
                b["type"] = m.group(1).replace(" ", "")
                b["label"] = " ".join(x.strip() for x in txt.splitlines() if x.strip())[:60]
    return cables, boxes, circles, texts


def build_nn_ground(doc, poles, proj, geo: Geo, labels, report):
    cables, boxes, circles, texts = read_nn_ground(doc)
    Z = np.array([0, 0, 1.0])
    proj_poles = [poles[i] for i in proj]

    def near_pole(p, d=3.0):
        return min((q for q in proj_poles if np.linalg.norm(q.xy - p) < d),
                   key=lambda q: float(np.linalg.norm(q.xy - p)), default=None)

    # ---- kabely NN připojené na projektované PB (trafostanici) ----------------
    used_boxes = []
    for cab in cables:
        pts = cab["pts"]
        qa, qb = near_pole(pts[0]), near_pole(pts[-1])
        if qa is None and qb is None:
            continue
        if qa is None:
            pts = pts[::-1]
            qa = qb
        # zjednodušit: vynechat body blíž než 0,3 m
        clean = [pts[0]]
        for p in pts[1:]:
            if np.linalg.norm(p - clean[-1]) > 0.3:
                clean.append(p)
        start = getattr(qa, "nn_point", None)
        path = [np.append(p, -NN_DEPTH) for p in clean]
        if start is not None:   # od rozváděče NN na sloupu dolů do výkopu
            path[0] = np.array([start[0], start[1], -NN_DEPTH])
            geo.cyl(L_NN, C_NN, np.array([start[0], start[1], 0.75]), path[0], 0.03, n=8)
        geo.tube(L_NN, C_NN, path, 0.03, n=8)
        end = clean[-1]
        L = sum(float(np.linalg.norm(a - b)) for a, b in zip(clean, clean[1:]))
        box = min(boxes, key=lambda b: float(np.linalg.norm(b["xy"] - end)), default=None)
        if box is not None and np.linalg.norm(box["xy"] - end) < 3.0:
            used_boxes.append(box)
            geo.cyl(L_NN, C_NN, path[-1], np.array([box["xy"][0], box["xy"][1], -0.3]), 0.03, n=8)
        report.append(f"kabel NN z PB {qa.num}: {L:.1f} m{' (nový)' if cab['new'] else ''}")

    # ---- skříně v pilíři (KL A411.003F) ------------------------------------------
    for b in used_boxes:
        typ = b["type"] or "SS200"
        w_, d_, h_all, h_up, h_box = PILLARS.get(typ, PILLARS["SS200"])
        a = math.radians(b["rot"])
        ex = np.array([math.cos(a), math.sin(a), 0.0])     # šířka pilíře
        ey = np.array([-ex[1], ex[0], 0.0])                # hloubka (čelo)
        c = np.array([b["xy"][0], b["xy"][1], 0.0])
        z0 = h_up - h_all
        geo.box(L_BOX, C_PILLAR, c + Z * ((z0 + h_up - h_box) / 2), ex, ey, Z, w_, d_, h_up - h_box - z0)
        geo.box(L_BOX, (214, 216, 212), c + Z * (h_up - h_box / 2), ex, ey, Z, w_, d_, h_box)
        geo.box(L_BOX, (175, 178, 174), c + Z * (h_up - h_box / 2) + ey * (d_ / 2 + 0.004), ex, ey, Z,
                w_ * 0.8, 0.008, h_box * 0.85)                    # dveře
        geo.box(L_BOX, (230, 200, 40), c + Z * (h_up - 0.18) + ey * (d_ / 2 + 0.01), ex, ey, Z, 0.07, 0.004, 0.06)
        labels.append({"pos": [c[0], c[1], h_up + 0.9], "h": typ + " v pilíři",
                       "t": b["label"] or "skříň NN"})
        report.append(f"skříň {typ} v pilíři ({b['label'] or ''})".strip())

    # ---- uzemnění: ekvipotenciální kruhy kolem PB --------------------------------------
    for q in proj_poles:
        radii = sorted({round(r, 2) for c, r in circles if np.linalg.norm(c - q.xy) < 0.5 and 0.6 <= r <= 6.0})
        if not radii:
            continue
        along, lat = q.frame
        c = np.array([q.xy[0], q.xy[1], 0.0])
        a = np.linspace(0, 2 * math.pi, 49)
        depths = []
        for k, r in enumerate(radii):
            dz = GND_DEPTHS[min(k, len(GND_DEPTHS) - 1)]
            depths.append(dz)
            ring = [c + np.array([r * math.cos(t), r * math.sin(t), -dz]) for t in a]
            geo.tube(L_GND, C_FEZN, ring, 0.015, n=6)
        # propojení kruhů a svod k PB (pásek FeZn 30x4)
        d = -lat
        pts = [c + d * (q.r_top + 0.03) + Z * TEST_CLAMP_Z, c + d * (q.r_top + 0.03) - Z * depths[0]]
        for r, dz in zip(radii, depths):
            pts.append(c + d * r - Z * dz)
        geo.tube(L_GND, C_FEZN, pts, 0.015, n=6)
        geo.box(L_GND, (90, 95, 100), c + d * (q.r_top + 0.06) + Z * TEST_CLAMP_Z, d, np.cross(Z, d), Z, 0.06, 0.08, 0.10)
        top = q.z_top - 1.2 if (q.us or q.ts) else None
        if top:
            geo.cyl(L_GND, C_FEZN, c + d * (q.r_top + 0.03) + Z * TEST_CLAMP_Z, c + d * (q.r_top + 0.03) + Z * top, 0.012, n=6)
        report.append(f"uzemnění PB {q.num}: {len(radii)}× ekvipotenciální kruh r = "
                      + ", ".join(f"{r:g} m (hl. {dz:g} m)" for r, dz in zip(radii, depths)))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="trasa3d",
                                 description="3D model venkovního vedení VN z 2D výkresu trasy (DWG/DXF).")
    ap.add_argument("input", help="výkres trasy .dwg nebo .dxf")
    ap.add_argument("-o", "--output", default="vystup", help="výstupní adresář")
    ap.add_argument("--vyrobce", choices=["auto", "M", "E"], default="auto",
                    help="výrobce sloupů: M = Sloupárna Majdalena, E = ELV Produkt (výchozí: podle výkresu)")
    ap.add_argument("--stavajici", action="store_true",
                    help="modelovat i stávající PB souvislé části (jinak jen projektované = nové PB)")
    ap.add_argument("--vse", action="store_true", help="všechny části vedení ve výkresu (jinak jen projektovaná)")
    ap.add_argument("--no-embed", action="store_true", help="nevkládat .glb do HTML")
    ap.add_argument("--no-dxf", action="store_true", help="nezapisovat 3D model do DXF (pro ZWCAD/AutoCAD)")
    ap.add_argument("--no-install", action="store_true", help="neinstalovat LibreDWG automaticky")
    args = ap.parse_args(argv)
    import logging
    logging.getLogger("ezdxf").setLevel(logging.ERROR)

    t0 = time.time()
    src = Path(args.input).resolve()
    out = Path(args.output).resolve()
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="trasa3d-"))
    try:
        if src.suffix.lower() == ".dwg":
            exe = w.ensure_dwg2dxf(not args.no_install)
            dxf = tmp / (src.stem + ".dxf")
            w.log(f"[1/4] DWG → DXF ({exe}) …")
            ok, msg = w.dwg_to_dxf(exe, src, dxf)
            if not ok:
                w.log("dwg2dxf selhal:\n" + msg[-1500:])
                return 3
        else:
            dxf = src
        w.log("[2/4] Načítám výkres …")
        rep = w.Report()
        doc, _aud = w.load_dxf(dxf, tmp, rep)
        notes: list[str] = []
        poles, spans, region_cond = read_drawing(doc, notes)
        maker = args.vyrobce
        if maker == "auto":
            alltxt = " ".join(_txt(e) for e in doc.modelspace().query("TEXT MTEXT"))
            maker = "E" if ("ELV" in alltxt and "Majdalena" not in alltxt) else "M"
            w.log("      výrobce sloupů: " + ("ELV Produkt" if maker == "E" else "Sloupárna Majdalena")
                  + (" (podle textu ve výkresu)" if ("Majdalena" in alltxt or "ELV" in alltxt) else " (výchozí)"))
        sel, comps = pick_component(poles, spans, args.vse)
        if not sel:
            w.log("Ve výkresu jsem nenašel žádné rozpětí vedení (vrstvy „Vedení … kV venkovní“ + bloky PB).")
            return 1
        w.log(f"      podpěrných bodů celkem {sum(1 for q in poles if q.spans)}, "
              f"souvislých částí vedení {len(comps)}, vybrána {'všechny' if args.vse else 'část s projektem'} "
              f"({len(sel)} PB)")
        w.log("[3/4] Stavím 3D model vedení …")
        geo = Geo()
        projected = None if args.stavajici else [i for i in sel if poles[i].new]
        if projected is not None and not projected:
            w.log("      ve výkresu nejsou označené nové PB – modeluji celou část vedení")
            projected = None
        if projected is not None:
            w.log("      projektované PB: " + ", ".join(str(poles[i].num or "?") for i in projected)
                  + "  (stávající síť jen naznačena začátkem vodičů)")
        spans_sel, labels = build(poles, spans, sel, geo, region_cond, maker, projected)
        nn_report: list[str] = []
        build_nn_ground(doc, poles, projected if projected is not None else sel, geo, labels, nn_report)
        sel = projected if projected is not None else sel

        # popisky do souřadnic glTF až po zápisu (známe posun počátku)
        w.log("[4/4] Zapisuji glTF a HTML …")
        glb = out / f"{src.stem}_vedeni3d.glb"
        html = out / f"{src.stem}_vedeni3d.html"
        extras = {"source": src.name, "dwg_version": "3D model vedení z 2D trasy (trasa3d)",
                  "loaded": {"podpěrné body": len(sel), "rozpětí": len(spans_sel),
                             "trafostanice": sum(poles[i].ts for i in sel),
                             "úsekové odpínače": sum(poles[i].us for i in sel)}}
        # předběžný zápis kvůli posunu počátku
        totals = w.write_glb(geo.model, geo.layer_info, glb, extras)
        cx, cy, cz = extras["origin_offset"]
        extras["ground_y"] = -cz          # terén 0,00 (uzemnění a kabely jsou pod ním)
        extras["labels"] = [{"p": [l["pos"][0] - cx, l["pos"][2] - cz, -(l["pos"][1] - cy)], "h": l["h"], "t": l["t"]}
                            for l in labels]
        totals = w.write_glb(geo.model, geo.layer_info, glb, extras)
        w.write_html(glb, html, f"{src.stem} – 3D vedení", embed=not args.no_embed)
        dxf_out = None
        if not args.no_dxf:
            dxf_out = out / f"{src.stem}_vedeni3d.dxf"
            w.write_dxf_3d(geo.model, dxf_out, labels, f"{src.stem} – 3D vedení")

        # ---- zpráva ----
        print()
        print("Podpěrné body:")
        print(f"  {'č.':>4}  {'sloup':<10} {'čelo vrcholu':<13} {'založení':<9} {'stav':<10} {'konzola / výstroj':<58} poznámka")
        for i in sorted(sel, key=lambda i: (poles[i].num is None, str(poles[i].num).zfill(4))):
            q = poles[i]
            vyb = {"rov_lehka": "rovinná lehká", "rov_tezka": "rovinná těžká", "parat": "Pařát III",
                   "bts": "BTS – rovinná konzola VN"}[q.kind]
            if "kotev" in " ".join(q.konz).lower():
                vyb += " kotevní"
            extra = []
            if q.branch:
                extra.append("odbočná")
            if "koncov" in " ".join(q.konz).lower():
                extra.append("koncovky/omezovače")
            if q.us:
                extra.append("úsekový odpínač")
            if q.ts:
                extra.append("trafostanice" + (f" {q.ts_name}" if q.ts_name else ""))
            if q.cable and not q.ts:
                extra.append("kabelový svod")
            s = vyb + (" + " + ", ".join(extra) if extra else "")
            key, l_real, emb, d1, d2 = q.spec
            znac = f"JB {key[0]:g}/{key[1]}".replace(".", ",")
            print(f"  {q.num or '?':>4}  {znac:<10} {FORCE_COLOR_NAMES.get(key[1], '?'):<13} h={emb:.1f} m  "
                  f"{'nový' if q.new else 'stávající':<10} "
                  f"{s:<58} {'; '.join(q.notes)}".replace(".", ",", 1))
        print()
        print("Rozpětí:")
        for si in spans_sel:
            s = spans[si]
            A, B = poles[s.a], poles[s.b]
            L = float(np.linalg.norm(A.xy - B.xy))
            print(f"  PB {A.num or '?':>3} – PB {B.num or '?':<3} {L:6.1f} m  {s.cond:<9} průvěs {s.sag:4.2f} m"
                  f"  {'nové' if s.new else 'stávající'}" + ("  (do stávající sítě – jen začátek vodičů)" if s.stub else ""))
        if nn_report:
            print()
            print("Kabely NN, skříně, uzemnění:")
            for r in nn_report:
                print("  " + r)
        print()
        print(f"Model: {totals['triangles']:,} trojúhelníků, {len(geo.layer_info)} vrstev, "
              f"{time.time() - t0:.1f} s".replace(",", " "))
        print(f"glTF:  {glb}")
        print(f"HTML:  {html}")
        if dxf_out:
            print(f"DXF:   {dxf_out}  (3D v souřadnicích výkresu – ZWCAD/AutoCAD, uložit jako DWG)")
        (out / f"{src.stem}_vedeni3d.json").write_text(json.dumps({
            "poles": [{"num": poles[i].num, "x": float(poles[i].xy[0]), "y": float(poles[i].xy[1]),
                       "length": poles[i].length, "force": poles[i].force,
                       "oznaceni": "JB %g/%d" % poles[i].spec[0], "celo_vrcholu": FORCE_COLOR_NAMES.get(poles[i].spec[0][1]),
                       "hloubka_zalozeni": poles[i].spec[2], "d1": poles[i].spec[3], "d2": poles[i].spec[4], "new": poles[i].new,
                       "konzoly": poles[i].konz, "kind": poles[i].kind, "us": poles[i].us, "ts": poles[i].ts,
                       "ts_name": poles[i].ts_name, "notes": poles[i].notes} for i in sel],
            "spans": [{"a": poles[spans[i].a].num, "b": poles[spans[i].b].num, "cond": spans[i].cond,
                       "new": spans[i].new, "sag": round(spans[i].sag, 3),
                       "length": round(float(np.linalg.norm(poles[spans[i].a].xy - poles[spans[i].b].xy)), 2)}
                      for i in spans_sel],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
