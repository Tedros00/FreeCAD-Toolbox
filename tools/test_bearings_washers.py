"""Headless tests for bearings and washers. Run: freecadcmd.exe tools/test_bearings_washers.py
FCTB_FULL=1 builds every size instead of a sample."""
import os
import sys
import time
import traceback  # noqa

ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "FCToolbox") \
    if "__file__" in dir() else r"C:\Users\User\Projects\FreeCAD port\FCToolbox"
sys.path.insert(0, ADDON)

from fctoolbox import db, families  # noqa: E402

failures = []
FULL = os.environ.get("FCTB_FULL") == "1"

print("== generator sweep")
t0 = time.time()
count = {}
for pid in db.ported_types():
    pt = db.part_type(pid)
    fam = families.get(pt["family"])
    if fam.KIND != "bearing":
        continue
    sizes = db.sizes(pid)
    if not sizes:
        failures.append(f"{pid}: no sizes")
        continue
    pick = sizes if FULL else [sizes[int(i * (len(sizes) - 1) / 7)] for i in range(8)]
    for label, base, p in pick:
        try:
            shape = fam.build(p, None, None, {"display": "Detailed"})
            bb = shape.optimalBoundingBox(True, False)
            problems = []
            if not shape.isValid():
                problems.append("invalid shape")
            if abs(bb.ZMin) > 0.02 * p["w"] + 1e-3 or abs(bb.ZMax - p["w"]) > 0.02 * p["w"] + 1e-3:
                problems.append(f"height {bb.ZMin:.3f}..{bb.ZMax:.3f} vs {p['w']}")
            if abs(bb.XMax - p["od"] / 2) > 0.02 * p["od"] + 1e-3:
                problems.append(f"outer radius {bb.XMax:.3f} vs {p['od'] / 2}")
            if any(s.Volume <= 0 for s in shape.Solids) or not shape.Solids:
                problems.append("empty or inverted solid")
            if not fam.mate_edge(shape, p):
                problems.append("no mate edge")
            if problems:
                failures.append(f"{pt['family']} {pid} {label}: {'; '.join(problems)}")
            count[pt["family"]] = count.get(pt["family"], 0) + 1
        except Exception as e:
            failures.append(f"{pt['family']} {pid} {label}: {type(e).__name__}: {e}")
print("  ", count, f"{time.time() - t0:.0f}s")

# ------------------------------------------------------------- bearing auto-fit + auto-mate
print("== bearing mating")
import FreeCAD as App  # noqa: E402
import Part  # noqa: E402
import JointObject  # noqa: E402
from fctoolbox import placement  # noqa: E402

V = App.Vector
doc = App.newDocument("Bearings")
asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
jg = asm.newObject("Assembly::JointGroup", "Joints")


def check(cond, msg):
    if not cond:
        failures.append(msg)
    return cond


def add_part(name, shape, plc, ground=False):
    o = asm.newObject("Part::Feature", name)
    o.Shape = shape
    o.Placement = plc
    if ground:
        g = jg.newObject("App::FeaturePython", f"Ground{name}")
        JointObject.GroundedJoint(g, o)
    return o


def edge_at(obj, c_local, radius):
    for i, e in enumerate(obj.Shape.Edges):
        c = getattr(e, "Curve", None)
        if c is not None and c.TypeId == "Part::GeomCircle" and abs(c.Radius - radius) < 1e-6:
            if (obj.Placement.inverse().multVec(c.Center) - c_local).Length < 1e-6:
                return f"Edge{i + 1}"
    return None


# stepped shaft: collar d50 z0..10, journal d40 z10..40 with a 1 mm end chamfer
journal = Part.makeCylinder(20, 30, V(0, 0, 10))
journal = journal.makeChamfer(1.0, [e for e in journal.Edges if abs(e.BoundBox.ZMin - 40) < 1e-6
                                    and abs(e.BoundBox.ZMax - 40) < 1e-6])
shaft = add_part("Shaft", Part.makeCylinder(25, 10).fuse(journal).removeSplitter(),
                 App.Placement(V(200, 0, 0), App.Rotation(V(0, 1, 0), 90)), ground=True)
# housing: d68 pocket 20 deep from the top, d50 through below it
box = Part.makeBox(100, 100, 30, V(-50, -50, 0))
box = box.cut(Part.makeCylinder(34, 21, V(0, 0, 10))).cut(Part.makeCylinder(25, 32, V(0, 0, -1)))
house = add_part("Housing", box, App.Placement(V(0, 200, 0), App.Rotation(V(1, 0, 0), 30)), ground=True)
# plate with a plain d62 through bore
plate = add_part("Plate", Part.makeBox(90, 90, 16, V(-45, -45, 0)).cut(Part.makeCylinder(31, 18, V(0, 0, -1))),
                 App.Placement(V(-200, 0, 0), App.Rotation()), ground=True)
