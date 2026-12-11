"""Generate a 3D test drawing (DXF) for dwg2web.

    python tests/make_test_model.py test_3d.dxf
    dxf2dwg -y -o test_3d.dwg test_3d.dxf     # optional, LibreDWG

Contains 3DFACE, MESH, POLYFACE, POLYMESH, extruded LINE/CIRCLE/ARC/LWPOLYLINE,
SOLID with thickness, nested / rotated / mirrored block references, MINSERT and
ACIS solids (box with a cylindrical hole, cylinder, cone, sphere, hemisphere,
torus) written as SAT 4.0 text.
"""
from __future__ import annotations

import math
import sys

import ezdxf
from ezdxf.render import forms


class Sat:
    """Tiny SAT (ACIS 4.0) writer for analytic test bodies."""

    def __init__(self):
        self.recs: list[str] = []

    def add(self, text: str) -> int:
        self.recs.append(text)
        return len(self.recs) - 1

    def set(self, i: int, text: str):
        self.recs[i] = text

    @staticmethod
    def v(p):
        return " ".join(f"{x:.12g}" for x in p)

    def lines(self) -> list[str]:
        def lp(text):  # length prefixed SAT string
            return f"@{len(text)} {text}"

        head = [
            "400 0 1 0",
            " ".join((lp("dwg2web"), lp("ACIS 4.0 test"), lp("Thu Jan  1 00:00:00 2026"))),
            "1 9.9999999999999995e-07 1e-10",
        ]
        return head + [r + " #" for r in self.recs] + ["End-of-ACIS-data"]


def _r(i):
    return f"${i}" if i is not None and i >= 0 else "$-1"




class BodyBuilder:
    def __init__(self):
        self.s = Sat()
        self.body = self.s.add("")
        self.lump = self.s.add("")
        self.shell = self.s.add("")
        self.faces: list[int] = []
        self.edges: dict[int, dict] = {}

    def point_vertex(self, p) -> int:
        pt = self.s.add(f"point $-1 {Sat.v(p)}")
        vx = self.s.add("")  # filled later (needs edge)
        self.edges.setdefault("_vertices", []).append((vx, pt))
        return vx

    def edge(self, v0: int, v1: int, curve_text: str | None, reversed_=False) -> int:
        curve = self.s.add(curve_text) if curve_text else -1
        e = self.s.add("")
        self.edges[e] = {"v0": v0, "v1": v1, "curve": curve, "rev": reversed_, "coedge": None}
        return e

    def face(self, surface_text: str, loops, reversed_=False):
        surf = self.s.add(surface_text)
        f = self.s.add("")
        loop_ids = []
        for loop in loops:
            lp = self.s.add("")
            ces = []
            for e, rev in loop:
                ce = self.s.add("")
                ces.append((ce, e, rev))
                if self.edges[e]["coedge"] is None:
                    self.edges[e]["coedge"] = ce
            n = len(ces)
            for k, (ce, e, rev) in enumerate(ces):
                nxt = ces[(k + 1) % n][0]
                prv = ces[(k - 1) % n][0]
                self.s.set(ce, f"coedge $-1 {_r(nxt)} {_r(prv)} $-1 {_r(e)} {'reversed' if rev else 'forward'} {_r(lp)} $-1")
            loop_ids.append((lp, ces[0][0] if ces else -1))
        for k, (lp, first) in enumerate(loop_ids):
            nxt = loop_ids[k + 1][0] if k + 1 < len(loop_ids) else -1
            self.s.set(lp, f"loop $-1 {_r(nxt)} {_r(first)} {_r(f)}")
        self.faces.append((f, loop_ids[0][0] if loop_ids else -1, surf, reversed_))

    def finish(self) -> list[str]:
        s = self.s
        s.set(self.body, f"body $-1 {_r(self.lump)} $-1 $-1")
        s.set(self.lump, f"lump $-1 $-1 {_r(self.shell)} {_r(self.body)}")
        s.set(self.shell, f"shell $-1 $-1 $-1 {_r(self.faces[0][0])} $-1 {_r(self.lump)}")
        for k, (f, lp, surf, rev) in enumerate(self.faces):
            nxt = self.faces[k + 1][0] if k + 1 < len(self.faces) else -1
            s.set(f, f"face $-1 {_r(nxt)} {_r(lp)} {_r(self.shell)} $-1 {_r(surf)} "
                     f"{'reversed' if rev else 'forward'} single")
        first_edge_of_vertex = {}
        for e, d in self.edges.items():
            if e == "_vertices":
                continue
            s.set(e, f"edge $-1 {_r(d['v0'])} {_r(d['v1'])} {_r(d['coedge'])} {_r(d['curve'])} "
                     f"{'reversed' if d['rev'] else 'forward'}")
            first_edge_of_vertex.setdefault(d["v0"], e)
            first_edge_of_vertex.setdefault(d["v1"], e)
        for vx, pt in self.edges.get("_vertices", []):
            s.set(vx, f"vertex $-1 {_r(first_edge_of_vertex.get(vx, -1))} {_r(pt)}")
        return s.lines()


