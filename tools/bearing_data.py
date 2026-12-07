"""Classify and normalise Toolbox bearing tables (used by build_db.py).

Common parameters (mm): d (bore), od, w, rc (corner radius), db (rolling element diameter),
n (element count), race_id, race_od, lr (roller length), groove, gap (thrust washer spacing),
angle, cone_w, cup_w, sid, inner, outer (0/1: ring present).

SOLIDWORKS' own ball bearing tables follow db = 0.3 (od - d), race_id = d + db,
race_od = od - db; the same rule fills tables that list only the envelope.
"""
import math
import re

ALIASES = {
    "d": ["bore", "bearing_inside_diameter", "insid_dia"],
    "od": ["od", "bearing_outside_diameter", "outsid_dia"],
    "w": ["width", "bearing_thickness", "thickness"],
    "rc": ["radius", "fillet_radius", "fillet_rad", "radius1", "chamfer"],
    "db": ["dia_ball", "dia_cyl", "ball_outer_diameter_unused"],
    "n": ["num_balls", "num_rollers"],
    "race_id": ["race_id"],
    "race_od": ["race_od"],
    "lr": ["cyl_len"],
    "groove": ["groove_dp"],
    "angle": ["taper_angle", "angle"],
    "cone_w": ["cone_width", "inner_thickness"],
    "cup_w": ["cup_width", "outer_thickness"],
    "sid": ["sid"],
}
UNSCALED = {"n", "angle"}


def is_bearing_category(category):
    return "bearing" in category.lower()


def classify(title, table, columns):
    """Return the family name for a bearing data table, or None if it cannot be generated."""
    t = f"{title} {table}".lower()
    c = {x.lower() for x in columns}
    if "double direction" in t:
        return None
    if {"bore", "od"} <= c:
        if "taper_angle" in c:
            return "tapered_roller_bearing"
        if "cyl_len" in c:
            return "thrust_roller_bearing" if "thrust" in t else "roller_bearing"
        if "dia_ball" in c:
            return "thrust_ball_bearing" if "thrust" in t else "ball_bearing"
        return None
    if "bearing_outside_diameter" in c:
        if "taper" in t:
            return "tapered_roller_bearing"
        if "thrust" in t:
            return "thrust_roller_bearing" if ("needle" in t or "roller" in t) else "thrust_ball_bearing"
        if "roller" in t or "needle" in t:
            return "roller_bearing"
        return "ball_bearing"
    if {"outsid_dia", "insid_dia"} <= c:
        return "spherical_roller_bearing"
    return None


def rings(title, table):
    t = f"{title} {table}".lower()
    inner = outer = 1
    if re.search(r"no_ir|without inner|w/o inner|\brna\b|drawn cup", t):
        inner = 0
    if re.search(r"without outer|no_or\b", t):
        outer = 0
    if re.search(r"no_race|cage and|cage assembl|and cage|thrust needle rollers|thrust needle and", t):
        inner = outer = 0
    return inner, outer


def params(family, title, table, row, scale, num):
    """row: dict with lower-case column names. Returns the parameter dict or None."""
    p = {}
    for name, aliases in ALIASES.items():
        for a in aliases:
            v = num(row.get(a))
            if v is not None:
                p[name] = v if name in UNSCALED else round(v * scale, 4)
                break
    if not all(p.get(k) for k in ("od", "w")) or p.get("d") is None or p["od"] <= p["d"]:
        return None
    d, od, w = p["d"], p["od"], p["w"]
    radial = (od - d) / 2
    dp = (od + d) / 2
    if family == "ball_bearing":
        p["db"] = p.get("db") or round(min(0.3 * (od - d), 0.7 * w), 4)
        p["race_id"] = p.get("race_id") or round(d + p["db"], 4)
        p["race_od"] = p.get("race_od") or round(od - p["db"], 4)
        p["n"] = int(p.get("n") or max(5, math.floor(0.75 * math.pi * dp / p["db"])))
    elif family == "thrust_ball_bearing":
        p["db"] = p.get("db") or round(min(0.5 * w, 0.6 * radial), 4)
        # in thrust tables RACE_ID is the spacing between the two washers
        gap = p.pop("race_id", None)
        p["gap"] = gap if gap and 0 < gap < w else round(0.8 * p["db"], 4)
        p.pop("race_od", None)
        p["n"] = int(p.get("n") or max(5, math.floor(0.8 * math.pi * dp / p["db"])))
    elif family == "thrust_roller_bearing":
        p["inner"], p["outer"] = rings(title, table)
        washers = p["inner"] and p["outer"]
        dr = p.pop("race_id", None)
        if not washers:
            p["db"] = w
        else:
            p["db"] = dr if dr and 0 < dr < 0.85 * w else round(0.5 * w, 4)
        p.pop("race_od", None)
        p["lr"] = p.get("lr") or round(0.7 * radial, 4)
        p["n"] = int(p.get("n") or max(6, math.floor(0.7 * math.pi * dp / p["db"])))
    elif family == "roller_bearing":
        p["inner"], p["outer"] = rings(title, table)
        g = p.get("groove")
        rid, rod = p.get("race_id"), p.get("race_od")
        if rid and rod and g is not None and rod > rid:
            p["db"] = round((rod - rid) / 2 + 2 * g, 4)
        else:
            p["db"] = round(0.5 * radial, 4)
            p["groove"] = round(p["db"] / 8, 4)
            p["race_id"] = round(dp - p["db"] + 2 * p["groove"], 4)
            p["race_od"] = round(dp + p["db"] - 2 * p["groove"], 4)
        p["lr"] = p.get("lr") or round(0.8 * w, 4)
        p["n"] = int(p.get("n") or max(6, math.floor(0.75 * math.pi * dp / p["db"])))
    elif family == "tapered_roller_bearing":
        p["angle"] = p.get("angle") or 12.0
        p["cone_w"] = p.get("cone_w") or round(0.93 * w, 4)
        p["cup_w"] = p.get("cup_w") or round(0.8 * w, 4)
        p["db"] = p.get("db") or round(0.45 * radial, 4)
        p["lr"] = p.get("lr") or round(0.65 * w, 4)
        p["sid"] = p.get("sid") or round(od - 0.62 * radial, 4)
        p["n"] = int(p.get("n") or max(8, math.floor(0.8 * math.pi * dp / p["db"])))
    elif family == "spherical_roller_bearing":
        p["db"] = round(0.55 * radial, 4)
        p["n"] = int(max(8, math.floor(0.8 * math.pi * dp / p["db"])))
    return p
