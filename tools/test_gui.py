"""Scripted GUI test for FCToolbox. Run: freecad.exe tools/test_gui.py
Env: FCTB_OUT = output folder (log + screenshots). Closes FreeCAD when done."""
import os
import traceback

import FreeCAD as App
import FreeCADGui as Gui
import Part
from PySide import QtCore, QtGui, QtWidgets

OUT = os.environ.get("FCTB_OUT", os.environ.get("TEMP", "."))
LOG = os.path.join(OUT, "gui_test.log")
lines = []
fails = []
V = App.Vector


def log(*a):
    s = " ".join(str(x) for x in a)
    lines.append(s)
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


def edge_at(obj, c_local, r):
    for i, e in enumerate(obj.Shape.Edges):
        c = getattr(e, "Curve", None)
        if c is not None and c.TypeId == "Part::GeomCircle" and abs(c.Radius - r) < 1e-6:
            if (obj.Placement.inverse().multVec(c.Center) - c_local).Length < 1e-6:
                return f"Edge{i + 1}"


def run():
    try:
        _run()
    except Exception:
        log("EXCEPTION\n" + traceback.format_exc())
        fails.append("exception")
    log(f"RESULT: {len(fails)} failures")
    for d in list(App.listDocuments()):
        App.closeDocument(d)
    QtCore.QTimer.singleShot(500, Gui.getMainWindow().close)