def plane(o, n, u):
    return f"plane-surface $-1 {Sat.v(o)} {Sat.v(n)} {Sat.v(u)} forward_v I I I I"


def circle(c, n, r, start_dir=(1, 0, 0)):
    major = tuple(r * x for x in start_dir)
    return f"ellipse-curve $-1 {Sat.v(c)} {Sat.v(n)} {Sat.v(major)} 1 I I"


def line(p0, p1):
    d = tuple(b - a for a, b in zip(p0, p1))
    return f"straight-curve $-1 {Sat.v(p0)} {Sat.v(d)} I I"


def cone(c, axis, r, sin_a=0.0, cos_a=1.0):
    return (f"cone-surface $-1 {Sat.v(c)} {Sat.v(axis)} {Sat.v((r, 0, 0))} 1 I I "
            f"{sin_a:.12g} {cos_a:.12g} {r:.12g} forward I I I I")


def make_cylinder(c=(0, 0, 0), r=1.0, h=2.0):
    b = BodyBuilder()
    x, y, z = c
    v0 = b.point_vertex((x + r, y, z))
    v1 = b.point_vertex((x + r, y, z + h))
    e0 = b.edge(v0, v0, circle((x, y, z), (0, 0, 1), r))
    e1 = b.edge(v1, v1, circle((x, y, z + h), (0, 0, 1), r))
    b.face(cone((x, y, z), (0, 0, 1), r), [[(e0, True)], [(e1, False)]])
    b.face(plane((x, y, z + h), (0, 0, 1), (1, 0, 0)), [[(e1, True)]])
    b.face(plane((x, y, z), (0, 0, -1), (1, 0, 0)), [[(e0, False)]])
    return b.finish()


def make_cone(c=(0, 0, 0), r=1.0, h=2.0):
    b = BodyBuilder()
    x, y, z = c
    half = math.atan2(r, h)
    vb = b.point_vertex((x + r, y, z))
    va = b.point_vertex((x, y, z + h))
    e0 = b.edge(vb, vb, circle((x, y, z), (0, 0, 1), r))
    ea = b.edge(va, va, None)
    b.face(cone((x, y, z), (0, 0, 1), r, -math.sin(half), math.cos(half)), [[(e0, True)], [(ea, False)]])
    b.face(plane((x, y, z), (0, 0, -1), (1, 0, 0)), [[(e0, False)]])
    return b.finish()


def make_sphere(c=(0, 0, 0), r=1.0):
    b = BodyBuilder()
    surf = f"sphere-surface $-1 {Sat.v(c)} {r:.12g} 1 0 0 0 0 1 forward_v I I I I"
    b.face(surf, [])
    return b.finish()


def make_hemisphere(c=(0, 0, 0), r=1.0):
    b = BodyBuilder()
    x, y, z = c
    v = b.point_vertex((x + r, y, z))
    e = b.edge(v, v, circle(c, (0, 0, 1), r))
    surf = f"sphere-surface $-1 {Sat.v(c)} {r:.12g} 1 0 0 0 0 1 forward_v I I I I"
    b.face(surf, [[(e, False)]])
    b.face(plane(c, (0, 0, -1), (1, 0, 0)), [[(e, True)]])
    return b.finish()


def make_torus(c=(0, 0, 0), R=2.0, r=0.5):
    b = BodyBuilder()
    surf = f"torus-surface $-1 {Sat.v(c)} 0 0 1 {R:.12g} {r:.12g} 1 0 0 forward_v I I I I"
    b.face(surf, [])
    return b.finish()


