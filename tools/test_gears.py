"""Headless gear tests. Run: freecadcmd.exe tools/test_gears.py"""
import math
import os
import sys
import time
import traceback

ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "FCToolbox") \
    if "__file__" in dir() else r"C:\Users\User\Projects\FreeCAD port\FCToolbox"
sys.path.insert(0, ADDON)

import FreeCAD as App  # noqa: E402
import Part  # noqa: E402
import JointObject  # noqa: E402
from fctoolbox import db, families, placement  # noqa: E402
from fctoolbox.feature import make  # noqa: E402

V = App.Vector
failures = []


def check(cond, msg):
    if not cond:
        failures.append(msg)
    return cond


def options(fam, **over):
    o = {n.lower(): (c[0] if k == "enum" else d) for n, k, d, c, _ in fam.FIELDS}
    o.update(over)
    return o


def build(name, std="ISO", module="2", **over):
    pid = [p for p in db.ported_types() if db.part_type(p)["family"] == name and db.part_type(p)["standard"] == std][0]
    fam = families.get(name)
    prm = db.size_params(pid, module)[1]
    return fam, prm, fam.build(prm, None, None, options(fam, **over)), pid


def valid(shape, name):
    check(shape.isValid() and len(shape.Solids) == 1 and shape.Volume > 0,
          f"{name}: invalid ({len(shape.Solids)} solids, valid {shape.isValid()})")


print("== gear shapes")
t0 = time.time()
families_list = ["spur_gear", "helical_gear", "internal_gear", "rack_gear", "bevel_gear", "bevel_pinion", "miter_gear"]
count = 0
for name in families_list:
    for module in ("0.5", "1", "2", "5"):
        for over in ({}, {"pressureangle": "14.5"}, {"toothdisplay": "Simplified"}):
            try:
                _, _, shape, _ = build(name, module=module, **over)
                valid(shape, f"{name} m{module} {over}")
                count += 1
            except Exception as e:
                failures.append(f"{name} m{module} {over}: {type(e).__name__}: {e}")
for teeth in (8, 10, 12, 17, 40, 42, 90, 150):
    for name in ("spur_gear", "helical_gear", "bevel_gear", "miter_gear"):
        try:
            _, _, shape, _ = build(name, teeth=teeth)
            valid(shape, f"{name} {teeth}T")
            count += 1
        except Exception as e:
            failures.append(f"{name} {teeth}T: {type(e).__name__}: {e}")
for name in ("spur_gear", "helical_gear"):
    for hub in ("None", "One side", "Both sides"):
        for key in ("None", "One", "Two"):
            try:
                _, _, shape, _ = build(name, teeth=30, bore=16.0, keyway=key, hubstyle=hub)
                valid(shape, f"{name} hub {hub} key {key}")
                count += 1
            except Exception as e:
                failures.append(f"{name} hub {hub} key {key}: {type(e).__name__}: {e}")
# an inch gear
try:
    pid = [p for p in db.ported_types() if db.part_type(p)["family"] == "spur_gear"
           and db.part_type(p)["standard"] == "ANSI Inch"][0]
    fam = families.get("spur_gear")
    prm = db.size_params(pid, "12 DP")[1]
    shape = fam.build(prm, None, None, options(fam, bore=12.7, keyway="One"))
    valid(shape, "ANSI 12 DP")
    check(abs(shape.optimalBoundingBox(True, False).XMax - (25.4 / 12) * 22 / 2) < 0.05, "ANSI 12 DP outside radius")
except Exception:
    failures.append("ANSI gear: " + traceback.format_exc())
print(f"   {count} shapes in {time.time() - t0:.0f}s")

print("== gear dimensions")
fam, prm, shape, _ = build("spur_gear", teeth=24)  # m2: pitch 48, tip 52, root 43
bb = shape.optimalBoundingBox(True, False)
check(abs(bb.XMax - 26) < 0.01 and abs(bb.ZLength - 16) < 1e-3, f"spur m2 24T tip radius {bb.XMax} width {bb.ZLength}")
radii = [math.hypot(v.X, v.Y) for v in shape.Vertexes]
check(abs(min(radii) - 21.5) < 0.05, f"spur root radius {min(radii)}")
# two meshing gears at the pitch centre distance must not overlap
a = build("spur_gear", teeth=20)[2]
b = build("spur_gear", teeth=30)[2]
b.rotate(V(0, 0, 0), V(0, 0, 1), 180 + 180.0 / 30)
b.translate(V(2 * (20 + 30) / 2.0, 0, 0))
overlap = a.common(b).Volume
print(f"   20T/30T at centre distance 50: overlap {overlap:.4f} mm^3")
check(overlap < 0.5, f"meshing spur gears overlap by {overlap}")
# internal gear and pinion
ring = build("internal_gear", teeth=60)[2]
pinion = build("spur_gear", teeth=20)[2]
pinion.translate(V(2 * (60 - 20) / 2.0, 0, 0))
overlap = ring.common(pinion).Volume
best = min(ring.common(pinion.copy()).Volume, overlap)
for turn in (4.5, 9.0, 13.5):  # the phase that meshes depends on the tooth counts
    p2 = build("spur_gear", teeth=20)[2]
    p2.rotate(V(0, 0, 0), V(0, 0, 1), turn)
    p2.translate(V(40, 0, 0))
    best = min(best, ring.common(p2).Volume)
