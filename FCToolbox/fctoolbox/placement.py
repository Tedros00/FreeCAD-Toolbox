"""Hole analysis, auto-size, placement and auto-mate for Toolbox parts.

analyze_hole(root, sub): root is the selection's top object, sub its full subname ending in an
element (e.g. "Assembly.Plate.Edge12"). All geometry is in document (global) coordinates.
"""
import FreeCAD as App
import Part

from . import db, families
from .feature import make
from .families import socket_head_cap_screw
from .families.washers import axial_edge

TOL = 1e-4
LAST_SIZE = {}  # part type -> last size used this session (Toolbox remembers it too)


def family_of(pid):
    return families.get(db.part_type(pid)["family"])


def default_size(pid):
    if pid in LAST_SIZE:
        return LAST_SIZE[pid]
    sizes = db.sizes(pid)
    if not sizes:
        return None
    fam = family_of(pid)
    if fam.KIND == "bearing":
        return fit_bearing(pid, fam.DEFAULT_D, "d")
    labels = {label for label, _, _ in sizes}
    for label in getattr(fam, "PREFERRED", ()):
        if label in labels:
            return label
    return min(sizes, key=lambda s: (abs(s[2]["d"] - fam.DEFAULT_D), -(s[2].get("pitch") or 0.0)))[0]


def default_length(pid, size):
    if not family_of(pid).HAS_LENGTH:
        return None
    for lbl, base, prm in db.sizes(pid):
        if lbl == size:
            lens = db.lengths(pid, base)
            if lens:
                return min(lens, key=lambda lb: abs(lb[0] - 3 * prm["d"]))[0]
            return round(3 * prm["d"], 1)
    return None


def fit_bearing(pid, diameter, key):
    """Closest bearing by bore (key "d", on a shaft) or outer diameter (key "od", in a bore).
    Among equal fits: the size used last, else the one closest to ordinary light-series
    proportions (family.PROPORTIONS = width / radial span, radial span / bore), which gives
    e.g. the 40x68x15 (6008 size) for a 40 mm shaft rather than an extra-wide variant."""
    sizes = db.sizes(pid)
    best = min(abs(p[key] - diameter) for _, _, p in sizes)
    same = [(label, p) for label, _, p in sizes if abs(p[key] - diameter) <= best + 1e-3]
    last = LAST_SIZE.get(pid)
    if any(label == last for label, _ in same):
        return last
    width, span = family_of(pid).PROPORTIONS

    def unusual(s):
        p = s[1]
        radial = p["od"] - p["d"]
        return abs(p["w"] / radial - width) + 0.5 * abs(radial / max(p["d"], 1e-6) - span)

    return min(same, key=unusual)[0]

def free_pose(root, sub, point):
    """Pose for a part not dropped on a hole: at the point, standing on the face under it
    (head away from the face), or upright when over empty space."""
    point = point if point is not None else App.Vector()
    if root is not None and sub:
        try:
            path, elem = _split(sub)
            if elem.startswith("Face"):
                face = Part.getShape(root, path).getElement(elem)
                u, v = face.Surface.parameter(point)
                n = face.normalAt(u, v)
                return App.Placement(point, App.Rotation(App.Vector(0, 0, 1), n))
        except Exception:
            pass
    return App.Placement(point, App.Rotation())


def _circle(edge):
    try:
        cur = getattr(edge, "Curve", None)
    except TypeError:  # degenerate edge (sphere pole, cone apex)
        return None
    if cur is None or cur.TypeId != "Part::GeomCircle":
        return None
    return cur


def _split(sub):
    elem = sub.split(".")[-1]
    return sub[: len(sub) - len(elem)], elem


def is_circular_edge(root, sub):
    try:
        edge = Part.getShape(root, sub, needSubElement=True)
        return edge.ShapeType == "Edge" and _circle(edge) is not None
    except Exception:  # null shape: joint icons, datums and the like under the cursor
        return False