def make_box_with_hole(c=(0, 0, 0), a=4.0, h=1.5, hr=0.8):
    """Box a x a x h with a vertical cylindrical hole of radius hr."""
    b = BodyBuilder()
    x0, y0, z0 = c
    P = {}
    for i, (dx, dy) in enumerate([(0, 0), (a, 0), (a, a), (0, a)]):
        P[("b", i)] = b.point_vertex((x0 + dx, y0 + dy, z0))
        P[("t", i)] = b.point_vertex((x0 + dx, y0 + dy, z0 + h))

    def pos(k):
        i = k[1]
        dx, dy = [(0, 0), (a, 0), (a, a), (0, a)][i]
        return (x0 + dx, y0 + dy, z0 + (h if k[0] == "t" else 0))

    E = {}
    for lev in "bt":
        for i in range(4):
            k0, k1 = (lev, i), (lev, (i + 1) % 4)
            E[(lev, i)] = b.edge(P[k0], P[k1], line(pos(k0), pos(k1)))
    for i in range(4):
        E[("v", i)] = b.edge(P[("b", i)], P[("t", i)], line(pos(("b", i)), pos(("t", i))))
    cx, cy = x0 + a / 2, y0 + a / 2
    hb = b.point_vertex((cx + hr, cy, z0))
    ht = b.point_vertex((cx + hr, cy, z0 + h))
    cb = b.edge(hb, hb, circle((cx, cy, z0), (0, 0, 1), hr))
    ct = b.edge(ht, ht, circle((cx, cy, z0 + h), (0, 0, 1), hr))
    # top (normal +z): outer ccw, hole cw
    b.face(plane((x0, y0, z0 + h), (0, 0, 1), (1, 0, 0)),
           [[(E[("t", i)], False) for i in range(4)], [(ct, True)]])
    # bottom (normal -z)
    b.face(plane((x0, y0, z0), (0, 0, -1), (1, 0, 0)),
           [[(E[("b", i)], True) for i in reversed(range(4))], [(cb, False)]])
    # sides
    normals = [(0, -1, 0), (1, 0, 0), (0, 1, 0), (-1, 0, 0)]
    for i in range(4):
        j = (i + 1) % 4
        b.face(plane(pos(("b", i)), normals[i], (1, 0, 0)),
               [[(E[("b", i)], False), (E[("v", j)], False), (E[("t", i)], True), (E[("v", i)], True)]])
    # hole surface: cylinder with normal pointing to the axis -> reversed face
    b.face(cone((cx, cy, z0), (0, 0, 1), hr), [[(cb, True)], [(ct, False)]], reversed_=True)
    return b.finish()


def add_solid(msp, sat_lines, layer, color=None, kind="3DSOLID"):
    attribs = {"layer": layer}
    if color is not None:
        attribs["color"] = color
    e = msp.add_3dsolid(dxfattribs=attribs) if kind == "3DSOLID" else msp.add_body(dxfattribs=attribs)
    e.sat = sat_lines
    return e


