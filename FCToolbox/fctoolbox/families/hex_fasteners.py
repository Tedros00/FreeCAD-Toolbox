"""Hex bolts / screws and hex and square nuts.

Local frame, as for the other fasteners: seat (bearing face) at z=0, axis along Z, head or nut
body towards +Z, bolt shank towards -Z. Threads are simplified: bolts are drawn at the major
diameter, nut bores at the minor diameter.
"""
import math

import FreeCAD as App
import Part

from . import socket_head_cap_screw
from .washers import axial_edge

V = App.Vector
Z = V(0, 0, 1)
O = V(0, 0, 0)
TAN30 = math.tan(math.radians(30))


def _revolve(points):
    pts = [V(r, 0, z) for r, z in points]
    return Part.Face(Part.makePolygon(pts + [pts[0]])).revolve(O, Z, 360)


def _hex(s, z1, z2, chamfer_top=True, chamfer_bottom=False):
    """Hexagon prism across flats s with the usual 30 degree corner chamfers."""
    R = s / math.sqrt(3)
    pts = [V(R * math.cos(math.radians(60 * i)), R * math.sin(math.radians(60 * i)), z1) for i in range(6)]
    prism = Part.Face(Part.makePolygon(pts + [pts[0]])).extrude(V(0, 0, z2 - z1))
    r0 = 0.49 * s
    h = min((R * 1.02 - r0) * TAN30, 0.35 * (z2 - z1))
    outer = r0 + h / TAN30
    profile = [(0, z1)]
    profile += [(r0, z1), (outer, z1 + h)] if chamfer_bottom else [(R * 1.1, z1)]
    profile += [(outer, z2 - h), (r0, z2)] if chamfer_top else [(R * 1.1, z2)]
    profile += [(0, z2)]
    return prism.common(_revolve(profile))


def _flange(df, tf, s, z=0.0):
    """Flange disc with a conical top running into the hexagon."""
    r_f, r_h = df / 2, s / 2
    rise = (r_f - r_h) * math.tan(math.radians(20))
    return _revolve([(0, z), (r_f, z), (r_f, z + tf), (r_h, z + tf + rise), (0, z + tf + rise)])


def _solid(shape):
    if shape.ShapeType != "Solid" and len(shape.Solids) == 1:
        return shape.Solids[0]
    return shape


class HexBolt:
    KIND = "screw"
    HAS_LENGTH = True
    OPTIONS = {"ThreadDisplay": ["Simplified", "Cosmetic"]}
    LABEL_PREFIX = "HexBolt"
    DEFAULT_D = 8.0
    COLOR = (0.38, 0.39, 0.41)

    auto_size = staticmethod(socket_head_cap_screw.auto_size)

    def build(self, p, length, thread_length=None, options=None):
        d, s, k = p["d"], p["s"], p["k"]
        L = float(length)
        b = float(thread_length) if thread_length else L
        r = p.get("shank_dia", d) / 2
        rt = d / 2
        c = max(0.05 * d, min(0.6 * p["pitch"], 0.3 * d, 0.45 * L))
        rf = max(0.0, min(p.get("r_fillet", 0.0), 0.3 * k, 0.3 * (s / 2 - r), 0.5 * L))

        pts = [(0, -L), (rt - c, -L), (rt, -L + c)]
        split = (options or {}).get("thread_display") == "Cosmetic" and c + 1e-3 < b < L - rf - 1e-3
        if r > rt + 1e-6:  # fit bolt: larger plain shank above the thread
            zt = -L + min(b, L - rf - 1e-3)
            pts += [(rt, zt), (r, zt)]
        elif split:
            pts += [(rt, -L + b)]
        edges = [Part.makeLine(V(a[0], 0, a[1]), V(bb[0], 0, bb[1])) for a, bb in zip(pts, pts[1:])]
        last = V(pts[-1][0], 0, pts[-1][1])
        if rf > 1e-6:
            start = V(r, 0, -rf)
            if (start - last).Length > 1e-7:
                edges.append(Part.makeLine(last, start))
            a = math.radians(135)
            mid = V(r + rf + rf * math.cos(a), 0, -rf + rf * math.sin(a))
            end = V(r + rf, 0, 0)
            edges.append(Part.Arc(start, mid, end).toShape())
        else:
            end = V(r, 0, 0)
            edges.append(Part.makeLine(last, end))
        edges.append(Part.makeLine(end, V(0, 0, 0)))
        edges.append(Part.makeLine(V(0, 0, 0), V(0, 0, -L)))
        shank = Part.Face(Part.Wire(edges)).revolve(O, Z, 360)
        shank = Part.Solid(shank) if shank.ShapeType != "Solid" else shank

        bh = min(p.get("bh", 0.0), 0.2 * k)
        if "df" in p:
            tf = min(p["tf"], 0.5 * k)
            flange = _flange(p["df"], tf, s)
            top = flange.BoundBox.ZMax
            head = flange.fuse(_hex(s, tf, max(k, top + 0.3 * k)))
        elif bh > 1e-3:
            dw = min(p.get("dw", 0.95 * s), 0.99 * s)
            head = Part.makeCylinder(dw / 2, bh).fuse(_hex(s, bh, k, chamfer_bottom=False))
        else:
            head = _hex(s, 0, k, chamfer_bottom=True)
        return _solid(head.fuse(shank))

    def mate_edge(self, shape, params):
        return axial_edge(shape, 0.0, 1e-5)


