"""Hexagon socket head cap screws (ISO 4762, DIN 912/7984/6912, ANSI B18.3, JIS B1176, GB/T 70.1,
AS 1420, IS 2269, MIL 16995/16996).

Parameters (mm): d, pitch, dk, k, s, t, r_top, r_fillet, head_chamfer, pilot_dia, pilot_depth,
d_minor, cbore_dia, cbore_depth.
"""
import math

import FreeCAD as App
import Part

KIND = "screw"
HAS_LENGTH = True
OPTIONS = {"ThreadDisplay": ["Simplified", "Cosmetic"]}
LABEL_PREFIX = "SHCS"
DEFAULT_D = 6.0
COLOR = (0.28, 0.28, 0.30)
V = App.Vector
EPS = 1e-7


def _clamped(params):
    p = dict(params)
    d, dk, k, s = p["d"], p["dk"], p["k"], p["s"]
    pitch = p.get("pitch") or 0.15 * d
    p["pitch"] = pitch
    p.setdefault("t", 0.5 * k)
    p["t"] = min(p["t"], 0.95 * k + 0.5 * d)
    p["d_minor"] = p.get("d_minor") or (d - 1.22687 * pitch)
    # Under-head fillet: must fit between shank and head rim
    rf = p.get("r_fillet") or 0.0
    p["r_fillet"] = max(0.0, min(rf, 0.4 * (dk - d) / 2, 0.3 * k))
    # Head top edge: radius or chamfer; the toolbox data has a few implausible radii (ISO M10 = 1.5)
    hc = p.get("head_chamfer") or 0.0
    p["head_chamfer"] = max(0.0, min(hc, 0.3 * k, 0.4 * (dk - s * 2 / math.sqrt(3)) / 2))
    rt = p.get("r_top") or 0.0
    p["r_top"] = 0.0 if p["head_chamfer"] > 0 else max(0.0, min(rt, 0.08 * dk, 0.3 * k))
    return p


def _arc(p1, pm, p2):
    return Part.Arc(p1, pm, p2).toShape()


def build(params, length, thread_length=None, options=None):
    options = options or {}
    p = _clamped(params)
    d, dk, k, s, t = p["d"], p["dk"], p["k"], p["s"], p["t"]
    L = float(length)
    b = float(thread_length) if thread_length else L
    rf, rt, hc = p["r_fillet"], p["r_top"], p["head_chamfer"]
    r = d / 2
    c = max(0.05 * d, min((d - p["d_minor"]) / 2, 0.3 * d, 0.45 * L))  # thread-end chamfer

    pts = []  # (radius, z) profile, counter-clockwise from the tip on the axis
    pts.append(("L", V(0, 0, -L)))
    pts.append(("L", V(r - c, 0, -L)))
    pts.append(("L", V(r, 0, -L + c)))
    if options.get("thread_display") == "Cosmetic" and (-L + b) < -rf - 1e-3 and b > c + 1e-3:
        pts.append(("L", V(r, 0, -L + b)))  # splits the shank face at the end of the thread
    if rf > EPS:
        pts.append(("L", V(r, 0, -rf)))
        a = math.radians(135)
        ctr = V(r + rf, 0, -rf)
        pts.append(("A", ctr + V(rf * math.cos(a), 0, rf * math.sin(a)), V(r + rf, 0, 0)))
    else:
        pts.append(("L", V(r, 0, 0)))
    pts.append(("L", V(dk / 2, 0, 0)))
    if hc > EPS:
        pts.append(("L", V(dk / 2, 0, k - hc)))
        pts.append(("L", V(dk / 2 - hc, 0, k)))
    elif rt > EPS:
        pts.append(("L", V(dk / 2, 0, k - rt)))
        ctr = V(dk / 2 - rt, 0, k - rt)
        a = math.radians(45)
        pts.append(("A", ctr + V(rt * math.cos(a), 0, rt * math.sin(a)), V(dk / 2 - rt, 0, k)))
    else:
        pts.append(("L", V(dk / 2, 0, k)))
    pts.append(("L", V(0, 0, k)))

    edges = []
    cur = pts[0][1]
    for item in pts[1:]:
        if item[0] == "L":
            nxt = item[1]
            edges.append(Part.LineSegment(cur, nxt).toShape())
        else:
            mid, nxt = item[1], item[2]
            edges.append(_arc(cur, mid, nxt))
        cur = nxt
    edges.append(Part.LineSegment(cur, pts[0][1]).toShape())  # back down the axis
    face = Part.Face(Part.Wire(edges))
    body = face.revolve(V(0, 0, 0), V(0, 0, 1), 360)
    body = Part.Solid(body) if body.ShapeType != "Solid" else body

    # Hexagon socket with a 118 degree drill-point bottom
    R = s / math.sqrt(3)
    hexpts = [V(R * math.cos(math.radians(60 * i)), R * math.sin(math.radians(60 * i)), k + 0.01)
              for i in range(6)]
    hexface = Part.Face(Part.makePolygon(hexpts + [hexpts[0]]))
    cutter = hexface.extrude(V(0, 0, -(t + 0.01)))
    cone_h = (s / 2) / math.tan(math.radians(59))
    cone = Part.makeCone(s / 2, 0, cone_h, V(0, 0, k - t), V(0, 0, -1))
    cutter = cutter.fuse(cone)
    pd, pdep = p.get("pilot_dia"), p.get("pilot_depth")
    if pd and pdep and pd < s:
        cutter = cutter.fuse(Part.makeCylinder(pd / 2, pdep + 0.01, V(0, 0, k - pdep), V(0, 0, 1)))
    shape = body.cut(cutter)
    if shape.ShapeType == "Compound" and len(shape.Solids) == 1:
        shape = shape.Solids[0]
    return shape


