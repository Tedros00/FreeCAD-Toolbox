"""Headless tests for FCToolbox. Run: freecadcmd.exe tools/test_headless.py"""
import os
import sys
import traceback

ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "FCToolbox") \
    if "__file__" in dir() else r"C:\Users\User\Projects\FreeCAD port\FCToolbox"
ADDON = os.environ.get("FCTOOLBOX_DIR", ADDON)
sys.path.insert(0, ADDON)

import FreeCAD as App
import Part

from fctoolbox import db, families
from fctoolbox.feature import make
from fctoolbox import placement

failures = []
V = App.Vector


def check(cond, msg):
    if not cond:
        failures.append(msg)
    return cond


# ------------------------------------------------------------- 1. every size of every type
print("== generator sweep")
n = 0
for pid in db.ported_types():
    pt = db.part_type(pid)
    if pt["family"] != "socket_head_cap_screw":
        continue  # bearings and washers: test_bearings_washers.py
    fam = families.get(pt["family"])
    for label, base, prm in db.sizes(pid):
        lens = db.lengths(pid, base) or [(4 * prm["d"], None)]
        picks = {lens[0], lens[-1], lens[len(lens) // 2]}
        for L, b in sorted(picks):
            for disp in ("Simplified", "Cosmetic"):
                tag = f"{pid} {label} L={L} {disp}"
                try:
                    sh = fam.build(prm, L, b, {"thread_display": disp})
                except Exception as e:
                    failures.append(f"{tag}: build error {e}")
                    continue
                n += 1
                bb = sh.optimalBoundingBox(True, False)
                check(sh.isValid(), f"{tag}: invalid shape")
                check(len(sh.Solids) == 1, f"{tag}: {len(sh.Solids)} solids")
                check(abs(bb.ZMin + L) < 1e-3, f"{tag}: ZMin {bb.ZMin:.3f} != {-L}")
                check(abs(bb.ZMax - prm["k"]) < 1e-3, f"{tag}: ZMax {bb.ZMax:.3f} != {prm['k']}")
                check(abs(bb.XMax - prm["dk"] / 2) < 1e-3, f"{tag}: head radius {bb.XMax:.3f}")
                check(sh.Volume > 0, f"{tag}: zero volume")
                check(fam.mate_edge(sh, prm) != "", f"{tag}: no seat edge")
print(f"   built {n} shapes")

# ------------------------------------------------------------- 2. feature behaviour
print("== feature")
doc = App.newDocument("FCToolboxTest")
iso = db.find_type("ISO", "4762")
check(iso is not None, "ISO 4762 type not found")
s = make(iso, size="M6", length=20, doc=doc)
check(s.Size == "M6" and s.Length == "20", f"initial size/length {s.Size} {s.Length}")
check(abs(s.Shape.BoundBox.ZMin + 20) < 1e-6, "M6x20 length wrong")
s.Size = "M8"
doc.recompute()
check(s.Size == "M8", "size change")
check(abs(float(s.Length) - 20) < 1e-9, f"length kept near 20 after size change: {s.Length}")
check(abs(s.Shape.optimalBoundingBox(True, False).XMax - 6.5) < 1e-3, "M8 head radius")
print("  ", s.Label, "|", s.Designation, "| thread", s.ThreadLength)

# ------------------------------------------------------------- 3. auto-size + auto-mate in an assembly
print("== assembly auto-mate")
import JointObject
import UtilsAssembly

asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
jg = asm.newObject("Assembly::JointGroup", "Joints")
plate = asm.newObject("Part::Feature", "Plate")
box = Part.makeBox(60, 40, 10)
box = box.cut(Part.makeCylinder(3.3, 12, V(15, 20, -1)))           # M6 clearance, through
box = box.cut(Part.makeCylinder(2.5, 8, V(35, 20, 2)))             # M6 tap drill, 8 deep blind
cb = Part.makeCylinder(5.5, 6.4, V(50, 20, 3.6))                   # M6 counterbore
box = box.cut(cb).cut(Part.makeCylinder(3.3, 12, V(50, 20, -1)))
plate.Shape = box
plate.Placement = App.Placement(V(100, 0, 0), App.Rotation(V(1, 0, 0), 90))  # rotated + moved
g = jg.newObject("App::FeaturePython", "GroundedJoint")
JointObject.GroundedJoint(g, plate)
doc.recompute()


def edge_at(obj, center_local, radius):
    for i, e in enumerate(obj.Shape.Edges):
        c = getattr(e, "Curve", None)
        if c is not None and c.TypeId == "Part::GeomCircle" and abs(c.Radius - radius) < 1e-6:
            lc = obj.Placement.inverse().multVec(c.Center)
            if (lc - center_local).Length < 1e-6:
                return f"Edge{i + 1}"
    return None


cases = [
    ("through", V(15, 20, 10), 3.3, "M6", 10.0),
    ("blind tapped", V(35, 20, 10), 2.5, "M6", 10.0),       # 8 deep, but ISO 4762 M6 starts at 10
    ("counterbore floor", V(50, 20, 3.6), 5.5, "M6", 10.0),  # picks the inner hole; 3.6 grip
    # top rim of the same counterbore: sized from the 6.6 thread hole, head seated on the floor
    ("counterbore top rim", V(50, 20, 10), 5.5, "M6", 10.0, V(50, 20, 3.6)),
]
for case in cases:
    name, c_local, r, exp_size, exp_len = case[:5]
    seat_local = case[5] if len(case) > 5 else c_local
    e = edge_at(plate, c_local, r)
    if not check(e is not None, f"{name}: edge not found"):
        continue
    try:
        obj, joint, hole = placement.insert_on_hole(iso, asm, f"{plate.Name}.{e}", assembly=asm)
    except Exception:
        failures.append(f"{name}: insert error\n{traceback.format_exc()}")
        continue
    doc.recompute()
    print(f"   {name}: hole d={hole['diameter']:.2f} depth={hole['depth']} blind={hole['blind']} "
          f"-> {obj.Size} x {obj.Length}")
    check(obj.Size == exp_size, f"{name}: size {obj.Size} != {exp_size}")
    check(abs(float(obj.Length) - exp_len) < 1e-6, f"{name}: length {obj.Length} != {exp_len}")
    # seat on the hole edge plane, head outside the plate
    seat = obj.getGlobalPlacement().multVec(V(0, 0, 0))
    top_global = plate.Placement.multVec(seat_local)
    check((seat - top_global).Length < 1e-4, f"{name}: seat {seat} != {top_global}")
    head = obj.getGlobalPlacement().multVec(V(0, 0, 3))
    check(not plate.Shape.isInside(head, 1e-6, True), f"{name}: head inside the plate")
    tip = obj.getGlobalPlacement().multVec(V(0, 0, -1))
    check(not plate.Shape.isInside(tip, 1e-6, True), f"{name}: shank axis not in the hole")
    check(joint is not None and joint.JointType == "Revolute", f"{name}: no revolute joint")

# closest-fit auto-size (by thread): always a size, even for non-standard holes
print("== closest-fit auto-size")
from fctoolbox import families as _fam
_szs = db.sizes(iso)
_shcs = _fam.get("socket_head_cap_screw")
for dia, blind, exp in [(6.6, False, "M6"), (9.0, False, "M8"), (11.0, False, "M10"),
                        (13.5, False, "M12"), (7.3, False, "M6"), (8.5, False, "M8"), (8.5, True, "M10"), (8.0, False, "M8"),
                        (5.0, True, "M6"), (6.8, True, "M8"), (8.5, True, "M10"),
                        (4.2, True, "M5"), (0.3, False, _szs[0][0]), (500.0, False, _szs[-1][0])]:
    got = _shcs.auto_size(_szs, {"diameter": dia, "blind": blind})
    check(got == exp, f"auto-size {dia} {'blind' if blind else 'through'}: {got} != {exp}")

# size change keeps the joint attached
screws = [o for o in asm.Group if hasattr(o, "PartType")]
if screws:
    sc = screws[0]
    old_edge = sc.MateEdge
    sc.Size = "M5"
    doc.recompute()
    asm.solve()
    j = [o for o in jg.Group if getattr(o, "JointType", "") == "Revolute"][0]
    check(j.Reference2[1][0] == sc.MateEdge, f"joint not retargeted: {j.Reference2} vs {sc.MateEdge}")
    seat = sc.getGlobalPlacement().multVec(V(0, 0, 0))
    check((seat - plate.Placement.multVec(V(15, 20, 10))).Length < 1e-4, "seat moved after resize")
    print(f"   resized to {sc.Size}: edge {old_edge} -> {sc.MateEdge}")
    # after placement any size may be chosen, even one that does not fit the hole
    sc.Size = "M10"
    sc.Length = "30"
    doc.recompute()
    asm.solve()
    check(sc.Size == "M10" and sc.Length == "30", f"edit after placement: {sc.Size} x {sc.Length}")
    check(j.Reference2[1][0] == sc.MateEdge, "joint follows the M10 seat edge")
    seat = sc.getGlobalPlacement().multVec(V(0, 0, 0))
    check((seat - plate.Placement.multVec(V(15, 20, 10))).Length < 1e-4, "M10 still seated on the hole")

# ------------------------------------------------------------- 4. save / reload
print("== save/reload")
tmp = os.environ.get("FCTOOLBOX_TMP", os.path.join(os.environ.get("TEMP", "."), "fctoolbox_test.FCStd"))
doc.saveAs(tmp)
App.closeDocument(doc.Name)
doc2 = App.openDocument(tmp)
for o in doc2.Objects:
    if hasattr(o, "PartType"):
        o.touch()
doc2.recompute()
bad = [o.Name for o in doc2.Objects if hasattr(o, "PartType") and not o.Shape.isValid()]
check(not bad, f"invalid after reload: {bad}")
check(all(o.isValid() for o in doc2.Objects if hasattr(o, "PartType")), "objects in error after reload")
print("   reloaded", len([o for o in doc2.Objects if hasattr(o, "PartType")]), "toolbox parts")
App.closeDocument(doc2.Name)

print("\nFAILURES:", len(failures))
from collections import Counter
kinds = Counter(f.split(": ", 1)[-1].split(" ")[0] + " / " + f.split(" ")[0] for f in failures)
for k, v in kinds.most_common(30):
    print(f"  {v:5d}  {k}")
for f in failures[:25]:
    print(" -", f)
