"""Render the README pictures from real FCToolbox parts.

Run with the FreeCAD GUI from the repository folder:  freecad tools/make_pictures.py
Writes docs/images/*.png and closes FreeCAD.
"""
import math
import os
import traceback

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtGui, QtWidgets

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "images")
V = App.Vector


def pump(ms=400):
    t = QtCore.QElapsedTimer()
    t.start()
    while t.elapsed() < ms:
        QtWidgets.QApplication.processEvents()


def pid(family, standard="ISO", title=""):
    from fctoolbox import db
    for p in db.ported_types():
        t = db.part_type(p)
        if t["family"] == family and t["standard"] == standard and title in t["title"]:
            return p
    raise ValueError(f"no {family} in {standard}")


def part(doc, family, size, at, length=None, standard="ISO", title="", **fields):
    from fctoolbox.feature import make
    o = make(pid(family, standard, title), size=size, length=length, doc=doc)
    for name, value in fields.items():
        setattr(o, name, value)
    o.Placement.Base = at
    doc.recompute()
    return o


def sized(family, standard, contains, title=""):
    from fctoolbox import db
    return next(lbl for lbl, _, _ in db.sizes(pid(family, standard, title)) if contains in lbl)


def grab(doc, name, width=1400, height=900, direction=None):
    view = Gui.getDocument(doc.Name).ActiveView
    if direction is None:
        view.viewIsometric()
    else:
        view.setCameraOrientation(direction.Q)
    view.setCameraType("Orthographic")
    view.fitAll()
    pump(900)
    view.saveImage(os.path.join(OUT, name), width, height, "White")


def new(name):
    doc = App.newDocument(name)
    pump(300)
    return doc


def gallery():
    doc = new("Gallery")
    part(doc, "socket_head_cap_screw", "M8", V(0, 0, 25), 25)
    part(doc, "hex_bolt", "M8", V(26, 0, 25), 25, title="4017")
    part(doc, "hex_nut", "M8", V(52, 0, 6), title="4032")
    part(doc, "plain_washer", sized("plain_washer", "ISO", "8 (", "7089"), V(76, 0, 6), title="7089")
    part(doc, "spring_washer", sized("spring_washer", "DIN", "9.3 ("), V(96, 0, 6), standard="DIN")
    part(doc, "ball_bearing", sized("ball_bearing", "ISO", "(20x42x12)", "Radial"), V(0, 55, 0), title="Radial")
    part(doc, "tapered_roller_bearing", sized("tapered_roller_bearing", "ISO", "(20x"), V(58, 55, 0))
    part(doc, "thrust_ball_bearing", sized("thrust_ball_bearing", "ISO", "(20x"), V(114, 55, 0))
    part(doc, "spur_gear", "2", V(10, 120, 0), Bore=10.0, HubStyle="One side", Keyway="One")
    part(doc, "roller_sprocket", "08B-1", V(85, 125, 0), title="Simple ISO 606", Bore=12.0, HubStyle="One side")
    grab(doc, "gallery.png", 1600, 1000)
    App.closeDocument(doc.Name)


def gears():
    doc = new("Gears")
    part(doc, "spur_gear", "2", V(0, 0, 0), Bore=10.0)
    part(doc, "helical_gear", "2", V(75, 0, 0), Bore=12.0)
    part(doc, "bevel_gear", "2", V(165, 0, 0), Bore=14.0)
    part(doc, "internal_gear", "2", V(20, 125, 0), Teeth=48)
    r = part(doc, "rack_gear", "2", V(90, 118, 0))
    grab(doc, "gears.png", 1600, 900)
    App.closeDocument(doc.Name)


