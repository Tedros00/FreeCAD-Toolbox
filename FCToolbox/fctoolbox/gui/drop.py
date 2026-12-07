"""Drag-and-drop from the Toolbox browser into the 3D view.

While dragging, a transparent preview of the part follows the cursor (preview.py). Near a hole
it snaps in, seated and auto-sized, and turns green; the hole edge is pre-highlighted.
Dropping there inserts the part exactly as previewed, with a revolute joint (concentric +
coincident) when an assembly is active. Dropping anywhere else places the part where the
preview stood. The Toolbox panel then opens, like the PropertyManager.
"""
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from .. import placement
from ..feature import make
from .browser import MIME

_filter = None


def _active_assembly():
    try:
        import UtilsAssembly
        return UtilsAssembly.activeAssembly()
    except Exception:
        return None


def _active_view():
    view = Gui.ActiveDocument.ActiveView if Gui.ActiveDocument else None
    if view is None or not hasattr(view, "getObjectInfo"):
        return None
    return view


def _target_at_cursor():
    """(root_obj, subname, point) under the cursor in the active 3D view, or (None, None, pt)."""
    view = _active_view()
    if view is None:
        return None, None, None
    return target_at(view, view.getCursorPos())


def view_pos(view, watched, event):
    """Convert a drag event's widget position into FreeCAD view coordinates
    (device pixels, origin bottom-left), the convention of getObjectInfo/getPointOnScreen."""
    p = event.position().toPoint() if hasattr(event, "position") else event.pos()
    vp = view.graphicsView().viewport()
    if watched is not vp:
        p = vp.mapFrom(watched, p)
    dpr = vp.devicePixelRatioF()
    return (int(round(p.x() * dpr)), int(round((vp.height() - p.y()) * dpr)))


def _target_from_event(watched, event):
    view = _active_view()
    if view is None:
        return None, None, None
    try:
        return target_at(view, view_pos(view, watched, event))
    except Exception:
        return target_at(view, view.getCursorPos())


def _is_joint(info):
    obj = App.getDocument(info["Document"]).getObject(info["Object"])
    return obj is not None and (hasattr(obj, "JointType") or hasattr(obj, "ObjectToGround"))


def _info_at(view, pos):
    """First thing under pos that is not an assembly joint icon. Those are drawn over the parts
    (a mated hole always has one on it), so the cursor has to look through them."""
    info = view.getObjectInfo(pos)
    if not info or not _is_joint(info):
        return info
    for other in view.getObjectsInfo(pos) or []:
        if not _is_joint(other):
            return other
    return None


def target_at(view, pos):
    """(root_obj, subname, point) at view position pos (FreeCAD view coordinates)."""
    info = _info_at(view, pos)
    point = None
    try:
        point = App.Vector(*view.getPoint(*pos))
    except Exception:
        pass
    if not info:
        return None, None, point
    doc = App.getDocument(info["Document"])
    point = App.Vector(info.get("x", 0), info.get("y", 0), info.get("z", 0))
    parent = info.get("ParentObject")
    if parent:
        root = parent if not isinstance(parent, str) else doc.getObject(parent)
        sub = info.get("SubName", "")
    else:
        root = doc.getObject(info["Object"])
        sub = info.get("Component", "")
    return root, sub, point


