"""Render the README animations (GIF) from real FCToolbox parts and the real drag and drop.

Run with the FreeCAD GUI from the repository folder:  freecad tools/make_gifs.py
Only some:  set FCTB_GIFS=gears,chain  (names of the functions below, comma separated)
Writes docs/images/anim/*.gif and closes FreeCAD. The log goes to FCTB_OUT (or the image folder).
"""
import math
import os
import traceback

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PIL import Image, ImageDraw
from PySide import QtCore, QtGui, QtWidgets

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "images", "anim")
TMP = os.path.join(os.environ.get("FCTB_OUT", OUT), "gif_frame.png")
V = App.Vector
LOG = []

GOLD = (0.62, 0.55, 0.36)
STEEL = (0.50, 0.56, 0.66)
DARK = (0.30, 0.31, 0.34)


def pump(ms=300):
    t = QtCore.QElapsedTimer()
    t.start()
    while t.elapsed() < ms:
        QtWidgets.QApplication.processEvents()


def to_pil(qimage):
    buf = QtCore.QBuffer()
    buf.open(QtCore.QIODevice.ReadWrite)
    qimage.save(buf, "PNG")
    from io import BytesIO
    return Image.open(BytesIO(bytes(buf.data()))).convert("RGB")


def draw_cursor(img, at):
    """A plain arrow pointer, tip at `at` (image pixels)."""
    x, y = at
    shape = [(0, 0), (0, 17), (4, 13), (7, 20), (10, 19), (7, 12), (12, 12)]
    pts = [(x + a, y + b) for a, b in shape]
    d = ImageDraw.Draw(img)
    d.polygon(pts, fill=(255, 255, 255), outline=(0, 0, 0))


class Recorder:
    def __init__(self, width, crop=False):
        self.width, self.crop = width, crop
        self.frames, self.durations = [], []

    def add(self, img, ms=70, cursor=None):
        if cursor is not None:
            draw_cursor(img, cursor)
        self.frames.append(img)
        self.durations.append(ms)

    def hold(self, ms):
        if self.durations:
            self.durations[-1] += ms

    def save(self, name):
        frames = self.frames
        if self.crop:  # to what moves, over the whole animation, with a margin
            from PIL import ImageChops
            box = None
            for f in frames:
                b = ImageChops.difference(f, Image.new("RGB", f.size, (255, 255, 255))).getbbox()
                if b:
                    box = b if box is None else (min(box[0], b[0]), min(box[1], b[1]),
                                                 max(box[2], b[2]), max(box[3], b[3]))
            if box:
                pad = 24
                box = (max(box[0] - pad, 0), max(box[1] - pad, 0),
                       min(box[2] + pad, frames[0].width), min(box[3] + pad, frames[0].height))
                frames = [f.crop(box) for f in frames]
        w = min(self.width, frames[0].width)
        frames = [f.resize((w, round(f.height * w / f.width)), Image.LANCZOS) for f in frames]
        frames = [f.convert("P", palette=Image.ADAPTIVE, colors=160) for f in frames]
        path = os.path.join(OUT, name)
        frames[0].save(path, save_all=True, append_images=frames[1:], duration=self.durations, loop=0,
                       optimize=True, disposal=1)
        LOG.append(f"   {name}: {len(frames)} frames, {os.path.getsize(path) / 1e6:.2f} MB")


# ------------------------------------------------------------------ helpers for motion scenes
def new(name):
    doc = App.newDocument(name)
    pump(300)
    return doc


def feature(doc, name, shape, color):
    o = doc.addObject("Part::Feature", name)
    o.Shape = shape
    o.ViewObject.ShapeAppearance = [App.Material(DiffuseColor=color)]
    return o


def options(fam, **over):
    o = {n.lower(): (c[0] if k == "enum" else d) for n, k, d, c, _ in fam.FIELDS}
    o.update(over)
    return o


def params(family, size, standard="ISO", title=""):
    from fctoolbox import db
    for pid in db.ported_types():
        t = db.part_type(pid)
        if t["family"] == family and t["standard"] == standard and title in t["title"]:
            return db.size_params(pid, size)[1]
    raise ValueError(family)


def clean(view):
    """No navigation cube, plain white background: in this view only, preferences untouched."""
    viewer = view.getViewer()
    viewer.setEnabledNaviCube(False)
    for call in (lambda: viewer.setGradientBackground("NONE"), lambda: viewer.setGradientBackground(0),
                 lambda: viewer.setGradientBackground(False)):
        try:
            call()
            break
        except Exception:
            pass
    for call in (lambda: viewer.setBackgroundColor(QtGui.QColor(255, 255, 255)),
                 lambda: viewer.setBackgroundColor((1.0, 1.0, 1.0))):
        try:
            call()
            break
        except Exception:
            pass


