"""ToolboxPart: a Part::FeaturePython whose shape is generated from the size tables.

Equivalent of a Toolbox component: Size / Length / Thread display are drop-downs on the object;
changing them regenerates the shape in place and keeps assembly joints attached.
"""
import os

import FreeCAD as App

from . import ADDON_DIR, db, families

THREAD_DISPLAYS = ["Simplified", "Cosmetic"]
GROUP = "Toolbox"


def _fmt(v):
    return f"{v:g}"


class ToolboxPart:
    def __init__(self, obj, part_type_id):
        obj.Proxy = self
        self.Type = "FCToolboxPart"
        self._busy = False
        pt = db.part_type(part_type_id)
        add = obj.addProperty
        add("App::PropertyString", "PartType", GROUP, "Toolbox part type id")
        add("App::PropertyString", "Standard", GROUP, "Standard")
        add("App::PropertyString", "Title", GROUP, "Part type")
        add("App::PropertyEnumeration", "Size", GROUP, "Size")
        add("App::PropertyEnumeration", "Length", GROUP, "Length (mm)")
        add("App::PropertyLength", "ThreadLength", GROUP, "Thread length from the size table")
        add("App::PropertyEnumeration", "ThreadDisplay", GROUP, "Simplified or cosmetic thread")
        add("App::PropertyString", "Designation", GROUP, "Designation")
        add("App::PropertyBool", "AutoLabel", GROUP, "Keep the label in step with size and length")
        add("App::PropertyString", "MateEdge", GROUP, "Seat edge used by auto-mating")
        for p in ("PartType", "Standard", "Title", "ThreadLength", "Designation", "MateEdge"):
            obj.setEditorMode(p, 1)  # read-only
        obj.PartType = part_type_id
        obj.Standard = pt["standard"]
        obj.Title = pt["title"]
        obj.ThreadDisplay = THREAD_DISPLAYS
        obj.ThreadDisplay = "Simplified"
        obj.AutoLabel = True
        labels = [s[0] for s in db.sizes(part_type_id)]
        self._busy = True
        obj.Size = labels
        obj.Size = labels[0]
        self._busy = False
        self._refresh_lengths(obj)

    # -- persistence: keep proxy state minimal
    def dumps(self):
        return {"Type": self.Type}

    def loads(self, state):
        self.Type = "FCToolboxPart"
        self._busy = False

    # -- helpers
    def family(self, obj):
        return families.get(db.part_type(obj.PartType)["family"])

    def params(self, obj):
        base, prm = db.size_params(obj.PartType, obj.Size)
        return base, prm

    def _refresh_lengths(self, obj, prefer=None):
        base, prm = self.params(obj)
        lens = db.lengths(obj.PartType, base) or [(round(4 * prm["d"], 1), None)]
        values = [_fmt(L) for L, _ in lens]
        old = prefer if prefer is not None else (float(obj.Length) if obj.Length else None)
        self._busy = True
        obj.Length = values
        if old is None:
            # sensible default: about 3 x d
            target = 3 * prm["d"]
        else:
            target = old
        best = min(lens, key=lambda lb: abs(lb[0] - target))
        obj.Length = _fmt(best[0])
        self._busy = False

    def set_size_length(self, obj, size, length=None):
        self._busy = True
        obj.Size = size
        self._busy = False
        self._refresh_lengths(obj, prefer=length)

    # -- FreeCAD callbacks
    def onChanged(self, obj, prop):
        if getattr(self, "_busy", False) or not hasattr(obj, "PartType"):
            return
        if prop == "Size" and obj.PartType:
            self._refresh_lengths(obj)

    def onDocumentRestored(self, obj):
        self._busy = False

    def execute(self, obj):
        fam = self.family(obj)
        base, prm = self.params(obj)
        L = float(obj.Length)
        b = None
        for LL, bb in db.lengths(obj.PartType, base):
            if abs(LL - L) < 1e-9:
                b = bb
                break
        shape = fam.build(prm, L, b, {"thread_display": obj.ThreadDisplay})
        plc = obj.Placement
        obj.Shape = shape
        obj.Placement = plc
        obj.ThreadLength = b if b else L
        obj.Designation = f"{obj.Title} - {obj.Size} x {_fmt(L)}"
        if obj.AutoLabel:
            obj.Label = f"{fam.LABEL_PREFIX} {obj.Size}x{_fmt(L)} {obj.Standard}"
        new_edge = fam.mate_edge(shape, prm)
        old_edge = obj.MateEdge
        if new_edge != old_edge:
            obj.MateEdge = new_edge
            if old_edge and new_edge:
                retarget_joints(obj, old_edge, new_edge)


def retarget_joints(obj, old, new):
    """Point joints that referenced obj's old seat edge at the new one after a regeneration."""
    for o in obj.Document.Objects:
        for prop in ("Reference1", "Reference2"):
            if not hasattr(o, prop):
                continue
            ref = getattr(o, prop)
            if not ref or len(ref) != 2 or not ref[1]:
                continue
            root, subs = ref
            changed = False
            new_subs = []
            for s in subs:
                if root is obj and s == old:
                    s, changed = new, True
                elif s.endswith(f"{obj.Name}.{old}"):
                    s, changed = s[: -len(old)] + new, True
                new_subs.append(s)
            if changed:
                setattr(o, prop, (root, new_subs))


class ViewProviderToolboxPart:
    def __init__(self, vobj):
        vobj.Proxy = self

    def attach(self, vobj):
        self.Object = vobj.Object

    def getIcon(self):
        return os.path.join(ADDON_DIR, "Resources", "icons", "FCToolbox_Part.svg")

    def setEdit(self, vobj, mode=0):
        if mode != 0:
            return None
        from .gui import taskpanel
        import FreeCADGui as Gui
        Gui.Control.showDialog(taskpanel.ToolboxPartPanel(vobj.Object, inserting=False))
        return True

    def unsetEdit(self, vobj, mode=0):
        import FreeCADGui as Gui
        Gui.Control.closeDialog()
        return True

    def doubleClicked(self, vobj):
        vobj.Document.setEdit(vobj.Object.Name)
        return True

    def setupContextMenu(self, vobj, menu):
        from PySide import QtGui
        action = QtGui.QAction("Edit Toolbox Definition", menu)
        action.triggered.connect(lambda: vobj.Document.setEdit(vobj.Object.Name))
        menu.addAction(action)

    def dumps(self):
        return None

    def loads(self, state):
        return None


def make(part_type_id, size=None, length=None, doc=None, container=None, name=None):
    """Create a Toolbox part. container: Assembly/App::Part to put it in."""
    doc = doc or App.ActiveDocument or App.newDocument()
    pt = db.part_type(part_type_id)
    obj_name = name or families.get(pt["family"]).LABEL_PREFIX
    if container is not None:
        obj = container.newObject("Part::FeaturePython", obj_name)
    else:
        obj = doc.addObject("Part::FeaturePython", obj_name)
    ToolboxPart(obj, part_type_id)
    if size:
        obj.Proxy.set_size_length(obj, size, length)
    elif length is not None:
        obj.Proxy._refresh_lengths(obj, prefer=length)
    if App.GuiUp:
        ViewProviderToolboxPart(obj.ViewObject)
        obj.ViewObject.ShapeAppearance = [App.Material(DiffuseColor=(0.28, 0.28, 0.30),
                                                       Shininess=0.6)]
    obj.recompute()
    return obj