def resolve_target(root, sub, point=None, snap=3.0):
    """Snap whatever is under the cursor to a hole edge, like Toolbox does near a hole.

    * circular edge             -> itself
    * vertex on a circular edge -> that edge
    * cylindrical face (hole)   -> its circular end edge nearest the cursor
    * planar face               -> the hole rim on that face nearest the cursor, if the cursor is
                                   within `snap` mm (or 0.75 x radius) of the rim
    Returns a subname ending in "EdgeN", or None.
    """
    if root is None or not sub:
        return None
    path, elem = _split(sub)
    target = toolbox_at(root, path)
    if target is not None:
        # anything picked on a placed washer or nut means "on top of it", on a bolt "this bolt"
        edge = getattr(target, "TopEdge", "") or (target.MateEdge if _kind(target) == "screw" else "")
        if edge:
            return path + edge
    if is_circular_edge(root, sub):
        return sub
    try:
        owner = Part.getShape(root, path)
        picked = owner.getElement(elem)
    except Exception:
        return None
    circles = [(i, e) for i, e in enumerate(owner.Edges) if _circle(e) is not None]
    if not circles:
        return None
    best = None

    def consider(i, e, dist):
        nonlocal best
        if best is None or dist < best[0]:
            best = (dist, i)

    if picked.ShapeType == "Vertex":
        p = picked.Point
        for i, e in circles:
            if any((v.Point - p).Length < 1e-6 for v in e.Vertexes):
                consider(i, e, 0.0)
    elif picked.ShapeType == "Face":
        p = point if point is not None else picked.CenterOfMass
        for i, e in circles:
            if not any(e.isSame(fe) for fe in picked.Edges):
                continue
            c = _circle(e)
            if picked.Surface.TypeId == "Part::GeomCylinder":
                consider(i, e, (App.Vector(c.Center) - p).Length)
            else:
                rim_dist = e.distToShape(Part.Vertex(p))[0]
                if rim_dist <= max(snap, 0.75 * c.Radius):
                    consider(i, e, rim_dist)
    if best is None:
        return None
    return f"{path}Edge{best[1] + 1}"


def toolbox_at(root, path):
    """The placed Toolbox part that `path` (subname without element) leads to, or None."""
    try:
        obj = root.getSubObject(path, retType=1) if path else root
    except Exception:
        return None
    return obj if obj is not None and hasattr(obj, "PartType") else None


def _kind(obj):
    return obj.Proxy.family(obj).KIND


def _along_axis(root, start, down, d, limit):
    """Circles around the axis start + t*down (0 < t <= limit) on the parts under `root`.

    Returns (candidates [(t, radius, subname)], is_free(t)); is_free tells whether there is empty
    space just past t, next to the screw."""
    side = _perp(down) * (0.72 * d)
    parts = []
    for child in getattr(root, "Group", []):
        if hasattr(child, "PartType") and _kind(child) == "screw":
            continue
        try:
            shape = Part.getShape(root, child.Name + ".")
        except Exception:
            continue
        if not shape.isNull() and shape.Solids:
            parts.append((child.Name + ".", shape))

    candidates = []
    for prefix, shape in parts:
        for i, e in enumerate(shape.Edges):
            c = _circle(e)
            if c is None or not 0.4 * d <= c.Radius <= 2.0 * d:
                continue
            centre = App.Vector(c.Center)
            t = (centre - start).dot(down)
            if not TOL < t <= limit + TOL or ((centre - start) - down * t).Length > 1e-3:
                continue
            if App.Vector(c.Axis).cross(down).Length > 1e-3:
                continue
            candidates.append((t, c.Radius, f"{prefix}Edge{i + 1}"))
    candidates.sort(key=lambda c: (c[0], c[1]))

    def is_free(t):
        beyond = start + down * (t + 0.05) + side
        return not any(s.isInside(beyond, TOL, False) for _, shape in parts for s in shape.Solids)

    return candidates, is_free


def extend_grip(root, hole, d):
    """Follow the hole into further parts stacked on it (cover on a body, two flanges), so the
    screw length covers the whole joint, not only the first part."""
    first = hole.get("depth")
    if not first or hole.get("blind") or not hasattr(root, "Group"):
        return
    candidates, is_free = _along_axis(root, hole["center"], hole["into"], d, 40.0 * d)
    beyond = [c for c in candidates if c[0] >= first - TOL]
    for t, _, _ in beyond:
        if is_free(t):
            hole["depth"] = max(first, t)
            return
    if beyond and beyond[-1][0] > first + TOL:  # ends in a blind (tapped) hole of the next part
        hole["depth"], hole["blind"] = beyond[-1][0], True