print(f"   60T internal with 20T pinion: least overlap {best:.4f} mm^3")
check(best < 1.0, f"internal gear overlap {best}")
hel = build("helical_gear", teeth=20)[2]
tip = max(math.hypot(v.X, v.Y) for v in hel.Vertexes)
want = 20 * 2 / math.cos(math.radians(45)) / 2 + 2
print(f"   helical 20T tip radius {tip:.3f} (expected {want:.3f}), box {hel.optimalBoundingBox(True, False).XMax:.3f}")
check(abs(tip - want) < 0.05, f"helical normal module tip radius {tip} vs {want}")

print("== gears on shafts")
doc = App.newDocument("Gears")
asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
jg = asm.newObject("Assembly::JointGroup", "Joints")


def add_part(name, shape, plc):
    o = asm.newObject("Part::Feature", name)
    o.Shape = shape
    o.Placement = plc
    g = jg.newObject("App::FeaturePython", "Ground" + name)
    JointObject.GroundedJoint(g, o)
    return o


def edge_at(obj, c_local, radius):
    for i, e in enumerate(obj.Shape.Edges):
        c = getattr(e, "Curve", None)
        if c is not None and c.TypeId == "Part::GeomCircle" and abs(c.Radius - radius) < 1e-6:
            if (obj.Placement.inverse().multVec(c.Center) - c_local).Length < 1e-6:
                return f"Edge{i + 1}"
    return None


tilt = App.Placement(V(10, 5, 0), App.Rotation(V(1, 0, 0), 35))
shaft = add_part("Shaft", Part.makeCylinder(12, 5).fuse(Part.makeCylinder(8, 40, V(0, 0, 5))).removeSplitter(), tilt)
house = add_part("House", Part.makeBox(200, 200, 20, V(200, -100, 0)).cut(Part.makeCylinder(75, 22, V(300, 0, -1))),
                 App.Placement())
doc.recompute()
up = tilt.Rotation.multVec(V(0, 0, 1))
try:
    for name in ("spur_gear", "helical_gear", "bevel_gear", "miter_gear"):
        pid = build(name)[3]
        e = edge_at(shaft, V(0, 0, 5), 8)
        obj, joint, info = placement.insert_on_hole(pid, asm, f"Shaft.{e}", assembly=asm)
        doc.recompute()
        asm.solve()
        gp = obj.getGlobalPlacement()
        print(f"   {name}: {obj.Label}, bore {obj.Bore:g}")
        check(abs(obj.Bore - 16) < 1e-6, f"{name}: bore {obj.Bore}")
        check((gp.Base - tilt.multVec(V(0, 0, 5))).Length < 1e-4 and (gp.Rotation.multVec(V(0, 0, 1)) - up).Length < 1e-4,
              f"{name}: not seated on the shoulder")
        check(joint is not None, f"{name}: no joint")
        # change teeth, keyway and module after placing: stays mated
        obj.Teeth = 32
        obj.Keyway = "One"
        obj.Size = "2.5"
        doc.recompute()
        asm.solve()
        gp = obj.getGlobalPlacement()
        refs = [j.Reference2[1][0] for j in jg.Group if getattr(j, "JointType", "") == "Revolute" and j.Reference2[0] == obj]
        check(refs == [obj.MateEdge], f"{name}: joint edge {refs} vs {obj.MateEdge}")
        check((gp.Base - tilt.multVec(V(0, 0, 5))).Length < 1e-4, f"{name}: moved after editing")
        check(obj.Shape.isValid() and len(obj.Shape.Solids) == 1, f"{name}: edited shape invalid")
        bad = [j.Label for j in jg.Group if "Invalid" in j.State or "Error" in j.State]
        check(not bad, f"{name}: joints in error after editing: {bad}")
    pid = build("internal_gear")[3]
    e = edge_at(house, V(300, 0, 20), 75)
    obj, joint, info = placement.insert_on_hole(pid, asm, f"House.{e}", assembly=asm)
    doc.recompute()
    bb = obj.Shape.optimalBoundingBox(True, False)
    print(f"   internal gear in 150 bore: {obj.Label}, outside {obj.OutsideDiameter:g}")
    check(abs(obj.OutsideDiameter - 150) < 1e-6 and abs(bb.XLength - 150) < 0.05, "internal gear fits the bore")
    rack = build("rack_gear")[3]
    r = make(rack, size="2", doc=doc)
    check(r.Shape.isValid() and r.MateEdge == "", "rack placed free")
