# FreeCAD port

A SolidWorks Toolbox equivalent for FreeCAD 26.3 (`FCToolbox`), built from the Toolbox size
tables on this machine. Part of the SolidWorks to Fedora/FreeCAD migration.

## Port progress

| Item | Status |
|---|---|
| Research: SW Toolbox workflow and data (`research/toolbox_workflow.md`) | Done |
| Toolbox size tables extracted, 2,048 part types inventoried | Done |
| Toolbox browser, Tools menu entry, edit panel | Done |
| Drag-and-drop with live preview, click-to-place | Done |
| Auto-size (closest fit by thread), auto-length, auto-mate, counterbores | Done |
| Socket head cap screws (15 standards) | Done |
| Bearings | Next |
| Washers | After bearings |
| Nuts, hex bolts/screws, other fasteners and parts | Not started |
| Converting own SLDPRT/SLDASM files | On hold |

## Use it

FCToolbox is linked into FreeCAD (`%APPDATA%\FreeCAD\v26-3\Mod\FCToolbox` is a junction to
`FCToolbox\` here), so it loads on FreeCAD start.

1. Open the library: **Tools > Toolbox** (any workbench), shortcut `T, B`, or the Toolbox workbench.
   It docks on the right and stays across workbenches, like the Design Library.
2. Browse Standard > Category > Type, or search (`4762`, `socket`, ...). Grey entries are Toolbox
   types not ported yet.
3. In an assembly (double-click the Assembly to make it active), **drag a part into the 3D view**.
   A transparent copy of the screw follows the cursor: blue, standing on the face under the
   cursor; green and seated, at the size and length it will get, when over a hole (the hole
   edge, its seam vertex, the hole wall, or the face within ~3 mm of the rim). The hole edge
   also highlights. Release to insert exactly what the preview shows.
   Alternative: double-click the part type with nothing selected, move the mouse over the
   model (same preview), click to place, Esc to cancel.
   The size is a closest fit by the thread, and there is always a result, even for a hole that
   suits no standard size: each size is compared with the hole as a clearance hole (anywhere
   in the ISO 273 fine..coarse range), a tapped hole (tap drill d - P) or a hole drawn at the
   thread diameter. Blind holes are read as tapped or nominal only. On a counterbore, the top
   rim and the floor edge give the same result: sized from the thread hole, head seated on
   the floor. The length is chosen next (next longer for
   through holes, next shorter for blind), seated, and mated with a Revolute joint
   (concentric + coincident, free to spin).
4. The Toolbox panel opens right after the drop: change Size / Length / Thread display (any
   size, even one that does not fit the hole); OK keeps it, Cancel removes it.
5. Later: **double-click** the part (or right-click > Edit Toolbox Definition) to change it. Joints
   stay attached.
6. Several holes at once: select their edges, then double-click the part type in the browser.
   Outside an assembly the part is placed without a joint.

## What is ported

| Family | Standards | Sizes | Size x length rows |
|---|---|---|---|
| Socket head cap screws | ISO 4762, DIN 912 (+fine), DIN 7984, DIN 6912, EN ISO 4762 (DIN, BSI), ANSI B18.3 (inch), ANSI B18.3.1M, JIS B1176, GB/T 70.1, AS 1420, IS 2269, MIL 16995/16996 | 297 | 7,672 |

The other 1,800 Toolbox part types are catalogued in the browser and inventoried in
`research/inventory.csv` (2,048 types, grouped into schema families in `research/inventory.md`).

## Layout

- `FCToolbox/`: the addon
  - `fctoolbox/families/`: one geometry generator per part family (`socket_head_cap_screw.py`)
  - `fctoolbox/feature.py`: the parametric part object (Size/Length drop-downs, regenerates in place)
  - `fctoolbox/placement.py`: hole snapping, hole analysis, auto-size/length, joint creation
  - `fctoolbox/gui/`: browser dock, drag-and-drop, task panel, commands
  - `data/fctoolbox.sqlite`: normalised size tables (mm); `data/data_quality.txt`
- `data/swbrowser.sqlite`: copy of the SolidWorks Toolbox DB (`C:\SOLIDWORKS Data\lang\english\swbrowser.sldedb`)
- `tools/`: `build_db.py` (rebuild the addon DB), `inventory.py`, `probe_*.py`, `test_headless.py`, `test_gui.py`
- `research/`: Toolbox workflow notes and inventory

## Rebuild and test

```powershell
& 'C:\Program Files\FreeCAD 26.3\bin\python.exe' -I tools\build_db.py data\swbrowser.sqlite FCToolbox\data\fctoolbox.sqlite
& 'C:\Program Files\FreeCAD 26.3\bin\freecadcmd.exe' tools\test_headless.py
& 'C:\Program Files\FreeCAD 26.3\bin\freecad.exe' tools\test_gui.py
```

Last run (2026-12-07): headless 0 failures (1,782 shapes across all 15 types and sizes, auto-mate
on through/blind-tapped/counterbore holes in a moved and rotated plate, resize keeps the joint,
save/reload); GUI 0 failures (browser, snapping from edge/vertex/face, drop, panel, cancel,
real Qt drag events with the preview free and snapped, click-to-place, edit, Tools > Toolbox
menu entry). Preview screenshots are viewport grabs; `view.saveImage` does not include the
preview, because it renders only the document's own objects.

## Data notes

- Derived from SOLIDWORKS Toolbox data: personal use, do not redistribute (keep out of public repos).
- ISO/BSI/IS/ANSI-metric M10 tables have a head top radius of 1.5 mm (about 0.5 expected); the
  generator clamps it.
- Inch standards store pitch as threads per inch; converted to mm pitch.

## Known limits / next

- Threads are simplified or cosmetic (split face at thread end); no modelled helix yet.
- The preview was tested with synthetic Qt drag events and scripted mouse moves, not by a
  person dragging with a mouse.
- Countersinks (conical seats) are not detected yet; plain, blind and counterbored holes are.
- Next families: hex bolts/screws, nuts, washers (with stacking under bolts), deep-groove ball
  bearings (ball count/diameter table to be added from bearing catalogues; one common option
  per size).
- `Init.py` path handling and Hole Wizard / Smart Fastener hole series are not covered.
