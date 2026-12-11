"""Tessellation of ACIS bodies (3DSOLID, REGION, BODY, SURFACE) into triangles.

``ezdxf.acis`` parses SAT/SAB data but its ``mesh_from_body()`` only supports
flat polygonal faces.  This module adds the analytic surfaces that make up most
AutoCAD solids:

    plane-surface, cone-surface (cylinders and cones), sphere-surface,
    torus-surface and the curves straight-curve and ellipse-curve.

Each face boundary is discretized in 3D, mapped into the (u, v) parameter
space of its surface, triangulated by ear clipping (with holes), refined by
conforming edge bisection and mapped back onto the surface.

Faces on other surfaces (spline-surface, ...) or edges on other curves
(intcurve, ...) are approximated: such edges become straight lines between
their vertices and such faces are triangulated in a best-fit plane.  These
approximations are counted in ``TessStats``.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from ezdxf.math import Vec2, Vec3
from ezdxf.math.triangulation import mapbox_earcut_2d

try:  # ezdxf >= 1.0
    from ezdxf.acis import api as acis
    from ezdxf.acis import entities as acis_entities
except ImportError:  # ezdxf 0.18: ezdxf.addons.acis
    from ezdxf.addons import acis  # type: ignore
    from ezdxf.addons.acis import entities as acis_entities  # type: ignore

TAU = 2.0 * math.pi
ANGLE_STEP = math.radians(10.0)  # curve discretization
SPLIT_ANGLE = math.radians(14.0)  # max. angular extent of a triangle edge


# --------------------------------------------------------------------------
# Additional ACIS entity types for the ezdxf ACIS loader
# --------------------------------------------------------------------------
_Surface = acis_entities.Surface
_Curve = acis_entities.Curve


class ConeSurface(_Surface):
    type = "cone-surface"

    def restore_data(self, loader):
        self.center = Vec3(loader.read_vec3())
        self.axis = Vec3(loader.read_vec3())
        self.major = Vec3(loader.read_vec3())
        self.ratio = loader.read_double()
        loader.read_interval()
        loader.read_interval()
        self.sine = loader.read_double()
        self.cosine = loader.read_double()

    def evaluate(self, u, v):  # pragma: no cover - not used
        raise NotImplementedError


class SphereSurface(_Surface):
    type = "sphere-surface"

    def restore_data(self, loader):
        self.center = Vec3(loader.read_vec3())
        self.radius = loader.read_double()
        self.uv_origin = Vec3(loader.read_vec3())
        self.pole = Vec3(loader.read_vec3())

    def evaluate(self, u, v):  # pragma: no cover
        raise NotImplementedError


class TorusSurface(_Surface):
    type = "torus-surface"

    def restore_data(self, loader):
        self.center = Vec3(loader.read_vec3())
        self.axis = Vec3(loader.read_vec3())
        self.major_radius = loader.read_double()
        self.minor_radius = loader.read_double()
        self.uv_origin = Vec3(loader.read_vec3())

    def evaluate(self, u, v):  # pragma: no cover
        raise NotImplementedError


class EllipseCurve(_Curve):
    type = "ellipse-curve"

    def restore_data(self, loader):
        self.center = Vec3(loader.read_vec3())
        self.normal = Vec3(loader.read_vec3())
        self.major = Vec3(loader.read_vec3())
        self.ratio = loader.read_double()

    def evaluate(self, param):
        minor = self.normal.normalize().cross(self.major) * self.ratio
        return self.center + self.major * math.cos(param) + minor * math.sin(param)


def _patch_sat_bool():
    """ACIS 1.x SAT (DWG R13/R14) writes booleans as 0/1 instead of keywords."""
    try:
        from ezdxf.acis import sat as _sat
    except ImportError:  # pragma: no cover
        return
    loader = _sat.SatDataLoader
    if getattr(loader, "_dwg2web_patched", False):
        return
    original = loader.read_bool

    def read_bool(self, true: str, false: str) -> bool:
        value = self.data[self.index] if self.index < len(self.data) else None
        if value in ("0", "1"):
            self.index += 1
            return value == "1"
        return original(self, true, false)

    loader.read_bool = read_bool
    loader._dwg2web_patched = True


_patch_sat_bool()


class TolerantShell(acis_entities.Shell):
    """ACIS 1.x shells have no 'wire' pointer (DWG R13/R14)."""

    def restore_common(self, loader, entity_factory):
        acis_entities.SupportsPattern.restore_common(self, loader, entity_factory)
        restore = acis_entities.restore_entity
        self.next_shell = restore("next_shell", loader, entity_factory)
        self.subshell = restore("subshell", loader, entity_factory)
        self.face = restore("face", loader, entity_factory)
        raw = loader.read_ptr()
        if raw.is_null_ptr:
            self.wire = acis_entities.NONE_REF
            try:
                self.lump = restore("lump", loader, entity_factory)
            except (IndexError, acis.ParsingError):
                self.lump = acis_entities.NONE_REF
        elif raw.name.endswith("lump"):
            self.wire = acis_entities.NONE_REF
            self.lump = entity_factory(raw)
        else:
            self.wire = entity_factory(raw)
            self.lump = restore("lump", loader, entity_factory)


class TolerantCoedge(acis_entities.Coedge):
    """Some SAB streams (DWG 2004-2010) have no integer field before 'pcurve'."""

    def restore_common(self, loader, entity_factory):
        acis_entities.SupportsPattern.restore_common(self, loader, entity_factory)
        restore = acis_entities.restore_entity
        self.next_coedge = restore("coedge", loader, entity_factory)
        self.prev_coedge = restore("coedge", loader, entity_factory)
        self.partner_coedge = restore("coedge", loader, entity_factory)
        self.edge = restore("edge", loader, entity_factory)
        self.sense = loader.read_bool("reversed", "forward")
        self.loop = restore("loop", loader, entity_factory)
        try:
            self.unknown = loader.read_int(skip_sat=0)
        except acis.ParsingError:
            self.unknown = 0
        try:
            self.pcurve = restore("pcurve", loader, entity_factory)
        except (IndexError, acis.ParsingError):
            self.pcurve = acis_entities.NONE_REF


class TolerantVertex(acis_entities.Vertex):
    """Some SAB streams (DWG 2004) have no reference count in vertices."""

    def restore_common(self, loader, entity_factory):
        acis_entities.SupportsPattern.restore_common(self, loader, entity_factory)
        self.edge = acis_entities.restore_entity("edge", loader, entity_factory)
        try:
            self.ref_count = loader.read_int(skip_sat=0)
        except acis.ParsingError:
            self.ref_count = 0
        self.point = acis_entities.restore_entity("point", loader, entity_factory)


for _cls in (ConeSurface, SphereSurface, TorusSurface, EllipseCurve, TolerantShell,
             TolerantCoedge, TolerantVertex):
    acis_entities.ENTITY_TYPES[_cls.type] = _cls


# --------------------------------------------------------------------------
# Surface parameterizations (u, v) <-> xyz
# --------------------------------------------------------------------------
def _frame(axis: Vec3, ref: Vec3 | None):
    z = axis.normalize()
    if ref is None or ref.is_null or z.cross(ref).is_null:
        ref = Vec3(1, 0, 0) if abs(z.x) < 0.9 else Vec3(0, 1, 0)
    x = (ref - z * ref.dot(z)).normalize()
    y = z.cross(x)
    return x, y, z


class _Param:
    periodic_u = False
    periodic_v = False
    curved = True
    angular_u = False  # u is an angle
    angular_v = False  # v is an angle

    def to_uv(self, p: Vec3) -> tuple[float, float]:
        raise NotImplementedError

    def to_xyz(self, u: float, v: float) -> Vec3:
        raise NotImplementedError

    def edge_metric(self, a, b) -> float:
        """Angular extent of a uv segment, used for refinement."""
        return 0.0

    def singular_v(self) -> list[float]:
        return []

    def grid_steps(self, v: float):
        """(du, dv) spacing of interior points at parameter v, or None if the
        surface needs no interior points (ruled surfaces)."""
        return None


class PlaneParam(_Param):
    curved = False

    def __init__(self, origin: Vec3, normal: Vec3):
        self.o = origin
        self.x, self.y, self.z = _frame(normal, None)

    def to_uv(self, p):
        d = p - self.o
        return d.dot(self.x), d.dot(self.y)

    def to_xyz(self, u, v):
        return self.o + self.x * u + self.y * v


class ConeParam(_Param):
    periodic_u = True
    angular_u = True

    def __init__(self, s: ConeSurface):
        self.c = s.center
        self.R = s.major.magnitude
        self.ratio = s.ratio or 1.0
        self.x, self.y, self.z = _frame(s.axis, s.major)
        self.k = (s.sine / s.cosine) if abs(s.cosine) > 1e-12 else 0.0
        if s.axis.magnitude < 1e-12:
            raise ValueError("invalid cone axis")

    def _scale(self, h):
        return 1.0 + self.k * h / self.R

    def to_uv(self, p):
        d = p - self.c
        h = d.dot(self.z)
        return math.atan2(d.dot(self.y) / self.ratio, d.dot(self.x)), h

    def to_xyz(self, u, v):
        s = self._scale(v) * self.R
        return self.c + self.z * v + self.x * (s * math.cos(u)) + self.y * (s * self.ratio * math.sin(u))

    def edge_metric(self, a, b):
        # angular extent weighted by the local radius (no splits near the apex)
        w = max(abs(self._scale(a[1])), abs(self._scale(b[1])))
        return abs(a[0] - b[0]) * min(1.0, w)

    def singular_v(self):
        if abs(self.k) > 1e-12:
            return [-self.R / self.k]  # apex
        return []


class SphereParam(_Param):
    periodic_u = True
    angular_u = True
    angular_v = True

    def __init__(self, s: SphereSurface):
        self.c = s.center
        self.r = abs(s.radius)
        self.x, self.y, self.z = _frame(s.pole, s.uv_origin)

    def to_uv(self, p):
        d = p - self.c
        z = max(-1.0, min(1.0, d.dot(self.z) / self.r))
        return math.atan2(d.dot(self.y), d.dot(self.x)), math.asin(z)

    def to_xyz(self, u, v):
        cv = math.cos(v)
        return self.c + (self.x * (cv * math.cos(u)) + self.y * (cv * math.sin(u)) + self.z * math.sin(v)) * self.r

    def edge_metric(self, a, b):
        cv = max(math.cos(a[1]), math.cos(b[1]))
        return max(abs(a[0] - b[0]) * cv, abs(a[1] - b[1]))

    def singular_v(self):
        return [-math.pi / 2, math.pi / 2]

    def grid_steps(self, v):
        return ANGLE_STEP / max(math.cos(v), 0.08), ANGLE_STEP


class TorusParam(_Param):
    periodic_u = True
    periodic_v = True
    angular_u = True
    angular_v = True

    def __init__(self, s: TorusSurface):
        self.c = s.center
        self.R = s.major_radius
        self.r = abs(s.minor_radius)
        self.x, self.y, self.z = _frame(s.axis, s.uv_origin)

    def to_uv(self, p):
        d = p - self.c
        u = math.atan2(d.dot(self.y), d.dot(self.x))
        rho = math.hypot(d.dot(self.x), d.dot(self.y))
        v = math.atan2(d.dot(self.z), rho - self.R)
        return u, v

    def to_xyz(self, u, v):
        rho = self.R + self.r * math.cos(v)
        return self.c + self.x * (rho * math.cos(u)) + self.y * (rho * math.sin(u)) + self.z * (self.r * math.sin(v))

    def edge_metric(self, a, b):
        return max(abs(a[0] - b[0]), abs(a[1] - b[1]))

    def grid_steps(self, v):
        return ANGLE_STEP, ANGLE_STEP


def make_param(surface) -> _Param | None:
    t = getattr(surface, "type", "")
    if t == "plane-surface":
        return PlaneParam(surface.origin, surface.normal)
    if isinstance(surface, ConeSurface):
        return ConeParam(surface)
    if isinstance(surface, SphereSurface):
        return SphereParam(surface)
    if isinstance(surface, TorusSurface):
        return TorusParam(surface)
    return None


# --------------------------------------------------------------------------
# Edge discretization
# --------------------------------------------------------------------------
@dataclass
class TessStats:
    faces: int = 0
    approx_faces: int = 0
    approx_edges: int = 0
    failed_faces: int = 0
    surface_types: dict = field(default_factory=dict)
    approx_types: dict = field(default_factory=dict)


def _vertex_point(v) -> Vec3:
    return v.point.location


def _ellipse_angle(c: EllipseCurve, p: Vec3) -> float:
    n = c.normal.normalize()
    mj = c.major
    a = mj.magnitude
    xdir = mj / a
    ydir = n.cross(xdir)
    d = p - c.center
    return math.atan2(d.dot(ydir) / (c.ratio or 1.0), d.dot(xdir))


def _edge_points(edge, stats: TessStats, cache: dict) -> list[Vec3]:
    """Points along the edge from start vertex to end vertex."""
    key = id(edge)
    if key in cache:
        return cache[key]
    p0 = _vertex_point(edge.start_vertex)
    p1 = _vertex_point(edge.end_vertex)
    curve = edge.curve
    ctype = getattr(curve, "type", "")
    pts: list[Vec3]
    if curve is None or ctype in ("", "none") or getattr(curve, "is_none", False):
        pts = [p0] if p0.isclose(p1) else [p0, p1]
    elif ctype == "straight-curve":
        pts = [p0, p1]
    elif isinstance(curve, EllipseCurve):
        t0 = _ellipse_angle(curve, p0)
        t1 = _ellipse_angle(curve, p1)
        if edge.sense:  # reversed: parameter decreases from start to end
            delta = (t0 - t1) % TAU
            if delta < 1e-9:
                delta = TAU
            delta = -delta
        else:
            delta = (t1 - t0) % TAU
            if delta < 1e-9:
                delta = TAU
        n = max(2, int(math.ceil(abs(delta) / ANGLE_STEP)))
        pts = [curve.evaluate(t0 + delta * i / n) for i in range(n + 1)]
        pts[0], pts[-1] = p0, p1
    else:
        stats.approx_edges += 1
        stats.approx_types[ctype] = stats.approx_types.get(ctype, 0) + 1
        pts = [p0] if p0.isclose(p1) else [p0, p1]
    cache[key] = pts
    return pts


def _loop_points(loop, stats, cache) -> list[Vec3]:
    out: list[Vec3] = []
    for coedge in loop.coedges():
        pts = _edge_points(coedge.edge, stats, cache)
        if coedge.sense:  # reversed
            pts = pts[::-1]
        if out and out[-1].isclose(pts[0], abs_tol=1e-9):
            out.extend(pts[1:])
        else:
            out.extend(pts)
    if len(out) > 1 and out[0].isclose(out[-1], abs_tol=1e-9):
        out.pop()
    return out


# --------------------------------------------------------------------------
# Face triangulation
# --------------------------------------------------------------------------
def _unwrap(seq: list[float], period_ok: bool) -> list[float]:
    if not period_ok or not seq:
        return seq
    out = [seq[0]]
    for x in seq[1:]:
        prev = out[-1]
        x += TAU * round((prev - x) / TAU)
        out.append(x)
    return out


def _area(poly) -> float:
    a = 0.0
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        a += x0 * y1 - x1 * y0
    return a * 0.5


def _uv_loops(param: _Param, loops3d):
    """Map 3D loops to uv; returns (normal loops, u-circuits, v-circuits).
    Circuits are open polylines spanning a full period, with their closing
    offset (du, dv)."""
    normal, ucirc, vcirc = [], [], []
    for pts in loops3d:
        uv = [param.to_uv(p) for p in pts]
        us = _unwrap([q[0] for q in uv], param.periodic_u)
        vs = _unwrap([q[1] for q in uv], param.periodic_v)
        # number of turns around a period, including the closing step
        du = round((us[-1] - us[0] + _wrap(us[0] - us[-1])) / TAU) if param.periodic_u else 0
        dv = round((vs[-1] - vs[0] + _wrap(vs[0] - vs[-1])) / TAU) if param.periodic_v else 0
        poly = list(zip(us, vs))
        if du:
            ucirc.append((poly, du))
        elif dv:
            vcirc.append((poly, dv))
        else:
            normal.append(poly)
    return normal, ucirc, vcirc


def _wrap(a: float) -> float:
    """Wrap angle difference into [-pi, pi)."""
    return (a + math.pi) % TAU - math.pi


def _fix_singular(param: _Param, loops):
    """Points at a singular v (apex/pole) have an undefined u: give them the
    u of their neighbours so that the uv polygon stays simple."""
    sing = param.singular_v()
    if not sing:
        return loops
    out = []
    for poly in loops:
        poly = list(poly)
        n = len(poly)
        for i, (u, v) in enumerate(poly):
            if any(abs(v - s) < 1e-7 for s in sing):
                prev_u = poly[i - 1][0]
                next_u = poly[(i + 1) % n][0]
                # replace by two points (prev u and next u) -> degenerate edge
                poly[i] = (prev_u, v, next_u)  # type: ignore
        fixed = []
        for q in poly:
            if len(q) == 3:
                fixed.append((q[0], q[1]))
                if abs(q[2] - q[0]) > 1e-9:
                    fixed.append((q[2], q[1]))
            else:
                fixed.append(q)
        out.append(fixed)
    return out


def _build_polygons(param: _Param, normal, ucirc, vcirc, face_reversed: bool):
    """Returns list of (outer, holes) in uv."""
    polys = []
    if ucirc or vcirc:
        circ, axis = (ucirc, 0) if ucirc else (vcirc, 1)
        other = 1 - axis
        # sort circuits by their mean "other" coordinate
        circ = sorted(circ, key=lambda c: sum(q[other] for q in c[0]) / len(c[0]))
        strips = []
        if len(circ) >= 2:
            pairs = [(circ[i], circ[i + 1]) for i in range(0, len(circ) - 1, 2)]
            for (a, da), (b, db) in pairs:
                a = a if da > 0 else a[::-1]
                b = b if db > 0 else b[::-1]
                # a increasing along axis, b increasing; strip = a + reversed(b)
                # align b's start with a's start
                shift = TAU * round((a[0][axis] - b[0][axis]) / TAU)
                b = [tuple(q[k] + (shift if k == axis else 0) for k in range(2)) for q in b]
                a_closed = a + [tuple(a[0][k] + (TAU if k == axis else 0) for k in range(2))]
                b_closed = b + [tuple(b[0][k] + (TAU if k == axis else 0) for k in range(2))]
                strips.append(a_closed + b_closed[::-1])
        else:
            (a, da), = circ
            a = a if da > 0 else a[::-1]
            mean = sum(q[other] for q in a) / len(a)
            # closing coordinate: singular value (apex / pole) on the face side
            sing = [s for s in param.singular_v()] if axis == 0 else []
            if sing:
                if len(sing) == 1:
                    s = sing[0]
                else:
                    # loop direction decides the side (face is on the left side
                    # of an increasing-u loop, if the face is not reversed)
                    s = sing[1] if (da > 0) != face_reversed else sing[0]
            else:
                s = mean + (math.pi if (da > 0) != face_reversed else -math.pi)
            a_closed = a + [tuple(a[0][k] + (TAU if k == axis else 0) for k in range(2))]
            end = list(a_closed[-1])
            start = list(a_closed[0])
            end[other] = s
            start[other] = s
            strips.append(a_closed + [tuple(end), tuple(start)])
        for strip in strips:
            u0 = min(q[axis] for q in strip)
            u1 = max(q[axis] for q in strip)
            holes = []
            for h in normal:
                hc = sum(q[axis] for q in h) / len(h)
                shift = 0.0
                if (axis == 0 and param.periodic_u) or (axis == 1 and param.periodic_v):
                    while hc + shift < u0:
                        shift += TAU
                    while hc + shift > u1:
                        shift -= TAU
                holes.append([tuple(q[k] + (shift if k == axis else 0) for k in range(2)) for q in h])
            polys.append((strip, holes))
        return polys

    if not normal:
        # face without loops: the complete surface
        if isinstance(param, SphereParam):
            return [([(0, -math.pi / 2), (TAU, -math.pi / 2), (TAU, math.pi / 2), (0, math.pi / 2)], [])]
        if isinstance(param, TorusParam):
            return [([(0, 0), (TAU, 0), (TAU, TAU), (0, TAU)], [])]
        return []
    normal = sorted(normal, key=lambda p: abs(_area(p)), reverse=True)
    outer, holes = normal[0], []
    ou = [q[0] for q in outer]
    ov = [q[1] for q in outer]
    for h in normal[1:]:
        su = sv = 0.0
        if param.periodic_u:
            hc = sum(q[0] for q in h) / len(h)
            su = TAU * round(((min(ou) + max(ou)) / 2 - hc) / TAU)
        if param.periodic_v:
            hc = sum(q[1] for q in h) / len(h)
            sv = TAU * round(((min(ov) + max(ov)) / 2 - hc) / TAU)
        holes.append([(q[0] + su, q[1] + sv) for q in h])
    return [(outer, holes)]


def _densify(param: _Param, poly):
    """Split boundary segments with a large angular extent in uv (singular rows
    at apex/poles, seams, approximated edges)."""
    if not (param.angular_u or param.angular_v):
        return poly
    out = []
    n = len(poly)
    for i in range(n):
        a = poly[i]
        b = poly[(i + 1) % n]
        out.append(a)
        ext = max(
            abs(b[0] - a[0]) if param.angular_u else 0.0,
            abs(b[1] - a[1]) if param.angular_v else 0.0,
        )
        k = int(math.ceil(ext / ANGLE_STEP - 0.5)) if ext > 1.5 * ANGLE_STEP else 1
        for j in range(1, k):
            t = j / k
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
    return out


def _triangulate_uv(outer, holes):
    """Ear clipping; returns (points, triangle index list)."""
    tris = mapbox_earcut_2d([Vec2(p) for p in outer], [[Vec2(p) for p in h] for h in holes])
    index: dict = {}
    pts: list[tuple[float, float]] = []

    def idx(p):
        key = (round(p.x, 9), round(p.y, 9))
        i = index.get(key)
        if i is None:
            i = index[key] = len(pts)
            pts.append((p.x, p.y))
        return i

    faces = []
    for t in tris:
        a, b, c = idx(t[0]), idx(t[1]), idx(t[2])
        if a != b and b != c and a != c:
            faces.append([a, b, c])
    return pts, faces


def _point_in_polys(p, loops) -> bool:
    x, y = p
    inside = False
    for poly in loops:
        n = len(poly)
        for i in range(n):
            x0, y0 = poly[i]
            x1, y1 = poly[(i + 1) % n]
            if (y0 > y) != (y1 > y):
                xi = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
                if xi > x:
                    inside = not inside
    return inside


def _seg_dist2(p, a, b, su, sv) -> float:
    px, py = p[0] * su, p[1] * sv
    ax, ay = a[0] * su, a[1] * sv
    bx, by = b[0] * su, b[1] * sv
    dx, dy = bx - ax, by - ay
    ll = dx * dx + dy * dy
    t = 0.0 if ll == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / ll))
    qx, qy = ax + t * dx - px, ay + t * dy - py
    return qx * qx + qy * qy


def _interior_points(param: _Param, outer, holes):
    """Regular grid of uv points strictly inside the polygon (with a margin)."""
    loops = [outer] + list(holes)
    vs = [q[1] for q in outer]
    us = [q[0] for q in outer]
    v0, v1 = min(vs), max(vs)
    u0, u1 = min(us), max(us)
    if param.grid_steps((v0 + v1) / 2) is None:
        return []
    dv0 = param.grid_steps((v0 + v1) / 2)[1]
    rows = max(0, int((v1 - v0) / dv0))
    segs = [(poly[i], poly[(i + 1) % len(poly)]) for poly in loops for i in range(len(poly))]
    out = []
    for r in range(1, rows + 1):
        v = v0 + (v1 - v0) * r / (rows + 1)
        du, dv = param.grid_steps(v)
        cols = max(0, int((u1 - u0) / du))
        for c in range(1, cols + 1):
            u = u0 + (u1 - u0) * c / (cols + 1)
            p = (u, v)
            if not _point_in_polys(p, loops):
                continue
            # margin to the boundary in "step" units
            su, sv = 1.0 / du, 1.0 / dv
            if any(_seg_dist2(p, a, b, su, sv) < 0.16 for a, b in segs):
                continue
            out.append(p)
    return out


def _insert_points(pts, faces, new_pts):
    """Insert Steiner points into a triangulation (split containing triangle)."""
    if not new_pts:
        return pts, faces
    pts = list(pts)
    faces = [list(f) for f in faces]
    alive = [True] * len(faces)
    xs = [p[0] for p in pts] + [p[0] for p in new_pts]
    ys = [p[1] for p in pts] + [p[1] for p in new_pts]
    x0, y0 = min(xs), min(ys)
    nb = max(1, int(math.sqrt(len(new_pts) + len(faces))))
    cw = (max(xs) - x0) / nb or 1.0
    ch = (max(ys) - y0) / nb or 1.0
    buckets: dict = {}

    def cell(x, y):
        return int((x - x0) / cw), int((y - y0) / ch)

    def bucket(fi):
        f = faces[fi]
        fx = [pts[i][0] for i in f]
        fy = [pts[i][1] for i in f]
        i0, j0 = cell(min(fx), min(fy))
        i1, j1 = cell(max(fx), max(fy))
        for i in range(i0, i1 + 1):
            for j in range(j0, j1 + 1):
                buckets.setdefault((i, j), []).append(fi)

    for fi in range(len(faces)):
        bucket(fi)

    def bary(p, f):
        (ax, ay), (bx, by), (cx, cy) = pts[f[0]], pts[f[1]], pts[f[2]]
        d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if d == 0:
            return None
        l1 = ((by - cy) * (p[0] - cx) + (cx - bx) * (p[1] - cy)) / d
        l2 = ((cy - ay) * (p[0] - cx) + (ax - cx) * (p[1] - cy)) / d
        return l1, l2, 1.0 - l1 - l2

    for p in new_pts:
        for fi in buckets.get(cell(*p), ()):
            if not alive[fi]:
                continue
            f = faces[fi]
            b = bary(p, f)
            if b is None or min(b) < 1e-6:
                continue
            k = len(pts)
            pts.append(p)
            a, bb, c = f
            alive[fi] = False
            for nf in ([a, bb, k], [bb, c, k], [c, a, k]):
                faces.append(nf)
                alive.append(True)
                bucket(len(faces) - 1)
            break
    return pts, [f for f, ok in zip(faces, alive) if ok]


def _refine(param: _Param, pts, faces, max_points=20000):
    """Conforming bisection in uv until every edge is short; the edge with the
    largest (angular) extent is split first, which guarantees termination."""
    import heapq

    pts = list(pts)
    faces = [list(f) for f in faces]
    edge_faces: dict = {}

    def ekey(a, b):
        return (a, b) if a < b else (b, a)

    def metric(e):
        pa, pb = pts[e[0]], pts[e[1]]
        # tie breaker: plain uv length
        return param.edge_metric(pa, pb), math.hypot(pa[0] - pb[0], pa[1] - pb[1])

    for fi, f in enumerate(faces):
        for k in range(3):
            edge_faces.setdefault(ekey(f[k], f[(k + 1) % 3]), []).append(fi)
    heap = []
    for e in edge_faces:
        m, l = metric(e)
        if m > SPLIT_ANGLE:
            heapq.heappush(heap, (-m, -l, e))
    while heap and len(pts) < max_points:
        _, _, e = heapq.heappop(heap)
        fl = edge_faces.pop(e, None)
        if fl is None:
            continue
        a, b = e
        pa, pb = pts[a], pts[b]
        mid = len(pts)
        pts.append(((pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2))
        new_edges = {ekey(a, mid), ekey(mid, b)}
        for fi in fl:
            f = faces[fi]
            for k in range(3):
                if ekey(f[k], f[(k + 1) % 3]) == e:
                    x, y, c = f[k], f[(k + 1) % 3], f[(k + 2) % 3]
                    break
            else:
                continue
            edge_faces[ekey(y, c)].remove(fi)
            f1 = [x, mid, c]
            f2 = [mid, y, c]
            faces[fi] = f1
            faces.append(f2)
            fj = len(faces) - 1
            for ff, fidx in ((f1, fi), (f2, fj)):
                for k in range(3):
                    ed = ekey(ff[k], ff[(k + 1) % 3])
                    lst = edge_faces.setdefault(ed, [])
                    if fidx not in lst:
                        lst.append(fidx)
            new_edges.add(ekey(mid, c))
        for ed in new_edges:
            m, l = metric(ed)
            if m > SPLIT_ANGLE:
                heapq.heappush(heap, (-m, -l, ed))
    return pts, faces


def _flip_delaunay(pts, faces, su: float, sv: float):
    """Lawson edge flips in scaled uv space (approximately the developed
    surface), until the triangulation is (constrained) Delaunay.
    Boundary edges (one adjacent triangle) are never flipped."""
    P = [(p[0] * su, p[1] * sv) for p in pts]

    def ekey(a, b):
        return (a, b) if a < b else (b, a)

    def orient(a, b, c):
        return (P[b][0] - P[a][0]) * (P[c][1] - P[a][1]) - (P[b][1] - P[a][1]) * (P[c][0] - P[a][0])

    def in_circle(a, b, c, d):
        ax, ay = P[a][0] - P[d][0], P[a][1] - P[d][1]
        bx, by = P[b][0] - P[d][0], P[b][1] - P[d][1]
        cx, cy = P[c][0] - P[d][0], P[c][1] - P[d][1]
        return (
            (ax * ax + ay * ay) * (bx * cy - cx * by)
            - (bx * bx + by * by) * (ax * cy - cx * ay)
            + (cx * cx + cy * cy) * (ax * by - bx * ay)
        )

    faces = [list(f) for f in faces]
    # make all triangles ccw in scaled uv
    for f in faces:
        if orient(*f) < 0:
            f[1], f[2] = f[2], f[1]
    edge_faces: dict = {}
    for fi, f in enumerate(faces):
        for k in range(3):
            edge_faces.setdefault(ekey(f[k], f[(k + 1) % 3]), []).append(fi)
    stack = list(edge_faces)
    budget = 50 * len(faces) + 1000
    while stack and budget > 0:
        budget -= 1
        e = stack.pop()
        fl = edge_faces.get(e)
        if not fl or len(fl) != 2:
            continue
        i1, i2 = fl
        f1, f2 = faces[i1], faces[i2]
        a, b = e
        # orient so that f1 = (a, b, c1) ccw
        k = f1.index(a)
        if f1[(k + 1) % 3] != b:
            a, b = b, a
        c1 = next(v for v in f1 if v != a and v != b)
        c2 = next(v for v in f2 if v != a and v != b)
        scale = max(abs(v) for q in (P[a], P[b], P[c1], P[c2]) for v in q) + 1.0
        if in_circle(a, b, c1, c2) <= 1e-12 * scale ** 4:
            continue
        # quad a, c2, b, c1 must be strictly convex for the flip
        if orient(a, c2, c1) <= 0 or orient(c2, b, c1) <= 0:
            continue
        faces[i1] = [a, c2, c1]
        faces[i2] = [c2, b, c1]
        del edge_faces[e]
        edge_faces.setdefault(ekey(c1, c2), []).extend([i1, i2])
        # edge (b, c1) moved from f1 to f2, (a, c2) from f2 to f1
        lst = edge_faces[ekey(b, c1)]
        lst[lst.index(i1)] = i2
        lst = edge_faces[ekey(a, c2)]
        lst[lst.index(i2)] = i1
        stack.extend((ekey(a, c2), ekey(c2, b), ekey(b, c1), ekey(c1, a)))
    return faces


def _scales(param: _Param, pts) -> tuple[float, float]:
    """Average metric scale factors |dP/du|, |dP/dv| over the given uv points."""
    if not pts:
        return 1.0, 1.0
    step = max(1, len(pts) // 16)
    su = sv = 0.0
    n = 0
    eps = 1e-4
    for u, v in pts[::step]:
        p = param.to_xyz(u, v)
        su += (param.to_xyz(u + eps, v) - p).magnitude / eps
        sv += (param.to_xyz(u, v + eps) - p).magnitude / eps
        n += 1
    su, sv = su / n, sv / n
    if su < 1e-12:
        su = 1e-12
    if sv < 1e-12:
        sv = 1e-12
    return su, sv


def _newell_normal(pts: list[Vec3]) -> Vec3:
    n = Vec3()
    for i in range(len(pts)):
        a = pts[i]
        b = pts[(i + 1) % len(pts)]
        n += Vec3((a.y - b.y) * (a.z + b.z), (a.z - b.z) * (a.x + b.x), (a.x - b.x) * (a.y + b.y))
    return n


def tessellate_face(face, stats: TessStats, cache: dict) -> list[tuple[Vec3, Vec3, Vec3]]:
    surface = face.surface
    stype = getattr(surface, "type", "unknown")
    stats.faces += 1
    stats.surface_types[stype] = stats.surface_types.get(stype, 0) + 1
    loops3d = [lp for lp in (_loop_points(loop, stats, cache) for loop in face.loops()) if len(lp) >= 2]
    param = None
    try:
        param = make_param(surface)
    except (ValueError, ZeroDivisionError):
        param = None

    tris: list[tuple[Vec3, Vec3, Vec3]] = []
    if param is None:
        # unsupported surface: triangulate in best-fit plane
        stats.approx_faces += 1
        stats.approx_types[stype] = stats.approx_types.get(stype, 0) + 1
        loops3d = [lp for lp in loops3d if len(lp) >= 3]
        if not loops3d:
            return []
        outer = max(loops3d, key=lambda lp: _newell_normal(lp).magnitude)
        n = _newell_normal(outer)
        if n.is_null:
            return []
        param = PlaneParam(outer[0], n)
        face_rev = False
    else:
        face_rev = bool(face.sense)

    normal, ucirc, vcirc = _uv_loops(param, loops3d)
    normal = _fix_singular(param, [p for p in normal if len(p) >= 3])
    polys = _build_polygons(param, normal, ucirc, vcirc, face_rev)
    for outer, holes in polys:
        if len(outer) < 3:
            continue
        if param.curved:
            outer = _densify(param, outer)
            holes = [_densify(param, h) for h in holes]
        pts, faces = _triangulate_uv(outer, holes)
        if param.curved:
            pts, faces = _insert_points(pts, faces, _interior_points(param, outer, holes))
            su, sv = _scales(param, pts)
            faces = _flip_delaunay(pts, faces, su, sv)
            pts, faces = _refine(param, pts, faces)
            faces = _flip_delaunay(pts, faces, su, sv)
        xyz = [param.to_xyz(u, v) for u, v in pts]
        for f in faces:
            tris.append((xyz[f[0]], xyz[f[1]], xyz[f[2]]))

    # orientation: make triangle normals point along the face normal
    if tris and surface is not None:
        ref = None
        if isinstance(param, PlaneParam) and getattr(surface, "type", "") == "plane-surface":
            ref = surface.normal
        if ref is not None:
            if face.sense:
                ref = -ref
            out = []
            for a, b, c in tris:
                if (b - a).cross(c - a).dot(ref) < 0:
                    out.append((a, c, b))
                else:
                    out.append((a, b, c))
            tris = out
        else:
            tris = _orient_curved(param, surface, tris, face.sense)
    return tris


def _orient_curved(param, surface, tris, reversed_face):
    out = []
    for a, b, c in tris:
        n = (b - a).cross(c - a)
        centroid = (a + b + c) / 3
        if isinstance(param, (SphereParam,)):
            ref = centroid - param.c
            if surface.radius < 0:
                ref = -ref
        elif isinstance(param, ConeParam):
            d = centroid - param.c
            ref = d - param.z * d.dot(param.z)
        elif isinstance(param, TorusParam):
            d = centroid - param.c
            radial = d - param.z * d.dot(param.z)
            ref = centroid - (param.c + radial.normalize() * param.R) if not radial.is_null else n
            if surface.minor_radius < 0:
                ref = -ref
        else:
            ref = n
        if reversed_face:
            ref = -ref
        if n.dot(ref) < 0:
            out.append((a, c, b))
        else:
            out.append((a, b, c))
    return out


def body_triangles(body, stats: TessStats) -> list[tuple[Vec3, Vec3, Vec3]]:
    cache: dict = {}
    tris: list = []
    for lump in body.lumps():
        for shell in lump.shells():
            for face in shell.faces():
                try:
                    tris.extend(tessellate_face(face, stats, cache))
                except Exception:  # noqa: BLE001 - one bad face must not kill the body
                    stats.failed_faces += 1
    tr = getattr(body, "transform", None)
    m = getattr(tr, "matrix", None)
    if m is not None and tris and not getattr(tr, "is_none", False):
        tris = [tuple(m.transform_vertices(t)) for t in tris]
    return tris


def _fix_sat(lines):
    """Repair damaged SAT terminators (LibreDWG sometimes cuts the last
    character: 'End-of-ACIS-dat')."""
    out = [ln.rstrip("\r\n") for ln in lines]
    while out and not out[-1].strip():
        out.pop()
    # ACIS < 7.0 (R13/R14): the header has no product / units lines
    if len(out) > 1 and ("$" in out[1] or out[1].rstrip().endswith("#")):
        out[1:1] = ["@7 unknown @7 unknown @24 Thu Jan  1 00:00:00 1998", "1 9.9999999999999995e-07 1e-10"]
    # long records are split over several DXF lines (even inside numbers):
    # join every record up to its terminating '#'
    head, body = out[:3], out[3:]
    records: list[str] = []
    cur = ""
    for line in body:
        if not cur and line.lstrip().startswith("End-of-"):
            records.append(line.strip())
            continue
        cur += line
        if cur.rstrip().endswith("#"):
            records.append(cur.strip())
            cur = ""
    if cur.strip():
        records.append(cur.strip())
    out = head + records
    for i in range(len(out) - 1, max(-1, len(out) - 4), -1):
        line = out[i].strip()
        if line.startswith("End-of-AS"):
            out[i] = "End-of-ASM-data"
            break
        if line.startswith("End-of-AC") or line.startswith("End-of-"):
            out[i] = "End-of-ACIS-data"
            break
    return out


def load_bodies(data) -> list:
    """data: SAB bytes or SAT text lines."""
    if isinstance(data, str):
        data = data.splitlines()
    if not isinstance(data, (bytes, bytearray)):
        data = _fix_sat(data)
    return acis.load(data)


def tessellate(data) -> tuple[np.ndarray, TessStats]:
    """Returns (triangles as float64 array of shape (N, 3, 3), statistics)."""
    stats = TessStats()
    tris: list = []
    for body in load_bodies(data):
        tris.extend(body_triangles(body, stats))
    if not tris:
        return np.zeros((0, 3, 3)), stats
    return np.array([[tuple(p) for p in t] for t in tris], dtype=np.float64), stats
