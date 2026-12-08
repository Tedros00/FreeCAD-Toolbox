"""Involute gears: spur, helical, internal, rack, straight bevel / miter.

Size is the module (diametral pitch for ANSI inch); everything else (teeth, pressure angle, face
width, hub, bore, keyway, ...) is a field on the part. A length field left at 0 means automatic.
Local frame: mounting face (back of the hub) at z=0, axis along Z, as for bearings.
"""
import math

import FreeCAD as App
import Part

from .. import db
from .washers import axial_edge

V = App.Vector
Z = V(0, 0, 1)
O = V(0, 0, 0)


def inv(a):
    return math.tan(a) - a


def outline(m, z, alpha, add, ded, backlash, mapping=None, points=7):
    """Closed wire of a full gear in the XY plane.

    mapping(radius, angle from the tooth centre) -> (radius, angle) bends the profile, used to
    put the virtual (back cone) tooth form of a bevel gear on its real pitch circle."""
    r = m * z / 2.0
    rb = r * math.cos(alpha)
    ra, rf = r + add * m, max(r - ded * m, 0.2 * r)
    s = (math.pi * m / 2.0 - backlash) / (2.0 * r)  # half tooth angle on the pitch circle

    def half(rho):
        return s + inv(alpha) - inv(math.acos(min(1.0, rb / rho)))

    while half(ra) < 0.02 * s and ra > r + 0.1 * m:  # pointed teeth on small tooth counts
        ra -= 0.05 * m
    r0 = max(rb, rf)
    pitch = 2.0 * math.pi / z
    limit = 0.49 * pitch
    # flank samples, closer together near the base circle where the involute curves most
    flank = []
    for i in range(points):
        u = (i / (points - 1.0)) ** 1.4
        rho = r0 + (ra - r0) * u
        flank.append((rho, min(half(rho), limit)))
    if rf < r0 - 1e-9:
        root = (rf, min(half(r0), limit))
    else:
        root = None

    def pt(rho, local, centre):
        if mapping:
            rho, local = mapping(rho, local)
        a = centre + local
        return V(rho * math.cos(a), rho * math.sin(a), 0)

    edges = []
    for i in range(z):
        c = i * pitch
        lead = [pt(rho, -h, c) for rho, h in flank]
        trail = [pt(rho, h, c) for rho, h in flank][::-1]
        if root:
            edges.append(Part.makeLine(pt(root[0], -root[1], c), lead[0]))
        spline = Part.BSplineCurve()
        spline.interpolate(lead)
        edges.append(spline.toShape())
        edges.append(Part.Arc(lead[-1], pt(ra, 0, c), trail[0]).toShape())
        spline = Part.BSplineCurve()
        spline.interpolate(trail)
        edges.append(spline.toShape())
        end = trail[-1]
        if root:
            end = pt(root[0], root[1], c)
            edges.append(Part.makeLine(trail[-1], end))
        nxt = c + pitch
        rr, h = root if root else flank[0]
        start = pt(rr, -h, nxt)
        edges.append(Part.Arc(end, pt(rr, pitch / 2.0 if not mapping else _unmap(mapping, rr, pitch / 2.0), c),
                              start).toShape())
    return Part.Wire(edges), ra, rf


def _unmap(mapping, rho, real_angle):
    """Local virtual angle that the mapping turns into real_angle."""
    scale = mapping(rho, 1.0)[1]
    return real_angle / scale


def _hub_and_bore(body, p, o, z_gear, face, root_radius, merge=True):
    """Add hubs, then cut the bore and keyway(s). z_gear: height of the toothed part's back."""
    style = o.get("hubstyle", "None")
    bore = o.get("bore") or 0.0
    total = z_gear + face
    if style != "None" and z_gear > 1e-6:
        dh = o.get("hubdiameter") or min(1.8 * max(bore, 2 * p["m"]), 1.8 * root_radius)
        dh = max(min(dh, 2.0 * root_radius), bore + 1.0)
        body = body.fuse(Part.makeCylinder(dh / 2, z_gear))
        if style == "Both sides":
            body = body.fuse(Part.makeCylinder(dh / 2, z_gear, V(0, 0, z_gear + face)))
            total += z_gear
    if bore > 0:
        rb = min(bore / 2, root_radius - 0.4 * p["m"])
        cut = Part.makeCylinder(rb, total + 2, V(0, 0, -1))
        keys = {"One": [0], "Two": [0, 180]}.get(o.get("keyway", "None"), [])
        if keys:
            width, t2 = db.keyway(p["std"], bore)
            for angle in keys:
                box = Part.makeBox(rb + t2, width, total + 2, V(0, -width / 2, -1))
                box.rotate(O, Z, angle)
                cut = cut.fuse(box)
        body = body.cut(cut)
    if body.ShapeType != "Solid" and len(body.Solids) == 1:
        body = body.Solids[0]
    return body.removeSplitter() if merge and style != "None" else body