def bolt_exit(bolt, root, sub):
    """Where a nut or washer goes on a placed bolt: the last face the bolt comes out of."""
    path, _ = _split(sub)
    pose = App.Placement(root.getSubObject(path, retType=3)) if path else bolt.Placement
    prm = bolt.Proxy.params(bolt)[1]
    d, length = prm["d"], float(bolt.Length)
    start = pose.Base
    down = pose.Rotation.multVec(App.Vector(0, 0, -1))
    candidates, is_free = _along_axis(root, start, down, d, length)
    for t, _, seat_sub in sorted(candidates, key=lambda c: (-c[0], c[1])):
        if is_free(t):
            center = start + down * t
            break
    else:  # nothing found: near the tip, unmated
        center, seat_sub = start + down * max(length - d, 0.0), None
    return {"center": center, "head_dir": down, "into": down * -1, "diameter": d, "thread": d,
            "pitch": prm.get("pitch"), "depth": 0.0, "blind": False, "seat_sub": seat_sub}


def lengthen_bolt(container, nut):
    """Make a bolt long enough for the nut just put on it (as Smart Fasteners do)."""
    base = nut.getGlobalPlacement().Base
    axis = nut.getGlobalPlacement().Rotation.multVec(App.Vector(0, 0, 1))
    height = _top(nut)
    for bolt in getattr(container, "Group", []):
        if not hasattr(bolt, "PartType") or _kind(bolt) != "screw":
            continue
        pose = bolt.getGlobalPlacement()
        down = pose.Rotation.multVec(App.Vector(0, 0, -1))
        t = (base - pose.Base).dot(down)
        if down.dot(axis) < 0.999 or t <= 0 or ((base - pose.Base) - down * t).Length > 1e-3:
            continue
        need = t + height
        if float(bolt.Length) >= need - 1e-6 or t > float(bolt.Length) + 2 * height:
            continue
        lens = [L for L, _ in db.lengths(bolt.PartType, bolt.Proxy.params(bolt)[0]) if L >= need - 1e-6]
        if lens:
            old = bolt.Length
            bolt.Proxy.set_size_length(bolt, bolt.Size, min(lens))
            bolt.recompute()
            App.Console.PrintMessage(f"FCToolbox: {bolt.Label}: length {old} -> {bolt.Length} for the nut\n")
            return bolt
    return None

def _top(washer):
    return washer.Proxy.family(washer).top_height(washer.Proxy.params(washer)[1])


def stack_on(washer, root, sub):
    """Target on top of a placed washer: same axis, seat on its top face, and the hole depth
    below it carried up so screw lengths include the washer."""
    path, _ = _split(sub)
    prm = washer.Proxy.params(washer)[1]
    top = _top(washer)
    local = washer.Shape.transformed(washer.Placement.inverse().toMatrix(), True)
    edge = axial_edge(local, top, 1e-4)
    if not edge:
        return None
    # global pose of the washer through the selection path (assembly placements included)
    matrix = root.getSubObject(path, retType=3) if path else washer.Placement.toMatrix()
    pose = App.Placement(matrix)
    up = pose.Rotation.multVec(App.Vector(0, 0, 1))
    return {"center": pose.multVec(App.Vector(0, 0, top)), "head_dir": up, "into": up * -1,
            "diameter": prm.get("id", prm["d"]), "thread": prm["d"], "pitch": prm.get("pitch"),
            "depth": top + washer.HoleDepth, "blind": washer.HoleBlind, "seat_sub": path + edge}


