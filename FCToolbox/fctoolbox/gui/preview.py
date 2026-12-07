"""Live 3D preview of a Toolbox part following the cursor.

Over a hole (edge, seam vertex, hole wall or face near the rim) the preview snaps into the
hole, seated, at the size and length the drop will produce, and turns green. Elsewhere it
follows the cursor in blue, standing on the face under it. The preview is unpickable, so it
never hides the hole underneath from the snapping logic.

Used by drag-and-drop (drop.py) and by click-to-place mode (PlaceMode, started by
double-clicking a part type in the browser).
"""
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore

from .. import db, families, placement

FREE_COLOR = (0.25, 0.55, 0.95)
SNAP_COLOR = (0.20, 0.80, 0.35)
_mesh_cache = {}   # (pid, size, length) -> (points, indices)
_plan_cache = {}   # (pid, doc, root, sub) -> (size, length, hole)


def _coin():
    from pivy import coin
    return coin


def _mesh(pid, size, length, fields=()):
    key = (pid, size, length, fields)
    if key in _mesh_cache:
        return _mesh_cache[key]
    pt = db.part_type(pid)
    fam = families.get(pt["family"])
    base, prm = db.size_params(pid, size)
    b = None
    if length is not None:
        length = float(length)
        for L, bb in db.lengths(pid, base):
            if abs(L - length) < 1e-9:
                b = bb
    options = {name.lower(): (choices[0] if kind == "enum" else default)
               for name, kind, default, choices, _ in getattr(fam, "FIELDS", [])}
    options.update({name.lower(): value for name, value in fields})
    shape = fam.build(prm, length, b, options)
    verts, tris = shape.tessellate(max(0.01, 0.01 * prm.get("od", 2 * prm["d"])))
    pts = [(v.x, v.y, v.z) for v in verts]
    idx = []
    for t in tris:
        idx.extend((t[0], t[1], t[2], -1))
    _mesh_cache[key] = (pts, idx)
    return pts, idx


class Preview:
    def __init__(self, pid, view):
        coin = _coin()
        self.pid = pid
        self.view = view
        self.state = None
        self._mesh_key = None
        self.node = coin.SoSeparator()
        pick = coin.SoPickStyle()
        pick.style = coin.SoPickStyle.UNPICKABLE
        hints = coin.SoShapeHints()
        hints.vertexOrdering = coin.SoShapeHints.COUNTERCLOCKWISE
        hints.creaseAngle = 0.6
        self.mat = coin.SoMaterial()
        self.mat.diffuseColor.setValue(*FREE_COLOR)
        self.mat.transparency.setValue(0.3)
        self.xf = coin.SoTransform()
        self.geom = coin.SoSeparator()
        for n in (pick, hints, self.mat, self.xf, self.geom):
            self.node.addChild(n)
        self.switch = coin.SoSwitch()
        self.switch.addChild(self.node)
        self.switch.whichChild = coin.SO_SWITCH_NONE
        view.getSceneGraph().addChild(self.switch)

    # -- geometry / pose
    def _set_mesh(self, size, length, fields=()):
        key = (size, length, fields)
        if key == self._mesh_key:
            return
        coin = _coin()
        pts, idx = _mesh(self.pid, size, length, fields)
        coords = coin.SoCoordinate3()
        coords.point.setValues(0, len(pts), pts)
        faces = coin.SoIndexedFaceSet()
        faces.coordIndex.setValues(0, len(idx), idx)
        self.geom.removeAllChildren()
        self.geom.addChild(coords)
        self.geom.addChild(faces)
        self._mesh_key = key

    def _set_pose(self, plc):
        self.xf.translation.setValue(plc.Base.x, plc.Base.y, plc.Base.z)
        q = plc.Rotation.Q
        self.xf.rotation.setValue(q[0], q[1], q[2], q[3])

    # -- public
    def update(self, root, sub, point):
        """Recompute the preview for what is under the cursor; returns the state."""
        fields = ()
        snapped = placement.resolve_target(root, sub, point) if root is not None else None
        plan = None
        if snapped:
            key = (self.pid, root.Document.Name, root.Name, snapped)
            if key not in _plan_cache:
                _plan_cache[key] = placement.plan_on_hole(self.pid, root, snapped)
            plan = _plan_cache[key]
        if plan and plan[2] is not None:
            size, length, hole = plan
            plc = placement.placement_for(hole)
            fields = tuple(sorted(hole.get("fields", {}).items()))
            self.state = {"kind": "hole", "root": root, "sub": snapped, "size": size,
                          "length": length, "placement": plc}
            self.mat.diffuseColor.setValue(*SNAP_COLOR)
        else:
            if point is None:
                self.hide()
                self.state = None
                return None
            size = placement.default_size(self.pid)
            length = placement.default_length(self.pid, size)
            plc = placement.free_pose(root, sub, point)
            self.state = {"kind": "free", "root": None, "sub": None, "size": size,
                          "length": length, "placement": plc}
            self.mat.diffuseColor.setValue(*FREE_COLOR)
        self._set_mesh(size, length, fields)
        self._set_pose(plc)
        self.switch.whichChild = 0
        return self.state

    def hide(self):
        self.switch.whichChild = _coin().SO_SWITCH_NONE

    def visible(self):
        return self.switch.whichChild.getValue() == 0

    def remove(self):
        try:
            self.view.getSceneGraph().removeChild(self.switch)
        except Exception:
            pass


