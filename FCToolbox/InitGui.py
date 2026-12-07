# FreeCAD executes this file in a scope where functions and classes cannot see its other
# top-level names, so everything a class method needs is imported inside it, and the menu
# hook lives in the fctoolbox package.
import FreeCADGui as Gui


class FCToolboxWorkbench(Gui.Workbench):
    MenuText = "Toolbox"
    ToolTip = "SolidWorks-Toolbox-style standard parts library"

    def __init__(self):
        import os
        import fctoolbox
        self.__class__.Icon = os.path.join(fctoolbox.ADDON_DIR, "Resources", "icons", "FCToolbox.svg")

    def Initialize(self):
        from fctoolbox.gui import commands  # noqa: F401  (registers commands)
        cmds = ["FCToolbox_Browser", "FCToolbox_InsertOnSelection", "FCToolbox_Edit"]
        self.appendToolbar("Toolbox", cmds)
        self.appendMenu("Toolbox", cmds)

    def Activated(self):
        from fctoolbox.gui import browser
        browser.show()

    def GetClassName(self):
        return "Gui::PythonWorkbench"


if "FCToolboxWorkbench" not in Gui.listWorkbenches():
    Gui.addWorkbench(FCToolboxWorkbench())

from fctoolbox.gui import manipulator as _fctb_manipulator  # noqa: E402

_fctb_manipulator.install()
