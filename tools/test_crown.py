"""Crown gear tests: shapes, and meshing with a spur pinion over a roll.
Run: freecadcmd.exe tools/test_crown.py"""
import math
import os
import sys
import time

ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "FCToolbox") \
    if "__file__" in dir() else os.path.join(os.getcwd(), "FCToolbox")
sys.path.insert(0, ADDON)

import FreeCAD as App  # noqa: E402
import Part  # noqa: E402
from fctoolbox import db, families  # noqa: E402
from fctoolbox.families.crown_gear import crown_gear  # noqa: E402
from fctoolbox.families.gears import spur_gear  # noqa: E402

V = App.Vector
failures = []
PROGRESS = os.path.join(os.environ.get("FCTB_OUT", os.environ.get("TEMP", ".")), "crown_progress.log")
open(PROGRESS, "w").close()


def note(text):
    """Written at once, so a slow or stuck case can be seen while the test runs."""
    with open(PROGRESS, "a") as f:
        f.write(f"{time.strftime('%H:%M:%S')} {text}\n")



def check(cond, msg):
    if not cond:
        failures.append(msg)
    return cond


def sound(shape):
    """One valid solid that also passes the kernel's deeper check used before booleans."""
    if not (shape.isValid() and len(shape.Solids) == 1 and shape.Volume > 0):
        return False
    try:
        shape.check(True)
    except Exception:
        return False
    return True


def params(m, inch=False):
    return {"m": m, "d": m, "add": 1.0, "ded": 1.25, "bl": 0.02 * m, "std": "AI" if inch else "ISO"}


def options(fam, **over):
    o = {n.lower(): (c[0] if k == "enum" else d) for n, k, d, c, _ in fam.FIELDS}
    o.update(over)
    return o


def meshing(m, zg, zp, alpha="20", rolls=6):
    """Overlap volume between crown gear and its spur pinion at several roll positions, and the
    smallest gap between them (they must also be close, or they do not drive each other)."""
    p = params(m)
    o = options(crown_gear, teeth=zg, pinionteeth=zp, pressureangle=alpha)
    crown = crown_gear.build(p, None, None, o)
    inner, outer = crown_gear.radii(p, o)
    pitch_z = crown_gear.layout(p, o)[2]
    Rg = m * zg / 2.0
    width = outer - inner + 2 * m
    pinion = spur_gear.build(p, None, None, options(spur_gear, teeth=zp, pressureangle=alpha, facewidth=width))
    # spur gear axis Z, a tooth at angle 0: turn the axis to +Y with that tooth pointing down
    turn = App.Rotation(V(0, 1, 0), 90)  # tooth direction +X -> -Z
    tip = App.Rotation(V(1, 0, 0), -90)  # axis +Z -> +Y
    base = pinion.copy()
    base.Placement = App.Placement(V(0, 0, 0), tip.multiply(App.Rotation(V(0, 0, 1), 0)))
    first = base.copy()
    direction = first.Placement.Rotation.multVec(V(1, 0, 0))
    down = math.degrees(math.atan2(direction.x, -direction.z))
    worst, closest = 0.0, 1e9
    for k in range(rolls):
        phi = 360.0 / zp * k / rolls
        gear = pinion.copy()
        rotation = App.Rotation(V(0, 1, 0), down - phi).multiply(tip)
        gear.Placement = App.Placement(V(0, inner - m, pitch_z + m * zp / 2.0), rotation)
        face = crown.copy()
        face.rotate(V(0, 0, 0), V(0, 0, 1), -phi * zp / zg)
        worst = max(worst, face.common(gear).Volume)
        closest = min(closest, face.distToShape(gear)[0])
    return crown, worst, closest


print("== meshing with a spur pinion")
for m, zg, zp, alpha in ((2.0, 40, 20, "20"), (1.0, 60, 18, "20"), (2.0, 48, 16, "14.5"), (25.4 / 16, 36, 18, "20")):
    note(f"mesh m{m:.3f} {zg}/{zp}")
    try:
        t0 = time.time()
        crown, worst, closest = meshing(m, zg, zp, alpha)
        full = crown.Volume
        line = (f"m{m:.3f} {zg}T/{zp}T {alpha} deg: worst overlap {worst:.4f} mm^3 "
                f"(gear {full:.0f}), closest {closest:.4f} mm, {len(crown.Faces)} faces "
                f"[{time.time() - t0:.0f}s]")
        print("   " + line)
        note(line)
        # one smooth surface per gap, not a fan of facets
        check(len(crown.Faces) <= 8 * zg + 12, f"m{m} {zg}/{zp}: {len(crown.Faces)} faces")
        check(worst < 0.05 * m ** 3, f"m{m} {zg}/{zp}: overlap {worst}")
        check(closest < 0.12 * m, f"m{m} {zg}/{zp}: teeth do not touch ({closest})")
    except Exception as e:
        import traceback
        failures.append(f"mesh m{m} {zg}/{zp}: {traceback.format_exc()}")

print("== crown gear shapes")
t0 = time.time()
count = 0
for m, inch in ((0.5, False), (1.0, False), (2.0, False), (5.0, False), (25.4 / 12, True), (25.4 / 48, True)):
    for over in ({}, {"teeth": 60, "pinionteeth": 15}, {"toothdisplay": "Simplified"},
                 {"bore": 8 * m, "keyway": "One", "hubstyle": "One side"}, {"pressureangle": "14.5"}):
        note(f"shape m{m:.3f} {over}")
        try:
            shape = crown_gear.build(params(m, inch), None, None, options(crown_gear, **over))
            check(sound(shape), f"m{m:.3f} {over}: invalid ({len(shape.Solids)} solids)")
            count += 1
        except Exception as e:
            failures.append(f"m{m:.3f} {over}: {type(e).__name__}: {e}")
print(f"   {count} shapes in {time.time() - t0:.0f}s")

print("== library sizes with their own backlash, across pinion tooth counts")
t0 = time.time()
count = 0
for pid, sizes in (("ISO:crown_gear", ("0.5", "1", "2", "3", "8")), ("AI:crown_gear", ("8 DP", "24 DP"))):
    for size in sizes:
        prm = db.size_params(pid, size)[1]
        if prm is None:
            failures.append(f"{pid} has no size {size}")
            continue
        for zp in (12, 14, 16, 18, 20, 24):
            note(f"library {pid} {size} pinion {zp}")
            try:
                shape = crown_gear.build(prm, None, None, options(crown_gear, pinionteeth=zp))
                check(sound(shape), f"{pid} {size} pinion {zp}: invalid")
            except Exception as e:
                failures.append(f"{pid} {size} pinion {zp}: {e}")
            count += 1
print(f"   {count} shapes in {time.time() - t0:.0f}s")

note(f"FAILURES: {len(failures)} " + " | ".join(f.split(chr(10))[0] for f in failures[:8]))
print("\nFAILURES:", len(failures))
for f in failures[:20]:
    print(" -", f)