def _run():
    import JointObject
    from fctoolbox import db
    from fctoolbox.gui import browser, drop, taskpanel

    # --- the Tools menu entry, as a user reaches it (before the Toolbox workbench is ever loaded)
    Gui.activateWorkbench("AssemblyWorkbench")
    pump(800)
    act = None
    for a in Gui.getMainWindow().menuBar().actions():
        if a.menu() and a.text().replace("&", "") == "Tools":
            for x in a.menu().actions():
                if x.text().replace("&", "") == "Toolbox":
                    act = x
    check(act is not None, "Tools menu has Toolbox (Assembly workbench)")
    if act is not None:
        log("   shortcut:", act.shortcut().toString())
        act.trigger()
        pump(500)
    dock = browser._dock
    check(dock is not None and dock.isVisible(), "Tools > Toolbox opens the library dock")
    if dock is None:
        dock = browser.show()
    pump(300)
    tree = dock.widget().tree
    tops = [tree.topLevelItem(i).text(0) for i in range(tree.topLevelItemCount())]
    check(len(tops) >= 15, f"browser shows {len(tops)} standards: {', '.join(tops)}")

    iso = db.find_type("ISO", "4762")
    doc = App.newDocument("FCToolboxGui")
    asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
    jg = asm.newObject("Assembly::JointGroup", "Joints")
    plate = asm.newObject("Part::Feature", "Plate")
    box = Part.makeBox(80, 40, 10)
    for x in (15, 40):
        box = box.cut(Part.makeCylinder(3.3, 12, V(x, 20, -1)))
    box = box.cut(Part.makeCylinder(4.25, 12, V(65, 20, -1)))  # M8 clearance 8.5
    plate.Shape = box
    g = jg.newObject("App::FeaturePython", "GroundedJoint")
    JointObject.GroundedJoint(g, plate)
    JointObject.ViewProviderGroundedJoint(g.ViewObject)
    doc.recompute()
    Gui.ActiveDocument.setEdit(asm)  # make it the active assembly, as a user would
    pump(500)
    import UtilsAssembly
    check(UtilsAssembly.activeAssembly() == asm, "assembly is active")
    view = Gui.ActiveDocument.ActiveView
    view.viewIsometric()
    view.fitAll()
    pump(500)

    # --- picking + snapping: what is under the cursor near a hole rim?
    from fctoolbox import placement
    import math
    e1 = edge_at(plate, V(15, 20, 10), 3.3)
    c45 = math.cos(math.radians(45))
    rim = V(15 + 3.3 * c45, 20 + 3.3 * c45, 10)
    pos = view.getPointOnScreen(rim)
    info = view.getObjectInfo(pos)
    log("getObjectInfo keys:", sorted(info.keys()) if info else info)
    root, sub, pt = drop.target_at(view, pos)
    snapped = placement.resolve_target(root, sub, pt)
    log("on rim ->", root.Name if root else None, sub, "snapped", snapped)
    check(bool(snapped) and snapped.endswith(e1), f"rim pick snaps to the hole edge ({snapped} vs {e1})")
    seam = V(15 + 3.3, 20, 10)
    r_, s_, p_ = drop.target_at(view, view.getPointOnScreen(seam))
    sn = placement.resolve_target(r_, s_, p_)
    log("on seam vertex ->", s_, "snapped", sn)
    check(bool(sn) and sn.endswith(e1), f"seam-vertex pick snaps to the hole edge ({sn})")
    near = V(15 + 4.5 * c45, 20 + 4.5 * c45, 10)   # on the top face, 1.2 mm outside the rim
    r_, s_, p_ = drop.target_at(view, view.getPointOnScreen(near))
    sn = placement.resolve_target(r_, s_, p_)
    log("near rim on face ->", s_, "snapped", sn)
    check(bool(sn) and sn.endswith(e1), f"face pick near the rim snaps to the hole edge ({sn})")

    # --- drop on the hole: insert + auto-size + joint + panel
    n0 = len([o for o in doc.Objects if hasattr(o, "PartType")])
    drop.insert_from_state(iso, drop.state_for(iso, root, sub, pt))
    pump(500)
    panel = taskpanel.LAST
    screws = [o for o in doc.Objects if hasattr(o, "PartType")]
    check(len(screws) == n0 + 1, "drop created one screw")
    s = screws[-1]
    check(s.Size == "M6", f"auto size M6 (got {s.Size} x {s.Length})")
    check(Gui.Control.activeDialog(), "edit panel open after drop")
    joints = [o for o in jg.Group if getattr(o, "JointType", "") == "Revolute"]
    check(len(joints) == 1, "revolute joint created")
    # change size from the panel, like the PropertyManager
    panel.size.setCurrentText("M8")
    pump(300)
    check(s.Size == "M8", f"panel size change applied ({s.Size})")
    seat = s.getGlobalPlacement().multVec(V(0, 0, 0))
    check((seat - V(15, 20, 10)).Length < 1e-4, f"still seated after resize ({seat})")
    panel.size.setCurrentText("M6")
    pump(200)
    panel.accept()
    pump(300)
    check(not Gui.Control.activeDialog(), "panel closed on OK")

    # --- drop then cancel: nothing left behind
    pos2 = view.getPointOnScreen(V(40 + 4.5 * c45, 20 + 4.5 * c45, 10))
    root2, sub2, pt2 = drop.target_at(view, pos2)
    drop.insert_from_state(iso, drop.state_for(iso, root2, sub2, pt2))
    pump(400)
    taskpanel.LAST.reject()
    pump(300)
    after = [o for o in doc.Objects if hasattr(o, "PartType")]
    check(len(after) == n0 + 1, f"cancel removed the inserted screw ({len(after)} parts)")
    check(len([o for o in jg.Group if getattr(o, "JointType", "") == "Revolute"]) == 1,
          "cancel removed its joint")

    # --- real Qt drag/drop events on the 3D view viewport (no real cursor movement)
    drop.ensure_installed()
    ws = [w for w in drop.drop_widgets() if w.property("fctoolbox_drop")]
    check(bool(ws), f"drop handler installed on {len(ws)} view widgets")
    gl = view.graphicsView().viewport()
    check(bool(gl.property("fctoolbox_drop")), "drop handler is on the 3D viewport")
    rim3 = V(65 + 4.25, 20, 10)  # seam vertex of the M8 hole: exercises vertex snapping
    dpr = gl.devicePixelRatioF()
    vh = gl.height() * dpr
    x, y = view.getPointOnScreen(rim3)
    local = QtCore.QPoint(int(round(x / dpr)), int(round((vh - y) / dpr)))
    md = QtCore.QMimeData()
    md.setData(browser.MIME, QtCore.QByteArray(iso.encode()))
    def send_drag(et, at):
        cls = QtGui.QDragEnterEvent if et == QtCore.QEvent.DragEnter else QtGui.QDragMoveEvent
        ev = cls(at, QtCore.Qt.CopyAction, md, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier)
        QtWidgets.QApplication.sendEvent(gl, ev)
        pump(150)

    def to_local(p3):
        sx, sy = view.getPointOnScreen(p3)
        return QtCore.QPoint(int(round(sx / dpr)), int(round((vh - sy) / dpr)))

    sg_children_before = view.getSceneGraph().getNumChildren()
    # 1) dragging over the plate face, away from holes: free preview at the cursor
    free_spot = V(40, 32, 10)
    lp = to_local(free_spot)
    send_drag(QtCore.QEvent.DragEnter, lp)
    send_drag(QtCore.QEvent.DragMove, lp)
    pv = drop.drop_filter().preview
    check(pv is not None and pv.visible(), "preview appears as soon as the drag enters the view")
    if pv is not None and pv.state:
        st = pv.state
        log("   free preview:", st["kind"], st["size"], st["length"], st["placement"].Base)
        check(st["kind"] == "free", "preview is free (unsnapped) over the plain face")
        check((st["placement"].Base - free_spot).Length < 0.5, "free preview sits at the cursor")
        axis = st["placement"].Rotation.multVec(V(0, 0, 1))
        check((axis - V(0, 0, 1)).Length < 1e-6, "free preview stands on the face (head up)")
    pump(300); gl.grab().save(os.path.join(OUT, "preview_free.png"))
    # 2) dragging onto the M8 hole (seam vertex): preview snaps into the hole
    send_drag(QtCore.QEvent.DragMove, local)
    pv = drop.drop_filter().preview
    if pv is not None and pv.state:
        st = pv.state
        log("   snapped preview:", st["kind"], st["size"], st["length"], st["placement"].Base)
        check(st["kind"] == "hole" and st["size"] == "M8", "preview snaps into the M8 hole as M8")
        check((st["placement"].Base - V(65, 20, 10)).Length < 1e-4, "snapped preview is seated")
    pump(300); gl.grab().save(os.path.join(OUT, "preview_snapped.png"))
    presel = Gui.Selection.getPreselection()
    log("preselection while dragging:", presel.ObjectName if presel else None,
        presel.SubElementNames if presel else None)
    ev = QtGui.QDropEvent(QtCore.QPointF(local), QtCore.Qt.CopyAction, md, QtCore.Qt.LeftButton,
                          QtCore.Qt.NoModifier)
    QtWidgets.QApplication.sendEvent(gl, ev)
    pump(800)
    screws = [o for o in doc.Objects if hasattr(o, "PartType")]
    check(len(screws) == n0 + 2, f"Qt drop event inserted a screw ({len(screws)} parts)")
    if len(screws) == n0 + 2:
        check(screws[-1].Size == "M8", f"Qt drop auto-sized to M8 ({screws[-1].Size} x {screws[-1].Length})")
    check(drop.drop_filter().preview is None, "preview removed after the drop")
    check(view.getSceneGraph().getNumChildren() == sg_children_before,
          "no preview left in the scene after the drop")
    if Gui.Control.activeDialog():
        taskpanel.LAST.accept()
        pump(300)

    # --- click-to-place: double-click the part type with nothing selected
    from fctoolbox.gui.preview import PlaceMode
    Gui.Selection.clearSelection()
    bw = dock.widget()
    leaf = None
    it = QtWidgets.QTreeWidgetItemIterator(bw.tree)
    while it.value():
        if it.value().data(0, browser.ROLE_PID) == iso:
            leaf = it.value()
            break
        it += 1
    n_before = len([o for o in doc.Objects if hasattr(o, "PartType")])
    bw._double_clicked(leaf, 0)
    pump(200)
    pm = PlaceMode.active
    check(pm is not None, "double-click starts click-to-place mode")
    if pm is not None:
        st = pm.move_to(view.getPointOnScreen(V(40 + 3.3 * c45, 20 + 3.3 * c45, 10)))
        check(bool(st) and st["kind"] == "hole" and st["size"] == "M6",
              f"click-to-place preview snaps into the middle hole ({st and st['size']})")
        pump(300); view.graphicsView().viewport().grab().save(os.path.join(OUT, "preview_place_mode.png"))
        pm.commit()
        pump(400)
        n_after = len([o for o in doc.Objects if hasattr(o, "PartType")])
        check(n_after == n_before + 1, "click places the part")
        check(PlaceMode.active is None, "place mode ends after the click")
        if Gui.Control.activeDialog():
            taskpanel.LAST.accept()
            pump(300)
        bw._double_clicked(leaf, 0)
        pump(200)
        PlaceMode.active.move_to(view.getPointOnScreen(V(40, 32, 10)))
        PlaceMode.active.cancel()
        pump(200)
        check(len([o for o in doc.Objects if hasattr(o, "PartType")]) == n_after,
              "Esc/cancel leaves nothing behind")
        check(view.getSceneGraph().getNumChildren() == sg_children_before,
              "no preview left after cancel")

    # --- edit later (double-click equivalent)
    Gui.ActiveDocument.resetEdit()
    pump(200)
    s.ViewObject.Proxy.doubleClicked(s.ViewObject)
    pump(300)
    check(Gui.Control.activeDialog(), "double-click opens Edit Toolbox Definition")
    taskpanel.LAST.length.setCurrentText("16")
    pump(200)
    check(s.Length == "16", "edit panel length change")
    taskpanel.LAST.reject()
    pump(300)
    check(s.Length != "16", f"cancel restored length ({s.Length})")

    # --- screenshots
    Gui.Selection.clearSelection()
    view.viewIsometric()
    view.fitAll()
    pump(400)
    view.saveImage(os.path.join(OUT, "gui_view.png"), 1400, 900, "White")
    Gui.getMainWindow().grab().save(os.path.join(OUT, "gui_window.png"))
    log("screenshots saved")


QtCore.QTimer.singleShot(1500, run)
