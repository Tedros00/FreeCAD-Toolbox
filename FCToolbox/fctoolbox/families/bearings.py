"""Rolling bearings: radial/angular ball, thrust ball, cylindrical and needle roller, thrust
roller, tapered roller and spherical roller.

Local frame: axis along Z, mounting face at z=0, body towards +Z (the same frame the mating
code uses for screws, where z=0 is the seat). Shapes are compounds of rings and rolling
elements; "Simplified" is a plain ring of the envelope size.
"""
import math

import FreeCAD as App
import Part

V = App.Vector
Z = V(0, 0, 1)
O = V(0, 0, 0)


# ---------------------------------------------------------------- 2D/3D helpers (XZ half plane)
def _poly(points):
    pts = [V(r, 0, z) for r, z in points]
    return Part.Face(Part.makePolygon(pts + [pts[0]]))


def _revolve(face):
    return face.revolve(O, Z, 360)


def _rect(r1, r2, z1, z2, c_in=0.0, c_out=0.0):
    """Ring section r1..r2 x z1..z2; c_in / c_out chamfer the corners at r1 / r2."""
    limit = 0.3 * min(r2 - r1, z2 - z1)
    ci, co = max(0.0, min(c_in, limit)), max(0.0, min(c_out, limit))
    pts = []
    pts += [(r1, z1 + ci), (r1 + ci, z1)] if ci else [(r1, z1)]
    pts += [(r2 - co, z1), (r2, z1 + co), (r2, z2 - co), (r2 - co, z2)] if co else [(r2, z1), (r2, z2)]
    pts += [(r1 + ci, z2), (r1, z2 - ci)] if ci else [(r1, z2)]
    return _poly(pts)


def _disk(r, z, radius):
    circ = Part.makeCircle(radius, V(r, 0, z), V(0, 1, 0))
    return Part.Face(Part.Wire([circ]))


def _ring(face, cut=None):
    if cut is not None:
        face = face.cut(cut)
    return [_revolve(f) for f in face.Faces]


def _around(element, n):
    out = []
    for i in range(n):
        e = element.copy()
        e.rotate(O, Z, 360.0 * i / n)
        out.append(e)
    return out


def _fit_count(n, pitch_radius, size):
    return max(3, min(int(n), int(math.pi * 2 * pitch_radius / (1.02 * size))))


def _cage(r1, r2, z1, z2):
    return _ring(_rect(r1, r2, z1, z2))


# ---------------------------------------------------------------- families
class _Bearing:
    KIND = "bearing"
    HAS_LENGTH = False
    LABEL_PREFIX = "Bearing"
    OPTIONS = {"Display": ["Detailed", "Simplified"]}
    DEFAULT_D = 20.0
    PROPORTIONS = (0.52, 0.8)  # width / (od - d), (od - d) / d of the usual series
    COLOR = (0.62, 0.63, 0.66)

    def build(self, p, length=None, thread_length=None, options=None):
        if (options or {}).get("display") == "Simplified":
            parts = _ring(_rect(p["d"] / 2, p["od"] / 2, 0, p["w"], p.get("rc", 0), p.get("rc", 0)))
        else:
            parts = self.detailed(p)
        return Part.makeCompound(parts)

    def mate_edge(self, shape, params):
        """Smallest axial circle on the mounting face (z=0)."""
        best = None
        for i, e in enumerate(shape.Edges):
            try:
                cur = e.Curve  # degenerate edges (sphere poles) have none
            except TypeError:
                continue
            if cur.TypeId != "Part::GeomCircle":
                continue
            c = cur.Center
            if abs(c.x) > 1e-6 or abs(c.y) > 1e-6 or abs(c.z) > 1e-6:
                continue
            if best is None or cur.Radius < best[0]:
                best = (cur.Radius, i)
        return f"Edge{best[1] + 1}" if best else ""


class BallBearing(_Bearing):
    def detailed(self, p):
        d, od, w, rc = p["d"], p["od"], p["w"], p.get("rc", 0)
        rp = (od + d) / 4
        db = min(p["db"], 0.85 * w, 0.85 * (od - d) / 2)
        ri = min(max(p["race_id"] / 2, d / 2 + 0.08 * (od - d)), rp - 0.15 * db)
        ro = max(min(p["race_od"] / 2, od / 2 - 0.08 * (od - d)), rp + 0.15 * db)
        groove = _disk(rp, w / 2, db / 2)
        parts = _ring(_rect(d / 2, ri, 0, w, c_in=rc), groove)
        parts += _ring(_rect(ro, od / 2, 0, w, c_out=rc), groove)
        ball = Part.makeSphere(db / 2, V(rp, 0, w / 2))
        parts += _around(ball, _fit_count(p["n"], rp, db))
        return parts


