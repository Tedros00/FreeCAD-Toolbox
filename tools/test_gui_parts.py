"""GUI test for bearings and washers: real Qt drag events, preview, drop, panel.
Run: freecad.exe tools/test_gui_parts.py   (env FCTB_OUT = output folder for log and screenshots)"""
import os
import traceback

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtGui, QtWidgets

OUT = os.environ.get("FCTB_OUT", os.environ.get("TEMP", "."))
LOG = os.path.join(OUT, "gui_parts.log")
lines, fails = [], []
V = App.Vector


def log(*a):
    lines.append(" ".join(str(x) for x in a))
    with open(LOG, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def check(c, m):
    log(("PASS " if c else "FAIL ") + m)
    if not c:
        fails.append(m)


def pump(ms=300):
    t = QtCore.QElapsedTimer()
    t.start()
    while t.elapsed() < ms:
        QtWidgets.QApplication.processEvents()


def _run():
    import JointObject
    from fctoolbox import db
    from fctoolbox.gui import browser, drop, taskpanel

    Gui.activateWorkbench("AssemblyWorkbench")
    pump(800)
    browser.show()
    doc = App.newDocument("Parts")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")

    def part(name, shape, x):
        o = asm.newObject("Part::Feature", name)
        o.Shape = shape
        o.Placement = App.Placement(V(x, 0, 0), App.Rotation())
        g = jg.newObject("App::FeaturePython", "Ground" + name)
        JointObject.GroundedJoint(g, o)
        JointObject.ViewProviderGroundedJoint(g.ViewObject)
        return o

    shaft = part("Shaft", Part.makeCylinder(27, 8).fuse(Part.makeCylinder(20, 40, V(0, 0, 8))).removeSplitter(), 0)
    house = part("Housing", Part.makeBox(90, 90, 22, V(-45, -45, 0))
                 .cut(Part.makeCylinder(34, 17, V(0, 0, 7))).cut(Part.makeCylinder(25, 24, V(0, 0, -1))), 110)
    plate = part("Plate", Part.makeBox(50, 40, 10, V(-15, -20, 0)).cut(Part.makeCylinder(3.3, 12, V(20, 0, -1))), 190)
    doc.recompute()
    Gui.ActiveDocument.setEdit(asm)
    pump(500)
    view = Gui.ActiveDocument.ActiveView
    view.viewIsometric()
    view.fitAll()
    pump(600)
    drop.ensure_installed()
    gl = view.graphicsView().viewport()
    dpr = gl.devicePixelRatioF()

    def local(p3):
        sx, sy = view.getPointOnScreen(p3)
        return QtCore.QPoint(int(round(sx / dpr)), int(round((gl.height() * dpr - sy) / dpr)))

    def drag_and_drop(pid, p3, shot, expect_text, expect):
        md = QtCore.QMimeData()
        md.setData(browser.MIME, QtCore.QByteArray(pid.encode()))
        at = local(p3)
        for cls in (QtGui.QDragEnterEvent, QtGui.QDragMoveEvent):
            QtWidgets.QApplication.sendEvent(gl, cls(at, QtCore.Qt.CopyAction, md, QtCore.Qt.LeftButton,
                                                     QtCore.Qt.NoModifier))
            pump(200)
        pv = drop.drop_filter().preview
        st = pv.state if pv else None
        log("   preview:", st and (st["kind"], st["size"], st["length"], st["placement"].Base))
        check(bool(st) and st["kind"] == "hole" and expect(st), f"{shot}: preview snaps, {expect_text}")
        pump(300)
        gl.grab().save(os.path.join(OUT, shot + ".png"))
        before = [o.Name for o in doc.Objects if hasattr(o, "PartType")]
        QtWidgets.QApplication.sendEvent(gl, QtGui.QDropEvent(QtCore.QPointF(at), QtCore.Qt.CopyAction, md,
                                                              QtCore.Qt.LeftButton, QtCore.Qt.NoModifier))
        pump(900)
        new = [o for o in doc.Objects if hasattr(o, "PartType") and o.Name not in before]
        check(len(new) == 1, f"{shot}: drop inserted one part")
        if not new:
            return None
        if st:
            check(new[0].Size == st["size"] and (new[0].getGlobalPlacement().Base - st["placement"].Base).Length < 1e-3,
                  f"{shot}: inserted as previewed ({new[0].Label})")
        check(bool(Gui.Control.activeDialog()), f"{shot}: Toolbox panel open")
        return new[0]

    def close_panel():
        if Gui.Control.activeDialog():
            taskpanel.LAST.accept()
            pump(300)

    bearing = db.find_type("ISO", "Radial Ball Bearing")
    washer = db.find_type("ISO", "7089")
    screw = db.find_type("ISO", "4762")
    c = 0.7071

    def state(obj, step):
        gp = obj.getGlobalPlacement()
        axis = gp.Rotation.multVec(V(0, 0, 1))
        j = [o for o in jg.Group if getattr(o, "Reference2", None) and obj.Name in str(o.Reference2[0].Name) + str(o.Reference2[1])]
        log("   STATE", step, "base", tuple(round(x, 3) for x in gp.Base), "axis", tuple(round(x, 3) for x in axis),
            "mate", obj.MateEdge, "joint", [(o.Reference1[1], o.Reference2[0].Name, o.Reference2[1]) for o in j])
        check((gp.Base - V(0, 0, 8)).Length < 1e-3 and (axis - V(0, 0, 1)).Length < 1e-3, f"shaft bearing stays put: {step}")

    b1 = drag_and_drop(bearing, V(20 * c, -20 * c, 8), "bearing_shaft", "40 bore",
                       lambda s: "(40x68x15)" in s["size"])
    if b1:
        state(b1, "inserted")
        panel = taskpanel.LAST
        other = [lbl for lbl, _, p in db.sizes(bearing) if abs(p["d"] - 40) < 1e-6 and "(40x80x" in lbl][0]
        panel.size.setCurrentText(other)
        pump(400)
        check(b1.Size == other, f"panel changes the bearing size ({b1.Size})")
        state(b1, "resized")
        panel.size.setCurrentText([lbl for lbl, _, p in db.sizes(bearing) if "(40x68x15)" in lbl][0])
        pump(300)
        state(b1, "size back")
        panel.options["Display"].setCurrentText("Simplified")
        pump(300)
        state(b1, "simplified")
        check(len(b1.Shape.Solids) == 1, "panel switches to simplified display")
        panel.options["Display"].setCurrentText("Detailed")
        pump(300)
        state(b1, "detailed")
    close_panel()
    drag_and_drop(bearing, V(110 + 34 * c, -34 * c, 22), "bearing_housing", "68 outer diameter",
                  lambda s: "(40x68x15)" in s["size"] and abs(s["placement"].Base.z - 7) < 1e-3)
    close_panel()
    w = drag_and_drop(washer, V(210 + 3.3 * c, -3.3 * c, 10), "washer_hole", "M6 washer",
                      lambda s: s["size"].startswith("6 "))
    close_panel()
    if w:
        h = w.Proxy.params(w)[1]["h"]
        s = drag_and_drop(screw, V(210 + 4.5, 0, 10 + h), "screw_on_washer", "M6 seated on the washer",
                          lambda st: st["size"] == "M6" and abs(st["placement"].Base.z - (10 + h)) < 1e-3)
        close_panel()
        if s:
            check(float(s.Length) >= 10 + h, f"screw length includes the washer ({s.Length})")

    if b1:
        state(b1, "at end")
    view.fitAll()
    pump(800)
    gl.grab().save(os.path.join(OUT, "parts_placed.png"))


def run():
    try:
        _run()
    except Exception:
        check(False, "exception:\n" + traceback.format_exc())
    log(f"RESULT: {len(fails)} failures")
    for d in list(App.listDocuments()):
        App.closeDocument(d)
    QtCore.QTimer.singleShot(300, Gui.getMainWindow().close)


QtCore.QTimer.singleShot(2000, run)