class _Gear:
    KIND = "gear"
    HAS_LENGTH = False
    OPTIONS = {}
    LABEL_PREFIX = "Gear"
    SIZE_LABEL = "Module"
    SIZE_PREFIX = "M"
    DEFAULT_D = 2.0  # module
    COLOR = (0.62, 0.55, 0.36)

    TEETH = ("Teeth", "int", 20, None, "Number of teeth")
    PRESSURE = ("PressureAngle", "enum", None, ["20", "14.5"], "Pressure angle")
    FACE = ("FaceWidth", "float", 0.0, None, "Face width")
    HUB = [("HubStyle", "enum", None, ["None", "One side", "Both sides"], "Hub style"),
           ("HubDiameter", "float", 0.0, None, "Hub diameter"),
           ("OverallLength", "float", 0.0, None, "Overall length")]
    BORE = [("Bore", "bore", 0.0, None, "Shaft diameter"),
            ("Keyway", "enum", None, ["None", "One", "Two"], "Keyway")]
    DISPLAY = ("ToothDisplay", "enum", None, ["Detailed", "Simplified"], "Tooth display")

    def mate_edge(self, shape, params):
        return axial_edge(shape, 0.0, 1e-5)

    def face_width(self, p, o):
        return o.get("facewidth") or round(8.0 * p["m"], 3)

    def alpha(self, o):
        return math.radians(float(o.get("pressureangle") or 20))

    def teeth(self, o):
        return max(6, int(o.get("teeth") or 20))

    def summary(self, p, o):
        return f"{self.teeth(o)}T"

    def pitch_diameter(self, p, o):
        return p["m"] * self.teeth(o)


class SpurGear(_Gear):
    FIELDS = [_Gear.TEETH, _Gear.PRESSURE, _Gear.FACE] + _Gear.HUB + _Gear.BORE + [_Gear.DISPLAY]

    def transverse(self, p, o):
        return p["m"], self.alpha(o)

    def blank(self, p, o, z0, face):
        m, alpha = self.transverse(p, o)
        z = self.teeth(o)
        if o.get("toothdisplay") == "Simplified":
            return (Part.makeCylinder(m * z / 2 + p["add"] * p["m"], face, V(0, 0, z0)),
                    m * z / 2 - p["ded"] * p["m"])
        wire, ra, rf = outline(m, z, alpha, p["add"] * p["m"] / m, p["ded"] * p["m"] / m, p["bl"])
        wire.translate(V(0, 0, z0))
        return self.extrude(p, o, wire, face), rf

    def extrude(self, p, o, wire, face):
        return Part.Face(wire).extrude(V(0, 0, face))

    def build(self, p, length=None, thread_length=None, options=None):
        o = options or {}
        face = self.face_width(p, o)
        hub = 0.0
        if o.get("hubstyle", "None") != "None":
            sides = 2 if o.get("hubstyle") == "Both sides" else 1
            overall = o.get("overalllength") or face * (1 + 0.6 * sides)
            hub = max((overall - face) / sides, 0.5)
        blank, rf = self.blank(p, o, hub, face)
        return _hub_and_bore(blank, p, o, hub, face, rf)


class HelicalGear(SpurGear):
    FIELDS = [_Gear.TEETH, _Gear.PRESSURE, _Gear.FACE,
              ("HelixAngle", "float", 45.0, None, "Helix angle (deg)"),
              ("HelixHand", "enum", None, ["Right hand", "Left hand"], "Helix direction"),
              ("ModuleType", "enum", None, ["Normal", "Transverse"], "Module is")] \
        + _Gear.HUB + _Gear.BORE + [_Gear.DISPLAY]

    def beta(self, o):
        return math.radians(min(max(o.get("helixangle") or 45.0, 1.0), 60.0))

    def transverse(self, p, o):
        alpha = self.alpha(o)
        if o.get("moduletype", "Normal") == "Transverse":
            return p["m"], alpha
        c = math.cos(self.beta(o))
        return p["m"] / c, math.atan(math.tan(alpha) / c)

    def pitch_diameter(self, p, o):
        return self.transverse(p, o)[0] * self.teeth(o)

    def extrude(self, p, o, wire, face):
        radius = self.pitch_diameter(p, o) / 2
        twist = math.degrees(face * math.tan(self.beta(o)) / radius)
        if o.get("helixhand") == "Left hand":
            twist = -twist
        sections = max(4, int(abs(twist) / 12.0) + 2)
        wires = []
        for i in range(sections):
            w = wire.copy()
            w.rotate(O, Z, twist * i / (sections - 1.0))
            w.translate(V(0, 0, face * i / (sections - 1.0)))
            wires.append(w)
        return Part.makeLoft(wires, True, False)