class ThrustBallBearing(_Bearing):
    PROPORTIONS = (0.65, 0.55)

    def detailed(self, p):
        d, od, w, rc = p["d"], p["od"], p["w"], p.get("rc", 0)
        rp = (od + d) / 4
        db = min(p["db"], 0.8 * w, 0.75 * (od - d) / 2)
        gap = min(max(p["gap"], 0.2 * db), 0.9 * db, 0.7 * w)
        h = (w - gap) / 2
        groove = _disk(rp, w / 2, db / 2)
        parts = _ring(_rect(d / 2, od / 2, 0, h, rc, rc), groove)
        parts += _ring(_rect(d / 2, od / 2, w - h, w, rc, rc), groove)
        parts += _around(Part.makeSphere(db / 2, V(rp, 0, w / 2)), _fit_count(p["n"], rp, db))
        return parts


class RollerBearing(_Bearing):
    """Cylindrical and needle roller bearings, with or without inner/outer ring."""

    def detailed(self, p):
        d, od, w, rc = p["d"], p["od"], p["w"], p.get("rc", 0)
        inner, outer = p.get("inner", 1), p.get("outer", 1)
        radial = (od - d) / 2
        rp = (od + d) / 4
        dr = min(p["db"], (0.55 if inner and outer else 0.7 if (inner or outer) else 1.0) * radial)
        lr = min(p["lr"], 0.9 * w)
        if not inner and outer:
            rp = d / 2 + dr / 2
        if not outer and inner:
            rp = od / 2 - dr / 2
        flange = 0.25 * dr
        z1, z2 = (w - lr) / 2, (w + lr) / 2
        parts = []
        if inner:
            land = max(min(rp - dr / 2 + flange, rp), d / 2 + 0.05 * radial)
            race = max(rp - dr / 2, d / 2 + 0.02 * radial)
            parts += _ring(_rect(d / 2, land, 0, w, c_in=rc), _rect(race, land + 1, z1, z2))
        if outer:
            land = min(max(rp + dr / 2 - flange, rp), od / 2 - 0.05 * radial)
            race = min(rp + dr / 2, od / 2 - 0.02 * radial)
            parts += _ring(_rect(land, od / 2, 0, w, c_out=rc), _rect(land - 1, race, z1, z2))
        roller = Part.makeCylinder(dr / 2, lr, V(rp, 0, z1), Z)
        parts += _around(roller, _fit_count(p["n"], rp, dr))
        if not inner and not outer:  # cage assembly: end rings hold the needles
            for a, b in ((0, z1), (z2, w)):
                if b - a > 1e-3:
                    parts += _cage(d / 2, od / 2, a, b)
        return parts


class ThrustRollerBearing(_Bearing):
    PROPORTIONS = (0.5, 0.55)

    def detailed(self, p):
        d, od, w, rc = p["d"], p["od"], p["w"], p.get("rc", 0)
        washers = p.get("inner", 1) and p.get("outer", 1)
        radial = (od - d) / 2
        rp = (od + d) / 4
        lr = min(p["lr"], 0.85 * radial)
        dr = min(p["db"], (0.8 if washers else 1.0) * w)
        n = _fit_count(p["n"], rp - lr / 2, dr)
        roller = Part.makeCylinder(dr / 2, lr, V(rp - lr / 2, 0, w / 2), V(1, 0, 0))
        parts = []
        if washers:
            gap = 0.75 * dr
            h = (w - gap) / 2
            pocket = _rect(rp - lr / 2, rp + lr / 2, w / 2 - dr / 2, w / 2 + dr / 2)
            parts += _ring(_rect(d / 2, od / 2, 0, h, rc, rc), pocket)
            parts += _ring(_rect(d / 2, od / 2, w - h, w, rc, rc), pocket)
        else:  # needle and cage assembly: inner and outer cage rings
            parts += _cage(d / 2, rp - lr / 2, 0, w)
            parts += _cage(rp + lr / 2, od / 2, 0, w)
        parts += _around(roller, n)
        return parts


