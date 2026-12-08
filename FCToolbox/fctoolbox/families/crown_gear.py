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
POLES = 32       # of the cubic curve through one gap section
ROLL_STEPS = 120  # pinion positions per pinion tooth pitch
BINS = 200        # samples across one face gear tooth pitch


class _Cutter:
    """One tooth of the pinion as a dense cloud of outline points (radius, angle from its
    centre line)."""

    def __init__(self, m, zp, alpha, add, ded, backlash):
        # longer than the real pinion by the root clearance, thicker by the backlash. Its root is
        # sunk below the face gear's tip face, so only the tooth itself ever cuts
        wire, _, _ = outline(m, zp, alpha, ded, add + 0.25, -backlash)
        points = []
        for edge in wire.Edges[:len(wire.Edges) // zp]:
            points += edge.discretize(Number=max(2, int(edge.Length / (0.006 * m)) + 1))
        self.r = np.array([math.hypot(q.x, q.y) for q in points])
        self.a = np.array([math.atan2(q.y, q.x) for q in points])
        self.m, self.zp = m, zp
        self.rp = m * zp / 2.0

    def section(self, Y, zg, top, floor):
        """Lowest height (above the pitch plane) the tooth reaches on the plane y=Y of the face
        gear, across one tooth pitch centred on x=0. Returns arrays (x, height); where the
        tooth never goes, the height is `top`."""
        half = Y * math.tan(math.pi / zg)
        pitch = 2 * math.pi / self.zp
        # only roll angles at which the tooth can be below `top` at all
        reach = math.acos(max(-1.0, (self.rp - top) / self.r.max())) + 0.5 * pitch
        count = int(reach / pitch * ROLL_STEPS) + 1
        phi = pitch * np.arange(-count, count + 1) / ROLL_STEPS
        keep = self.r > self.rp - top
        r, a = self.r[keep], self.a[keep]
        psi = (phi * self.zp / zg)[:, None]
        angle = a[None, :] + phi[:, None]
        cos = np.cos(angle)
        height = self.rp - r[None, :] * cos
        x = (r[None, :] * np.sin(angle) - Y * np.sin(psi)) / np.cos(psi)
        inside = (height < top) & (cos > 0) & (x >= -half) & (x < half)
        x, height = x[inside], np.maximum(height[inside], floor)
        index = ((x + half) / (2 * half) * BINS).astype(int).clip(0, BINS - 1)
        # the lowest point of every bin, at its true x (the flanks are steep)
        order = np.lexsort((height, index))
        lowest = order[np.unique(index[order], return_index=True)[1]]
        xs = -half + (np.arange(BINS) + 0.5) * 2 * half / BINS
        hs = np.full(BINS, float(top))
        xs[index[lowest]], hs[index[lowest]] = x[lowest], height[lowest]
        return xs, hs


@lru_cache(maxsize=32)
def _cutter(m, zp, alpha, add, ded, backlash):
    return _Cutter(m, zp, alpha, add, ded, backlash)


def gap_section(cutter, Y, zg, top, floor):
    """The tooth gap at plane y=Y: (x, height) arrays from the tip face on the left, down
    through the root and back up to the tip face on the right."""
    xs, hs = cutter.section(Y, zg, top, floor)
    below = hs < top - 1e-9
    i = j = len(xs) // 2
    if not below[i]:
        return None
    while i > 0 and below[i - 1]:
        i -= 1
    while j < len(xs) - 1 and below[j + 1]:
        j += 1

    def reach(end, inner):  # follow the flank up to the tip face
        rise = hs[end] - hs[inner]
        step = (top - hs[end]) * (xs[end] - xs[inner]) / rise if rise > 1e-9 else 0.0
        return xs[end] + max(-0.05 * cutter.m, min(step, 0.05 * cutter.m))

    left, right = reach(i, i + 3), reach(j, j - 3)
    return (np.concatenate([[left], xs[i:j + 1], [right]]),
            np.concatenate([[top], hs[i:j + 1], [top]]))


@lru_cache(maxsize=64)
def _radii(cutter, zg, alpha, add, ded, face_width):
    """(inner, outer) radius of the toothed ring."""
    m = cutter.m
    inner = m * zg / 2.0 * math.cos(alpha) / math.cos(math.radians(9.0))  # undercut limit
    step = 0.25 * m

    def usable(k):  # the top land narrows outwards: stop before the teeth come to a point
        Y = inner + k * step
        gap = gap_section(cutter, Y, zg, add * m, -ded * m)
        return gap is not None and 2 * Y * math.tan(math.pi / zg) - (gap[0][-1] - gap[0][0]) >= 0.3 * m

    low, high = 0, int((face_width or 7.0 * m) / step + 1e-9)
    while low < high:
        middle = (low + high + 1) // 2
        if usable(middle):
            low = middle
        else:
            high = middle - 1
    return inner, max(inner + low * step, inner + m)


def _knots():
    return [0.0] * 3 + [i / (POLES - 3.0) for i in range(POLES - 2)] + [1.0] * 3


@lru_cache(maxsize=1)
def _basis(samples=300):
    """Cubic B-spline basis values (samples x POLES) at evenly spaced parameters."""
    knots = np.array(_knots())
    t = np.clip(np.linspace(0.0, 1.0, samples), 0.0, 1.0 - 1e-12)
    values = np.array([(t >= knots[i]) & (t < knots[i + 1]) for i in range(len(knots) - 1)], float)
    for degree in (1, 2, 3):
        raised = []
        for i in range(len(knots) - 1 - degree):
            total = 0.0 * t
            if knots[i + degree] > knots[i]:
                total = total + (t - knots[i]) / (knots[i + degree] - knots[i]) * values[i]
            if knots[i + degree + 1] > knots[i + 1]:
                total = total + ((knots[i + degree + 1] - t)
                                 / (knots[i + degree + 1] - knots[i + 1]) * values[i + 1])
            raised.append(total)
        values = np.array(raised)
    return values.T


def gap_poles(cutter, xs, hs):
    """Control points (POLES x 2) of a least squares curve along the gap, so every section has
    the same structure and the lofted gap is one smooth surface."""
    run = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(xs), np.diff(hs)))])
    even = np.linspace(0.0, run[-1], 121)
    ex, eh = np.interp(even, run, xs), np.interp(even, run, hs)
    turn = np.abs(np.diff(np.unwrap(np.arctan2(np.diff(eh), np.diff(ex)))))
    turn = np.concatenate([[0.0], turn, [0.0]])
    # more of the curve's parameter, and so more control points, where the profile bends
    bend = np.minimum(0.5 * (turn[1:] + turn[:-1]), 0.6) * 0.5 * cutter.m
    weight = np.concatenate([[0.0], np.cumsum(np.diff(even) + bend)])
    at = np.interp(np.linspace(0.0, weight[-1], 300), weight, even)
    points = np.stack([np.interp(at, run, xs), np.interp(at, run, hs)], axis=1)
    basis = _basis()
    poles = np.zeros((POLES, 2))
    poles[0], poles[-1] = points[0], points[-1]
    rest = points - basis[:, [0, -1]] @ poles[[0, -1]]
    poles[1:-1] = np.linalg.lstsq(basis[:, 1:-1], rest, rcond=None)[0]
    return poles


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
            disc = self.toothed_disc(p, cutter, zg, inner, outer, pitch_z, hub, overshoot)
        # merging faces after adding the hub would damage the curved gap surfaces
        return _hub_and_bore(disc, p, o, hub, face, inner - m, merge=False)

    def toothed_disc(self, p, cutter, zg, inner, outer, pitch_z, hub, overshoot=0.04):
        """One tooth pitch of the whole disc is cut, copied round and sewn: much faster than
        cutting every gap or merging a tooth ring with a disc."""
        m = p["m"]
        add, ded = p["add"] * m, p["ded"] * m
        top, root = pitch_z + add, pitch_z - ded
        sections = 6
        first, last = inner - 0.35 * m, outer + 0.35 * m
        wires = []
        for k in range(sections):
            Y = first + (last - first) * k / (sections - 1.0)
            # cut a little past the tip face: a gap ending exactly on it makes a bad boolean
            section = gap_section(cutter, Y, zg, add + overshoot * m, -ded)
            if section is None:
                break
            poles = gap_poles(cutter, *section)
            # the gap must stay inside its own tooth pitch, or it reaches the sector's sides
            limit = 0.97 * Y * math.tan(math.pi / zg)
            squeeze = min(1.0, limit / max(-poles[0, 0], poles[-1, 0]))
            points = [V(float(x) * squeeze, Y, pitch_z + float(h)) for x, h in poles]
            curve = Part.BSplineCurve()
            mults = [4] + [1] * (POLES - 4) + [4]
            curve.buildFromPolesMultsKnots(points, mults, sorted(set(_knots())), False, 3)
            high = top + m
            over_right = V(points[-1].x, Y, high)
            over_left = V(points[0].x, Y, high)
            wires.append(Part.Wire([curve.toShape(), Part.makeLine(points[-1], over_right),
                                    Part.makeLine(over_right, over_left),
                                    Part.makeLine(over_left, points[0])]))
        gap = Part.makeLoft(wires, True, False)

        angle = 360.0 / zg
        sector = Part.makeCylinder(outer, top - hub, V(0, 0, hub), Z, angle)
        # inside the tooth ring the face sits just under the root level: exactly on it, the gap
        # floors would only graze it and leave slivers that do not sew
        middle = root - 0.01 * m
        sector = sector.cut(Part.makeCylinder(inner, top - middle, V(0, 0, middle)))
        sector.rotate(O, Z, 90.0 - angle / 2)  # centred on +Y, where the gap is
        sector = sector.cut(gap)

        def is_side(face):
            for sign in (-1, 1):
                a = math.radians(90.0 + sign * angle / 2)
                normal = V(-math.sin(a), math.cos(a), 0)
                if all(abs(v.Point.dot(normal)) < 1e-6 for v in face.Vertexes):
                    return True
            return False

        def at_height(face, z):
            return face.BoundBox.ZLength < 1e-6 and abs(face.BoundBox.ZMin - z) < 1e-6

        keep, back, centre = [], [], []
        for f in sector.Faces:
            if is_side(f):
                continue
            # the back and the middle of the face each become one face, not zg wedges
            to_axis = any(math.hypot(v.Point.x, v.Point.y) < 1e-6 for v in f.Vertexes)
            if to_axis and (at_height(f, hub) or at_height(f, middle)):
                rim = back if at_height(f, hub) else centre
                rim += [e for e in f.Edges
                        if all(math.hypot(v.Point.x, v.Point.y) > 1e-6 for v in e.Vertexes)]
            else:
                keep.append(f)

        def turned(shapes):
            for i in range(zg):
                for one in shapes:
                    copy = one.copy()
                    copy.rotate(O, Z, angle * i)
                    yield copy

        faces = list(turned(keep))
        for rim in (back, centre):
            faces.append(Part.Face(Part.Wire(Part.sortEdges(list(turned(rim)))[0])))
        shell = Part.makeShell(faces)
        shell.sewShape()
        solid = Part.makeSolid(shell)
        if solid.Volume < 0:
            solid.reverse()
        # the edges cut into the curved gap surface lie on it only to about this accuracy
        solid.fixTolerance(2e-3)
        return solid


crown_gear = CrownGear()
