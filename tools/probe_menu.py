"""Read the real Tools menu in a normal FreeCAD start. Run: freecad.exe tools/probe_menu.py
Env FCTB_OUT: folder for menu_probe.log. Closes FreeCAD when done."""
import os
import traceback

import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore, QtWidgets

LOG = os.path.join(os.environ.get("FCTB_OUT", os.environ.get("TEMP", ".")), "menu_probe.log")
out = []


def log(*a):
    out.append(" ".join(str(x) for x in a))
    with open(LOG, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")


def pump(ms):
    t = QtCore.QElapsedTimer()
    t.start()
    while t.elapsed() < ms:
        QtWidgets.QApplication.processEvents()


def tools_menu():
    mb = Gui.getMainWindow().menuBar()
    for a in mb.actions():
        if a.menu() and a.text().replace("&", "") == "Tools":
            return [x.text().replace("&", "") or "---" for x in a.menu().actions()]
    return None


def report_text():
    mw = Gui.getMainWindow()
    for w in mw.findChildren(QtWidgets.QTextEdit) + mw.findChildren(QtWidgets.QPlainTextEdit):
        txt = w.toPlainText()
        if txt.strip():
            return txt
    return ""


def run():
    try:
        rep = report_text()
        log("Report view lines mentioning FCToolbox/InitGui/Traceback:")
        for line in rep.splitlines():
            if any(k in line for k in ("FCToolbox", "fctoolbox", "InitGui", "Traceback", "Error", "error")):
                log("   ", line)
        log("workbench registered:", "FCToolboxWorkbench" in Gui.listWorkbenches())
        log("command registered:", "FCToolbox_Browser" in Gui.listCommands())
        log("manipulator attr:", getattr(Gui, "FCToolbox_Manipulator", None))
        log("active workbench:", Gui.activeWorkbench().name())
        log("Tools menu:", tools_menu())
        for wb in ("AssemblyWorkbench", "PartDesignWorkbench"):
            Gui.activateWorkbench(wb)
            pump(800)
            log(f"[{wb}] Tools menu:", tools_menu())
    except Exception:
        log(traceback.format_exc())
    for d in list(App.listDocuments()):
        App.closeDocument(d)
    QtCore.QTimer.singleShot(300, Gui.getMainWindow().close)


QtCore.QTimer.singleShot(2500, run)