class _DropFilter(QtCore.QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.preview = None

    def _ensure_preview(self, pid):
        from .preview import Preview, clear_caches
        view = _active_view()
        if view is None:
            return None
        if self.preview is not None and (self.preview.pid != pid or self.preview.view is not view):
            self._drop_preview()
        if self.preview is None:
            clear_caches()
            self.preview = Preview(pid, view)
        return self.preview

    def _drop_preview(self):
        if self.preview is not None:
            self.preview.remove()
            self.preview = None
        _clear_presel()

    def eventFilter(self, watched, event):
        et = event.type()
        if et not in (QtCore.QEvent.DragEnter, QtCore.QEvent.DragMove, QtCore.QEvent.Drop,
                      QtCore.QEvent.DragLeave):
            return False
        if et == QtCore.QEvent.DragLeave:
            if self.preview is not None:
                self.preview.hide()
            _clear_presel()
            return False
        md = event.mimeData()
        if md is None or not md.hasFormat(MIME):
            return False
        pid = bytes(md.data(MIME)).decode("utf-8")
        if et in (QtCore.QEvent.DragEnter, QtCore.QEvent.DragMove):
            event.setDropAction(QtCore.Qt.CopyAction)
            event.accept()
            pv = self._ensure_preview(pid)
            root, sub, pt = _target_from_event(watched, event)
            state = pv.update(root, sub, pt) if pv is not None else None
            if state and state["kind"] == "hole":
                try:
                    Gui.Selection.setPreselection(state["root"], state["sub"])
                except Exception:
                    pass
            else:
                _clear_presel()
            return True
        # Drop: insert exactly what the preview showed
        event.setDropAction(QtCore.Qt.CopyAction)
        event.accept()
        root, sub, pt = _target_from_event(watched, event)
        state = self.preview.update(root, sub, pt) if self.preview is not None else None
        self._drop_preview()
        if state is None:
            state = state_for(pid, root, sub, pt)
        # defer so the drag loop has ended before we open dialogs
        QtCore.QTimer.singleShot(0, lambda: insert_from_state(pid, state))
        return True


def _clear_presel():
    try:
        Gui.Selection.clearPreselection()
    except Exception:
        pass


def state_for(pid, root, sub, point):
    """What a drop at (root, sub, point) does: snap into a hole, or place freely."""
    snapped = placement.resolve_target(root, sub, point) if root is not None else None
    if snapped:
        size, length, hole = placement.plan_on_hole(pid, root, snapped)
        if hole is not None:
            return {"kind": "hole", "root": root, "sub": snapped, "size": size,
                    "length": length, "placement": placement.placement_for(hole)}
    size = placement.default_size(pid)
    return {"kind": "free", "root": None, "sub": None, "size": size,
            "length": placement.default_length(pid, size),
            "placement": placement.free_pose(root, sub, point)}


def insert_from_state(pid, state):
    if state["kind"] == "hole":
        return insert_many(pid, [(state["root"], state["sub"])])
    return insert_free(pid, state["placement"], state.get("size"), state.get("length"))


def drop_widgets():
    """The 3D view widgets of every open document (graphics view + its viewport)."""
    out = []
    for gdoc_name in App.listDocuments():
        gdoc = Gui.getDocument(gdoc_name)
        if gdoc is None:
            continue
        for view in gdoc.mdiViewsOfType("Gui::View3DInventor"):
            try:
                gv = view.graphicsView()
            except Exception:
                continue
            if gv is None:
                continue
            out.append(gv)
            vp = gv.viewport() if hasattr(gv, "viewport") else None
            if vp is not None:
                out.append(vp)
    return out


def _install_on(w):
    try:
        if w.property("fctoolbox_drop"):
            return
        w.setAcceptDrops(True)
        w.installEventFilter(_filter)
        w.setProperty("fctoolbox_drop", True)
    except RuntimeError:
        pass  # widget already destroyed


def ensure_installed():
    """Install the drop handler on every open 3D view; called again whenever a view activates."""
    global _filter
    if _filter is None:
        _filter = _DropFilter(Gui.getMainWindow())
        mdi = Gui.getMainWindow().findChild(QtWidgets.QMdiArea)
        if mdi is not None:
            mdi.subWindowActivated.connect(lambda _sw: QtCore.QTimer.singleShot(0, ensure_installed))
    for w in drop_widgets():
        _install_on(w)


def drop_filter():
    return _filter


def _close_open_dialog():
    if Gui.Control.activeDialog():
        try:
            Gui.Control.closeDialog()
        except Exception:
            pass


def insert_many(pid, targets):
    """Insert one part per hole target [(root, sub)], then open the Toolbox panel."""
    _close_open_dialog()
    doc = App.ActiveDocument
    if doc is None:
        doc = App.newDocument()
    asm = _active_assembly()
    doc.openTransaction("Insert Toolbox part")
    created = []
    try:
        for root, sub in targets:
            sub = placement.resolve_target(root, sub)
            if not sub:
                continue
            obj, joint, hole = placement.insert_on_hole(pid, root, sub, assembly=asm)
            created.append((obj, joint))
            placement.LAST_SIZE[pid] = obj.Size
        doc.recompute()
    except Exception as e:
        doc.abortTransaction()
        App.Console.PrintError(f"FCToolbox: insert failed: {e}\n")
        return []
    if not created:
        doc.abortTransaction()
        App.Console.PrintWarning("FCToolbox: no hole edge in the selection\n")
        return []
    from . import taskpanel
    Gui.Control.showDialog(taskpanel.ToolboxPartPanel(created[0][0], inserting=True,
                                                      created=created))
    return created


def insert_free(pid, plc, size=None, length=None):
    """Insert with a given pose and no mate (dropped away from any hole)."""
    _close_open_dialog()
    doc = App.ActiveDocument or App.newDocument()
    asm = _active_assembly()
    doc.openTransaction("Insert Toolbox part")
    try:
        size = size or placement.default_size(pid)
        obj = make(pid, size=size, length=length, doc=doc, container=asm)
        placement.LAST_SIZE[pid] = obj.Size
        if asm is not None:
            plc = asm.getGlobalPlacement().inverse().multiply(plc)
        obj.Placement = plc
        doc.recompute()
    except Exception as e:
        doc.abortTransaction()
        App.Console.PrintError(f"FCToolbox: insert failed: {e}\n")
        return None
    from . import taskpanel
    Gui.Control.showDialog(taskpanel.ToolboxPartPanel(obj, inserting=True, created=[(obj, None)]))
    return obj
