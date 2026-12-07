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
| Bearings (160 of 183 Toolbox types) | Done |
| Washers, with stacking under screws (136 of 163 types) | Done |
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
   A transparent copy of the part follows the cursor: blue, standing on the face under the
   cursor; green and seated, at the size and length it will get, when over a hole (the hole
   edge, its seam vertex, the hole wall, or the face within ~3 mm of the rim). The hole edge
   also highlights. Release to insert exactly what the preview shows.
   Alternative: double-click the part type with nothing selected, move the mouse over the
   model (same preview), click to place, Esc to cancel.
   **Screws:** the size is a closest fit by the thread, and there is always a result, even for a hole that
   suits no standard size: each size is compared with the hole as a clearance hole (anywhere
   in the ISO 273 fine..coarse range), a tapped hole (tap drill d - P) or a hole drawn at the
   thread diameter. Blind holes are read as tapped or nominal only. On a counterbore, the top
   rim and the floor edge give the same result: sized from the thread hole, head seated on
   the floor. The length is chosen next (next longer for
   through holes, next shorter for blind), seated, and mated with a Revolute joint
   (concentric + coincident, free to spin).
   **Bearings:** drag onto a shaft edge (bore fitted to the shaft) or a housing bore edge
   (outer diameter fitted to the bore). The bearing seats against the shoulder or bore floor if
   there is one, otherwise flush with the edge; chamfered ends are followed to the cylinder.
   Among equal fits the ordinary light series is offered (40 mm shaft: 40x68x15).
   **Washers:** drag onto a hole (sized for the screw that fits it) or a shaft shoulder. Then
   drag a screw, or another washer, onto the washer: it sits on top, takes the same thread
   size, and the screw length includes the washer thickness.
4. The Toolbox panel opens right after the drop: change Size, and Length / Thread display for
   screws or Detailed / Simplified for bearings (any size, even one that does not fit); OK keeps
   it, Cancel removes it. Type part of a size (e.g. `40x80`) to filter long lists.
5. Later: **double-click** the part (or right-click > Edit Toolbox Definition) to change it. Joints
   stay attached.
6. Several holes at once: select their edges, then double-click the part type in the browser.
   Outside an assembly the part is placed without a joint.

## What is ported

| Family | Types | Sizes |
|---|---|---|
| Socket head cap screws (ISO 4762, DIN 912/7984/6912, ANSI B18.3, JIS B1176, GB/T 70.1, AS 1420, IS 2269, MIL) | 15 | 297 (7,672 size x length) |
| Ball bearings: radial, angular contact, instrument | 43 | 22,334 |
| Thrust ball bearings | 18 | 3,613 |
| Cylindrical and needle roller bearings | 56 | 21,274 |
| Thrust roller bearings | 16 | 2,401 |
| Tapered roller bearings | 26 | 3,359 |
| Spherical roller bearings (DIN 635) | 1 | 139 |
| Plain washers (incl. chamfered) | 74 | 1,536 |
| Toothed lock washers | 29 | 425 |
| Split spring washers | 15 | 300 |
| Square washers (flat and tapered) | 10 | 109 |
| Conical spring washers | 8 | 94 |

Not ported: GB bearings and some IS bearings (their tables only point to series tables), one KS
double-direction thrust bearing, tab washers, GB circlips and special washers, and two washer
tables without usable dimensions. Everything else in the Toolbox is catalogued in the browser
(grey) and inventoried in `research/inventory.md`.
## Layout

- `FCToolbox/`: the addon
  - `fctoolbox/families/`: geometry generators (`socket_head_cap_screw.py`, `bearings.py`, `washers.py`)
  - `fctoolbox/feature.py`: the parametric part object (Size/Length drop-downs, regenerates in place)
  - `fctoolbox/placement.py`: snapping, hole/shaft analysis, stacking, auto-size/length, joints
  - `fctoolbox/gui/`: browser dock, drag-and-drop, task panel, commands
  - `data/fctoolbox.sqlite`: normalised size tables (mm); `data/data_quality.txt`
- `data/swbrowser.sqlite`: copy of the SolidWorks Toolbox DB (`C:\SOLIDWORKS Data\lang\english\swbrowser.sldedb`)
- `tools/`: `build_db.py` (rebuild the addon DB, with `bearing_data.py`, `washer_data.py`),
  `inventory.py`, `probe_*.py`, tests
- The size databases are not in git (SOLIDWORKS data). On a new machine copy
  `FCToolbox/data/fctoolbox.sqlite` over by hand.
- `research/`: Toolbox workflow notes and inventory

## Rebuild and test

```powershell
& 'C:\Program Files\FreeCAD 26.3\bin\python.exe' -I tools\build_db.py data\swbrowser.sqlite FCToolbox\data\fctoolbox.sqlite
& 'C:\Program Files\FreeCAD 26.3\bin\freecadcmd.exe' tools\test_headless.py
& 'C:\Program Files\FreeCAD 26.3\bin\freecadcmd.exe' tools\test_bearings_washers.py
& 'C:\Program Files\FreeCAD 26.3\bin\freecad.exe' tools\test_gui.py
& 'C:\Program Files\FreeCAD 26.3\bin\freecad.exe' tools\test_gui_parts.py
```

Last run (2026-12-07): all four 0 failures. Screws: every shape of all 15 types. Washers: every
size. Bearings: 8 sizes per type (1,280 shapes), not all 53,000. Mating tested on moved and
rotated parts; GUI tests drive real Qt drag events and check the preview, drop and panel.
Preview screenshots are viewport grabs (`view.saveImage` does not include the preview).
## Data notes

- Derived from SOLIDWORKS Toolbox data: personal use, do not redistribute (keep out of public repos).
- ISO/BSI/IS/ANSI-metric M10 tables have a head top radius of 1.5 mm (about 0.5 expected); the
  generator clamps it.
- Inch standards store pitch as threads per inch; converted to mm pitch.
- Ball and roller counts and diameters come from the Toolbox tables, not from manufacturer
  catalogues; where a table lists only the envelope they are derived.
- A few tapered bearing rows have an impossible raceway diameter (listed in
  `FCToolbox/data/data_quality.txt`); the generator derives it.

## Known limits / next

- Threads are simplified or cosmetic (split face at thread end); no modelled helix yet.
- The preview was tested with synthetic Qt drag events and scripted mouse moves, not by a
  person dragging with a mouse.
- Countersinks (conical seats) are not detected yet; plain, blind and counterbored holes are.
- Bearings and washers are simplified: curved and wave washers are drawn flat, bearing cages
  and seals are not modelled.
- A washer cannot be slipped under a screw that is already placed: place the washer first.
  Nothing can be stacked on a tapered square washer.
- Next families: hex bolts and screws, nuts.
- Hole Wizard / Smart Fastener hole series are not covered.