def camera(doc, direction=None, zoom=1.0):
    view = Gui.getDocument(doc.Name).ActiveView
    clean(view)
    if direction is None:
        view.viewIsometric()
    else:
        view.setCameraOrientation(direction.Q)
    view.setCameraType("Orthographic")
    view.fitAll()
    if zoom != 1.0:
        from pivy import coin  # noqa: F401  (needed before the camera node can be read)
        cam = view.getCameraNode()
        cam.height.setValue(cam.height.getValue() / zoom)
    pump(500)
    return view


def shot(view, rec, width=None, height=None, ms=60):
    """At the window's own proportions, so the framing is what fitAll chose; cropped later."""
    gl = view.graphicsView().viewport()
    view.saveImage(TMP, int(gl.width() * 1.6), int(gl.height() * 1.6), "White")
    rec.add(Image.open(TMP).convert("RGB"), ms)


def overlap(a, pa, b, pb):
    x, y = a.copy(), b.copy()
    x.Placement, y.Placement = pa, pb
    return x.common(y).Volume


def tune(a, place_a, b, place_b, pitch_deg, steps=12):
    """Phase of b (degrees) and the sense of rotation for which the pair meshes without
    overlapping: checked at the start and a third of a tooth later."""
    best = None
    for k in range(steps):
        phase = pitch_deg * k / steps
        v = overlap(a, place_a(0), b, place_b(0, phase, 1))
        if best is None or v < best[0]:
            best = (v, phase)
    phase = best[1]
    signs = []
    for sign in (1, -1):
        signs.append((overlap(a, place_a(0.33), b, place_b(0.33, phase, sign)), sign))
    LOG.append(f"   tuned phase {phase:.2f} deg, overlap {best[0]:.4f}, signs {signs}")
    return phase, min(signs)[1]


def animate(doc, rec, objs, poses, frames, view, **kw):
    """poses(t) -> placements of objs; t runs over [0, 1)."""
    for i in range(frames):
        for o, plc in zip(objs, poses(i / frames)):
            o.Placement = plc
        pump(15)
        shot(view, rec, **kw)


# ------------------------------------------------------------------ motion scenes
def gears():
    """Spur, helical, internal and rack: each pair turning in mesh."""
    from fctoolbox.families.gears import helical_gear, internal_gear, rack_gear, spur_gear
    doc = new("GearsMesh")
    m = 2.0
    p = params("spur_gear", "2")
    rot = App.Rotation
    objs, movers = [], []

    def pair(name, a, b, place_a, place_b, pitch_b, color_b=STEEL):
        phase, sign = tune(a, place_a, b, place_b, pitch_b)
        oa = feature(doc, name + "A", a, GOLD)
        ob = feature(doc, name + "B", b, color_b)
        objs.extend([oa, ob])
        movers.append(lambda t: [place_a(t), place_b(t, phase, sign)])

    # spur 20T / 30T; a tooth pitch of the small gear per unit of t
    za, zb = 20, 30
    a = spur_gear.build(p, None, None, options(spur_gear, teeth=za, bore=10.0))
    b = spur_gear.build(p, None, None, options(spur_gear, teeth=zb, bore=12.0))
    ca = V(0, 0, 0)
    cb = V(m * (za + zb) / 2, 0, 0)
    pair("Spur", a, b,
         lambda t: App.Placement(ca, rot(V(0, 0, 1), 360 / za * t)),
         lambda t, ph, s: App.Placement(cb, rot(V(0, 0, 1), ph - s * 360 / zb * t)), 360 / zb)

    # helical pair, opposite hands
    oa = options(helical_gear, teeth=za, bore=10.0)
    ob = options(helical_gear, teeth=zb, bore=12.0, helixhand="Left hand")
    a = helical_gear.build(p, None, None, oa)
    b = helical_gear.build(p, None, None, ob)
    y = 95
    hcentre = (helical_gear.pitch_diameter(p, oa) + helical_gear.pitch_diameter(p, ob)) / 2
    pair("Helical", a, b,
         lambda t: App.Placement(V(0, y, 0), rot(V(0, 0, 1), 360 / za * t)),
         lambda t, ph, s: App.Placement(V(hcentre, y, 0), rot(V(0, 0, 1), ph - s * 360 / zb * t)), 360 / zb)

    # internal 48T ring with an 18T pinion
    zr, zp = 48, 18
    ring = internal_gear.build(p, None, None, options(internal_gear, teeth=zr))
    pin = spur_gear.build(p, None, None, options(spur_gear, teeth=zp, bore=8.0))
    cr = V(170, 20, 0)
    off = V(m * (zr - zp) / 2, 0, 0)
    pair("Internal", ring, pin,
         lambda t: App.Placement(cr, rot(V(0, 0, 1), 360 / zr * t)),
         lambda t, ph, s: App.Placement(cr + off, rot(V(0, 0, 1), ph + s * 360 / zp * t)), 360 / zp)

    # rack with an 18T pinion on a Y axis
    length = 25 * math.pi * m
    rack = rack_gear.build(p, None, None, options(rack_gear, racklength=length))
    height = 4 * m
    pin = spur_gear.build(p, None, None, options(spur_gear, teeth=zp, bore=8.0))
    r = m * zp / 2
    base = V(-40, 190, 0)
    tip = rot(V(1, 0, 0), -90)  # pinion axis +Z -> +Y
    rcentre = base + V(length / 2, 0, height + r)
    shift = math.pi * m  # one rack pitch per unit of t
    pair("Rack", rack, pin,
         lambda t: App.Placement(base + V(-shift * t, 0, 0), rot()),
         lambda t, ph, s: App.Placement(rcentre, rot(V(0, 1, 0), ph + s * 360 / zp * t).multiply(tip)), 360 / zp)

    for o, plc in zip(objs, [plc for mover in movers for plc in mover(0)]):
        o.Placement = plc
    doc.recompute()
    view = camera(doc, rot(V(0, 0, 1), 20).multiply(rot(V(1, 0, 0), 48)))
    rec = Recorder(760, crop=True)
    frames = 20  # per tooth: the loop runs over whole teeth of the pinions
    for i in range(frames * 2):
        t = i / frames
        places = [plc for mover in movers for plc in mover(t)]
        for o, plc in zip(objs, places):
            o.Placement = plc
        pump(10)
        shot(view, rec, 1100, 760, 50)
    rec.save("gears_meshing.gif")
    App.closeDocument(doc.Name)