def analyze_hole(root, sub):
    edge = Part.getShape(root, sub, needSubElement=True)
    circ = _circle(edge)
    if edge.ShapeType != "Edge" or circ is None:
        return None
    path, _ = _split(sub)
    owner = Part.getShape(root, path)  # solid that owns the edge, global coordinates
    C = App.Vector(circ.Center)
    A = App.Vector(circ.Axis)
    A.normalize()

    # smallest concentric circle in the same plane = the hole (user may pick a counterbore rim)
    r_hole = circ.Radius
    for e in owner.Edges:
        c2 = _circle(e)
        if c2 is None:
            continue
        dv = App.Vector(c2.Center) - C
        if abs(dv.dot(A)) < TOL and dv.cross(A).Length < TOL and c2.Radius < r_hole - TOL:
            r_hole = c2.Radius

    # which side is material? probe just outside the hole wall
    U = A.cross(App.Vector(1, 0, 0))
    if U.Length < 0.1:
        U = A.cross(App.Vector(0, 1, 0))
    U.normalize()
    probe_r = r_hole + min(0.5, 0.25 * r_hole)
    eps = min(0.05, 0.1 * r_hole)
    solid = owner.Solids[0] if owner.Solids else owner
    inside_pos = solid.isInside(C + U * probe_r + A * eps, TOL, True)
    inside_neg = solid.isInside(C + U * probe_r - A * eps, TOL, True)
    into = A if (inside_pos and not inside_neg) else (A * -1 if inside_neg else A * -1)

    # Counterbore picked at its top rim: the pocket wall ends at a floor that carries a smaller
    # concentric hole. Step down to that floor: the head seats there and the size comes from the
    # thread/clearance hole, not the pocket. (Repeats for stepped holes.)
    seat = C
    counterbore = False
    for _ in range(4):
        ext = _cyl_extent(owner, seat, A, r_hole, into)
        if ext is None or ext < TOL:
            break
        floor_c = seat + into * ext
        inner = None
        for e in owner.Edges:
            c2 = _circle(e)
            if c2 is None or c2.Radius >= r_hole - TOL:
                continue
            if (App.Vector(c2.Center) - floor_c).Length < TOL and App.Vector(c2.Axis).cross(A).Length < TOL:
                inner = c2.Radius if inner is None else min(inner, c2.Radius)
        if inner is None:
            break
        # the floor must be material (a ledge), not the far opening of the hole
        if not solid.isInside(floor_c + U * (0.5 * (inner + r_hole)) + into * eps, TOL, True):
            break
        seat, r_hole, counterbore = floor_c, inner, True

    # edge the joint should use: the picked one, or for a counterbore the thread-hole edge on the floor
    seat_sub = sub
    if counterbore:
        for i, e in enumerate(owner.Edges):
            c2 = _circle(e)
            if c2 is not None and abs(c2.Radius - r_hole) < TOL \
                    and (App.Vector(c2.Center) - seat).Length < TOL:
                seat_sub = f"{path}Edge{i + 1}"
                break

    # depth = extent of the coaxial cylinder of the hole, measured into the material from the seat
    depth = _cyl_extent(owner, seat, A, r_hole, into)
    blind = False
    if depth is not None:
        blind = solid.isInside(seat + into * (depth + 0.2), TOL, True)

    return {
        "center": seat,
        "into": into,
        "head_dir": into * -1,
        "diameter": 2 * r_hole,
        "depth": depth,
        "blind": blind,
        "counterbore": counterbore,
        "seat_sub": seat_sub,
        "edge_radius": circ.Radius,
    }


def _cyl_extent(owner, C, A, r, into):
    """How far the coaxial cylindrical wall of radius r reaches from C along `into` (or None)."""
    depth = None
    for f in owner.Faces:
        s = f.Surface
        if s.TypeId != "Part::GeomCylinder" or abs(s.Radius - r) > TOL:
            continue
        if App.Vector(s.Axis).cross(A).Length > TOL:
            continue
        if (App.Vector(s.Center) - C).cross(A).Length > TOL:
            continue
        ext = max((App.Vector(v.Point) - C).dot(into) for v in f.Vertexes)
        depth = ext if depth is None else max(depth, ext)
    return depth


def auto_length(lengths, hole):
    """Smart-Fastener rule: next longer standard length for a through hole, next shorter for a
    blind hole. lengths: [(L, b)]."""
    Ls = [L for L, _ in lengths]
    if not Ls or not hole.get("depth"):
        return None
    dep = hole["depth"]
    if hole.get("blind"):
        shorter = [L for L in Ls if L <= dep + 1e-6]
        return max(shorter) if shorter else min(Ls)
    longer = [L for L in Ls if L >= dep - 1e-6]
    return min(longer) if longer else max(Ls)


def placement_for(hole, container=None):
    rot = App.Rotation(App.Vector(0, 0, 1), hole["head_dir"])
    plc = App.Placement(hole["center"], rot)
    if container is not None and hasattr(container, "Placement"):
        # convert from document coordinates into the container's frame
        g = container.getGlobalPlacement() if hasattr(container, "getGlobalPlacement") \
            else container.Placement
        plc = g.inverse().multiply(plc)
    return plc


def _perp(axis):
    u = axis.cross(App.Vector(1, 0, 0))
    if u.Length < 0.1:
        u = axis.cross(App.Vector(0, 1, 0))
    u.normalize()
    return u