class InternalGear(_Gear):
    FIELDS = [("Teeth", "int", 60, None, "Number of teeth"), _Gear.PRESSURE, _Gear.FACE,
              ("OutsideDiameter", "float", 0.0, None, "Outside diameter"), _Gear.DISPLAY]

    def build(self, p, length=None, thread_length=None, options=None):
        o = options or {}
        m, z, face = p["m"], max(20, int(o.get("teeth") or 60)), self.face_width(p, o)
        root = m * z / 2 + p["ded"] * m
        od = o.get("outsidediameter") or 2 * (root + 3 * m)
        od = max(od, 2 * (root + 0.5 * m))
        ring = Part.makeCylinder(od / 2, face)
        if o.get("toothdisplay") == "Simplified":
            return ring.cut(Part.makeCylinder(m * z / 2 - p["add"] * m, face)).Solids[0]
        # the tooth spaces are the teeth of an external gear with addendum and dedendum swapped
        wire, _, _ = outline(m, z, self.alpha(o), p["ded"], p["add"], -p["bl"])
        return ring.cut(Part.Face(wire).extrude(V(0, 0, face))).Solids[0]


class Rack(_Gear):
    KIND = "rack"
    LABEL_PREFIX = "Rack"
    FIELDS = [_Gear.PRESSURE, _Gear.FACE, ("PitchHeight", "float", 0.0, None, "Pitch height"),
              ("RackLength", "float", 0.0, None, "Length"), _Gear.DISPLAY]

    def summary(self, p, o):
        return f"x{o.get('racklength') or round(20 * math.pi * p['m'], 1):g}"

    def build(self, p, length=None, thread_length=None, options=None):
        o = options or {}
        m, face = p["m"], self.face_width(p, o)
        pitch = math.pi * m
        total = o.get("racklength") or round(20 * pitch, 3)
        height = max(o.get("pitchheight") or 4 * m, (p["ded"] + 0.5) * m)
        low, high = height - p["ded"] * m, height + p["add"] * m
        if o.get("toothdisplay") == "Simplified":
            return Part.makeBox(total, face, high)
        t = math.tan(self.alpha(o))
        half = (pitch / 2 - p["bl"]) / 2  # half tooth thickness on the pitch line
        pts = [(0.0, 0.0), (0.0, low)]
        count = int(total / pitch + 1e-9)
        offset = (total - count * pitch) / 2 + pitch / 2
        for i in range(count):
            c = offset + i * pitch
            pts += [(c - half - (height - low) * t, low), (c - half + (high - height) * t, high),
                    (c + half - (high - height) * t, high), (c + half + (height - low) * t, low)]
        pts += [(total, low), (total, 0.0)]
        verts = [V(x, 0, z) for x, z in pts]
        clean = [verts[0]]
        for v in verts[1:]:
            if (v - clean[-1]).Length > 1e-6:
                clean.append(v)
        return Part.Face(Part.makePolygon(clean + [clean[0]])).extrude(V(0, face, 0))

    def mate_edge(self, shape, params):
        return ""


