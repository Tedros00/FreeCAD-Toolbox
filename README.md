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
| Hex bolts and screws (101 types) | Done |
| Nuts (226 of 298 types) | Done |
| Gears: spur, helical, internal, rack, bevel, miter | Done |
| Sprockets: roller and silent chain | Done |
| Timing pulleys | To be explored |
| Other fasteners and parts (button/countersunk heads, pins, rings, ...) | Not started |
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
   **Bolts:** hex bolts behave like the socket screws. For any screw the length follows the
   holes through all the parts stacked on the joint (two flanges, a cover on a tapped body).
   **Nuts:** drag onto a hole edge on the far face, onto a washer or another nut, onto a plain
   stud, or straight onto a placed bolt: the nut goes where the bolt comes out. A washer
   dropped on a bolt goes there too. A bolt too short for its nut is lengthened to the next
   standard length (a note appears in the Report view).
   **Gears:** the Size list is the module (diametral pitch for ANSI inch). The panel also has
   teeth, pressure angle, face width, hub, shaft diameter, keyway and, per type, helix, outside
   diameter, mating teeth and mounting distance; "Auto" lets the Toolbox pick. Drag onto a shaft
   and the bore is matched to it; an internal gear dropped into a bore takes the bore as its
   outside diameter. Gears are not mated to each other: place them on shafts at the right centre
   distance and add an Assembly gear joint if you want them to turn together.
   **Sprockets:** the Size list is the chain number (default 08B / #40). The panel has teeth,
   hub, shaft diameter, keyway and, for ANSI/JIS roller chain, the number of strands. Drag onto a
   shaft and the bore is matched; teeth are added if the shaft would not fit.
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
| Hex bolts and screws: plain, washer face, flange, heavy, structural, fit | 101 | 1,433 |
| Hex nuts: plain, thin, flange, slotted, castle, cap, prevailing torque | 217 | 2,801 |
| Square nuts | 9 | 106 |
| Gears: spur, helical, internal, rack, straight bevel gear and pinion, miter | 44 | module / DP list, any tooth count |
| Sprockets: roller chain (1 to 8 strands), conveyor, welded, heavy offset, detachable link, silent chain | 21 | 424 chain sizes, any tooth count |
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
double-direction thrust bearing, tab washers, GB circlips and special washers, two washer
tables without usable dimensions, and PEM clinch, wing, round, T, eye, weld, rivet and knurled
nuts. Everything else in the Toolbox is catalogued in the browser
(grey) and inventoried in `research/inventory.md`.
## Layout

- `FCToolbox/`: the addon
  - `fctoolbox/families/`: geometry generators (`socket_head_cap_screw.py`, `hex_fasteners.py`,
    `bearings.py`, `washers.py`, `gears.py`, `sprockets.py`)
  - `fctoolbox/feature.py`: the parametric part object (Size/Length drop-downs, regenerates in place)
  - `fctoolbox/placement.py`: snapping, hole/shaft analysis, stacking, auto-size/length, joints
  - `fctoolbox/gui/`: browser dock, drag-and-drop, task panel, commands
  - `data/fctoolbox.sqlite`: normalised size tables (mm); `data/data_quality.txt`
- `data/swbrowser.sqlite`: copy of the SolidWorks Toolbox DB (`C:\SOLIDWORKS Data\lang\english\swbrowser.sldedb`)
- `tools/`: `build_db.py` (rebuild the addon DB, with `bearing_data.py`, `washer_data.py`,
  `fastener_data.py`, `gear_data.py`, `sprocket_data.py`),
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
& 'C:\Program Files\FreeCAD 26.3\bin\freecad.exe' tools\test_gui_bolts.py
& 'C:\Program Files\FreeCAD 26.3\bin\freecadcmd.exe' tools\test_gears.py
& 'C:\Program Files\FreeCAD 26.3\bin\freecad.exe' tools\test_gui_gears.py
& 'C:\Program Files\FreeCAD 26.3\bin\freecad.exe' tools\test_gui_sprockets.py
```

Last run (2026-12-07): all eight 0 failures. Meshing spur and internal gear pairs and chain
rollers in sprocket gaps do not overlap. Every chain size is built. `test_gears.py` takes about
four minutes. Screws: every shape of all 15 socket head types.
Washers, nuts and hex bolts: every size (bolts at one length each). Bearings: 8 sizes per type (1,280 shapes), not all 53,000. Mating tested on moved and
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
- GB hex bolt tables omit head height and width across flats: the ISO 4014/4017 values for the
  same diameter are used. A few KS/GB nut tables omit the height: derived from the diameter
  (listed in `data_quality.txt`).
- Nut threads are drawn as a bore at the minor diameter, so a nut overlaps its bolt's shank,
  as simplified threads do.
- Gear tooth forms are true involutes; roots are not filleted. Bevel teeth use the back-cone
  approximation. Gear tie bars (two-gear helper parts) are not ported.
- Helical gears treat the module as the normal module (pitch diameter = m z / cos helix); a
  "Module is: Transverse" setting is there if that does not match your SolidWorks parts. Not
  checked against a SolidWorks-generated gear.
- Roller sprocket teeth follow the ISO 606 form. Conveyor, welded, offset and detachable-link
  sprockets use the same form from their roller size; silent-chain teeth are straight-sided
  approximations.
- Next: a look at timing pulleys. The Toolbox has them only for inch belts (MXL to XXH).
- Hole Wizard / Smart Fastener hole series are not covered.
