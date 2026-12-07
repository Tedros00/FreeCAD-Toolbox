"""Crown (face) gears that mesh with a spur pinion of the same module on a 90 degree axis.

The tooth surface is not an approximation of a rack: it is what is left of the blank after the
pinion has rolled through it. For several radii the lowest point the pinion's teeth reach is
computed over the whole roll, which gives the conjugate gap section; the gap is lofted through
those sections and repeated round the disc. The cutting pinion has a slightly longer tooth
(root clearance) and the real pinion's tooth count, which the face gear depends on.

Local frame: back face at z=0, axis along Z, teeth on top. The pinion axis is radial, one
pinion pitch radius above the pitch plane.
"""
import math
from functools import lru_cache

import FreeCAD as App
import numpy as np
import Part

from .gears import _Gear, _hub_and_bore, outline

V = App.Vector
Z = V(0, 0, 1)
O = V(0, 0, 0)
FLOOR_POINTS = 13


class _Cutter:
    """The pinion as a cloud of outline points (radius, angle from its bottom tooth)."""

    def __init__(self, m, zp, alpha, add, ded, backlash):
        # longer than the real pinion by the root clearance, thicker by the backlash
        wire, _, _ = outline(m, zp, alpha, ded, add, -backlash)
        count = max(1200, 90 * zp)
        self.points = [(math.hypot(q.x, q.y), math.atan2(q.y, q.x)) for q in wire.discretize(Number=count)]
        self.m, self.zp = m, zp
        self.rp = m * zp / 2.0
        self.tip = max(r for r, _ in self.points)

    def section(self, Y, zg, top, floor, bins=240):
        """Lowest height (above the pitch plane) the pinion reaches on the plane y=Y of the face
        gear, across one tooth pitch centred on x=0. Returns [(x, height)]."""
        half = Y * math.tan(math.pi / zg)
        pitch = 2 * math.pi / self.zp
        steps = 70
        phi = pitch * np.arange(-3 * steps, 3 * steps + 1) / steps  # roll positions
        r = np.array([q[0] for q in self.points])
        a = np.array([q[1] for q in self.points])
        keep = r > self.rp - top  # only points that can ever get below the face gear's tip
        r, a = r[keep], a[keep]
        psi = (phi * self.zp / zg)[:, None]
        angle = a[None, :] + phi[:, None]
        cos = np.cos(angle)
        height = self.rp - r[None, :] * cos
        x = (r[None, :] * np.sin(angle) - Y * np.sin(psi)) / np.cos(psi)
        inside = (height < top) & (cos > 0) & (x >= -half) & (x < half)
        low = np.full(bins, float(top))
        index = ((x[inside] + half) / (2 * half) * bins).astype(int).clip(0, bins - 1)
        np.minimum.at(low, index, height[inside])
        width = 2 * half / bins
        return [(-half + (i + 0.5) * width, max(float(h), floor)) for i, h in enumerate(low)]


@lru_cache(maxsize=32)
def _cutter(m, zp, alpha, add, ded, backlash):
    return _Cutter(m, zp, alpha, add, ded, backlash)


@lru_cache(maxsize=64)
def _radii(cutter, zg, alpha, add, ded, face_width):
    """(inner, outer) radius of the toothed ring."""
    m = cutter.m
    inner = m * zg / 2.0 * math.cos(alpha) / math.cos(math.radians(9.0))  # undercut limit
    wanted = inner + (face_width or 7.0 * m)
    outer, step = inner, 0.25 * m
    while outer + step <= wanted + 1e-9:  # stop before the teeth come to a point
        section = gap_section(cutter, outer + step, zg, add * m, -ded * m)
        if section is None or section[3] < 0.3 * m:
            break
        outer += step
    return inner, max(outer, inner + m)

def gap_section(cutter, Y, zg, top, floor):
    """(left x, right x, [(x, height)] along the gap floor, top land width) at plane y=Y."""
    samples = cutter.section(Y, zg, top, floor)
    centre = len(samples) // 2
    if samples[centre][1] >= top - 1e-9:
        return None
    i = centre
    while i > 0 and samples[i - 1][1] < top - 1e-9:
        i -= 1
    j = centre
    while j < len(samples) - 1 and samples[j + 1][1] < top - 1e-9:
        j += 1
    width = samples[1][0] - samples[0][0]
    left, right = samples[i][0] - width / 2, samples[j][0] + width / 2
    inside = [(left, top)] + samples[i:j + 1] + [(right, top)]

    # floor points evenly spaced along the curve (not across x), so the steep flanks do not make
    # the fitted spline overshoot
    xs = np.array([q[0] for q in inside])
    hs = np.array([q[1] for q in inside])
    run = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(xs), np.diff(hs)))])
    at = np.linspace(0.0, run[-1], FLOOR_POINTS)
    floor = [(float(x), float(h)) for x, h in zip(np.interp(at, run, xs), np.interp(at, run, hs))]
    land = 2 * samples[-1][0] + width - (right - left)
    return left, right, floor, land


