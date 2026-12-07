import os

import FreeCAD as App
import FreeCADGui as Gui

from .. import ADDON_DIR

ICONS = os.path.join(ADDON_DIR, "Resources", "icons")


class BrowserCommand:
    def GetResources(self):
        return {"Pixmap": os.path.join(ICONS, "FCToolbox.svg"),
                "MenuText": "Toolbox",
                "Accel": "T, B",
                "ToolTip": "Show the Toolbox library (drag parts onto hole edges)"}

    def Activated(self):
        from . import browser
        browser.show()

    def IsActive(self):
        return True


class InsertOnSelectionCommand:
    def GetResources(self):
        return {"Pixmap": os.path.join(ICONS, "FCToolbox_Part.svg"),
                "MenuText": "Insert on selected hole edges",
                "ToolTip": "Insert the part chosen in the Toolbox browser on every selected "
                           "circular edge (auto-size, auto-mate)"}

    def Activated(self):
        from . import browser, drop
        pid = browser.current_part_type()
        if not pid:
            App.Console.PrintWarning("FCToolbox: pick a part in the Toolbox browser first\n")
            return
        targets = []
        for sel in Gui.Selection.getSelectionEx("", 0):
            for sub in sel.SubElementNames:
                targets.append((sel.Object, sub))
        drop.insert_many(pid, targets)

    def IsActive(self):
        return App.ActiveDocument is not None


class EditCommand:
    def GetResources(self):
        return {"Pixmap": os.path.join(ICONS, "FCToolbox_Part.svg"),
                "MenuText": "Edit Toolbox Definition",
                "ToolTip": "Change size, length or thread display of the selected Toolbox part"}

    def Activated(self):
        for o in Gui.Selection.getSelection():
            if hasattr(o, "PartType"):
                o.ViewObject.Document.setEdit(o.Name)
                return

    def IsActive(self):
        return any(hasattr(o, "PartType") for o in Gui.Selection.getSelection())


Gui.addCommand("FCToolbox_Browser", BrowserCommand())
Gui.addCommand("FCToolbox_InsertOnSelection", InsertOnSelectionCommand())
Gui.addCommand("FCToolbox_Edit", EditCommand())
