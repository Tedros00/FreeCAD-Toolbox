"""Chain sprockets: roller chain (single and multi strand) and inverted-tooth (silent) chain.

Size is the chain number; teeth, hub, bore and keyway are fields. Local frame as for gears:
mounting face at z=0, axis along Z. Tooth form follows ISO 606: roller seating arc of
0.505 d1 on the pitch circle, convex flank, tip diameter D + 0.6 d1.
"""
import math

import FreeCAD as App
import Part

from .gears import _Gear, _hub_and_bore

V = App.Vector
Z = V(0, 0, 1)
O = V(0, 0, 0)


def pitch_diameter(p, z):
    return p["pitch"] / math.sin(math.pi / z)


def roller_outline(p, z):
    """Closed wire of the sprocket tooth ring in the XY plane; returns (wire, tip radius)."""
    d1 = p["roller"]
    Rp = pitch_diameter(p, z) / 2
    ri = 0.505 * d1
    Ra = min(Rp + 0.3 * d1, Rp + 0.62 * p["pitch"] - 0.5 * d1 if p["pitch"] > 1.2 * d1 else Rp + 0.2 * d1)
    Ra = max(Ra, Rp + 0.12 * d1)
    re = max(0.12 * d1 * (z + 2), 1.2 * ri)
    alpha = math.radians((140.0 - 90.0 / z) / 2.0)
    pitch = 2 * math.pi / z

    P = V(Rp - ri * math.cos(alpha), ri * math.sin(alpha), 0)
    u = V(-math.cos(alpha), math.sin(alpha), 0)
    F = P + u * re  # centre of the flank arc, tangent to the seating arc at P

    def tip_point(ra):
        # intersection of the flank circle with the tip circle, the one just beyond P
        dist = F.Length
        a = (ra * ra - re * re + dist * dist) / (2 * dist)
        h2 = ra * ra - a * a
        if h2 < 0:
            return None
        base = F * (a / dist)
        side = V(-F.y, F.x, 0) * (math.sqrt(h2) / dist)
        options = [base + side, base - side]
        return min(options, key=lambda q: (q - P).Length)

    Q = tip_point(Ra)
    limit = pitch / 2 * 0.96
    while (Q is None or math.atan2(Q.y, Q.x) > limit) and Ra > Rp + 0.05 * d1:  # keep a tip land
        Ra -= 0.02 * d1
        Q = tip_point(Ra)
    if Q is None or math.atan2(Q.y, Q.x) > limit:
        a = limit
        Q = V(Ra * math.cos(a), Ra * math.sin(a), 0)
    mid_dir = (P + Q) * 0.5 - F
    mid = F + mid_dir * (re / mid_dir.Length)

    def rot(v, a):
        return V(v.x * math.cos(a) - v.y * math.sin(a), v.x * math.sin(a) + v.y * math.cos(a), 0)

    def mirror(v):
        return V(v.x, -v.y, 0)

    bottom = V(Rp - ri, 0, 0)
    edges = []
    for i in range(z):
        c = i * pitch
        edges.append(Part.Arc(rot(mirror(Q), c), rot(mirror(mid), c), rot(mirror(P), c)).toShape())
        edges.append(Part.Arc(rot(mirror(P), c), rot(bottom, c), rot(P, c)).toShape())
        edges.append(Part.Arc(rot(P, c), rot(mid, c), rot(Q, c)).toShape())
        start, end = rot(Q, c), rot(mirror(Q), c + pitch)
        half = c + pitch / 2
        edges.append(Part.Arc(start, V(Ra * math.cos(half), Ra * math.sin(half), 0), end).toShape())
    return Part.Wire(edges), Ra


def _revolve(points):
    pts = [V(r, 0, z) for r, z in points]
    return Part.Face(Part.makePolygon(pts + [pts[0]])).revolve(O, Z, 360)


class _Sprocket(_Gear):
    KIND = "sprocket"
    LABEL_PREFIX = "Sprocket"
    SIZE_LABEL = "Chain number"
    SIZE_PREFIX = ""
    DEFAULT_D = 12.7  # chain pitch
    PREFERRED = ("08B-1", "08B-2", "08B-3", "08B", "40", "08A-1")  # the everyday 1/2 inch chains
    COLOR = (0.50, 0.52, 0.56)
    FIELDS = [("Teeth", "int", 17, None, "Number of teeth")] + _Gear.HUB + _Gear.BORE + [_Gear.DISPLAY]

    def teeth(self, o):
        return max(7, int(o.get("teeth") or 17))

    def root_diameter(self, p, teeth):
        return pitch_diameter(p, teeth) - p["roller"]

    def pitch_diameter(self, p, o):
        return pitch_diameter(p, self.teeth(o))


