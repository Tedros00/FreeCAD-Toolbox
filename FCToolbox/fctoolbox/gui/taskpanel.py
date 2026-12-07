"""Task panel equivalent of the Toolbox PropertyManager / Edit Toolbox Definition.

OK commits; Cancel rolls back (on insert that removes the new parts and their joints).
When several parts were inserted at once, changes apply to all of them.
"""
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtWidgets

from .. import db
from ..feature import THREAD_DISPLAYS

LAST = None  # most recent panel, for scripted tests


def _assembly_of(obj):
    for o in obj.InListRecursive:
        if o.isDerivedFrom("Assembly::AssemblyObject"):
            return o
    return None


class ToolboxPartPanel:
    def __init__(self, obj, inserting=False, created=None):
        global LAST
        LAST = self
        self.obj = obj
        self.doc = obj.Document
        self.inserting = inserting
        self.objs = [o for o, _ in created] if created else [obj]
        if not inserting:
            self.doc.openTransaction("Edit Toolbox part")
        self._busy = False

        w = QtWidgets.QWidget()
        w.setWindowTitle("Toolbox part" if inserting else "Edit Toolbox Definition")
        form = QtWidgets.QFormLayout(w)
        title = QtWidgets.QLabel(f"<b>{obj.Standard}</b><br>{obj.Title}")
        title.setWordWrap(True)
        form.addRow(title)
        if len(self.objs) > 1:
            form.addRow(QtWidgets.QLabel(f"Applies to {len(self.objs)} inserted parts"))
        self.size = QtWidgets.QComboBox()
        self.size.addItems([s[0] for s in db.sizes(obj.PartType)])
        self.size.setCurrentText(obj.Size)
        self.length = QtWidgets.QComboBox()
        self.thread = QtWidgets.QComboBox()
        self.thread.addItems(THREAD_DISPLAYS)
        self.thread.setCurrentText(obj.ThreadDisplay)
        self.thread_len = QtWidgets.QLabel()
        self.desig = QtWidgets.QLabel()
        self.desig.setWordWrap(True)
        self.autolabel = QtWidgets.QCheckBox("Name the part from size and length")
        self.autolabel.setChecked(obj.AutoLabel)
        form.addRow("Size", self.size)
        form.addRow("Length (mm)", self.length)
        form.addRow("Thread length", self.thread_len)
        form.addRow("Thread display", self.thread)
        form.addRow("Designation", self.desig)
        form.addRow(self.autolabel)
        self.form = w
        self._load_lengths()
        self._show_info()
        self.size.currentTextChanged.connect(self._size_changed)
        self.length.currentTextChanged.connect(self._length_changed)
        self.thread.currentTextChanged.connect(self._thread_changed)
        self.autolabel.toggled.connect(self._autolabel_changed)

    # -- helpers
    def _load_lengths(self):
        self._busy = True
        self.length.clear()
        self.length.addItems(list(self.obj.getEnumerationsOfProperty("Length")))
        self.length.setCurrentText(self.obj.Length)
        self._busy = False

    def _show_info(self):
        self.thread_len.setText(f"{self.obj.ThreadLength.Value:g} mm")
        self.desig.setText(self.obj.Designation)

    def _apply(self, fn):
        for o in self.objs:
            fn(o)
        self.doc.recompute()
        asm = _assembly_of(self.obj)
        if asm is not None:
            try:
                asm.solve()
            except Exception:
                pass
        self._show_info()

    # -- slots
    def _size_changed(self, size):
        if self._busy or not size:
            return
        keep = float(self.obj.Length)
        self._apply(lambda o: o.Proxy.set_size_length(o, size, keep))
        self._load_lengths()

    def _length_changed(self, length):
        if self._busy or not length:
            return
        self._apply(lambda o: setattr(o, "Length", length))

    def _thread_changed(self, mode):
        if self._busy:
            return
        self._apply(lambda o: setattr(o, "ThreadDisplay", mode))

    def _autolabel_changed(self, on):
        self._apply(lambda o: setattr(o, "AutoLabel", on))

    # -- task dialog API
    def getStandardButtons(self):
        return QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel

    def accept(self):
        self.doc.commitTransaction()
        self._finish()
        return True

    def reject(self):
        self.doc.abortTransaction()
        self.doc.recompute()
        self._finish()
        return True

    def _finish(self):
        Gui.Control.closeDialog()
        if not self.inserting and Gui.ActiveDocument and Gui.ActiveDocument.getInEdit():
            Gui.ActiveDocument.resetEdit()