def main(path: str):
    doc = ezdxf.new("R2000", setup=False)
    msp = doc.modelspace()
    for name, color in [("SOLIDS", 1), ("FACES", 3), ("MESH", 5), ("EXTRUDED", 30),
                        ("BLOCKS", 4), ("WIRE", 8), ("HIDDEN", 2)]:
        doc.layers.add(name, color=color)
    doc.layers.get("HIDDEN").off()

    # --- ACIS solids
    add_solid(msp, make_box_with_hole((0, 0, 0)), "SOLIDS")
    add_solid(msp, make_cylinder((7, 2, 0), 1.0, 3.0), "SOLIDS", color=6)
    add_solid(msp, make_cone((10, 2, 0), 1.2, 2.5), "SOLIDS", color=2)
    add_solid(msp, make_sphere((13, 2, 1.0), 1.0), "SOLIDS", color=140)
    add_solid(msp, make_hemisphere((16, 2, 0), 1.0), "SOLIDS", color=40)
    add_solid(msp, make_torus((20, 2, 0.5), 1.5, 0.5), "SOLIDS", color=210)

    # --- 3DFACE (a small pyramid)
    a, b, c, d, t = (0, 8, 0), (3, 8, 0), (3, 11, 0), (0, 11, 0), (1.5, 9.5, 2.5)
    for f in ((a, b, t), (b, c, t), (c, d, t), (d, a, t)):
        msp.add_3dface([f[0], f[1], f[2], f[2]], dxfattribs={"layer": "FACES"})
    msp.add_3dface([a, d, c, b], dxfattribs={"layer": "FACES", "color": 1})

    # --- MESH (cube), POLYFACE (cylinder), POLYMESH (wave surface)
    cube = forms.cube().scale_uniform(2).translate(6, 9.5, 1)
    cube.render_mesh(msp, dxfattribs={"layer": "MESH"})
    cyl = forms.cylinder(count=24, radius=1, top_center=(0, 0, 2)).translate(10, 9.5, 0)
    cyl.render_polyface(msp, dxfattribs={"layer": "MESH", "color": 6})
    pm = msp.add_polymesh((12, 8), dxfattribs={"layer": "MESH", "color": 4})
    for m in range(12):
        for n in range(8):
            pm.set_mesh_vertex((m, n), (13 + m * 0.4, 8 + n * 0.4, 0.4 * math.sin(m * 0.6) * math.cos(n * 0.7)))

    # --- extruded entities (thickness)
    msp.add_line((0, 15, 0), (4, 15, 0), dxfattribs={"layer": "EXTRUDED", "thickness": 1.5})
    msp.add_circle((7, 15, 0), 1.0, dxfattribs={"layer": "EXTRUDED", "thickness": 2.0, "color": 1})
    msp.add_arc((11, 15, 0), 1.5, 0, 200, dxfattribs={"layer": "EXTRUDED", "thickness": 1.0})
    msp.add_lwpolyline([(14, 14), (17, 14, 0, 0, 0.5), (17, 16), (14, 16)], format="xyseb",
                            close=True, dxfattribs={"layer": "EXTRUDED", "thickness": 0.8, "color": 3})
    msp.add_solid([(19, 14), (21, 14), (19, 16), (21, 16)], dxfattribs={"layer": "EXTRUDED", "thickness": 1.2})

    # --- wireframe 3D polyline + spline
    msp.add_polyline3d([(0, 20, 0), (2, 21, 1), (4, 20, 2), (6, 21, 3)], dxfattribs={"layer": "WIRE"})
    msp.add_spline([(8, 20, 0), (9, 22, 1), (11, 20, 2), (12, 22, 0)], dxfattribs={"layer": "WIRE"})

    # --- blocks: color BYBLOCK + nested + rotated/scaled/mirrored + MINSERT
    chair = doc.blocks.new("CHAIR", base_point=(0.5, 0.5, 0))
    forms.cube().scale(1, 1, 0.1).translate(0.5, 0.5, 0.5).render_polyface(chair, dxfattribs={"color": 0})
    for x, y in ((0.05, 0.05), (0.95, 0.05), (0.05, 0.95), (0.95, 0.95)):
        chair.add_line((x, y, 0), (x, y, 0), dxfattribs={"thickness": 0.45, "color": 0})
        chair.add_circle((x, y, 0), 0.04, dxfattribs={"thickness": 0.45, "color": 8})
    forms.cube().scale(1, 0.1, 0.8).translate(0.5, 0.95, 0.95).render_polyface(chair, dxfattribs={"color": 0})
    add_solid(chair, make_sphere((0.5, 0.95, 1.45), 0.12), "0", color=0)

    table = doc.blocks.new("TABLE")
    add_solid(table, make_cylinder((0, 0, 0), 0.1, 0.7), "0", color=8)
    add_solid(table, make_cylinder((0, 0, 0.7), 1.2, 0.06), "0")
    for k in range(4):
        ang = 90 * k
        rad = math.radians(ang)
        table.add_blockref("CHAIR", (1.6 * math.cos(rad), 1.6 * math.sin(rad), 0),
                           dxfattribs={"rotation": ang + 90, "color": 0})

    msp.add_blockref("TABLE", (5, 28, 0), dxfattribs={"layer": "BLOCKS", "color": 4})
    msp.add_blockref("TABLE", (12, 28, 0), dxfattribs={"layer": "BLOCKS", "color": 1, "rotation": 30,
                                                       "xscale": 1.2, "yscale": 1.2, "zscale": 1.2})
    msp.add_blockref("CHAIR", (18, 27, 0), dxfattribs={"layer": "BLOCKS", "color": 2, "xscale": -1})
    mi = msp.add_blockref("CHAIR", (0, 34, 0), dxfattribs={"layer": "BLOCKS", "color": 5})
    mi.grid(size=(2, 4), spacing=(1.5, 1.5))

    # --- layer that is off, plus some 2D annotations (skipped)
    msp.add_circle((25, 2, 0), 1, dxfattribs={"layer": "HIDDEN", "thickness": 1})
    msp.add_text("dwg2web test", dxfattribs={"layer": "WIRE", "height": 0.5}).set_placement((0, -3))
    msp.add_point((1, -4, 0), dxfattribs={"layer": "WIRE"})

    doc.saveas(path)
    print("written", path)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "test_3d.dxf")