except Exception:
    failures.append("gear placement: " + traceback.format_exc())
App.closeDocument(doc.Name)

print("== sprockets (every chain size)")
count = 0
t0 = time.time()
for pid in db.ported_types():
    pt = db.part_type(pid)
    if not pt["family"].endswith("sprocket"):
        continue
    fam = families.get(pt["family"])
    for i, (label, base, p) in enumerate(db.sizes(pid)):
        try:
            over = {}
            if i % 5 == 1:
                over = {"hubstyle": "One side", "bore": 0.3 * fam.root_diameter(p, 17), "keyway": "One"}
            if pt["family"] == "strand_sprocket" and i % 4 == 0:
                over["strands"] = "3"
            shape = fam.build(p, None, None, options(fam, **over))
            valid(shape, f"{pt['standard']} {pt['title']} {label} {over}")
            count += 1
        except Exception as e:
            failures.append(f"{pt['family']} {pt['standard']} {label}: {type(e).__name__}: {e}")
print(f"   {count} sprockets in {time.time() - t0:.0f}s")
iso = db.find_type("ISO", "Simple ISO 606")
fam = families.get("roller_sprocket")
prm = db.size_params(iso, "08B-1")[1]  # 1/2 inch pitch, 8.51 roller
for z in (9, 17, 38, 90):
    s = fam.build(prm, None, None, options(fam, teeth=z))
    Rp = prm["pitch"] / math.sin(math.pi / z) / 2
    radii = [math.hypot(v.X, v.Y) for v in s.Vertexes]
    valid(s, f"08B {z}T")
    # a roller of the chain must sit in a tooth gap without cutting into the teeth
    roller = Part.makeCylinder(prm["roller"] / 2, prm["tooth_w"], V(Rp, 0, 0))
    overlap = s.common(roller).Volume
    check(overlap < 0.5, f"08B {z}T: roller does not seat, overlap {overlap:.2f}")
    print(f"   08B {z}T: pitch dia {2 * Rp:.2f}, outside {2 * max(radii):.2f}, roller overlap {overlap:.4f}")

doc = App.newDocument("Sprockets")
asm = doc.addObject("Assembly::AssemblyObject", "Assembly")
jg = asm.newObject("Assembly::JointGroup", "Joints")
try:
    shaft = add_part("Shaft", Part.makeCylinder(20, 5).fuse(Part.makeCylinder(12.5, 40, V(0, 0, 5))).removeSplitter(),
                     App.Placement(V(0, 0, 0), App.Rotation(V(0, 1, 0), 90)))
    doc.recompute()
    e = edge_at(shaft, V(0, 0, 5), 12.5)
    obj, joint, info = placement.insert_on_hole(iso, asm, f"Shaft.{e}", assembly=asm)
    doc.recompute(); asm.solve()
    print(f"   on a 25 mm shaft: {obj.Label}, bore {obj.Bore:g}")
    want = App.Rotation(V(0, 1, 0), 90).multVec(V(0, 0, 1))
    check(abs(obj.Bore - 25) < 1e-6 and joint is not None, f"sprocket bore/joint {obj.Bore}")
    check((obj.getGlobalPlacement().Base - V(5, 0, 0)).Length < 1e-4
          and (obj.getGlobalPlacement().Rotation.multVec(V(0, 0, 1)) - want).Length < 1e-4, "sprocket seated")
    obj.Teeth = 30
    obj.HubStyle = "Both sides"
    doc.recompute(); asm.solve()
    check(obj.Shape.isValid() and (obj.getGlobalPlacement().Base - V(5, 0, 0)).Length < 1e-4, "sprocket after edit")
except Exception:
    failures.append("sprocket placement: " + traceback.format_exc())
App.closeDocument(doc.Name)

print("\nFAILURES:", len(failures))
for f in failures[:30]:
    print(" -", f)
