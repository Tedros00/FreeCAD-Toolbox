"""GUI test for timing pulleys: real Qt drag events, preview, drop, panel fields.
Run: freecad.exe tools/test_gui_pulleys.py   (env FCTB_OUT = output folder for log and screenshots)"""
import os
import traceback

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtGui, QtWidgets

OUT = os.environ.get("FCTB_OUT", os.environ.get("TEMP", "."))
LOG = os.path.join(OUT, "gui_pulleys.log")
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
    doc = App.newDocument("PulleysGui")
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
        return Part.makeCylinder(10, 5, V(x, 0, 0)).fuse(Part.makeCylinder(6.35, 45, V(x, 0, 5))).removeSplitter()

    part("ShaftA", shaft(0))
    part("ShaftB", shaft(70))
    part("ShaftC", shaft(-60))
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
        log("   cursor", (at.x(), at.y()), "in view", (gl.width(), gl.height()))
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

    pid = next(p for p in db.ported_types()
               if db.part_type(p)["family"] == "timing_pulley" and db.part_type(p)["standard"] == "ANSI Inch")
    c = 0.7071
    g1 = drag_and_drop(pid, V(6.7 * c, -6.7 * c, 5), "pulley_drag", "on the 12.7 mm shaft",
                       lambda s: abs(s["placement"].Base.z - 5) < 1e-3)
    if g1:
        check(abs(g1.Bore - 12.7) < 1e-6, f"bore matched to the shaft ({g1.Bore})")
        p = taskpanel.LAST
        widths = p.options["BeltWidth"]
        check(widths.count() == 1 and widths.currentText().startswith("037"), f"XL widths: {widths.currentText()}")
        p.options["Teeth"].setValue(22)
        pump(500)
        check(g1.Teeth == 22 and "22T" in g1.Label, f"panel teeth ({g1.Label})")
        p.size.setCurrentText("L")
        pump(900)
        listed = [widths.itemText(i)[:3] for i in range(widths.count())]
        check(g1.Size == "L" and listed == ["050", "075", "100"], f"widths follow the belt section: {listed}")
        widths.setCurrentIndex(2)
        pump(900)
        check(abs(g1.BeltWidth - 25.4) < 1e-6 and "100" in g1.Label, f"panel belt width ({g1.Label})")
        before = g1.Shape.BoundBox.ZLength
        p.options["PulleyStyle"].setCurrentText("Unflanged")
        pump(900)
        check(g1.PulleyStyle == "Unflanged" and g1.Shape.isValid() and abs(g1.Shape.BoundBox.ZLength - before) > 0.1,
              "panel removes the flanges")
        p.options["PulleyStyle"].setCurrentText("Flanged")
        p.options["Keyway"].setCurrentText("One")
        p.options["HubStyle"].setCurrentText("One side")
        pump(1200)
        check(g1.HubStyle == "One side" and g1.Keyway == "One" and g1.Shape.isValid(), "panel adds hub and keyway")
        check((g1.getGlobalPlacement().Base - V(0, 0, 5)).Length < 1e-3, "pulley stays seated through the edits")
        pump(300)
        Gui.getMainWindow().grab().save(os.path.join(OUT, "pulley_panel.png"))
    close_panel()
    g2 = drag_and_drop(pid, V(70 + 6.7 * c, -6.7 * c, 5), "pulley2_drag", "on the second shaft",
                       lambda s: abs(s["placement"].Base.x - 70) < 1e-3)
    if g2:
        check(g2.Size == "L", f"the last belt section is remembered ({g2.Size})")
    close_panel()
    g3 = drag_and_drop("metric:timing_pulley_gt2", V(-60 + 6.7 * c, -6.7 * c, 5), "gt2_drag", "GT2 on the third shaft",
                       lambda s: abs(s["placement"].Base.x + 60) < 1e-3)
    if g3:
        p = taskpanel.LAST
        widths = p.options["BeltWidth"]
        check(g3.Size == "2mm" and abs(g3.Bore - 12.7) < 1e-6, f"GT2 2mm, bore {g3.Bore}")
        check([widths.itemText(i)[:1] for i in range(widths.count())] == ["6", "9"], "GT2 2mm widths")
        p.options["Teeth"].setValue(40)
        widths.setCurrentIndex(1)
        pump(1500)
        check(g3.Teeth == 40 and abs(g3.BeltWidth - 9) < 1e-6 and g3.Shape.isValid(), f"GT2 panel edits ({g3.Label})")
        check((g3.getGlobalPlacement().Base - V(-60, 0, 5)).Length < 1e-3, "GT2 pulley stays seated")
    close_panel()
    view.fitAll()
    pump(900)
    gl.grab().save(os.path.join(OUT, "pulleys_placed.png"))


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
