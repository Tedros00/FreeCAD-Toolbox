"""Task panel equivalent of the Toolbox PropertyManager / Edit Toolbox Definition.

OK commits; Cancel rolls back (on insert that removes the new parts and their joints).
When several parts were inserted at once, changes apply to all of them.
"""
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

from .. import db, families, placement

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
        self.fam = families.get(db.part_type(obj.PartType)["family"])
        self.size = QtWidgets.QComboBox()
        self.size.addItems([s[0] for s in db.sizes(obj.PartType)])
        self.size.setCurrentText(obj.Size)
        # long lists (bearings): type part of a size, e.g. "40x68", to filter
        self.size.setEditable(True)
        self.size.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
        completer = self.size.completer()
        completer.setCompletionMode(QtWidgets.QCompleter.PopupCompletion)
        completer.setFilterMode(QtCore.Qt.MatchContains)
        self.size.setMinimumContentsLength(14)
        self.length = self.thread_len = None
        unit = "Size"
        if hasattr(self.fam, "FIELDS"):
            unit = "Diametral pitch" if "DP" in obj.Size else self.fam.SIZE_LABEL
        form.addRow(unit, self.size)
        if self.fam.HAS_LENGTH:
            self.length = QtWidgets.QComboBox()
            self.thread_len = QtWidgets.QLabel()
            form.addRow("Length (mm)", self.length)
            form.addRow("Thread length", self.thread_len)
        self.options = {}
        self._width_box = None
        for name, choices in self.fam.OPTIONS.items():
            box = QtWidgets.QComboBox()
            box.addItems(choices)
            box.setCurrentText(getattr(obj, name))
            form.addRow("Thread display" if name == "ThreadDisplay" else name, box)
            self.options[name] = box
        for name, kind, default, choices, label in getattr(self.fam, "FIELDS", []):
            form.addRow(label, self._field_widget(name, kind, choices))
        self.desig = QtWidgets.QLabel()
        self.desig.setWordWrap(True)
        self.autolabel = QtWidgets.QCheckBox("Name the part from its size")
        self.autolabel.setChecked(obj.AutoLabel)
        form.addRow("Designation", self.desig)
        form.addRow(self.autolabel)
        self.form = w
        self._load_lengths()
        self._show_info()
        self.size.currentTextChanged.connect(self._size_changed)
        if self.length is not None:
            self.length.currentTextChanged.connect(self._length_changed)
        for name in self.fam.OPTIONS:  # gear field widgets are connected where they are made
            self.options[name].currentTextChanged.connect(lambda value, n=name: self._option_changed(n, value))
        self.autolabel.toggled.connect(self._autolabel_changed)

    # -- helpers
    def _field_widget(self, name, kind, choices):
        value = getattr(self.obj, name)
        if kind == "int":
            box = QtWidgets.QSpinBox()
            box.setRange(6, 1000)
            box.setKeyboardTracking(False)
            box.setValue(value)
            box.valueChanged.connect(lambda v, n=name: self._option_changed(n, v))
        elif kind == "float":
            box = QtWidgets.QDoubleSpinBox()
            box.setRange(0.0, 100000.0)
            box.setDecimals(3)
            box.setSpecialValueText("Auto")  # shown for 0
            box.setKeyboardTracking(False)
            box.setValue(value)
            box.valueChanged.connect(lambda v, n=name: self._option_changed(n, v))
        elif kind == "bore":
            box = QtWidgets.QComboBox()
            box.setEditable(True)
            box.setInsertPolicy(QtWidgets.QComboBox.NoInsert)
            box.addItem("None")
            box.addItems([f"{b[0]:g}" for b in db.bores(db.part_type(self.obj.PartType)["prefix"])])
            box.setCurrentText(f"{value:g}" if value else "None")

            def bore_changed(text, n=name):
                try:
                    number = 0.0 if text == "None" else float(text)
                except ValueError:
                    return  # still typing
                self._option_changed(n, number)

            box.currentTextChanged.connect(bore_changed)
        elif kind == "width":
            box = QtWidgets.QComboBox()
            self._width_box = (name, box)
            self._load_widths()
            box.currentIndexChanged.connect(
                lambda _, n=name, b=box: self._option_changed(n, b.currentData()))
        else:
            box = QtWidgets.QComboBox()
            box.addItems(choices)
            box.setCurrentText(value)
            box.currentTextChanged.connect(lambda v, n=name: self._option_changed(n, v))
        self.options[name] = box
        return box

    def _load_widths(self):
        """The widths made for the current size; the stored value moves to the closest one."""
        if self._width_box is None:
            return
        name, box = self._width_box
        widths = db.size_params(self.obj.PartType, self.obj.Size)[1]["widths"]
        wanted = getattr(self.obj, name)
        self._busy = True
        box.clear()
        for entry in widths:
            box.addItem(f"{entry[0]}  ({entry[1]:.2f} mm)", entry[1])
        box.setCurrentIndex(min(range(len(widths)), key=lambda i: abs(widths[i][1] - wanted)))
        self._busy = False

    def _load_lengths(self):
        if self.length is None:
            return
        self._busy = True
        self.length.clear()
        self.length.addItems(list(self.obj.getEnumerationsOfProperty("Length")))
        self.length.setCurrentText(self.obj.Length)
        self._busy = False

    def _show_info(self):
        if self.thread_len is not None:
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
        if self._busy or self.size.findText(size) < 0:
            return  # still typing in the filter
        keep = float(self.obj.Length) if self.length is not None else None
        self._apply(lambda o: o.Proxy.set_size_length(o, size, keep))
        self._load_lengths()
        self._load_widths()

    def _length_changed(self, length):
        if self._busy or not length:
            return
        self._apply(lambda o: setattr(o, "Length", length))

    def _option_changed(self, name, value):
        if self._busy:
            return
        self._apply(lambda o: setattr(o, name, value))

    def _autolabel_changed(self, on):
        self._apply(lambda o: setattr(o, "AutoLabel", on))
    # -- task dialog API
    def getStandardButtons(self):
        return QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel

    def accept(self):
        # the next drag offers what was settled on here, where the target does not decide
        placement.LAST_SIZE[self.obj.PartType] = self.obj.Size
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
