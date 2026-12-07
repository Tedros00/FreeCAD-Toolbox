"""GUI test for hex bolts and nuts: real Qt drag events, preview, drop.
Run: freecad.exe tools/test_gui_bolts.py   (env FCTB_OUT = output folder for log and screenshots)"""
import os
import traceback

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtGui, QtWidgets

OUT = os.environ.get("FCTB_OUT", os.environ.get("TEMP", "."))
LOG = os.path.join(OUT, "gui_bolts.log")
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
    doc = App.newDocument("Bolts")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")

    def plate(name, z, height):
        o = asm.newObject("Part::Feature", name)
        o.Shape = Part.makeBox(50, 40, height, V(-15, -20, z)).cut(Part.makeCylinder(4.5, height + 2, V(15, 0, z - 1)))
        g = jg.newObject("App::FeaturePython", "Ground" + name)
        JointObject.GroundedJoint(g, o)
        JointObject.ViewProviderGroundedJoint(g.ViewObject)
        return o

    plate("Lower", 0, 6)
    plate("Upper", 6, 6)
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

    def drag_and_drop(pid, p3, shot, text, expect):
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
        check(bool(st) and st["kind"] == "hole" and expect(st), f"{shot}: preview snaps, {text}")
        pump(300)
        gl.grab().save(os.path.join(OUT, shot + ".png"))
        before = [o.Name for o in doc.Objects if hasattr(o, "PartType")]
        QtWidgets.QApplication.sendEvent(gl, QtGui.QDropEvent(QtCore.QPointF(at), QtCore.Qt.CopyAction, md,
                                                              QtCore.Qt.LeftButton, QtCore.Qt.NoModifier))
        pump(900)
        new = [o for o in doc.Objects if hasattr(o, "PartType") and o.Name not in before]
        check(len(new) == 1, f"{shot}: drop inserted one part")
        if Gui.Control.activeDialog():
            taskpanel.LAST.accept()
            pump(300)
        return new[0] if new else None

    bolt_type = db.find_type("ISO", "4017")
    nut_type = db.find_type("ISO", "4032")
    washer_type = db.find_type("ISO", "7089")
    c = 0.7071
    bolt = drag_and_drop(bolt_type, V(15 + 4.5 * c, -4.5 * c, 12), "bolt_drag", "M8 through both plates",
                         lambda s: s["size"] == "M8" and s["length"] >= 12)
    if not bolt:
        return
    L = float(bolt.Length)
    log("   bolt", bolt.Label)

    # look from underneath, where the bolt comes out
    view.setCameraOrientation(App.Rotation(V(1, 0, 0), 135).Q)
    pump(300)
    view.fitAll()
    pump(600)
    tip = V(15, 0, 12 - L)
    w = drag_and_drop(washer_type, tip, "washer_on_bolt", "M8 washer under the lower plate",
                      lambda s: s["size"].startswith("8 ") and abs(s["placement"].Base.z) < 1e-3)
    if not w:
        return
    h = w.Proxy.params(w)[1]["h"]
    nut = drag_and_drop(nut_type, V(15, -6.5, -h), "nut_on_washer", "M8 nut on the washer",
                        lambda s: s["size"].startswith("M8") and abs(s["placement"].Base.z + h) < 1e-3)
    if nut:
        m = nut.Proxy.params(nut)[1]["m"]
        check(float(bolt.Length) >= 12 + h + m - 1e-6, f"bolt long enough for washer + nut ({L:g} -> {bolt.Length})")
        check((bolt.getGlobalPlacement().Base - V(15, 0, 12)).Length < 1e-3, "bolt still seated")
        check((nut.getGlobalPlacement().Base - V(15, 0, -h)).Length < 1e-3, "nut still seated")
    pump(500)
    gl.grab().save(os.path.join(OUT, "bolted_below.png"))
    view.viewIsometric()
    view.fitAll()
    pump(600)
    gl.grab().save(os.path.join(OUT, "bolted_above.png"))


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