def analyze_seat(root, sub):
    """Where a bearing goes for a circular edge: on a shaft or inside a bore.

    The part sits on the cylinder that starts at the picked edge, one face against the shoulder
    (or bore floor) of that cylinder if it has one, otherwise flush with the picked edge."""
    edge = Part.getShape(root, sub, needSubElement=True)
    circ = _circle(edge)
    if edge.ShapeType != "Edge" or circ is None:
        return None
    path, _ = _split(sub)
    owner = Part.getShape(root, path)
    C = App.Vector(circ.Center)
    A = App.Vector(circ.Axis)
    A.normalize()
    r = circ.Radius
    solid = owner
    for s in owner.Solids:
        if any(e.isSame(edge) or (_circle(e) is not None and (App.Vector(e.Curve.Center) - C).Length < TOL
                                  and abs(e.Curve.Radius - r) < TOL) for e in s.Edges):
            solid = s
            break

    def coaxial(face_axis, face_point):
        return App.Vector(face_axis).cross(A).Length < TOL and (App.Vector(face_point) - C).cross(A).Length < TOL

    def touches(face):
        return any((c := _circle(e)) is not None and (App.Vector(c.Center) - C).Length < TOL
                   and abs(c.Radius - r) < TOL for e in face.Edges)

    def has_cylinder(radius, at):
        return any(f.Surface.TypeId == "Part::GeomCylinder" and abs(f.Surface.Radius - radius) < TOL
                   and coaxial(f.Surface.Axis, f.Surface.Center)
                   and any(abs((App.Vector(v.Point) - at).dot(A)) < TOL for v in f.Vertexes)
                   for f in owner.Faces)

    # a chamfered shaft end or bore mouth: follow the cone to the cylinder behind it
    if not has_cylinder(r, C):
        for f in owner.Faces:
            if f.Surface.TypeId != "Part::GeomCone" or not touches(f):
                continue
            for e in f.Edges:
                c = _circle(e)
                if c is not None and (App.Vector(c.Center) - C).Length > TOL and has_cylinder(c.Radius, App.Vector(c.Center)):
                    C, r = App.Vector(c.Center), c.Radius
                    break
            else:
                continue
            break

    # a shoulder's outer rim picked while a smaller shaft rises from the same face: the part
    # belongs on that shaft (the two edges are only a few pixels apart on screen)
    inner = []
    for ed in owner.Edges:
        c = _circle(ed)
        if c is None or c.Radius >= r - TOL or (App.Vector(c.Center) - C).Length > TOL:
            continue
        rise = max(_cyl_extent(owner, C, A, c.Radius, A) or 0, _cyl_extent(owner, C, A, c.Radius, A * -1) or 0)
        if rise <= TOL:
            continue
        way = A if (_cyl_extent(owner, C, A, c.Radius, A) or 0) >= rise - TOL else A * -1
        probe = C + way * (0.5 * rise) + _perp(A) * (c.Radius - min(0.05, 0.05 * c.Radius))
        if solid.isInside(probe, TOL, True):
            inner.append(c.Radius)
    if inner:
        r = max(inner)

    up = _cyl_extent(owner, C, A, r, A)
    down = _cyl_extent(owner, C, A, r, A * -1)
    if up is None and down is None:
        return None
    e = A if (up or 0) >= (down or 0) else A * -1
    h = max(up or 0, down or 0)
    U = _perp(A)
    eps = min(0.05, 0.05 * r)
    mid = C + e * (0.5 * h)
    shaft = solid.isInside(mid + U * (r - eps), TOL, True)
    side = r + eps if shaft else r - eps  # where a shoulder (shaft) or floor/ledge (bore) would be
    far = C + e * h
    here_ledge = solid.isInside(C - e * eps + U * side, TOL, True)
    far_ledge = solid.isInside(far + e * eps + U * side, TOL, True)
    seat, direction = (far, e * -1) if (far_ledge and not here_ledge) else (C, e)

    seat_sub = sub
    for i, ed in enumerate(owner.Edges):
        c = _circle(ed)
        if c is not None and abs(c.Radius - r) < TOL and (App.Vector(c.Center) - seat).Length < TOL:
            seat_sub = f"{path}Edge{i + 1}"
            break
    return {"center": seat, "head_dir": direction, "into": direction * -1, "diameter": 2 * r,
            "shaft": shaft, "depth": h, "blind": False, "seat_sub": seat_sub}


