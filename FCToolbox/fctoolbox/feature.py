"""ToolboxPart: a Part::FeaturePython whose shape is generated from the size tables.

Equivalent of a Toolbox component: Size (plus Length and display options, depending on the
family) are drop-downs on the object; changing them regenerates the shape in place and keeps
assembly joints attached.
"""
import os

import FreeCAD as App

from . import ADDON_DIR, db, families
from .families.washers import axial_edge

GROUP = "Toolbox"


def _fmt(v):
    return f"{v:g}"


class ToolboxPart:
    def __init__(self, obj, part_type_id):
        obj.Proxy = self
        self.Type = "FCToolboxPart"
        self._busy = False
        pt = db.part_type(part_type_id)
        fam = families.get(pt["family"])
        add = obj.addProperty
        add("App::PropertyString", "PartType", GROUP, "Toolbox part type id")
        add("App::PropertyString", "Standard", GROUP, "Standard")
        add("App::PropertyString", "Title", GROUP, "Part type")
        add("App::PropertyEnumeration", "Size", GROUP, "Size")
        readonly = ["PartType", "Standard", "Title", "Designation", "MateEdge"]
        if fam.HAS_LENGTH:
            add("App::PropertyEnumeration", "Length", GROUP, "Length (mm)")
            add("App::PropertyLength", "ThreadLength", GROUP, "Thread length from the size table")
            readonly.append("ThreadLength")
        for name, choices in fam.OPTIONS.items():
            add("App::PropertyEnumeration", name, GROUP, name)
            setattr(obj, name, choices)
            setattr(obj, name, choices[0])
        for name, kind, default, choices, label in getattr(fam, "FIELDS", []):
            ptype = {"int": "App::PropertyInteger", "enum": "App::PropertyEnumeration"}.get(kind, "App::PropertyFloat")
            add(ptype, name, GROUP, label)
            if kind == "enum":
                setattr(obj, name, choices)
                setattr(obj, name, choices[0])
            else:
                setattr(obj, name, default)
        add("App::PropertyString", "Designation", GROUP, "Designation")
        add("App::PropertyBool", "AutoLabel", GROUP, "Keep the label in step with the size")
        add("App::PropertyString", "MateEdge", GROUP, "Seat edge used by auto-mating")
        if fam.KIND in ("washer", "nut"):  # things can be stacked on these
            # material below the washer, so a screw dropped on it gets the right length
            add("App::PropertyFloat", "HoleDepth", GROUP, "Depth of the hole under this part (mm)")
            add("App::PropertyBool", "HoleBlind", GROUP, "The hole under this part is blind")
            add("App::PropertyString", "TopEdge", GROUP, "Top edge that stacked parts mate to")
            readonly += ["HoleDepth", "HoleBlind", "TopEdge"]
        for p in readonly:
            obj.setEditorMode(p, 1)  # read-only
        obj.PartType = part_type_id
        obj.Standard = pt["standard"]
        obj.Title = pt["title"]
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
        if not hasattr(obj, "Length"):
            return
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
        L = b = None
        if fam.HAS_LENGTH:
            L = float(obj.Length)
            for LL, bb in db.lengths(obj.PartType, base):
                if abs(LL - L) < 1e-9:
                    b = bb
                    break
        options = {("thread_display" if n == "ThreadDisplay" else n.lower()): getattr(obj, n)
                   for n in fam.OPTIONS}
        for name, _, _, _, _ in getattr(fam, "FIELDS", []):
            options[name.lower()] = getattr(obj, name)
        shape = fam.build(prm, L, b, options)
        # drop the modelling history names: they change with the tooth count, and FreeCAD then
        # reports joint references as missing; plain edge numbers are what we retarget
        try:
            shape.ElementMap = {}
        except Exception:
            pass
        # note which joints use which edge before the shape changes: FreeCAD renumbers
        # references on its own when it does, and the numbers no longer mean the same edge
        names = [n for n in ("MateEdge", "TopEdge") if hasattr(obj, n)]
        used = {n: joint_refs(obj, getattr(obj, n)) for n in names}
        for n in names:
            # an edge number the new shape does not have would put the joint into error for a
            # moment (gears lose edges with their teeth): park it on Edge1 until retargeted
            old = getattr(obj, n)
            if old and int(old[4:]) > len(shape.Edges):
                retarget_joints(used[n], "Edge1")
        plc = obj.Placement
        obj.Shape = shape
        obj.Placement = plc
        size_text = obj.Size
        if fam.HAS_LENGTH:
            obj.ThreadLength = b if b else L
            size_text = f"{obj.Size} x {_fmt(L)}"
        short = size_text.replace(" x ", "x").split(" (")[0]
        if hasattr(fam, "summary"):  # gears and sprockets: size and tooth count
            prefix = "" if "DP" in obj.Size else fam.SIZE_PREFIX
            short = f"{prefix}{obj.Size} {fam.summary(prm, options)}"
            size_text = short
        obj.Designation = f"{obj.Title} - {size_text}"
        if hasattr(fam, "note"):  # e.g. where a crown gear's pinion goes
            obj.Designation += f" ({fam.note(prm, options)})"
        if obj.AutoLabel:
            obj.Label = f"{fam.LABEL_PREFIX} {short} {obj.Standard}"
        edges = {"MateEdge": fam.mate_edge(shape, prm)}
        if "TopEdge" in names:
            edges["TopEdge"] = axial_edge(shape, fam.top_height(prm), 1e-4)
        for n in names:
            setattr(obj, n, edges[n])
            if edges[n]:
                retarget_joints(used[n], edges[n])


def joint_refs(obj, edge):
    """[(joint, property, index, prefix)] of every joint reference to obj's `edge`."""
    found = []
    if not edge:
        return found
    for o in obj.Document.Objects:
        for prop in ("Reference1", "Reference2"):
            ref = getattr(o, prop, None)
            if not ref or len(ref) != 2 or not ref[1]:
                continue
            for i, s in enumerate(ref[1]):
                if (ref[0] is obj and s == edge) or s.endswith(f"{obj.Name}.{edge}"):
                    found.append((o, prop, i, s[: -len(edge)]))
    return found


def retarget_joints(refs, new):
    """Point the recorded joint references at the regenerated edge."""
    for o, prop, i, prefix in refs:
        root, subs = getattr(o, prop)
        subs = list(subs)
        if subs[i] != prefix + new:
            subs[i] = prefix + new
            setattr(o, prop, (root, subs))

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
    fam = families.get(db.part_type(part_type_id)["family"])
    obj_name = name or fam.LABEL_PREFIX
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
        obj.ViewObject.ShapeAppearance = [App.Material(DiffuseColor=fam.COLOR,
                                                       Shininess=0.6)]
    obj.recompute()
    return obj