class _Nut:
    KIND = "nut"
    HAS_LENGTH = False
    OPTIONS = {}
    LABEL_PREFIX = "Nut"
    DEFAULT_D = 8.0
    COLOR = (0.45, 0.46, 0.48)

    def bore(self, p):
        return p["d"] - 1.0825 * p["pitch"]

    def mate_edge(self, shape, params):
        return axial_edge(shape, 0.0, 1e-5)

    def top_height(self, p):
        return p["m"]

    def drill(self, body, p, depth, through=True):
        """Threaded hole (minor diameter) with a countersink at each open end."""
        r, rc = self.bore(p) / 2, p["d"] / 2
        h = rc - r  # 90 degree countersink
        if through:
            hole = _revolve([(0, -1), (rc + 1, -1), (r, h), (r, depth - h), (rc + 1, depth + 1), (0, depth + 1)])
        else:
            hole = _revolve([(0, -1), (rc + 1, -1), (r, h), (r, depth), (0, depth + r * 0.6)])
        return _solid(body.cut(hole))


class HexNut(_Nut):
    """Plain, thin, flange, slotted, castle, cap and prevailing-torque hex nuts."""

    def build(self, p, length=None, thread_length=None, options=None):
        s, m, style = p["s"], p["m"], p.get("style")
        base = p.get("hex_h", m) if style in ("cap", "insert", "torque") else m
        if style == "castle":
            base = m - p["slot_h"]
        flange = "df" in p
        if flange:
            tf = min(p["tf"], 0.35 * base)
            body = _flange(p["df"], tf, s)
            top = max(base, body.BoundBox.ZMax + 0.3 * base)
            top = min(top, base)
            body = body.fuse(_hex(s, tf, top, chamfer_top=style is None or style == "slotted"))
        else:
            body = _hex(s, 0, base, chamfer_top=style in (None, "slotted"), chamfer_bottom=True)

        if style == "castle":
            rn = p.get("nose_d", 0.95 * s) / 2
            body = body.fuse(Part.makeCylinder(rn, m - base, V(0, 0, base)))
        elif style in ("insert", "torque"):
            rn = 0.46 * s
            c = 0.25 * (m - base)
            body = body.fuse(_revolve([(0, base), (rn, base), (rn, m - c), (rn - c, m), (0, m)]))
        elif style == "cap":
            R = max(min(p["dome_r"], 0.48 * s, m - base), min(0.62 * p["d"], 0.48 * s))
            zc = max(m - R, 0.3 * m)
            R = m - zc
            if zc > base:
                body = body.fuse(Part.makeCylinder(R, zc - base, V(0, 0, base)))
            dome = Part.makeSphere(R, V(0, 0, zc), Z, 0, 90, 360)
            body = body.fuse(dome)
            # blind thread: stop well inside the dome
            depth = max(0.3 * m, min(0.85 * max(zc, base), m - 0.35 * self.bore(p) - 0.15 * m))
            return self.drill(body, p, depth, through=False)

        if style in ("slotted", "castle"):
            w, depth = p["slot_w"], p["slot_h"]
            for i in range(3):
                slot = Part.makeBox(2 * s, w, depth + 1, V(-s, -w / 2, m - depth))
                slot.rotate(O, Z, 30 + 60 * i)
                body = body.cut(slot)
        return self.drill(body, p, m)


class SquareNut(_Nut):
    def build(self, p, length=None, thread_length=None, options=None):
        s, m = p["s"], p["m"]
        body = Part.makeBox(s, s, m, V(-s / 2, -s / 2, 0))
        h = min(0.25 * m, 0.2 * s)
        r0 = s / 2
        body = body.common(_revolve([(0, 0), (s, 0), (s, m - h), (r0, m), (0, m)]))
        return self.drill(body, p, m)


hex_bolt = HexBolt()
hex_nut = HexNut()
square_nut = SquareNut()
