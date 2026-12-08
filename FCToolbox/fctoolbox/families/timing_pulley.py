"""Timing belt pulleys for trapezoidal belts (MXL, XL, L, H, XH, XXH).

Size is the belt section; teeth, belt width, flanges, hub, bore and keyway are fields. Grooves
have straight flanks with rounded corners, from the groove opening, depth, angle and radii of
the size table. Local frame as for gears: mounting face at z=0, axis along Z.
"""
import math

import FreeCAD as App
import Part

from .gears import _Gear, _hub_and_bore

V = App.Vector
Z = V(0, 0, 1)


def outside_diameter(p, z):
    """Tabulated where the tooth count is listed, else the pitch diameter less the belt's pitch
    line offset (the same for every count of a section)."""
    table = p["outside"]
    if str(z) in table:
        return table[str(z)]
    offsets = [int(n) * p["pitch"] / math.pi - od for n, od in table.items()]
    return z * p["pitch"] / math.pi - sum(offsets) / len(offsets)


def groove(p, radius):
    """One groove centred on the +X axis, from its lead-in on the outside circle (negative
    side) to its run-out (positive side): [("line"|"arc", start, [middle,] end)]."""
    half = math.radians(p["groove_angle"] / 2.0)
    floor = radius - p["groove_h"]
    flat = p["groove_w"] / 2.0 - p["groove_h"] * math.tan(half)  # half width of the floor
    flat = max(flat, 0.02 * p["pitch"])
    corner = V(floor, flat, 0)  # sharp corner floor / flank, positive side
    up = V(math.cos(half), math.sin(half), 0)  # along the flank, outwards
    aside = V(-math.sin(half), math.cos(half), 0)  # from the flank into the tooth

    # outer corner: radius rt, tangent to the flank and (inside) to the outside circle
    rt = min(p["radius_top"], 0.4 * p["groove_h"])
    base = corner + aside * rt  # the flank, moved into the tooth by rt
    along = base.dot(up)
    centre = base + up * (-along + math.sqrt(along * along - base.dot(base) + (radius - rt) ** 2))
    on_circle = centre * (radius / (radius - rt))
    on_flank = centre - aside * rt
    out = on_circle - centre
    out = out * (1.0 / out.Length)
    bisect = out - aside
    top_mid = centre + bisect * (rt / bisect.Length)

    # inner corner: radius rb, tangent to the floor and the flank
    turn = math.pi / 2 - half
    rb = min(p["radius_bottom"], 0.4 * p["groove_h"], 0.8 * flat / math.tan(turn / 2))
    cut = rb * math.tan(turn / 2)
    from_floor = corner - V(0, cut, 0)
    to_flank = corner + up * cut
    c2 = from_floor + V(rb, 0, 0)
    bisect = corner - c2
    low_mid = c2 + bisect * (rb / bisect.Length)

    positive = [("line", V(floor, 0, 0), from_floor), ("arc", from_floor, low_mid, to_flank),
                ("line", to_flank, on_flank), ("arc", on_flank, top_mid, on_circle)]

    def mirror(q):
        return V(q.x, -q.y, 0)

    negative = []
    for item in reversed(positive):
        points = [mirror(q) for q in reversed(item[1:])]
        negative.append((item[0], *points))
    # the two halves of the floor are one line
    negative[-1] = ("line", negative[-1][1], positive[0][2])
    return negative + positive[1:]


def outline(p, z):
    """Closed wire of the toothed section in the XY plane."""
    radius = outside_diameter(p, z) / 2.0
    pitch = 2 * math.pi / z
    shape = groove(p, radius)

    def rot(q, a):
        return V(q.x * math.cos(a) - q.y * math.sin(a), q.x * math.sin(a) + q.y * math.cos(a), 0)

    edges = []
    for i in range(z):
        a = i * pitch
        for item in shape:
            points = [rot(q, a) for q in item[1:]]
            if item[0] == "line":
                edges.append(Part.makeLine(*points))
            else:
                edges.append(Part.Arc(*points).toShape())
        # the tooth top, on the outside circle, to the next groove
        start, end = rot(shape[-1][-1], a), rot(shape[0][1], a + pitch)
        mid = a + pitch / 2
        edges.append(Part.Arc(start, V(radius * math.cos(mid), radius * math.sin(mid), 0), end).toShape())
    return Part.Wire(edges)