doc.recompute()

iso = db.find_type("ISO", "Radial Ball Bearing")
check(iso is not None, "ISO radial ball bearing type not found")
# name, part, edge centre, edge radius, fit key, diameter, seat (local), direction (local)
cases = [
    ("shaft shoulder", shaft, V(0, 0, 10), 20, "d", 40, V(0, 0, 10), V(0, 0, 1)),
    ("chamfered shaft end", shaft, V(0, 0, 40), 19, "d", 40, V(0, 0, 10), V(0, 0, 1)),
    ("housing top rim", house, V(0, 0, 30), 34, "od", 68, V(0, 0, 10), V(0, 0, 1)),
    ("housing floor edge", house, V(0, 0, 10), 34, "od", 68, V(0, 0, 10), V(0, 0, 1)),
    ("plain bore top", plate, V(0, 0, 16), 31, "od", 62, V(0, 0, 16), V(0, 0, -1)),
    ("plain bore bottom", plate, V(0, 0, 0), 31, "od", 62, V(0, 0, 0), V(0, 0, 1)),
]
made = []
for name, part, c, r, key, dia, seat, direction in cases:
    e = edge_at(part, c, r)
    if not check(e is not None, f"{name}: edge not found"):
        continue
    try:
        obj, joint, info = placement.insert_on_hole(iso, asm, f"{part.Name}.{e}", assembly=asm)
        doc.recompute()
        asm.solve()
    except Exception:
        failures.append(f"{name}: {traceback.format_exc()}")
        continue
    p = obj.Proxy.params(obj)[1]
    gp = obj.getGlobalPlacement()
    want_seat = part.Placement.multVec(seat)
    want_dir = part.Placement.Rotation.multVec(direction)
    print(f"   {name}: shaft={info['shaft']} dia={info['diameter']:.1f} -> {obj.Size}")
    check(abs(p[key] - dia) < 1e-6, f"{name}: {key}={p[key]} expected {dia}")
    check((gp.Base - want_seat).Length < 1e-4, f"{name}: seat {gp.Base} != {want_seat}")
    check((gp.Rotation.multVec(V(0, 0, 1)) - want_dir).Length < 1e-4, f"{name}: points the wrong way")
    check(joint is not None and joint.JointType == "Revolute", f"{name}: no joint")
    made.append((name, obj, want_seat, want_dir))

if made:
    name, obj, want_seat, want_dir = made[0]
    sizes = [lbl for lbl, _, p in db.sizes(iso) if abs(p["d"] - 40) < 1e-6]
    other = sizes[-1]
    obj.Size = other
    doc.recompute()
    asm.solve()
    gp = obj.getGlobalPlacement()
    check(obj.Size == other and (gp.Base - want_seat).Length < 1e-4
          and (gp.Rotation.multVec(V(0, 0, 1)) - want_dir).Length < 1e-4, "resized bearing left its seat")
    obj.Display = "Simplified"
    doc.recompute()
    asm.solve()
    check(len(obj.Shape.Solids) == 1 and (obj.getGlobalPlacement().Base - want_seat).Length < 1e-4,
          "simplified display")
    for display in ("Detailed", "Simplified", "Detailed"):
        obj.Display = display
        doc.recompute()
        asm.solve()
        gp = obj.getGlobalPlacement()
        refs = [j.Reference2[1][0] for j in jg.Group
                if getattr(j, "JointType", "") == "Revolute" and j.Reference2[0] == obj]
        check(refs == [obj.MateEdge], f"after {display}: joint uses {refs}, mate edge is {obj.MateEdge}")
        check((gp.Base - want_seat).Length < 1e-4 and (gp.Rotation.multVec(V(0, 0, 1)) - want_dir).Length < 1e-4,
              f"after {display}: bearing moved")
    print(f"   resized/simplified: {obj.Label}")
App.closeDocument(doc.Name)

# ------------------------------------------------------------- washers
print("== washer generator sweep (every size)")
wcount = {}
for pid in db.ported_types():
    pt = db.part_type(pid)
    fam = families.get(pt["family"])
    if fam.KIND != "washer":
        continue
    for label, base, p in db.sizes(pid):
        try:
            shape = fam.build(p)
            bb = shape.optimalBoundingBox(True, False)
            problems = []
            if not shape.isValid() or len(shape.Solids) != 1:
                problems.append(f"invalid shape ({len(shape.Solids)} solids)")
            if abs(bb.ZMin) > 1e-3:
                problems.append(f"does not sit on z=0 ({bb.ZMin})")
            if not fam.mate_edge(shape, p):
                problems.append("no mate edge")
            if not p.get("taper") and not placement.axial_edge(shape, fam.top_height(p), 1e-4):
                problems.append("no top edge to stack on")
            if problems:
                failures.append(f"{pt['family']} {pid} {label}: {'; '.join(problems)}")
            wcount[pt["family"]] = wcount.get(pt["family"], 0) + 1
        except Exception as e:
            failures.append(f"{pt['family']} {pid} {label}: {type(e).__name__}: {e}")