def crown():
    from fctoolbox.families.crown_gear import crown_gear
    from fctoolbox.families.gears import spur_gear
    doc = new("Crown")
    p = {"m": 2.0, "d": 2.0, "add": 1.0, "ded": 1.25, "bl": 0.04, "std": "ISO"}

    def opts(fam, **over):
        o = {n.lower(): (c[0] if k == "enum" else d) for n, k, d, c, _ in fam.FIELDS}
        o.update(over)
        return o

    o = opts(crown_gear, teeth=40, pinionteeth=20, bore=12.0, hubstyle="One side")
    face = doc.addObject("Part::Feature", "Crown")
    face.Shape = crown_gear.build(p, None, None, o)
    inner, outer = crown_gear.radii(p, o)
    pitch_z = crown_gear.layout(p, o)[2]
    pinion = doc.addObject("Part::Feature", "Pinion")
    pinion.Shape = spur_gear.build(p, None, None, opts(spur_gear, teeth=20, facewidth=outer - inner + 2, bore=8.0))
    tip = App.Rotation(V(1, 0, 0), -90)
    direction = tip.multVec(V(1, 0, 0))
    down = math.degrees(math.atan2(direction.x, -direction.z))
    pinion.Placement = App.Placement(V(0, inner - 1, pitch_z + 20), App.Rotation(V(0, 1, 0), down).multiply(tip))
    for obj, color in ((face, (0.62, 0.55, 0.36)), (pinion, (0.50, 0.56, 0.66))):
        obj.ViewObject.ShapeAppearance = [App.Material(DiffuseColor=color)]
    doc.recompute()
    grab(doc, "crown_gear.png", 1400, 950, App.Rotation(V(0, 0, 1), 150).multiply(App.Rotation(V(1, 0, 0), 66)))
    App.closeDocument(doc.Name)


def sprockets():
    doc = new("Sprockets")
    part(doc, "roller_sprocket", "08B-1", V(0, 0, 0), title="Simple ISO 606", Bore=14.0, HubStyle="One side",
         Keyway="One")
    part(doc, "roller_sprocket", "08B-3", V(100, 0, 0), title="Triplex ISO 606", Bore=14.0)
    part(doc, "silent_sprocket", sized("silent_sprocket", "ANSI Inch", "SC40", "Larger"), V(205, 0, 0),
         standard="ANSI Inch", title="Larger", Bore=19.05)
    grab(doc, "sprockets.png", 1600, 800)
    App.closeDocument(doc.Name)


def pulleys():
    doc = new("Pulleys")
    kind = dict(standard="ANSI Inch")
    part(doc, "timing_pulley", "XL", V(0, 0, 0), Teeth=18, Bore=9.525, HubStyle="One side", **kind)
    part(doc, "timing_pulley", "L", V(75, 0, 0), Teeth=20, Bore=15.875, Keyway="One", BeltWidth=25.4, **kind)
    part(doc, "timing_pulley", "H", V(205, 0, 0), Teeth=24, Bore=19.05, Keyway="One", HubStyle="One side",
         PulleyStyle="Unflanged", **kind)
    metric = dict(standard="Metric Belts")
    part(doc, "timing_pulley", "2mm", V(0, 95, 0), Teeth=20, Bore=5.0, HubStyle="One side", title="GT2", **metric)
    part(doc, "timing_pulley", "5M", V(75, 95, 0), Teeth=30, Bore=12.0, Keyway="One", title="HTD", **metric)
    part(doc, "timing_pulley", "8M", V(215, 150, 0), Teeth=32, Bore=20.0, Keyway="One", BeltWidth=30.0,
         PulleyStyle="Unflanged", title="HTD", **metric)
    grab(doc, "pulleys.png", 1600, 900)
    App.closeDocument(doc.Name)


def bolted_section():
    doc = new("Section")
    lower = Part.makeBox(50, 40, 8, V(-25, -20, 0)).cut(Part.makeCylinder(4.5, 10, V(0, 0, -1)))
    upper = Part.makeBox(50, 40, 8, V(-25, -20, 8)).cut(Part.makeCylinder(4.5, 10, V(0, 0, 7)))
    half = Part.makeBox(200, 100, 200, V(-100, -100, -100))
    shaded = []
    for name, shape, color in (("Lower", lower, (0.72, 0.76, 0.80)), ("Upper", upper, (0.60, 0.66, 0.72))):
        o = doc.addObject("Part::Feature", name)
        o.Shape = shape.cut(half)
        o.ViewObject.ShapeAppearance = [App.Material(DiffuseColor=color)]
        shaded.append(o)
    bolt = part(doc, "hex_bolt", "M8", V(0, 0, 17.6), 30, title="4017")
    w1 = part(doc, "plain_washer", sized("plain_washer", "ISO", "8 (", "7089"), V(0, 0, 16), title="7089")
    w2 = part(doc, "plain_washer", w1.Size, V(0, 0, -1.6), title="7089")
    nut = part(doc, "hex_nut", "M8", V(0, 0, -1.6), title="4032")
    nut.Placement = App.Placement(V(0, 0, -1.6), App.Rotation(V(1, 0, 0), 180))
    for obj in (w1, w2, nut):
        cut = doc.addObject("Part::Feature", obj.Name + "Cut")
        cut.Shape = obj.Shape.cut(half)
        cut.ViewObject.ShapeAppearance = obj.ViewObject.ShapeAppearance
        obj.ViewObject.Visibility = False
    doc.recompute()
    grab(doc, "bolted_joint.png", 1200, 900, App.Rotation(V(0, 0, 1), 18).multiply(App.Rotation(V(1, 0, 0), 80)))
    App.closeDocument(doc.Name)


