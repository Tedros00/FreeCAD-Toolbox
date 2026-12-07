"""GUI test for sprockets: real Qt drag events, preview, drop, panel fields.
Run: freecad.exe tools/test_gui_sprockets.py   (env FCTB_OUT = output folder for log and screenshots)"""
import os
import traceback

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtGui, QtWidgets

OUT = os.environ.get("FCTB_OUT", os.environ.get("TEMP", "."))
LOG = os.path.join(OUT, "gui_sprockets.log")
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
    doc = App.newDocument("GearsGui")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")

    def part(name, shape):
        o = asm.newObject("Part::Feature", name)
        o.Shape = shape
        g = jg.newObject("App::FeaturePython", "Ground" + name)
        JointObject.GroundedJoint(g, o)
        JointObject.ViewProviderGroundedJoint(g.ViewObject)
        return o

    def shaft(x):
        return Part.makeCylinder(10, 5, V(x, 0, 0)).fuse(Part.makeCylinder(8, 40, V(x, 0, 5))).removeSplitter()

    part("ShaftA", shaft(0))
    part("ShaftB", shaft(60))
    part("House", Part.makeBox(180, 180, 10, V(130, -90, 0)).cut(Part.makeCylinder(75, 12, V(220, 0, -1))))
    doc.recompute()
    Gui.ActiveDocument.setEdit(asm)
    pump(500)
    view = Gui.ActiveDocument.ActiveView
    view.viewIsometric()
    view.fitAll()
    pump(700)
    drop.ensure_installed()
    gl = view.graphicsView().viewport()
    dpr = gl.devicePixelRatioF()

    def local(p3):
        sx, sy = view.getPointOnScreen(p3)
        return QtCore.QPoint(int(round(sx / dpr)), int(round((gl.height() * dpr - sy) / dpr)))

    def drag_and_drop(pid, p3, shot, text, expect):
        md = QtCore.QMimeData()
        md.setData(browser.MIME, QtCore.QByteArray(pid.encode()))
        at = local(p3)
        for cls in (QtGui.QDragEnterEvent, QtGui.QDragMoveEvent):
            QtWidgets.QApplication.sendEvent(gl, cls(at, QtCore.Qt.CopyAction, md, QtCore.Qt.LeftButton,
                                                     QtCore.Qt.NoModifier))
            pump(300)
        pv = drop.drop_filter().preview
        st = pv.state if pv else None
        log("   preview:", st and (st["kind"], st["size"], st["placement"].Base))
        check(bool(st) and st["kind"] == "hole" and expect(st), f"{shot}: preview snaps, {text}")
        pump(300)
        gl.grab().save(os.path.join(OUT, shot + ".png"))
        before = [o.Name for o in doc.Objects if hasattr(o, "PartType")]
        QtWidgets.QApplication.sendEvent(gl, QtGui.QDropEvent(QtCore.QPointF(at), QtCore.Qt.CopyAction, md,
                                                              QtCore.Qt.LeftButton, QtCore.Qt.NoModifier))
        pump(1200)
        new = [o for o in doc.Objects if hasattr(o, "PartType") and o.Name not in before]
        check(len(new) == 1 and bool(Gui.Control.activeDialog()), f"{shot}: drop inserted one part, panel open")
        return new[0] if new else None

    def type_of(family):
        return [p for p in db.ported_types()
                if db.part_type(p)["family"] == family and db.part_type(p)["standard"] == "ISO"][0]

    def close_panel():
        if Gui.Control.activeDialog():
            taskpanel.LAST.accept()
            pump(300)

    c = 0.7071
    iso = db.find_type("ISO", "Simple ISO 606")
    s1 = drag_and_drop(iso, V(8.35 * c, -8.35 * c, 5), "sprocket_drag", "on the 16 mm shaft",
                       lambda s: s["size"] == "08B-1" and abs(s["placement"].Base.z - 5) < 1e-3)
    if s1:
        check(abs(s1.Bore - 16) < 1e-6, f"bore matched ({s1.Bore})")
        p = taskpanel.LAST
        p.options["Teeth"].setValue(20)
        pump(500)
        p.options["HubStyle"].setCurrentText("One side")
        pump(600)
        p.options["Keyway"].setCurrentText("One")
        pump(600)
        check(s1.Teeth == 20 and s1.HubStyle == "One side" and s1.Shape.isValid(), f"panel edits ({s1.Label})")
        check((s1.getGlobalPlacement().Base - V(0, 0, 5)).Length < 1e-3, "sprocket stays seated")
    close_panel()
    triple = db.find_type("ISO", "Triplex ISO 606")
    drag_and_drop(triple, V(60 + 8.35 * c, -8.35 * c, 5), "triplex_drag", "triplex on the second shaft",
                  lambda s: s["size"] == "08B-3")
    close_panel()
    view.fitAll()
    pump(900)
    for o in doc.Objects:
        if o.Name == "House":
            o.ViewObject.Visibility = False
    view.fitAll()
    pump(900)
    gl.grab().save(os.path.join(OUT, "sprockets_placed.png"))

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