class CrownGear(_Gear):
    LABEL_PREFIX = "CrownGear"
    FIELDS = [("Teeth", "int", 40, None, "Number of teeth"),
              ("PinionTeeth", "int", 20, None, "Teeth of the spur pinion"),
              _Gear.PRESSURE, _Gear.FACE,
              ("BackThickness", "float", 0.0, None, "Disc thickness under the teeth"),
              ("HubStyle", "enum", None, ["None", "One side"], "Hub style"),
              ("HubDiameter", "float", 0.0, None, "Hub diameter"),
              ("OverallLength", "float", 0.0, None, "Overall length")] + _Gear.BORE + [_Gear.DISPLAY]

    def teeth(self, o):
        return max(12, int(o.get("teeth") or 40))

    def pinion_teeth(self, o):
        # a face gear needs clearly more teeth than its pinion
        return max(8, min(int(o.get("pinionteeth") or 20), int(self.teeth(o) / 1.5)))

    def summary(self, p, o):
        return f"{self.teeth(o)}T for {self.pinion_teeth(o)}T"

    def radii(self, p, o, cutter=None):
        """(inner, outer) radius of the toothed ring."""
        return _radii(cutter or self.cutter(p, o), self.teeth(o), self.alpha(o), p["add"], p["ded"],
                      o.get("facewidth") or 0.0)

    def cutter(self, p, o):
        return _cutter(p["m"], self.pinion_teeth(o), self.alpha(o), p["add"], p["ded"], p["bl"])
    def layout(self, p, o):
        """(hub length, disc thickness under the teeth, height of the pitch plane above z=0)."""
        m = p["m"]
        back = o.get("backthickness") or max(2.5 * m, 3.0)
        face = back + (p["ded"] + p["add"]) * m
        hub = 0.0
        if o.get("hubstyle") == "One side":
            overall = o.get("overalllength") or face + max(4 * m, 6.0)
            hub = max(overall - face, 0.5)
        return hub, back, hub + back + p["ded"] * m

    def note(self, p, o):
        inner, outer = self.radii(p, o)
        axis = self.layout(p, o)[2] + p["m"] * self.pinion_teeth(o) / 2.0
        return (f"pinion axis {axis:.3f} mm above the back face, meshing at radius "
                f"{p['m'] * self.teeth(o) / 2.0:.3f}; teeth from dia {2 * inner:.2f} to {2 * outer:.2f}")

    def build(self, p, length=None, thread_length=None, options=None):
        # the solid kernel can trip on near-touching faces for particular numbers: check the
        # result and, if needed, cut again with the gap running a little further past the tip
        for overshoot in (0.04, 0.07, 0.055, 0.1):
            shape = self._build(p, options or {}, overshoot)
            if len(shape.Solids) == 1 and shape.isValid():
                return shape
        raise RuntimeError("could not build a valid crown gear for these values")

    def _build(self, p, o, overshoot):
        m, zg = p["m"], self.teeth(o)
        add, ded = p["add"] * m, p["ded"] * m
        cutter = self.cutter(p, o)
        inner, outer = self.radii(p, o, cutter)
        hub, back, pitch_z = self.layout(p, o)
        face = back + ded + add
        top, root = pitch_z + add, pitch_z - ded

        if o.get("toothdisplay") == "Simplified":
            disc = Part.makeCylinder(outer, face, V(0, 0, hub))
            disc = disc.cut(Part.makeCylinder(inner, ded + add + 1, V(0, 0, root)))
        else:
            ring = self.toothed_ring(p, cutter, zg, inner, outer, pitch_z, overshoot)
            low = root - min(0.5 * m, 0.5 * back)
            disc = Part.makeCylinder(outer, low - hub, V(0, 0, hub))
            # inside the tooth ring the face sits at the root level
            middle = Part.makeCylinder(inner, root - low, V(0, 0, low))
            disc = disc.fuse([middle, ring])
            disc = disc.Solids[0] if len(disc.Solids) == 1 else disc
        return _hub_and_bore(disc, p, o, hub, face, inner - m)

    def toothed_ring(self, p, cutter, zg, inner, outer, pitch_z, overshoot=0.04):
        """One tooth pitch is cut, copied round and sewn: much faster than cutting every gap."""
        m = p["m"]
        add, ded = p["add"] * m, p["ded"] * m
        top, root = pitch_z + add, pitch_z - ded
        low = root - min(0.5 * m, 0.5 * self.layout(p, {})[1])
        sections = 6
        first, last = inner - 0.35 * m, outer + 0.35 * m
        wires = []
        for k in range(sections):
            Y = first + (last - first) * k / (sections - 1.0)
            # cut a little past the tip face: a gap ending exactly on it makes a bad boolean
            section = gap_section(cutter, Y, zg, add + overshoot * m, -ded)
            if section is None:
                break
            left, right, profile, _ = section
            # the gap must stay inside its own tooth pitch, or it reaches the sector's sides
            limit = 0.97 * Y * math.tan(math.pi / zg)
            squeeze = min(1.0, limit / max(-left, right))
            left, right = left * squeeze, right * squeeze
            floor = [V(x * squeeze, Y, pitch_z + h) for x, h in profile]
            # straight segments: a fitted spline overshoots on the steep flanks and makes
            # self-intersecting faces
            high = top + m
            corners = floor + [V(right, Y, high), V(left, Y, high), floor[0]]
            wires.append(Part.makePolygon(corners))
        gap = Part.makeLoft(wires, True, False)

        angle = 360.0 / zg
        wedge = Part.makeCylinder(outer, top - low, V(0, 0, low), Z, angle)
        wedge = wedge.cut(Part.makeCylinder(inner, top - low, V(0, 0, low)))
        wedge.rotate(O, Z, 90.0 - angle / 2)  # centred on +Y, where the gap is
        sector = wedge.cut(gap)

        def is_side(face):
            for sign in (-1, 1):
                a = math.radians(90.0 + sign * angle / 2)
                normal = V(-math.sin(a), math.cos(a), 0)
                if all(abs(v.Point.dot(normal)) < 1e-6 for v in face.Vertexes):
                    return True
            return False

        keep = [f for f in sector.Faces if not is_side(f)]
        faces = []
        for i in range(zg):
            for f in keep:
                g = f.copy()
                g.rotate(O, Z, angle * i)
                faces.append(g)
        shell = Part.makeShell(faces)
        shell.sewShape()
        solid = Part.makeSolid(shell)
        if solid.Volume < 0:
            solid.reverse()
        return solid


crown_gear = CrownGear()
