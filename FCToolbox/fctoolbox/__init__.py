"""FCToolbox: a SolidWorks-Toolbox-style standard parts library for FreeCAD."""
import os

ADDON_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(ADDON_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "fctoolbox.sqlite")
