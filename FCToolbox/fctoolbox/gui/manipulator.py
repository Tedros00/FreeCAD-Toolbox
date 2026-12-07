"""Adds 'Toolbox' to the Tools menu of every workbench (installed once at FreeCAD start)."""
import FreeCADGui as Gui


class ToolboxManipulator:
    def modifyMenuBar(self):
        return [{"insert": "FCToolbox_Browser", "menuItem": "Std_AddonMgr", "after": ""}]


def install():
    from . import commands  # noqa: F401  (registers FCToolbox_* commands)
    if getattr(Gui, "FCToolbox_Manipulator", None) is None:
        Gui.FCToolbox_Manipulator = ToolboxManipulator()
        Gui.addWorkbenchManipulator(Gui.FCToolbox_Manipulator)