def mate_edge(shape, params):
    """Outer circle of the seat (under-head) face: radius dk/2 at z=0."""
    target = params["dk"] / 2
    for i, e in enumerate(shape.Edges):
        cur = e.Curve
        if cur.TypeId == "Part::GeomCircle" and abs(cur.Radius - target) < 1e-6 \
                and abs(cur.Center.z) < 1e-6:
            return f"Edge{i + 1}"
    return ""


# ISO 273 clearance holes (mm), fine and coarse series, keyed by thread diameter
ISO273 = {1.6: (1.7, 2.0), 2: (2.2, 2.6), 2.5: (2.7, 3.1), 3: (3.2, 3.6), 4: (4.3, 4.8),
          5: (5.3, 5.8), 6: (6.4, 7.0), 8: (8.4, 10), 10: (10.5, 12), 12: (13, 14.5),
          14: (15, 16.5), 16: (17, 18.5), 18: (19, 21), 20: (21, 24), 22: (23, 26), 24: (25, 28),
          27: (28, 32), 30: (31, 35), 33: (34, 38), 36: (37, 42), 39: (40, 45), 42: (43, 48),
          45: (46, 52), 48: (50, 56)}


def clearance_band(d):
    for k, v in ISO273.items():
        if abs(k - d) < 0.01:
            return v
    return (1.05 * d, 1.2 * d)  # inch and odd metric sizes: close to loose fit


def auto_size(sizes, hole):
    """Closest fit, sized by the thread: always returns a size, even for a hole that matches
    no standard one (the user changes it afterwards in the panel if the guess is wrong).

    Each size is compared with the hole as
      * a clearance hole (anywhere in the ISO 273 fine..coarse range counts as exact),
      * a tapped hole (tap drill = d - pitch),
      * a hole drawn at the thread diameter;
    the smallest error relative to d wins. Blind holes are not read as clearance holes.
    On a tie, blind holes prefer tapped, through holes prefer clearance.
    """
    dia = hole["diameter"]
    order = ("tap", "nominal") if hole.get("blind") else ("clear", "nominal", "tap")
    best = None
    for i, (label, base, prm) in enumerate(sizes):
        d = prm["d"]
        lo, hi = clearance_band(d)
        dist = {"clear": max(lo - dia, 0.0, dia - hi), "nominal": abs(dia - d),
                "tap": abs(dia - (d - (prm.get("pitch") or 0.15 * d)))}
        for kind in order:
            err = round(dist[kind] / d, 3)
            key = (err, order.index(kind), i)
            if best is None or key < best[0]:
                best = (key, label)
    return best[1]
