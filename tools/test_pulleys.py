"""Timing pulley tests: every section and tooth count, groove dimensions, widths, seating.
Run: freecadcmd.exe tools/test_pulleys.py"""
import math
import os
import sys
import time

ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "FCToolbox") \
    if "__file__" in dir() else os.path.join(os.getcwd(), "FCToolbox")
sys.path.insert(0, ADDON)

import FreeCAD as App  # noqa: E402
import Part  # noqa: E402
from fctoolbox import db, placement  # noqa: E402
from fctoolbox.families.timing_pulley import outside_diameter, timing_pulley  # noqa: E402
from fctoolbox.feature import make  # noqa: E402

V = App.Vector
failures = []


def check(cond, msg):
    if not cond:
        failures.append(msg)
    return cond


def options(**over):
    o = {n.lower(): (c[0] if k == "enum" else d) for n, k, d, c, _ in timing_pulley.FIELDS}
    o.update(over)
    return o


def sound(shape):
    if not (shape.isValid() and len(shape.Solids) == 1 and shape.Volume > 0):
        return False
    try:
        shape.check(True)
    except Exception:
        return False
    return True


found = [p for p in db.ported_types() if db.part_type(p)["family"] == "timing_pulley"]
check(len(found) == 1, f"one timing pulley entry in the library ({found})")
pid = found[0]
sizes = db.sizes(pid)
check([s[0] for s in sizes] == ["MXL", "XL", "L", "H", "XH", "XXH"], f"belt sections {[s[0] for s in sizes]}")

print("== every section and listed tooth count")
t0, count = time.time(), 0
for label, _, p in sizes:
    for z in sorted(int(n) for n in p["outside"]):
        try:
            shape = timing_pulley.build(p, None, None, options(teeth=z))
            check(sound(shape), f"{label} {z}T: invalid")
            box = shape.BoundBox
            check(abs(box.XMax - (p["outside"][str(z)] / 2 + p["flange_h"])) < 1e-3,
                  f"{label} {z}T: flange diameter {2 * box.XMax}")
            count += 1
        except Exception as e:
            failures.append(f"{label} {z}T: {type(e).__name__}: {e}")
print(f"   {count} shapes in {time.time() - t0:.0f}s")

print("== options")
t0, count = time.time(), 0
for label, _, p in sizes:
    bore = round(0.4 * (outside_diameter(p, 24) - 2 * p["groove_h"]), 1)
    for over in ({"pulleystyle": "Unflanged"}, {"toothdisplay": "Simplified"}, {"teeth": 27},
                 {"bore": bore, "keyway": "One", "hubstyle": "One side"},
                 {"bore": bore, "keyway": "Two", "hubstyle": "Both sides"},
                 {"pulleystyle": "Unflanged", "hubstyle": "One side"}, {"beltwidth": p["widths"][-1][1]}):
        over = dict({"teeth": 24}, **over)
        try:
            shape = timing_pulley.build(p, None, None, options(**over))
            check(sound(shape), f"{label} {over}: invalid")
            count += 1
        except Exception as e:
            failures.append(f"{label} {over}: {type(e).__name__}: {e}")
print(f"   {count} shapes in {time.time() - t0:.0f}s")

print("== dimensions")
for label, _, p in sizes:
    for width in p["widths"]:
        for style, expect in (("Flanged", width[2] + 2 * p["flange_t"]), ("Unflanged", width[3])):
            shape = timing_pulley.build(p, None, None, options(beltwidth=width[1], pulleystyle=style))
            check(abs(shape.BoundBox.ZLength - expect) < 1e-3 and abs(shape.BoundBox.ZMin) < 1e-6,
                  f"{label} {width[0]} {style}: face {shape.BoundBox.ZLength} not {expect}")
    # the groove: depth, opening at the outside circle, floor width as the flank angle gives it
    z = 24
    shape = timing_pulley.build(p, None, None, options(teeth=z, pulleystyle="Unflanged"))
    r = outside_diameter(p, z) / 2
    mid = shape.BoundBox.ZLength / 2

    def solid(radius, y):
        return shape.isInside(V(math.sqrt(radius * radius - y * y), y, mid), 1e-6, False)

    h, w = p["groove_h"], p["groove_w"]
    flat = w / 2 - h * math.tan(math.radians(p["groove_angle"] / 2))
    check(not solid(r - 0.95 * h, 0) and solid(r - 1.05 * h, 0), f"{label}: groove depth")
    half_way = (w / 2 + flat) / 2  # on the flank, half way down
    check(not solid(r - h / 2, half_way - 0.04 * w) and solid(r - h / 2, half_way + 0.04 * w),
          f"{label}: groove flank half way down")
    check(solid(r - 0.02 * h, math.pi * r / z), f"{label}: tooth top between grooves")
    pitch_dia = z * p["pitch"] / math.pi
    check(0 < pitch_dia - 2 * r < 0.45 * p["pitch"], f"{label}: pitch line offset {pitch_dia - 2 * r}")
print("   checked")

print("== on a shaft")
doc = App.newDocument("Pulleys")
plate = doc.addObject("Part::Feature", "Shaft")
plate.Shape = Part.makeCylinder(10, 4).fuse(Part.makeCylinder(6.35, 50, V(0, 0, 4))).removeSplitter()
doc.recompute()
rim = next(f"Edge{i + 1}" for i, e in enumerate(plate.Shape.Edges)
           if hasattr(e, "Curve") and hasattr(e.Curve, "Radius") and abs(e.Curve.Radius - 6.35) < 1e-6
           and abs(e.Curve.Center.z - 4) < 1e-6)
size, length, target = placement.plan_on_hole(pid, plate, rim)
check(size in ("XL", "L") and target and abs(target["fields"]["Bore"] - 12.7) < 1e-6,
      f"shaft plan: {size} {target and target.get('fields')}")
obj = placement.insert_on_hole(pid, plate, rim, doc=doc) if hasattr(placement, "insert_on_hole") else None
if obj is not None:
    obj = obj[0] if isinstance(obj, (tuple, list)) else obj
    doc.recompute()
    check(abs(obj.Bore - 12.7) < 1e-6 and obj.Shape.isValid(), f"inserted bore {obj.Bore}")
    check((obj.Placement.Base - V(0, 0, 4)).Length < 1e-3, f"seated on the shoulder ({obj.Placement.Base})")
    check("pitch dia" in obj.Designation and obj.Label.startswith("Pulley "), f"{obj.Label} | {obj.Designation}")
    print("  ", obj.Label, "|", obj.Designation)
free = make(pid, size="H", doc=doc)
free.Teeth = 10  # fewer than any H pulley has
free.BeltWidth = 30.0
doc.recompute()
check("14T" in free.Designation and "100" in free.Designation, f"clamped teeth and nearest width: {free.Designation}")

print("\nFAILURES:", len(failures))
for f in failures[:20]:
    print(" -", f)