def preview_and_window():
    """The live drag preview and the whole window, exactly as seen while working."""
    import JointObject
    from fctoolbox import db
    from fctoolbox.gui import browser, drop, taskpanel

    Gui.activateWorkbench("AssemblyWorkbench")
    pump(800)
    browser.show()
    doc = new("Assembly_demo")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")
    plate = asm.newObject("Part::Feature", "Plate")
    shape = Part.makeBox(80, 50, 10)
    for x in (18, 40, 62):
        shape = shape.cut(Part.makeCylinder(3.3, 12, V(x, 25, -1)))
    plate.Shape = shape
    ground = jg.newObject("App::FeaturePython", "GroundedJoint")
    JointObject.GroundedJoint(ground, plate)
    JointObject.ViewProviderGroundedJoint(ground.ViewObject)
    ground.ViewObject.Visibility = False
    doc.recompute()
    Gui.ActiveDocument.setEdit(asm)
    pump(600)
    view = Gui.ActiveDocument.ActiveView
    view.viewIsometric()
    view.fitAll()
    pump(600)
    drop.ensure_installed()
    gl = view.graphicsView().viewport()
    dpr = gl.devicePixelRatioF()
    iso = db.find_type("ISO", "4762")

    def local(p3):
        sx, sy = view.getPointOnScreen(p3)
        return QtCore.QPoint(int(round(sx / dpr)), int(round((gl.height() * dpr - sy) / dpr)))

    md = QtCore.QMimeData()
    md.setData(browser.MIME, QtCore.QByteArray(iso.encode()))
    at = local(V(40 + 3.3 * 0.7071, 25 - 3.3 * 0.7071, 10))
    for cls in (QtGui.QDragEnterEvent, QtGui.QDragMoveEvent):
        QtWidgets.QApplication.sendEvent(gl, cls(at, QtCore.Qt.CopyAction, md, QtCore.Qt.LeftButton,
                                                 QtCore.Qt.NoModifier))
        pump(300)
    gl.grab().save(os.path.join(OUT, "drag_preview.png"))
    QtWidgets.QApplication.sendEvent(gl, QtGui.QDropEvent(QtCore.QPointF(at), QtCore.Qt.CopyAction, md,
                                                          QtCore.Qt.LeftButton, QtCore.Qt.NoModifier))
    pump(1200)
    for o in jg.Group:
        o.ViewObject.Visibility = False
    pump(600)
    Gui.getMainWindow().grab().scaledToWidth(1600, QtCore.Qt.SmoothTransformation).save(
        os.path.join(OUT, "window.png"))
    if Gui.Control.activeDialog():
        taskpanel.LAST.accept()
    App.closeDocument(doc.Name)


def run():
    os.makedirs(OUT, exist_ok=True)
    log = []
    for step in (preview_and_window, gallery, gears, crown, sprockets, pulleys, bolted_section):
        try:
            step()
            log.append(f"ok {step.__name__}")
        except Exception:
            log.append(f"FAILED {step.__name__}\n{traceback.format_exc()}")
        for d in list(App.listDocuments()):
            App.closeDocument(d)
    with open(os.path.join(os.environ.get("FCTB_OUT", OUT), "make_pictures.log"), "w") as f:
        f.write("\n".join(log) + "\n")
    QtCore.QTimer.singleShot(300, Gui.getMainWindow().close)


QtCore.QTimer.singleShot(2000, run)