def clear_caches():
    _plan_cache.clear()


class PlaceMode:
    """Click-to-place: the part follows the mouse in the 3D view; left click places it
    (snapping into holes), Esc cancels."""

    active = None

    def __init__(self, pid):
        coin = _coin()
        if PlaceMode.active is not None:
            PlaceMode.active.cancel()
        self.pid = pid
        self.view = Gui.ActiveDocument.ActiveView
        self.preview = Preview(pid, self.view)
        clear_caches()
        self._cbs = [
            (coin.SoLocation2Event.getClassTypeId(),
             self.view.addEventCallbackPivy(coin.SoLocation2Event.getClassTypeId(), self._move)),
            (coin.SoMouseButtonEvent.getClassTypeId(),
             self.view.addEventCallbackPivy(coin.SoMouseButtonEvent.getClassTypeId(), self._click)),
            (coin.SoKeyboardEvent.getClassTypeId(),
             self.view.addEventCallbackPivy(coin.SoKeyboardEvent.getClassTypeId(), self._key)),
        ]
        PlaceMode.active = self
        App.Console.PrintMessage("FCToolbox: move over a hole and click to place; Esc to cancel\n")

    def _move(self, ecb):
        from .drop import target_at
        pos = ecb.getEvent().getPosition().getValue()
        root, sub, pt = target_at(self.view, (int(pos[0]), int(pos[1])))
        self.preview.update(root, sub, pt)

    def move_to(self, pos):
        """Scripted equivalent of a mouse move (view coordinates)."""
        from .drop import target_at
        root, sub, pt = target_at(self.view, pos)
        return self.preview.update(root, sub, pt)

    def _click(self, ecb):
        coin = _coin()
        ev = ecb.getEvent()
        if coin.SoMouseButtonEvent.isButtonPressEvent(ev, coin.SoMouseButtonEvent.BUTTON1):
            ecb.setHandled()
            QtCore.QTimer.singleShot(0, self.commit)

    def _key(self, ecb):
        coin = _coin()
        if coin.SoKeyboardEvent.isKeyPressEvent(ecb.getEvent(), coin.SoKeyboardEvent.ESCAPE):
            ecb.setHandled()
            QtCore.QTimer.singleShot(0, self.cancel)

    def _finish(self):
        for t, cb in self._cbs:
            try:
                self.view.removeEventCallbackPivy(t, cb)
            except Exception:
                pass
        self._cbs = []
        self.preview.remove()
        PlaceMode.active = None

    def commit(self):
        state = self.preview.state
        self._finish()
        if state:
            from .drop import insert_from_state
            insert_from_state(self.pid, state)

    def cancel(self):
        self._finish()