def bevel():
    from fctoolbox.families.gears import bevel_gear, bevel_pinion
    doc = new("BevelMesh")
    p = params("bevel_gear", "2")
    m, zg, zp = 2.0, 40, 20
    gear = bevel_gear.build(p, None, None, options(bevel_gear, teeth=zg, mateteeth=zp, bore=12.0))
    pin = bevel_pinion.build(p, None, None, options(bevel_pinion, teeth=zp, mateteeth=zg, bore=8.0))

    def apex(z, mate):
        d = math.atan2(z, mate)
        cone = m * z / 2 / math.sin(d)
        return max(3 * m, 6.0) + cone * math.cos(d)

    A = V(0, 0, apex(zg, zp))
    turn = App.Rotation(V(0, 1, 0), 90)  # pinion axis +Z -> +X: it sits on -X, apex towards +X
    base = A - turn.multVec(V(0, 0, apex(zp, zg)))

    def place_g(t):
        return App.Placement(V(0, 0, 0), App.Rotation(V(0, 0, 1), 360 / zg * t))

    def place_p(t, ph, s):
        return App.Placement(base, turn.multiply(App.Rotation(V(0, 0, 1), ph + s * 360 / zp * t)))

    phase, sign = tune(gear, place_g, pin, place_p, 360 / zp)
    og = feature(doc, "Gear", gear, GOLD)
    op = feature(doc, "Pinion", pin, STEEL)
    og.Placement, op.Placement = place_g(0), place_p(0, phase, sign)
    doc.recompute()
    view = camera(doc, App.Rotation(V(0, 0, 1), 200).multiply(App.Rotation(V(1, 0, 0), 62)))
    rec = Recorder(760, crop=True)
    animate(doc, rec, [og, op], lambda t: [place_g(2 * t), place_p(2 * t, phase, sign)], 60, view,
            width=1000, height=760, ms=50)
    rec.save("bevel_meshing.gif")
    App.closeDocument(doc.Name)


def crown():
    from fctoolbox.families.crown_gear import crown_gear
    from fctoolbox.families.gears import spur_gear
    doc = new("CrownMesh")
    p = {"m": 2.0, "d": 2.0, "add": 1.0, "ded": 1.25, "bl": 0.04, "std": "ISO"}
    zg, zp = 40, 20
    o = options(crown_gear, teeth=zg, pinionteeth=zp, bore=12.0, hubstyle="One side")
    face = feature(doc, "Crown", crown_gear.build(p, None, None, o), GOLD)
    inner, outer = crown_gear.radii(p, o)
    pitch_z = crown_gear.layout(p, o)[2]
    pinion = feature(doc, "Pinion", spur_gear.build(
        p, None, None, options(spur_gear, teeth=zp, facewidth=outer - inner + 2, bore=8.0)), STEEL)
    tip = App.Rotation(V(1, 0, 0), -90)
    direction = tip.multVec(V(1, 0, 0))
    down = math.degrees(math.atan2(direction.x, -direction.z))

    def poses(t):  # the same relation the meshing test checks
        phi = 2 * 360.0 / zp * t
        return [App.Placement(V(0, 0, 0), App.Rotation(V(0, 0, 1), -phi * zp / zg)),
                App.Placement(V(0, inner - 1, pitch_z + 20),
                              App.Rotation(V(0, 1, 0), down - phi).multiply(tip))]

    face.Placement, pinion.Placement = poses(0)
    doc.recompute()
    view = camera(doc, App.Rotation(V(0, 0, 1), 150).multiply(App.Rotation(V(1, 0, 0), 62)))
    rec = Recorder(760, crop=True)
    animate(doc, rec, [face, pinion], poses, 60, view, width=1000, height=720, ms=50)
    rec.save("crown_meshing.gif")
    App.closeDocument(doc.Name)


