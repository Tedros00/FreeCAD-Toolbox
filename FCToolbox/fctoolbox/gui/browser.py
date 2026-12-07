"""Toolbox browser dock: Standard > Category > Sub-category > Part type, drag source."""
import os

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtGui, QtWidgets

from .. import ADDON_DIR, db

MIME = "application/x-fctoolbox-part"
ROLE_PID = QtCore.Qt.UserRole + 1
_dock = None


class _Tree(QtWidgets.QTreeWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QtWidgets.QAbstractItemView.DragOnly)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        self.setUniformRowHeights(True)

    def mimeTypes(self):
        return [MIME]

    def mimeData(self, items):
        md = QtCore.QMimeData()
        pid = items[0].data(0, ROLE_PID) if items else None
        if pid:
            md.setData(MIME, QtCore.QByteArray(pid.encode("utf-8")))
            md.setText(pid)
        return md

    def startDrag(self, actions):
        item = self.currentItem()
        if item is None or not item.data(0, ROLE_PID):
            return
        from . import drop
        drop.ensure_installed()
        super().startDrag(QtCore.Qt.CopyAction)


class BrowserWidget(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QtWidgets.QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.search = QtWidgets.QLineEdit()
        self.search.setPlaceholderText("Search (e.g. 4762, socket, M6)")
        self.only_ported = QtWidgets.QCheckBox("Show only ported parts")
        self.only_ported.setChecked(False)
        self.tree = _Tree()
        self.hint = QtWidgets.QLabel(
            "Drag a part into the 3D view (or double-click it, then move the mouse): it follows "
            "the cursor and snaps into holes and onto shafts, sized and mated. Esc cancels.\n"
            "Double-click a placed part to change its size.")
        self.hint.setWordWrap(True)
        self.hint.setStyleSheet("color: gray;")
        lay.addWidget(self.search)
        lay.addWidget(self.only_ported)
        lay.addWidget(self.tree, 1)
        lay.addWidget(self.hint)
        self.search.textChanged.connect(self._filter)
        self.only_ported.toggled.connect(lambda _: self._filter(self.search.text()))
        self.tree.itemDoubleClicked.connect(self._double_clicked)
        self._icon_part = QtGui.QIcon(os.path.join(ADDON_DIR, "Resources", "icons", "FCToolbox_Part.svg"))
        self._populate()

    def _populate(self):
        self.tree.clear()
        nodes = {}
        grey = QtGui.QBrush(QtGui.QColor(150, 150, 150))
        for r in db.catalogue():
            path = [r["standard"], r["category"]] + ([r["subcategory"]] if r["subcategory"] else [])
            parent = None
            key = ()
            for name in path:
                key = key + (name,)
                if key not in nodes:
                    it = QtWidgets.QTreeWidgetItem([name])
                    it.setFlags(QtCore.Qt.ItemIsEnabled)
                    if parent is None:
                        self.tree.addTopLevelItem(it)
                    else:
                        parent.addChild(it)
                    nodes[key] = it
                parent = nodes[key]
            leaf = QtWidgets.QTreeWidgetItem([r["title"]])
            if r["family"]:
                leaf.setData(0, ROLE_PID, r["id"])
                leaf.setIcon(0, self._icon_part)
                leaf.setFlags(QtCore.Qt.ItemIsEnabled | QtCore.Qt.ItemIsSelectable
                              | QtCore.Qt.ItemIsDragEnabled)
                leaf.setToolTip(0, f"{r['title']}\nDrag onto a hole or shaft edge, or double-click to place")
            else:
                leaf.setFlags(QtCore.Qt.ItemIsEnabled)
                leaf.setForeground(0, grey)
                leaf.setToolTip(0, "Not ported to FreeCAD yet")
            parent.addChild(leaf)

    def _filter(self, text):
        text = text.strip().lower()
        only = self.only_ported.isChecked()

        def visit(item):
            pid = item.data(0, ROLE_PID)
            if item.childCount() == 0:
                ok = (not text or text in item.text(0).lower()) and (pid or not only)
                item.setHidden(not ok)
                return ok
            any_child = False
            for i in range(item.childCount()):
                any_child |= visit(item.child(i))
            own = bool(text) and text in item.text(0).lower()
            if own and not only:
                for i in range(item.childCount()):
                    _unhide(item.child(i))
                any_child = True
            item.setHidden(not any_child)
            if text and any_child:
                item.setExpanded(True)
            return any_child

        for i in range(self.tree.topLevelItemCount()):
            visit(self.tree.topLevelItem(i))

    def _double_clicked(self, item, col):
        pid = item.data(0, ROLE_PID)
        if not pid:
            return
        from . import drop
        targets = []
        for sel in Gui.Selection.getSelectionEx("", 0):
            for sub in sel.SubElementNames:
                targets.append((sel.Object, sub))
        if targets:
            drop.insert_many(pid, targets)
        elif Gui.ActiveDocument is not None:
            from .preview import PlaceMode
            PlaceMode(pid)  # the part follows the mouse; click a hole to place, Esc cancels
        else:
            App.Console.PrintWarning("FCToolbox: open a document first\n")

    def current(self):
        it = self.tree.currentItem()
        return it.data(0, ROLE_PID) if it else None


def _unhide(item):
    item.setHidden(False)
    for i in range(item.childCount()):
        _unhide(item.child(i))


def show():
    global _dock
    mw = Gui.getMainWindow()
    if _dock is None:
        _dock = QtWidgets.QDockWidget("Toolbox", mw)
        _dock.setObjectName("FCToolboxBrowser")
        _dock.setWidget(BrowserWidget(_dock))
        mw.addDockWidget(QtCore.Qt.RightDockWidgetArea, _dock)
    _dock.show()
    _dock.raise_()
    from . import drop
    drop.ensure_installed()
    return _dock


def current_part_type():
    if _dock is None:
        return None
    return _dock.widget().current()