class RollerSprocket(_Sprocket):
    def __init__(self, strands_selectable=False):
        if strands_selectable:
            self.FIELDS = [self.FIELDS[0], ("Strands", "enum", None, [str(i) for i in range(1, 9)],
                                            "Number of strands")] + self.FIELDS[1:]

    def strands(self, p, o):
        return int(o.get("strands") or p.get("strands") or 1)

    def build(self, p, length=None, thread_length=None, options=None):
        o = options or {}
        z, n = self.teeth(o), self.strands(p, o)
        T = p["tooth_w"] if n == 1 else p.get("tooth_wn") or p["tooth_w"]
        step = p.get("transverse") or T * 1.5
        face = T + (n - 1) * step
        simple = o.get("toothdisplay") == "Simplified"
        if simple:
            Ra = pitch_diameter(p, z) / 2 + 0.3 * p["roller"]
            disc = Part.makeCylinder(Ra, T)
        else:
            wire, Ra = roller_outline(p, z)
            disc = Part.Face(wire).extrude(V(0, 0, T))
        root = self.root_diameter(p, z) / 2
        # lead-in chamfers on both sides of the teeth
        a = min(p.get("relief") or 0.1 * p["pitch"], 0.3 * T)
        h = min(0.9 * (Ra - root), 0.45 * p["pitch"])
        if a > 1e-3 and h > 1e-3:
            disc = disc.common(_revolve([(0, 0), (Ra - h, 0), (Ra + 0.01, a), (Ra + 0.01, T - a),
                                         (Ra - h, T), (0, T)]))
        core = min(root, pitch_diameter(p, z) / 2 - 0.55 * (p.get("plate_w") or 0.85 * p["pitch"]))
        core = max(core, 0.55 * root)

        hub = 0.0
        if o.get("hubstyle", "None") != "None":
            sides = 2 if o.get("hubstyle") == "Both sides" else 1
            overall = o.get("overalllength") or face + sides * max(0.8 * p["pitch"], T)
            hub = max((overall - face) / sides, 0.5)
        body = disc.copy()
        body.translate(V(0, 0, hub))
        for i in range(1, n):
            more = disc.copy()
            more.translate(V(0, 0, hub + i * step))
            link = Part.makeCylinder(core, step - T, V(0, 0, hub + (i - 1) * step + T))
            body = body.fuse([link, more])
        if n > 1:
            body = body.removeSplitter()
        return _hub_and_bore(body, dict(p, m=0.25 * p["pitch"]), o, hub, face, core if n > 1 else root)


class SilentSprocket(_Sprocket):
    """Inverted-tooth chain: straight 60 degree tooth gaps, optional centre guide groove."""

    FIELDS = [("Teeth", "int", 21, None, "Number of teeth")] + _Gear.HUB + _Gear.BORE + [_Gear.DISPLAY]

    def root_diameter(self, p, teeth):
        return pitch_diameter(p, teeth) - 1.1 * p["pitch"]

    def build(self, p, length=None, thread_length=None, options=None):
        o = options or {}
        z = max(17, int(o.get("teeth") or 21))
        pitch, face = p["pitch"], p["tooth_w"]
        Rp = pitch_diameter(p, z) / 2
        Ra, Rf = Rp + 0.18 * pitch, Rp - 0.55 * pitch
        step = 2 * math.pi / z
        if o.get("toothdisplay") == "Simplified":
            body = Part.makeCylinder(Ra, face)
        else:
            pts = []
            tip = 0.16 * pitch / Ra  # half angle of the tooth tip land
            foot = step / 2 - 0.10 * pitch / Rf
            for i in range(z):
                c = i * step
                for radius, angle in ((Rf, c - foot), (Ra, c - tip), (Ra, c + tip), (Rf, c + foot)):
                    pts.append(V(radius * math.cos(angle), radius * math.sin(angle), 0))
            body = Part.Face(Part.makePolygon(pts + [pts[0]])).extrude(V(0, 0, face))
        groove = p.get("groove_w")
        if p.get("guide_center") and groove and groove < 0.6 * face:
            ring = Part.makeCylinder(Ra + 1, groove, V(0, 0, (face - groove) / 2)).cut(
                Part.makeCylinder(Rf - 0.3 * pitch, groove, V(0, 0, (face - groove) / 2)))
            body = body.cut(ring)
        hub = 0.0
        if o.get("hubstyle", "None") != "None":
            sides = 2 if o.get("hubstyle") == "Both sides" else 1
            overall = o.get("overalllength") or face + sides * max(pitch, 0.4 * face)
            hub = max((overall - face) / sides, 0.5)
        body.translate(V(0, 0, hub))
        root = Rf - 0.3 * pitch if p.get("guide_center") else Rf
        return _hub_and_bore(body, dict(p, m=0.25 * pitch), o, hub, face, root)


roller_sprocket = RollerSprocket()
strand_sprocket = RollerSprocket(strands_selectable=True)
silent_sprocket = SilentSprocket()