def _loop_points(z, pitch, spans, u, count):
    """Stations of a chain or belt on two equal wheels (pitch circles at x = -C/2, +C/2): the
    first runs along the top to the right. Returns [(point, outward normal, tangent)] for
    stations at u, u+1, ... (in pitches)."""
    R = pitch / (2 * math.sin(math.pi / z))
    C = spans * pitch
    total = 2 * spans + z
    step = 2 * math.pi / z
    out = []
    for k in range(count):
        s = (u + k) % total
        if s < spans:
            out.append((V(-C / 2 + s * pitch, R, 0), V(0, 1, 0), V(1, 0, 0)))
        elif s < spans + z / 2:
            a = math.pi / 2 - (s - spans) * step
            n = V(math.cos(a), math.sin(a), 0)
            out.append((V(C / 2, 0, 0) + n * R, n, V(n.y, -n.x, 0)))
        elif s < 2 * spans + z / 2:
            d = s - spans - z / 2
            out.append((V(C / 2 - d * pitch, -R, 0), V(0, -1, 0), V(-1, 0, 0)))
        else:
            a = -math.pi / 2 - (s - 2 * spans - z / 2) * step
            n = V(math.cos(a), math.sin(a), 0)
            out.append((V(-C / 2, 0, 0) + n * R, n, V(n.y, -n.x, 0)))
    return out, total, C


def chain():
    """Two roller chain sprockets driven by a chain of rollers and link plates."""
    from fctoolbox.families.sprockets import roller_sprocket
    doc = new("ChainDrive")
    p = params("roller_sprocket", "08B-1", title="Simple ISO 606")
    z, spans = 18, 9
    pitch, T = p["pitch"], p["tooth_w"]
    body = roller_sprocket.build(p, None, None, options(roller_sprocket, teeth=z, bore=15.0))
    stations, total, C = _loop_points(z, pitch, spans, 0, 1)
    left = feature(doc, "Left", body, GOLD)
    right = feature(doc, "Right", body.copy(), GOLD)
    links = feature(doc, "Chain", Part.Shape(), DARK)
    plate_t = 0.12 * pitch
    plate_h = p.get("plate_w") or 0.85 * pitch
    d1 = p["roller"]

    def plate(gap):
        r = plate_h / 2
        w = Part.Wire([Part.makeLine(V(0, -r, 0), V(pitch, -r, 0)),
                       Part.Arc(V(pitch, -r, 0), V(pitch + r, 0, 0), V(pitch, r, 0)).toShape(),
                       Part.makeLine(V(pitch, r, 0), V(0, r, 0)),
                       Part.Arc(V(0, r, 0), V(-r, 0, 0), V(0, -r, 0)).toShape()])
        f = Part.Face(w).extrude(V(0, 0, plate_t))
        lower, upper = f.copy(), f.copy()
        lower.translate(V(0, 0, -gap - plate_t))
        upper.translate(V(0, 0, T + gap))
        return [lower, upper]

    inner_plates = plate(0.3)
    outer_plates = plate(0.3 + plate_t + 0.1)
    roller = Part.makeCylinder(d1 / 2, T + 0.6, V(0, 0, -0.3))
    pin = Part.makeCylinder(0.35 * d1, T + 2 * (0.4 + 2 * plate_t) + 0.4, V(0, 0, -(0.4 + 2 * plate_t) - 0.2))

    def chain_shape(u):
        pts, _, _ = _loop_points(z, pitch, spans, u, total)
        shapes = []
        for k, (q, n, tan) in enumerate(pts):
            nxt = pts[(k + 1) % total][0]
            a = math.degrees(math.atan2(nxt.y - q.y, nxt.x - q.x))
            for s in [roller.copy(), pin.copy()]:
                s.translate(q)
                shapes.append(s)
            for s in (inner_plates if (k + round(u)) % 2 == 0 else outer_plates):
                s = s.copy()
                s.rotate(V(0, 0, 0), V(0, 0, 1), a)
                s.translate(q)
                shapes.append(s)
        return Part.makeCompound(shapes)

    def poses(u):
        turn = 90 - u * 360 / z
        return [App.Placement(V(-C / 2, 0, 0), App.Rotation(V(0, 0, 1), turn)),
                App.Placement(V(C / 2, 0, 0), App.Rotation(V(0, 0, 1), turn))]

    links.Shape = chain_shape(0)
    left.Placement, right.Placement = poses(0)
    doc.recompute()
    view = camera(doc, App.Rotation(V(0, 0, 1), 0).multiply(App.Rotation(V(1, 0, 0), 30)), zoom=1.05)
    rec = Recorder(860, crop=True)
    frames = 40  # two pitches: a whole inner + outer link, so the loop is seamless
    for i in range(frames):
        u = 2.0 * i / frames
        left.Placement, right.Placement = poses(u)
        links.Shape = chain_shape(u)
        pump(10)
        shot(view, rec, 1200, 600, 60)
    rec.save("chain_drive.gif")
    App.closeDocument(doc.Name)