class TaperedRollerBearing(_Bearing):
    """Cone (inner) on z=0..cone_w, cup (outer) on z=w-cup_w..w; raceways narrow towards +Z."""

    PROPORTIONS = (0.68, 0.8)

    def detailed(self, p):
        d, od, w, rc = p["d"], p["od"], p["w"], p.get("rc", 0)
        radial = (od - d) / 2
        cone_w, cup_w = min(p["cone_w"], w), min(p["cup_w"], w)
        a = math.radians(min(max(p["angle"], 3.0), 30.0))
        t = math.tan(a)
        sid = p["sid"] if d + 0.5 * radial < p["sid"] < od else od - 0.62 * radial  # bad table rows exist
        r_small = min(sid / 2, od / 2 - 0.08 * radial)

        def r_out(z):
            return min(r_small + (w - z) * t, od / 2 - 0.06 * radial)

        z0 = w - cup_w
        zc = (z0 + cone_w) / 2
        lr = min(p["lr"], 0.9 * (cone_w - z0)) if cone_w > z0 else 0.5 * w
        dr = min(p["db"], 0.7 * (r_out(zc) - d / 2))
        gap = dr / math.cos(a)
        cup = _poly([(r_out(z0), z0), (od / 2, z0), (od / 2, w), (r_out(w), w)])

        def r_in(z):
            return max(r_out(z) - gap, d / 2 + 0.06 * radial)

        cone = _poly([(d / 2, 0), (r_in(0) + 0.25 * dr, 0), (r_in(0) + 0.25 * dr, max(zc - lr / 2, 0.05 * w)),
                      (r_in(zc - lr / 2), max(zc - lr / 2, 0.05 * w)), (r_in(cone_w), cone_w), (d / 2, cone_w)])
        parts = [_revolve(cup), _revolve(cone)]
        rm = r_out(zc) - gap / 2
        axis = V(-math.sin(a), 0, math.cos(a))
        start = V(rm, 0, zc) - axis * (lr / 2)
        roller = Part.makeCone(dr / 2, 0.88 * dr / 2, lr, start, axis)
        parts += _around(roller, _fit_count(p["n"], rm, dr))
        return parts


class SphericalRollerBearing(_Bearing):
    """Single row barrel rollers running in a spherical outer raceway."""

    def detailed(self, p):
        d, od, w, rc = p["d"], p["od"], p["w"], p.get("rc", 0)
        radial = (od - d) / 2
        rp = (od + d) / 4
        dr = min(p["db"], 0.65 * radial, 0.8 * w)
        lr = min(0.75 * w, 1.4 * dr)
        sphere = _disk(0, w / 2, rp + dr / 2)
        outer = _rect(rp + 0.1 * dr, od / 2, 0, w, c_out=rc)
        parts = _ring(outer, sphere)
        parts += _ring(_rect(d / 2, rp - 0.1 * dr, 0, w, c_in=rc), _rect(rp - dr / 2, rp + dr, (w - lr) / 2,
                                                                         (w + lr) / 2))
        # barrel: revolve an arc about the roller's own axis
        r_end, r_mid = 0.42 * dr, 0.5 * dr
        arc = Part.Arc(V(r_end, 0, -lr / 2), V(r_mid, 0, 0), V(r_end, 0, lr / 2)).toShape()
        sides = [Part.makeLine(V(0, 0, -lr / 2), V(r_end, 0, -lr / 2)), arc,
                 Part.makeLine(V(r_end, 0, lr / 2), V(0, 0, lr / 2)),
                 Part.makeLine(V(0, 0, lr / 2), V(0, 0, -lr / 2))]
        barrel = Part.Face(Part.Wire(sides)).revolve(O, Z, 360)
        barrel.translate(V(rp, 0, w / 2))
        parts += _around(barrel, _fit_count(p["n"], rp, dr))
        return parts


ball_bearing = BallBearing()
thrust_ball_bearing = ThrustBallBearing()
roller_bearing = RollerBearing()
thrust_roller_bearing = ThrustRollerBearing()
tapered_roller_bearing = TaperedRollerBearing()
spherical_roller_bearing = SphericalRollerBearing()
