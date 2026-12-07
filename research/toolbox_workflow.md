# How SolidWorks Toolbox works, and how it maps to FreeCAD 26.3

## SolidWorks Toolbox: user workflow

1. **Browse.** Task Pane > Design Library > Toolbox. Tree: Standard (ISO, DIN, ANSI Inch, ...) >
   Category (bolts and screws, nuts, washers, bearings, pins, ...) > Sub-category > Part type (icon grid).
2. **Drag into the assembly.** The part follows the cursor. Hovering over a compatible circular edge
   (hole edge, counterbore inset edge) snaps it; on drop, SolidWorks adds **concentric + coincident**
   mates automatically (screw can still spin).
3. **Auto-size.** When dropped on a hole, Toolbox picks the size (and for Smart Fasteners the length)
   that fits the hole. Applies to bolts/screws, nuts, washers, pins, retaining rings, bearings, O-rings.
   Length rule (Smart Fasteners): next smaller standard length for a blind hole, next longer for a
   through hole.
4. **PropertyManager.** After dropping, a panel sets Size, Length, Thread length, Drive type,
   thread display (simplified / cosmetic / schematic), part number, description. Clicking OK inserts;
   the panel stays open to drop more of the same.
5. **Edit later.** Right-click the component > Edit Toolbox Definition reopens the same panel and
   changes size/length in place; mates stay.
6. **Storage.** Toolbox templates hold no sizes. Each size is generated on demand from the size tables
   (`swbrowser.sldedb`, SQLite) and stored either as a configuration of one part file (default) or as
   separate part files ("Create Parts").
7. **Admin.** Configure Toolbox enables/disables standards, sizes and lengths, and sets part numbers.

Sources: [Hawk Ridge: Toolbox fasteners](https://hawkridgesys.com/blog/solidworks-toolbox-manage-automate-fasteners),
[Toolbox auto sizing](https://help.solidworks.com/2018/English/SolidWorks/toolbox/t_toolbox_auto_sizing.htm),
[Toolbox overview](https://help.solidworks.com/2022/English/SolidWorks/toolbox/c_toolbox_overview.htm),
[Configs vs parts](https://help.solidworks.com/2022/English/SolidWorks/toolbox/c_toolbox_admin_concepts_configs_vs_parts.htm),
[Smart Fasteners overview](https://help.solidworks.com/2017/English/SolidWorks/sldworks/c_Smart_Fasteners_Overview.htm),
[Hole Series Smart Fasteners](https://help.solidworks.com/2025/English/SolidWorks/sldworks/HIDD_DVE_HOLESERIES_SF.htm),
[Fasteners and Design Library (LibreTexts)](https://workforce.libretexts.org/Courses/Northeast_Wisconsin_Technical_College/Introduction_to_SolidWorks_(NWTC)/07%3A_Assembly_Modeling/7.05%3A_Fasteners_and_Design_Library).

## FreeCAD 26.3 equivalents

| Toolbox behaviour | FreeCAD implementation |
|---|---|
| Design Library tree | Dock widget (Qt) with Standard > Category > Type tree |
| Drag into assembly | QDrag from the tree, drop handler on the 3D view viewport |
| Snap to hole edge | `view.getObjectInfo(pos)` during drag; accept circular edges |
| Concentric + coincident | Assembly workbench **Revolute** joint between the screw's head-seat edge and the hole edge (aligns axis and seat plane, leaves spin free) |
| Auto-size | Hole edge radius > nearest standard thread size |
| PropertyManager / Edit Toolbox Definition | Task panel bound to the part's properties (Standard, Size, Length, ...) |
| Size generated on demand | `App::FeaturePython` part; `execute()` rebuilds the shape from the size table |
| Size tables | `data/fctoolbox.sqlite`, extracted from `swbrowser.sqlite` and completed from published standards |

Assembly joint API (from `Mod/Assembly/JointObject.py` and `AssemblyTests/TestCore.py`):

```python
joint = assembly.Joints.newObject("App::FeaturePython", "Joint")  # JointGroup inside the assembly
JointObject.Joint(joint, JointObject.JointTypes.index("Revolute"))
joint.Reference1 = (hole_obj, ["Edge12", "Edge12"])   # circular edge -> JCS at its centre, Z on its axis
joint.Reference2 = (screw_obj, ["Edge3", "Edge3"])
```