def flanged_body(p, wire, radius, width):
    """Toothed section between two flanges, sewn from its faces (merging solids is slow for
    large pulleys and trips on the tooth tops meeting the flange)."""
    thick, height = p["flange_t"], p["flange_h"]
    lean = height * math.tan(math.radians(p["flange_angle"]))  # opens away from the belt
    # the sloped face starts a hair outside the tooth tops
    start = radius + min(0.02 * height, 0.05)
    teeth = wire.copy()
    teeth.translate(V(0, 0, thick))
    ledge = Part.Face([Part.Wire([Part.makeCircle(start, V(0, 0, thick))]), teeth],
                      "Part::FaceMakerBullseye")
    points = [V(start, 0, thick), V(radius + height, 0, thick - lean), V(radius + height, 0, 0), V(0, 0, 0)]
    rim = Part.makePolygon(points).revolve(V(0, 0, 0), Z, 360)
    lower = rim.Faces + ledge.Faces
    mirrored = [f.mirror(V(0, 0, thick + width / 2.0), Z) for f in lower]
    shell = Part.makeShell(lower + teeth.extrude(V(0, 0, width)).Faces + mirrored)
    shell.sewShape()
    solid = Part.makeSolid(shell)
    if solid.Volume < 0:
        solid.reverse()
    return solid


class TimingPulley(_Gear):
    KIND = "sprocket"  # fits a shaft the way a sprocket does
    LABEL_PREFIX = "Pulley"
    SIZE_LABEL = "Belt section"
    SIZE_PREFIX = ""
    DEFAULT_D = 5.08  # belt pitch
    PREFERRED = ("XL", "L")
    COLOR = (0.70, 0.72, 0.76)
    FIELDS = ([("Teeth", "int", 18, None, "Number of teeth"),
               ("BeltWidth", "width", 0.0, None, "Belt width"),
               ("PulleyStyle", "enum", None, ["Flanged", "Unflanged"], "Pulley style")]
              + _Gear.HUB + _Gear.BORE + [_Gear.DISPLAY])

    def teeth(self, p, o):
        smallest = min(int(n) for n in p["outside"])  # the smallest pulley made for the belt
        return max(smallest, int(o.get("teeth") or 18))

    def width(self, p, o):
        """[designation, belt, face flanged, face unflanged] closest to the chosen belt width."""
        wanted = o.get("beltwidth") or 0.0
        return min(p["widths"], key=lambda w: abs(w[1] - wanted))

    def summary(self, p, o):
        return f"{self.teeth(p, o)}T {self.width(p, o)[0]}"

    def pitch_diameter(self, p, o):
        return self.teeth(p, o) * p["pitch"] / math.pi

    def root_diameter(self, p, teeth):
        return outside_diameter(p, teeth) - 2 * p["groove_h"]

    def note(self, p, o):
        return (f"pitch dia {self.pitch_diameter(p, o):.2f}, outside dia "
                f"{outside_diameter(p, self.teeth(p, o)):.2f} mm")

    def build(self, p, length=None, thread_length=None, options=None):
        o = options or {}
        z = self.teeth(p, o)
        radius = outside_diameter(p, z) / 2.0
        flanged = o.get("pulleystyle", "Flanged") == "Flanged"
        _, _, between, plain = self.width(p, o)
        width = between if flanged else plain
        thick = p["flange_t"] if flanged else 0.0
        face = width + 2 * thick

        if o.get("toothdisplay") == "Simplified":
            wire = Part.Wire([Part.makeCircle(radius)])
        else:
            wire = outline(p, z)

        hub = 0.0
        if o.get("hubstyle", "None") != "None":
            sides = 2 if o.get("hubstyle") == "Both sides" else 1
            overall = o.get("overalllength") or face + sides * max(1.5 * p["pitch"], 0.5 * width, 6.0)
            hub = max((overall - face) / sides, 0.5)
        body = flanged_body(p, wire, radius, width) if flanged else Part.Face(wire).extrude(V(0, 0, width))
        body.translate(V(0, 0, hub))
        root = radius - p["groove_h"]
        return _hub_and_bore(body, dict(p, m=0.25 * p["pitch"]), o, hub, face, root)


timing_pulley = TimingPulley()