print("  ", wcount)

print("== washer mating and stacking")
doc = App.newDocument("Washers")
asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
jg = asm.newObject("Assembly::JointGroup", "Joints")
block = Part.makeBox(60, 40, 10).cut(Part.makeCylinder(3.3, 12, V(15, 20, -1)))
block = block.cut(Part.makeCylinder(4.5, 12, V(40, 20, -1)))
plate = add_part("Plate", block, App.Placement(V(10, -20, 5), App.Rotation(V(1, 1, 0), 40)), ground=True)
pin = add_part("Pin", Part.makeCylinder(15, 5).fuse(Part.makeCylinder(4, 25, V(0, 0, 5))).removeSplitter(),
               App.Placement(V(150, 0, 0), App.Rotation()), ground=True)
doc.recompute()
washer_type = db.find_type("ISO", "7089")
screw_type = db.find_type("ISO", "4762")


def seated(obj, want_seat, want_dir, name):
    gp = obj.getGlobalPlacement()
    check((gp.Base - want_seat).Length < 1e-4, f"{name}: seat {gp.Base} != {want_seat}")
    check((gp.Rotation.multVec(V(0, 0, 1)) - want_dir).Length < 1e-4, f"{name}: points the wrong way")


up = plate.Placement.Rotation.multVec(V(0, 0, 1))
try:
    e = edge_at(plate, V(15, 20, 10), 3.3)
    w1, j1, h1 = placement.insert_on_hole(washer_type, asm, f"Plate.{e}", assembly=asm)
    doc.recompute(); asm.solve()
    p1 = w1.Proxy.params(w1)[1]
    print(f"   washer on 6.6 hole: {w1.Size}, hole depth {w1.HoleDepth}")
    check(abs(p1["d"] - 6) < 1e-6, f"washer size for 6.6 hole: {w1.Size}")
    seated(w1, plate.Placement.multVec(V(15, 20, 10)), up, "washer on hole")
    top1 = plate.Placement.multVec(V(15, 20, 10 + p1["h"]))
    # second washer on top of the first (pick the first one by its face)
    w2, j2, h2 = placement.insert_on_hole(washer_type, asm,
                                          placement.resolve_target(asm, f"{w1.Name}.Face1"), assembly=asm)
    doc.recompute(); asm.solve()
    seated(w2, top1, up, "washer on washer")
    top2 = plate.Placement.multVec(V(15, 20, 10 + 2 * p1["h"]))
    target = placement.resolve_target(asm, f"{w2.Name}.Face2")
    s, j3, h3 = placement.insert_on_hole(screw_type, asm, target, assembly=asm)
    doc.recompute(); asm.solve()
    print(f"   screw on two washers: {s.Size} x {s.Length} (grip {h3['depth']:.2f})")
    check(s.Size == "M6", f"screw on washers: size {s.Size}")
    check(abs(h3["depth"] - (10 + 2 * p1["h"])) < 1e-4, f"screw on washers: grip {h3['depth']}")
    check(float(s.Length) >= h3["depth"] - 1e-6 and float(s.Length) > 10, f"screw on washers: length {s.Length}")
    seated(s, top2, up, "screw on washers")
    # resizing the washer under it moves the screw with the washer top
    w2.Size = [lbl for lbl, _, p in db.sizes(washer_type) if abs(p["d"] - 12) < 1e-6][0]
    doc.recompute(); asm.solve()
    h12 = w2.Proxy.params(w2)[1]["h"]
    seated(s, plate.Placement.multVec(V(15, 20, 10 + p1["h"] + h12)), up, "screw follows a thicker washer")
    # washer on a shaft shoulder
    e = edge_at(pin, V(0, 0, 5), 4)
    w3, j4, h4 = placement.insert_on_hole(washer_type, asm, f"Pin.{e}", assembly=asm)
    doc.recompute(); asm.solve()
    p3 = w3.Proxy.params(w3)[1]
    print(f"   washer on 8 mm pin: {w3.Size}")
    check(abs(p3["d"] - 8) < 1e-6, f"washer on pin: {w3.Size}")
    seated(w3, V(150, 0, 5), V(0, 0, 1), "washer on pin")
except Exception:
    failures.append("washer mating: " + traceback.format_exc())
App.closeDocument(doc.Name)

print("\nFAILURES:", len(failures))
from collections import Counter  # noqa: E402
for k, v in Counter(f.split(" ")[0] + " / " + f.split(": ", 1)[-1][:22] for f in failures).most_common(25):
    print(f"  {v:5d}  {k}")
for f in failures[:15]:
    print(" -", f)