def belt():
    """Two HTD 5M pulleys and a toothed belt."""
    from fctoolbox.families.timing_pulley import timing_pulley
    doc = new("BeltDrive")
    from fctoolbox import db
    p = db.size_params("metric:timing_pulley_htd", "5M")[1]
    z, spans = 24, 10
    pitch = p["pitch"]
    o = options(timing_pulley, teeth=z, bore=12.0, beltwidth=15.0)
    body = timing_pulley.build(p, None, None, o)
    _, total, C = _loop_points(z, pitch, spans, 0, 1)
    left = feature(doc, "Left", body, (0.70, 0.72, 0.76))
    right = feature(doc, "Right", body.copy(), (0.70, 0.72, 0.76))
    band = feature(doc, "Belt", Part.Shape(), (0.15, 0.15, 0.16))
    flange_t = p["flange_t"]
    width = 15.0
    pld = p["offset"] / 2
    back = 1.6  # band thickness outside the tooth roots
    h, w = 0.92 * p["groove_h"], 0.9 * p["groove_w"]
    r = min(w / 2, h)
    tooth_wire = Part.Wire([Part.makeLine(V(-w / 2, 0, 0), V(-w / 2, -(h - r), 0)),
                            Part.Arc(V(-w / 2, -(h - r), 0), V(0, -h, 0), V(w / 2, -(h - r), 0)).toShape(),
                            Part.makeLine(V(w / 2, -(h - r), 0), V(w / 2, 0.05, 0)),
                            Part.makeLine(V(w / 2, 0.05, 0), V(-w / 2, 0.05, 0)),
                            Part.makeLine(V(-w / 2, 0.05, 0), V(-w / 2, 0, 0))])
    tooth = Part.Face(tooth_wire).extrude(V(0, 0, width))

    def belt_shape(u):
        pts, _, _ = _loop_points(z, pitch, spans, u, total * 2)
        halves = []
        for k in range(total * 2):
            pts_k = _loop_points(z, pitch, spans, u + k / 2.0, 1)[0][0]
            halves.append(pts_k)
        shapes = []
        for k in range(total * 2):
            (q0, n0, _), (q1, n1, _) = halves[k], halves[(k + 1) % (total * 2)]
            a0, a1 = q0 - n0 * pld, q1 - n1 * pld
            b0, b1 = a0 + n0 * back, a1 + n1 * back
            face = Part.Face(Part.makePolygon([a0, a1, b1, b0, a0]))
            shapes.append(face.extrude(V(0, 0, width)))
        for k in range(total):
            q, n, tan = halves[2 * k]
            t = tooth.copy()
            # local +Y is outwards, +X along the belt
            ang = math.degrees(math.atan2(n.y, n.x)) - 90
            t.rotate(V(0, 0, 0), V(0, 0, 1), ang)
            t.translate(q - n * pld)
            shapes.append(t)
        c = Part.makeCompound(shapes)
        c.translate(V(0, 0, flange_t + (p["widths"][1][2] - width) / 2))
        return c

    def poses(u):
        turn = 90 - u * 360 / z
        return [App.Placement(V(-C / 2, 0, 0), App.Rotation(V(0, 0, 1), turn)),
                App.Placement(V(C / 2, 0, 0), App.Rotation(V(0, 0, 1), turn))]

    band.Shape = belt_shape(0)
    left.Placement, right.Placement = poses(0)
    doc.recompute()
    view = camera(doc, App.Rotation(V(0, 0, 1), -15).multiply(App.Rotation(V(1, 0, 0), 62)), zoom=1.05)
    rec = Recorder(860, crop=True)
    frames = 30
    for i in range(frames):
        u = 1.0 * i / frames
        left.Placement, right.Placement = poses(u)
        band.Shape = belt_shape(u)
        pump(10)
        shot(view, rec, 1200, 560, 60)
    rec.save("belt_drive.gif")
    App.closeDocument(doc.Name)


