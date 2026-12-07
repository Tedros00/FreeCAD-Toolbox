# FCToolbox: non-GUI initialisation. Makes the fctoolbox package importable so documents
# containing Toolbox parts recompute in FreeCADCmd as well as in the GUI.
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__)) if "__file__" in dir() else None
if _here and _here not in sys.path:
    sys.path.append(_here)