def plan_gear(pid, root, sub):
    """On a shaft: bore matched to the shaft. An internal gear in a bore: outside diameter
    matched to the bore. The module stays the last one used if it suits."""
    seat = analyze_seat(root, sub)
    if seat is None:
        return None, None, None
    fam = family_of(pid)
    names = {f[0]: f[2] for f in fam.FIELDS}
    teeth = names.get("Teeth") or 20
    sizes = db.sizes(pid)
    wanted = default_size(pid)
    module = {label: p["m"] for label, _, p in sizes}
    dia = seat["diameter"]
    if "OutsideDiameter" in names:
        if seat["shaft"]:
            return None, None, None
        limit = dia / (teeth + 4.0)
        if module[wanted] > limit:
            fitting = [label for label, m in module.items() if m <= limit]
            wanted = max(fitting, key=module.get) if fitting else min(module, key=module.get)
        return wanted, None, dict(seat, fields={"OutsideDiameter": round(dia, 4)})
    if not seat["shaft"]:
        return None, None, None
    bore = standard_bore(pid, dia)
    need = 1.35 * bore / max(teeth - 2.5, 1.0)  # leave a rim around the bore
    if module[wanted] < need:
        fitting = [label for label, m in module.items() if m >= need]
        wanted = min(fitting, key=module.get) if fitting else max(module, key=module.get)
    return wanted, None, dict(seat, fields={"Bore": bore})


def standard_bore(pid, dia):
    bores = [b[0] for b in db.bores(db.part_type(pid)["prefix"])]
    bore = min(bores, key=lambda b: abs(b - dia)) if bores else dia
    return bore if abs(bore - dia) <= 0.02 * dia else round(dia, 4)


def plan_sprocket(pid, root, sub):
    """On a shaft: bore matched; the chain stays as chosen, teeth are added if the sprocket
    would otherwise be too small for the shaft."""
    seat = analyze_seat(root, sub)
    if seat is None or not seat["shaft"]:
        return None, None, None
    fam = family_of(pid)
    size = default_size(pid)
    prm = db.size_params(pid, size)[1]
    bore = standard_bore(pid, seat["diameter"])
    default = teeth = next(f[2] for f in fam.FIELDS if f[0] == "Teeth")
    while fam.root_diameter(prm, teeth) < 1.35 * bore and teeth < 200:
        teeth += 1
    fields = {"Bore": bore}
    if teeth != default:
        fields["Teeth"] = teeth
    return size, None, dict(seat, fields=fields)


def plan_on_hole(part_type_id, root, sub):
    """Size, length and target info a drop on root/sub would produce (used by preview and insert).

    Returns (size, length, target) or (None, None, None) if root/sub is not a circular edge."""
    fam = family_of(part_type_id)
    if fam.KIND == "rack":
        return None, None, None
    if fam.KIND == "gear":
        return plan_gear(part_type_id, root, sub)
    if fam.KIND == "sprocket":
        return plan_sprocket(part_type_id, root, sub)
    if fam.KIND == "bearing":
        seat = analyze_seat(root, sub)
        if seat is None:
            return None, None, None
        return fit_bearing(part_type_id, seat["diameter"], "d" if seat["shaft"] else "od"), None, seat
    sizes = db.sizes(part_type_id)
    target = toolbox_at(root, _split(sub)[0])
    if target is not None and hasattr(target, "TopEdge"):
        hole = stack_on(target, root, sub)
    elif target is not None and _kind(target) == "screw":
        if fam.KIND == "screw":
            return None, None, None
        hole = bolt_exit(target, root, sub)
    else:
        hole = analyze_hole(root, sub)
        if fam.KIND in ("washer", "nut"):
            seat = analyze_seat(root, sub)
            if seat is not None and seat["shaft"]:  # spacer on a shaft: bore fits the shaft
                hole = dict(seat, thread=seat["diameter"])
    if hole is None:
        return None, None, None
    if "thread" in hole:  # stacking, on a bolt or on a shaft: the thread size is already known
        def match(s):
            pitch = s[2].get("pitch") or 0.0
            return (abs(s[2]["d"] - hole["thread"]),
                    abs(pitch - hole["pitch"]) if hole.get("pitch") else -pitch)

        size = min(sizes, key=match)[0]
    elif fam.KIND in ("washer", "nut"):
        size = socket_head_cap_screw.auto_size(sizes, hole)  # to go with the screw that fits
    else:
        size = fam.auto_size(sizes, hole)
    if fam.KIND in ("washer", "nut"):
        return size, None, hole
    base = next(b for (lbl, b, _) in sizes if lbl == size)
    lens = db.lengths(part_type_id, base)
    extend_grip(root, hole, next(p for (lbl, _, p) in sizes if lbl == size)["d"])
    length = auto_length(lens, hole)
    if length is None and lens:
        d = next(p for (lbl, _, p) in sizes if lbl == size)["d"]
        length = min(lens, key=lambda lb: abs(lb[0] - 3 * d))[0]
    return size, length, hole