def bearing():
    """A ball bearing turning: inner ring, balls at half speed, outer ring still."""
    from fctoolbox import db
    from fctoolbox.feature import make
    doc = new("Bearing")
    pid = next(p for p in db.ported_types() if db.part_type(p)["family"] == "ball_bearing"
               and db.part_type(p)["standard"] == "ISO" and "Radial" in db.part_type(p)["title"])
    size = next(lbl for lbl, _, _ in db.sizes(pid) if "(40x68x15)" in lbl)
    obj = make(pid, size=size, doc=doc)
    doc.recompute()
    shape = obj.Shape
    obj.ViewObject.Visibility = False
    solids = sorted(shape.Solids, key=lambda s: s.BoundBox.XLength)
    outer = max(shape.Solids, key=lambda s: s.BoundBox.XLength)
    inner_ring = sorted([s for s in shape.Solids if s.BoundBox.XLength > 30], key=lambda s: s.BoundBox.XLength)[0]
    balls = [s for s in shape.Solids if s.BoundBox.XLength <= 30]
    cut = Part.makeBox(200, 200, 200, V(-100, -200, -100))  # front half removed to see the balls
    ro = feature(doc, "Outer", outer.cut(cut), STEEL)
    ri = feature(doc, "Inner", inner_ring, STEEL)
    rb = feature(doc, "Balls", Part.makeCompound(balls), DARK)
    # a short shaft with a flat, so its turning can be seen
    shaft = feature(doc, "Shaft", Part.makeCylinder(20, 24, V(0, 0, -4)).cut(Part.makeBox(10, 50, 30, V(14, -25, -5))),
                    (0.80, 0.80, 0.80))
    doc.recompute()
    view = camera(doc, App.Rotation(V(1, 0, 0), 62), zoom=1.1)
    rec = Recorder(560, crop=True)
    n = len(balls) or 1

    def poses(t):
        a = 360.0 / n * t * 2
        return [App.Placement(), App.Placement(V(0, 0, 0), App.Rotation(V(0, 0, 1), a)),
                App.Placement(V(0, 0, 0), App.Rotation(V(0, 0, 1), a * 0.4)),
                App.Placement(V(0, 0, 0), App.Rotation(V(0, 0, 1), a))]

    animate(doc, rec, [ro, ri, rb, shaft], poses, 30, view, ms=60)
    rec.save("bearing.gif")
    App.closeDocument(doc.Name)


# ------------------------------------------------------------------ drag and drop in the window
class Session:
    """An assembly in the real window with the Toolbox open, and real drags into it."""

    def __init__(self, name, shapes):
        import JointObject
        from fctoolbox.gui import browser, drop
        self.browser, self.drop = browser, drop
        Gui.activateWorkbench("AssemblyWorkbench")
        pump(500)
        browser.show()
        self.doc = App.newDocument(name)
        self.asm = self.doc.addObject("Assembly::AssemblyObject", "Assembly")
        self.jg = self.asm.newObject("Assembly::JointGroup", "Joints")
        for label, shape, color in shapes:
            o = self.asm.newObject("Part::Feature", label)
            o.Shape = shape
            o.ViewObject.ShapeAppearance = [App.Material(DiffuseColor=color)]
            g = self.jg.newObject("App::FeaturePython", "Ground" + label)
            JointObject.GroundedJoint(g, o)
            JointObject.ViewProviderGroundedJoint(g.ViewObject)
            g.ViewObject.Visibility = False
        self.doc.recompute()
        Gui.ActiveDocument.setEdit(self.asm)
        pump(400)
        self.view = Gui.ActiveDocument.ActiveView
        clean(self.view)
        self.view.viewIsometric()
        self.view.fitAll()
        pump(500)
        drop.ensure_installed()
        self.gl = self.view.graphicsView().viewport()
        self.dpr = self.gl.devicePixelRatioF()

    def local(self, p3):
        sx, sy = self.view.getPointOnScreen(p3)
        return QtCore.QPointF(sx / self.dpr, (self.gl.height() * self.dpr - sy) / self.dpr)

    def frame(self, rec, at=None, ms=60, window=False):
        if window:
            mw = Gui.getMainWindow()
            img = to_pil(mw.grab().toImage())
            cursor = None
            if at is not None:
                q = self.gl.mapTo(mw, QtCore.QPoint(int(at.x()), int(at.y())))
                cursor = (q.x() * img.width / mw.width(), q.y() * img.height / mw.height())
        else:
            img = to_pil(self.gl.grab().toImage())
            cursor = None if at is None else (at.x() * img.width / self.gl.width(),
                                              at.y() * img.height / self.gl.height())
        rec.add(img, ms, cursor)

    def drag(self, rec, pid, target, start=None, steps=22, window=False, keep_panel=False):
        """Drag from a free spot (or `start`, view pixels) to the 3D point `target`, recording."""
        md = QtCore.QMimeData()
        md.setData(self.browser.MIME, QtCore.QByteArray(pid.encode()))
        end = self.local(target)
        if start is None:
            start = QtCore.QPointF(self.gl.width() * 0.12, self.gl.height() * 0.85)
        path = []
        for i in range(steps + 1):
            f = i / steps
            f = f * f * (3 - 2 * f)  # ease in and out
            path.append(QtCore.QPointF(start.x() + (end.x() - start.x()) * f,
                                       start.y() + (end.y() - start.y()) * f))
        before = {o.Name for o in self.doc.Objects}

        def send(cls, at):
            QtWidgets.QApplication.sendEvent(self.gl, cls(at.toPoint(), QtCore.Qt.CopyAction, md,
                                                          QtCore.Qt.LeftButton, QtCore.Qt.NoModifier))

        send(QtGui.QDragEnterEvent, path[0])
        pump(600)
        for at in path:
            send(QtGui.QDragMoveEvent, at)
            pump(40)
            self.frame(rec, at, 55, window)
        rec.hold(700)
        QtWidgets.QApplication.sendEvent(self.gl, QtGui.QDropEvent(path[-1], QtCore.Qt.CopyAction, md,
                                                                   QtCore.Qt.LeftButton, QtCore.Qt.NoModifier))
        pump(900)
        for o in self.jg.Group:
            o.ViewObject.Visibility = False
        new = [o for o in self.doc.Objects if o.Name not in before and hasattr(o, "PartType")]
        if not keep_panel:
            self.accept()
        pump(300)
        self.frame(rec, None, 900, window)
        return new[0] if new else None

    def accept(self):
        from fctoolbox.gui import taskpanel
        if Gui.Control.activeDialog():
            taskpanel.LAST.accept()
            pump(300)
        for o in self.jg.Group:
            o.ViewObject.Visibility = False

    def close(self):
        self.accept()
        App.closeDocument(self.doc.Name)


