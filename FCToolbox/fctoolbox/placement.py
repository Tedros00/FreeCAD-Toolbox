"""Hole analysis, auto-size, placement and auto-mate for Toolbox parts.

analyze_hole(root, sub): root is the selection's top object, sub its full subname ending in an
element (e.g. "Assembly.Plate.Edge12"). All geometry is in document (global) coordinates.
"""
import FreeCAD as App
import Part

from . import db, families
from .feature import make

TOL = 1e-4
LAST_SIZE = {}  # part type -> last size used this session (Toolbox remembers it too)


def default_size(pid):
    if pid in LAST_SIZE:
        return LAST_SIZE[pid]
    sizes = db.sizes(pid)
    return min(sizes, key=lambda s: abs(s[2]["d"] - 6.0))[0] if sizes else None


def default_length(pid, size):
    for lbl, base, prm in db.sizes(pid):
        if lbl == size:
            lens = db.lengths(pid, base)
            if lens:
                return min(lens, key=lambda lb: abs(lb[0] - 3 * prm["d"]))[0]
            return round(3 * prm["d"], 1)
    return None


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
    cur = getattr(edge, "Curve", None)
    if cur is None or cur.TypeId != "Part::GeomCircle":
        return None
    return cur


def _split(sub):
    elem = sub.split(".")[-1]
    return sub[: len(sub) - len(elem)], elem


def is_circular_edge(root, sub):
    try:
        edge = Part.getShape(root, sub, needSubElement=True)
    except Exception:
        return False
    return edge.ShapeType == "Edge" and _circle(edge) is not None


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
    if is_circular_edge(root, sub):
        return sub
    path, elem = _split(sub)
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


def plan_on_hole(part_type_id, root, sub):
    """Size, length and hole info a drop on root/sub would produce (used by preview and insert).

    Returns (size, length, hole) or (None, None, None) if root/sub is not a circular edge."""
    hole = analyze_hole(root, sub)
    if hole is None:
        return None, None, None
    pt = db.part_type(part_type_id)
    fam = families.get(pt["family"])
    sizes = db.sizes(part_type_id)
    size = fam.auto_size(sizes, hole)
    base = next(b for (lbl, b, _) in sizes if lbl == size)
    lens = db.lengths(part_type_id, base)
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
    obj.Placement = placement_for(hole, assembly)
    obj.recompute()
    joint = None
    if assembly is not None:
        joint = add_joint(assembly, obj, root, hole.get("seat_sub") or sub)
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
    joint.Label = f"Concentric-Coincident {obj.Label}"
    joint.Reference1 = (comp, [rel, rel])
    joint.Reference2 = (obj, [obj.MateEdge, obj.MateEdge])
    obj.Document.recompute()
    _solve_and_orient(assembly, joint, obj)
    return joint


def _solve_and_orient(assembly, joint, obj):
    """Solve; if the solver seated the screw head-first into the material, flip the joint."""
    import UtilsAssembly
    try:
        assembly.solve()
    except Exception:
        return
    ref_obj = UtilsAssembly.getObject(joint.Reference1)
    if ref_obj is None or not hasattr(ref_obj, "Shape"):
        return
    other = ref_obj.Shape.copy()
    try:
        other.Placement = ref_obj.getGlobalPlacement()
    except Exception:
        pass
    # point inside the head, half a head height above the seat (local frame of the part)
    k_mid = 0.5 * obj.Proxy.params(obj)[1]["k"]
    head_pt = obj.getGlobalPlacement().multVec(App.Vector(0, 0, k_mid))
    if other.isInside(head_pt, TOL, True) and hasattr(joint, "Reverse"):
        joint.Reverse = not joint.Reverse
        try:
            assembly.solve()
        except Exception:
            pass