class BevelGear(_Gear):
    """Straight bevel gear; the teeth run towards the cone apex, which lies on +Z."""

    MATE_FIELD = ("MateTeeth", "int", 40, None, "Pinion teeth")
    DEFAULT_TEETH = 40

    def __init__(self, role):
        self.role = role
        own = {"gear": (40, 20, "Pinion teeth"), "pinion": (20, 40, "Gear teeth"), "miter": (20, 0, "")}[role]
        fields = [("Teeth", "int", own[0], None, "Number of teeth")]
        if role != "miter":
            fields.append(("MateTeeth", "int", own[1], None, own[2]))
        self.FIELDS = fields + [_Gear.PRESSURE, _Gear.FACE, ("HubDiameter", "float", 0.0, None, "Hub diameter"),
                                ("MountingDistance", "float", 0.0, None, "Mounting distance")] \
            + _Gear.BORE + [_Gear.DISPLAY]
        self.default_teeth = own[:2]

    def teeth(self, o):
        return max(8, int(o.get("teeth") or self.default_teeth[0]))

    def build(self, p, length=None, thread_length=None, options=None):
        o = options or {}
        m, z = p["m"], self.teeth(o)
        mate = z if self.role == "miter" else max(8, int(o.get("mateteeth") or self.default_teeth[1]))
        delta = math.atan2(z, mate)  # pitch cone angle
        r = m * z / 2
        cone = r / math.sin(delta)
        face = min(o.get("facewidth") or 8.0 * m, cone / 3.0)
        apex = cone * math.cos(delta)  # above the outer pitch circle
        zv = z / math.cos(delta)  # Tredgold: tooth form of the gear on the back cone
        rv = m * zv / 2
        if o.get("toothdisplay") == "Simplified":
            wire = Part.Wire([Part.makeCircle(r + p["add"] * m * math.cos(delta))])
            rf = r - p["ded"] * m / math.cos(delta)
        else:
            def mapping(rho_v, angle_v):
                return r + (rho_v - rv) / math.cos(delta), angle_v * rv / r

            wire, rf = _bevel_outline(m, z, zv, self.alpha(o), p, mapping)
        k = (cone - face) / cone
        top = wire.copy()
        top.scale(k, V(0, 0, apex))
        blank = Part.makeLoft([wire, top], True, True)

        mounting = o.get("mountingdistance") or apex + max(3 * m, 6.0)
        back = max(mounting - apex, 0.5)  # hub behind the outer pitch circle
        bore = o.get("bore") or 0.0
        dh = o.get("hubdiameter") or min(1.8 * max(bore, 2 * m), 1.7 * rf)
        dh = max(min(dh, 2 * rf), bore + 1.0)
        blank.translate(V(0, 0, back))
        body = blank.fuse(Part.makeCylinder(dh / 2, back))
        q = dict(o, hubstyle="None")
        return _hub_and_bore(body, p, q, back, face * math.cos(delta), rf).removeSplitter()


def _bevel_outline(m, z, zv, alpha, p, mapping):
    """Outline with z real teeth, each shaped like a tooth of the zv-tooth virtual gear."""
    rv = m * zv / 2
    rb = rv * math.cos(alpha)
    ra, rf = rv + p["add"] * m, rv - p["ded"] * m
    s = (math.pi * m / 2.0 - p["bl"]) / (2.0 * rv)

    def half(rho):
        return s + inv(alpha) - inv(math.acos(min(1.0, rb / rho)))

    r0 = max(rb, rf)
    pitch = 2 * math.pi / z
    limit = 0.49 * pitch

    def pt(rho_v, local_v, centre):
        rho, local = mapping(rho_v, local_v)
        local = max(-limit, min(limit, local))
        return V(rho * math.cos(centre + local), rho * math.sin(centre + local), 0)

    flank = [r0 + (ra - r0) * (i / 6.0) ** 1.4 for i in range(7)]
    edges = []
    for i in range(z):
        c = i * pitch
        lead = [pt(x, -half(x), c) for x in flank]
        trail = [pt(x, half(x), c) for x in flank][::-1]
        if rf < r0 - 1e-9:
            edges.append(Part.makeLine(pt(rf, -half(r0), c), lead[0]))
        sp = Part.BSplineCurve()
        sp.interpolate(lead)
        edges.append(sp.toShape())
        edges.append(Part.Arc(lead[-1], pt(ra, 0, c), trail[0]).toShape())
        sp = Part.BSplineCurve()
        sp.interpolate(trail)
        edges.append(sp.toShape())
        end = trail[-1]
        low = r0
        if rf < r0 - 1e-9:
            end = pt(rf, half(r0), c)
            edges.append(Part.makeLine(trail[-1], end))
            low = rf
        start = pt(low, -half(r0), c + pitch)
        rho = mapping(low, 0)[0]
        mid = V(rho * math.cos(c + pitch / 2), rho * math.sin(c + pitch / 2), 0)
        edges.append(Part.Arc(end, mid, start).toShape())
    return Part.Wire(edges), mapping(rf, 0)[0]


spur_gear = SpurGear()
helical_gear = HelicalGear()
internal_gear = InternalGear()
rack_gear = Rack()
bevel_gear = BevelGear("gear")
bevel_pinion = BevelGear("pinion")
miter_gear = BevelGear("miter")
