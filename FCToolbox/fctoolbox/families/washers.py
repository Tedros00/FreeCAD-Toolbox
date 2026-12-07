"""Washers: flat, split spring, toothed lock, conical spring and square.

Local frame: bearing face at z=0, axis along Z, washer towards +Z. Every shape keeps a circle
(or arc) centred on the axis at z=0 and one at the top, which the mating code uses.
"""
import math

import FreeCAD as App
import Part

V = App.Vector
Z = V(0, 0, 1)
O = V(0, 0, 0)


def _profile(points):
    pts = [V(r, 0, z) for r, z in points]
    return Part.Face(Part.makePolygon(pts + [pts[0]])).revolve(O, Z, 360)


def _annulus(r1, r2, h):
    return Part.makeCylinder(r2, h).cut(Part.makeCylinder(r1, h))


class _Washer:
    KIND = "washer"
    HAS_LENGTH = False
    OPTIONS = {}
    LABEL_PREFIX = "Washer"
    DEFAULT_D = 6.0
    COLOR = (0.55, 0.56, 0.58)

    def build(self, p, length=None, thread_length=None, options=None):
        shape = self.shape(p)
        if shape.ShapeType != "Solid" and len(shape.Solids) == 1:
            shape = shape.Solids[0]
        return shape

    def mate_edge(self, shape, params):
        """Circle or arc centred on the axis, on the z=0 face."""
        return axial_edge(shape, 0.0)

    def top_height(self, p):
        return p["h"]


def axial_edge(shape, z, tol=1e-5):
    best = None
    for i, e in enumerate(shape.Edges):
        try:
            cur = e.Curve
        except TypeError:
            continue
        if cur.TypeId != "Part::GeomCircle":
            continue
        c = cur.Center
        if abs(c.x) < tol and abs(c.y) < tol and abs(c.z - z) < tol:
            if best is None or cur.Radius < best[0]:
                best = (cur.Radius, i)
    return f"Edge{best[1] + 1}" if best else ""


class PlainWasher(_Washer):
    def shape(self, p):
        ri, ro, h = p["id"] / 2, p["od"] / 2, p["h"]
        if p.get("chamfer"):
            c = min(0.4 * h, 0.3 * (ro - ri))
            return _profile([(ri, 0), (ro, 0), (ro, h - c), (ro - c, h), (ri, h)])
        return _annulus(ri, ro, h)


class SpringWasher(_Washer):
    """Split lock washer: a ring with one slanted cut."""

    def shape(self, p):
        ri, ro, h = p["id"] / 2, p["od"] / 2, p["h"]
        gap = max(0.35 * h, 0.05 * ro)
        slot = Part.makeBox(1.4 * (ro - ri), gap, 3 * h, V(ri - 0.2 * (ro - ri), -gap / 2, -h))
        slot.rotate(V(0, 0, h / 2), V(1, 0, 0), 30)
        return _annulus(ri, ro, h).cut(slot)


class ToothedWasher(_Washer):
    def shape(self, p):
        ri, ro, h, n = p["id"] / 2, p["od"] / 2, p["h"], max(4, int(p["teeth"]))
        depth = 0.45 * (ro - ri)
        internal = p.get("internal")
        r0, r1 = (ri - 0.2 * depth, ri + depth) if internal else (ro - depth, ro + 0.2 * depth)
        ref = (ri + depth / 2) if internal else (ro - depth / 2)
        width = 0.4 * 2 * math.pi * ref / n
        notches = []
        for i in range(n):
            box = Part.makeBox(r1 - r0, width, h * 3, V(r0, -width / 2, -h))
            box.rotate(O, Z, 360.0 * i / n)
            notches.append(box)
        return _annulus(ri, ro, h).cut(Part.makeCompound(notches))


class ConicalWasher(_Washer):
    """Disc spring: h is the overall height of the dished washer."""

    def shape(self, p):
        ri, ro, h = p["id"] / 2, p["od"] / 2, p["h"]
        t = 0.65 * h
        rise = h - t
        c = min(0.15 * (ro - ri), 0.5)
        return _profile([(ro - c, 0), (ro, 0), (ro, t), (ri + c, h), (ri, h), (ri, rise), (ri + c, rise)])


class SquareWasher(_Washer):
    """Square washer, flat or tapered (for sloped flanges); h is the mean thickness."""

    def shape(self, p):
        a, h, ri = p["od"], p["h"], p["id"] / 2
        b = p.get("side2") or a
        slope = p.get("taper") or 0.0
        h1, h2 = max(0.2 * h, h - slope * a / 2), h + slope * a / 2
        pts = [V(-a / 2, -b / 2, 0), V(a / 2, -b / 2, 0), V(a / 2, -b / 2, h2), V(-a / 2, -b / 2, h1)]
        block = Part.Face(Part.makePolygon(pts + [pts[0]])).extrude(V(0, b, 0))
        return block.cut(Part.makeCylinder(ri, 3 * h2 + 1, V(0, 0, -h2)))


plain_washer = PlainWasher()
spring_washer = SpringWasher()
toothed_washer = ToothedWasher()
conical_washer = ConicalWasher()
square_washer = SquareWasher()