def type_of(family, standard="ISO", title=""):
    from fctoolbox import db
    return next(p for p in db.ported_types() if db.part_type(p)["family"] == family
                and db.part_type(p)["standard"] == standard and title in db.part_type(p)["title"])


PLATE = (0.68, 0.71, 0.75)
c45 = 0.7071


def place_screws():
    """Socket head screws into a plain and a counterbored hole: sized by the thread."""
    plate = Part.makeBox(80, 40, 12, V(-20, -20, 0))
    plate = plate.cut(Part.makeCylinder(3.3, 14, V(0, 0, -1)))
    plate = plate.cut(Part.makeCylinder(4.5, 14, V(40, 0, -1))).cut(Part.makeCylinder(7.5, 8.6, V(40, 0, 3.4)))
    s = Session("Screws", [("Plate", plate, PLATE)])
    rec = Recorder(720)
    s.frame(rec, None, 600)
    s.drag(rec, type_of("socket_head_cap_screw", "ISO", "4762"), V(3.3 * c45, -3.3 * c45, 12))
    s.drag(rec, type_of("socket_head_cap_screw", "ISO", "4762"), V(40 + 4.5 * c45, -4.5 * c45, 3.4))
    rec.hold(1200)
    rec.save("place_screws.gif")
    s.close()


def place_bolted_joint():
    """Washer, hex bolt, then from below a washer and a nut: the bolt grows to fit."""
    def plate(z):
        return Part.makeBox(50, 40, 6, V(-25, -20, z)).cut(Part.makeCylinder(4.5, 8, V(0, 0, z - 1)))
    s = Session("Bolted", [("Lower", plate(0), PLATE), ("Upper", plate(6), (0.60, 0.66, 0.72))])
    rec = Recorder(720)
    s.frame(rec, None, 600)
    w = s.drag(rec, type_of("plain_washer", "ISO", "7089"), V(4.5 * c45, -4.5 * c45, 12))
    h = w.Proxy.params(w)[1]["h"] if w else 1.6
    bolt = s.drag(rec, type_of("hex_bolt", "ISO", "4017"), V(0, -7, 12 + h))
    L = float(bolt.Length) if bolt else 20
    s.view.setCameraOrientation(App.Rotation(V(1, 0, 0), 135).Q)
    pump(300)
    s.view.fitAll()
    pump(500)
    s.frame(rec, None, 700)
    w2 = s.drag(rec, type_of("plain_washer", "ISO", "7089"), V(0, 0, 12 + h - L))
    h2 = w2.Proxy.params(w2)[1]["h"] if w2 else 1.6
    s.drag(rec, type_of("hex_nut", "ISO", "4032"), V(0, -6.5, -h2))
    s.view.viewIsometric()
    s.view.fitAll()
    pump(500)
    s.frame(rec, None, 1500)
    rec.save("place_bolted_joint.gif")
    s.close()


def place_bearings():
    """A bearing onto a shaft against its shoulder, another into a housing bore."""
    shaft = Part.makeCylinder(27, 8).fuse(Part.makeCylinder(20, 40, V(0, 0, 8))).removeSplitter()
    house = Part.makeBox(90, 90, 22, V(-45, -45, 0)).cut(Part.makeCylinder(34, 17, V(0, 0, 7))) \
        .cut(Part.makeCylinder(25, 24, V(0, 0, -1)))
    house.translate(V(110, 0, 0))
    s = Session("Bearings", [("Shaft", shaft, PLATE), ("Housing", house, PLATE)])
    rec = Recorder(720)
    s.frame(rec, None, 600)
    pid = type_of("ball_bearing", "ISO", "Radial")
    s.drag(rec, pid, V(20 * c45, -20 * c45, 8))
    s.drag(rec, pid, V(110 + 34 * c45, -34 * c45, 7))
    rec.hold(1200)
    rec.save("place_bearings.gif")
    s.close()