def insert_on_hole(part_type_id, root, sub, assembly=None, size=None, length=None,
                   auto=True, doc=None):
    """Create a Toolbox part seated in the hole whose edge is root/sub.

    Returns (obj, joint_or_None, hole_info)."""
    p_size, p_len, hole = plan_on_hole(part_type_id, root, sub)
    if hole is None:
        raise ValueError("Drop target is not a circular edge")
    if auto and size is None:
        size = p_size
    if auto and length is None:
        length = p_len
    obj = make(part_type_id, size=size, length=length, doc=doc or root.Document, container=assembly)
    for name, value in hole.get("fields", {}).items():
        setattr(obj, name, value)
    obj.Placement = placement_for(hole, assembly)
    if hasattr(obj, "HoleDepth"):
        obj.HoleDepth = float(hole.get("depth") or 0.0)
        obj.HoleBlind = bool(hole.get("blind"))
    obj.recompute()
    joint = None
    seat_sub = hole.get("seat_sub", sub)
    if assembly is not None and seat_sub:
        joint = add_joint(assembly, obj, root, seat_sub)
    if assembly is not None and obj.Proxy.family(obj).KIND == "nut" and lengthen_bolt(assembly, obj):
        obj.Document.recompute()
        try:
            assembly.solve()
        except Exception:
            pass
    return obj, joint, hole


def add_joint(assembly, obj, root, sub):
    """Revolute joint between the hole edge and the screw's seat edge (concentric + coincident,
    free to spin), the FreeCAD equivalent of the Toolbox's automatic mates."""
    import JointObject
    import UtilsAssembly

    comp, rel = UtilsAssembly.getComponentReference(assembly, root, sub)
    if comp is None:
        # root may already be the component itself (selection rooted below the assembly)
        comp, rel = root, sub
    jg = UtilsAssembly.getJointGroup(assembly)
    joint = jg.newObject("App::FeaturePython", "Revolute")
    JointObject.Joint(joint, JointObject.JointTypes.index("Revolute"))
    if App.GuiUp:
        JointObject.ViewProviderJoint(joint.ViewObject)
    direction = obj.getGlobalPlacement().Rotation.multVec(App.Vector(0, 0, 1))
    joint.Label = f"Concentric-Coincident {obj.Label}"
    joint.Reference1 = (comp, [rel, rel])
    joint.Reference2 = (obj, [obj.MateEdge, obj.MateEdge])
    obj.Document.recompute()
    _solve_and_orient(assembly, joint, obj, direction)
    return joint


def _solve_and_orient(assembly, joint, obj, direction):
    """Solve; if the solver turned the part round (a screw head-first into the material, a bearing
    off the end of its shaft), flip the joint. direction: the part's intended +Z before solving,
    kept relative to the mated component in case the solver moves that instead."""
    import UtilsAssembly
    ref_obj = UtilsAssembly.getObject(joint.Reference1)
    local = None
    if ref_obj is not None and hasattr(ref_obj, "getGlobalPlacement"):
        local = ref_obj.getGlobalPlacement().Rotation.inverted().multVec(direction)
    try:
        assembly.solve()
    except Exception:
        return
    wanted = ref_obj.getGlobalPlacement().Rotation.multVec(local) if local is not None else direction
    now = obj.getGlobalPlacement().Rotation.multVec(App.Vector(0, 0, 1))
    if now.dot(wanted) < 0 and hasattr(joint, "Reverse"):
        joint.Reverse = not joint.Reverse
        try:
            assembly.solve()
        except Exception:
            pass