def place_drives():
    """Gear, sprocket and timing pulley each dropped on a shaft: bore matched, seated."""
    def shaft(x):
        return Part.makeCylinder(12, 5, V(x, 0, 0)).fuse(Part.makeCylinder(8, 45, V(x, 0, 5))).removeSplitter()
    s = Session("Drives", [("ShaftA", shaft(0), PLATE), ("ShaftB", shaft(75), PLATE), ("ShaftC", shaft(150), PLATE)])
    rec = Recorder(720)
    s.frame(rec, None, 600)
    s.drag(rec, type_of("spur_gear"), V(8 * c45, -8 * c45, 5))
    s.drag(rec, type_of("roller_sprocket", "ISO", "Simple ISO 606"), V(75 + 8 * c45, -8 * c45, 5))
    s.drag(rec, "metric:timing_pulley_gt2", V(150 + 8 * c45, -8 * c45, 5))
    s.view.fitAll()
    pump(400)
    s.frame(rec, None, 1500)
    rec.save("place_drives.gif")
    s.close()


def workflow():
    """The whole window: search the library, drag a screw in, change its size in the panel."""
    mw = Gui.getMainWindow()
    mw.showNormal()
    mw.resize(1360, 820)
    pump(600)
    plate = Part.makeBox(80, 50, 10).cut(Part.makeCylinder(4.5, 12, V(25, 25, -1))) \
        .cut(Part.makeCylinder(4.5, 12, V(55, 25, -1)))
    s = Session("Workflow", [("Plate", plate, PLATE)])
    pump(500)
    rec = Recorder(1000)
    box = s.browser._panel.search if hasattr(s.browser, "_panel") else None
    if box is None:
        box = next((w for w in mw.findChildren(QtWidgets.QLineEdit)
                    if "4762" in (w.placeholderText() or "")), None)
    s.frame(rec, None, 700, window=True)
    if box is not None:
        for ch in "4762":
            box.setText(box.text() + ch)
            pump(250)
            s.frame(rec, None, 220, window=True)
        rec.hold(600)
    pid = type_of("socket_head_cap_screw", "ISO", "4762")
    obj = s.drag(rec, pid, V(25 + 4.5 * c45, 25 - 4.5 * c45, 10), window=True, keep_panel=True)
    from fctoolbox.gui import taskpanel
    panel = taskpanel.LAST
    if obj is not None and panel is not None:
        for size in ("M10", "M6", "M8"):
            panel.size.setCurrentText(size)
            pump(700)
            s.frame(rec, None, 900, window=True)
        lengths = [panel.length.itemText(i) for i in range(panel.length.count())]
        for L in ("40", "25"):
            if L in lengths:
                panel.length.setCurrentText(L)
                pump(700)
                s.frame(rec, None, 900, window=True)
    s.accept()
    s.frame(rec, None, 1500, window=True)
    if box is not None:
        box.setText("")
    rec.save("workflow.gif")
    s.close()


def edit_gear():
    """Changing a placed gear in the panel: teeth, hub, keyway; it stays on its shaft."""
    mw = Gui.getMainWindow()
    shaft = Part.makeCylinder(12, 5).fuse(Part.makeCylinder(8, 45, V(0, 0, 5))).removeSplitter()
    s = Session("EditGear", [("Shaft", shaft, PLATE)])
    rec = Recorder(1000)
    s.drag(rec, type_of("spur_gear"), V(8 * c45, -8 * c45, 5), window=True, keep_panel=True, steps=14)
    from fctoolbox.gui import taskpanel
    p = taskpanel.LAST
    if p is not None:
        for name, value in (("Teeth", 30), ("Teeth", 40), ("HubStyle", "One side"), ("Keyway", "One"),
                            ("Teeth", 24), ("FaceWidth", 24.0)):
            w = p.options[name]
            if isinstance(w, (QtWidgets.QSpinBox, QtWidgets.QDoubleSpinBox)):
                w.setValue(value)
            else:
                w.setCurrentText(value)
            pump(900)
            s.view.fitAll()
            pump(200)
            s.frame(rec, None, 900, window=True)
    s.accept()
    s.frame(rec, None, 1500, window=True)
    rec.save("edit_gear.gif")
    s.close()


ALL = [gears, bevel, crown, chain, belt, bearing, place_screws, place_bolted_joint, place_bearings,
       place_drives, workflow, edit_gear]


def run():
    os.makedirs(OUT, exist_ok=True)
    wanted = [w for w in os.environ.get("FCTB_GIFS", "").split(",") if w]
    mw = Gui.getMainWindow()
    mw.showNormal()
    mw.resize(1360, 820)
    pump(500)
    for step in ALL:
        if wanted and step.__name__ not in wanted:
            continue
        try:
            step()
            LOG.append(f"ok {step.__name__}")
        except Exception:
            LOG.append(f"FAILED {step.__name__}\n{traceback.format_exc()}")
        for d in list(App.listDocuments()):
            App.closeDocument(d)
        with open(os.path.join(os.environ.get("FCTB_OUT", OUT), "make_gifs.log"), "w") as f:
            f.write("\n".join(LOG) + "\n")
    QtCore.QTimer.singleShot(300, Gui.getMainWindow().close)


QtCore.QTimer.singleShot(2000, run)
