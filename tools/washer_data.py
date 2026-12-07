"""Classify and normalise Toolbox washer tables (used by build_db.py).

Common parameters (mm): d (nominal thread the washer is for), id, od (side length for square
washers), h (thickness; overall height for conical), teeth, taper (slope), width (second side).
Where a table offers variants (A/B/C, small/normal/large) the normal or A variant is taken.
"""
import re

ALIASES = {
    "id": ["insid_dia", "inner_dia", "inside_diameter_unused", "holedia", "holesize"],
    "od": ["outsid_dia", "outsiddia", "outer_dia", "outsidedia", "outside_diameter", "squaresize",
           "width_b", "outsidediaa", "outsidedian", "nomod"],
    "h": ["thickness", "thickness_h", "thicknessa", "thicknessn", "supportthick", "height"],
    "teeth": ["numberofteeth", "num_tooth", "numteeth", "numteetha", "teeth_ext", "teeth_int", "num_expat"],
    "side2": ["depth_a"],
}
THREAD_COLUMNS = ["for_thread", "forthread", "nominal_size", "diameter", "screws_size", "forbolt", "size"]
SKIP = re.compile(r"circlip|snap ring|grip ring|\be\W*rings|lock ring|tab\b|ball face|cone face|"
                  r"split gb|round nut", re.I)


def is_washer_category(category):
    return "washer" in category.lower()


def classify(title, subcategory, columns):
    c = {x.lower() for x in columns}
    t = f"{subcategory} {title}".lower()
    if SKIP.search(title):
        return None
    if not (c & {a for a in ALIASES["id"]}) or not (c & set(ALIASES["od"]) or "width" in c):
        return None
    if "square" in t:
        return "square_washer"
    if "tooth" in t or "teeth" in t or "serrated" in t:
        return "toothed_washer"
    if "conical" in t:
        return "conical_washer"
    if re.search(r"curved|wave", t):
        return "plain_washer"  # drawn flat
    if "spring" in t:
        return "spring_washer"
    return "plain_washer"


def _thread(row, id_mm, scale):
    """Nominal thread diameter the washer is made for; falls back to the bore."""
    for col in THREAD_COLUMNS:
        v = row.get(col)
        if v is None:
            continue
        m = re.fullmatch(r"\s*M?\s*([0-9]*\.?[0-9]+)\s*", str(v), re.I)
        if m:
            d = float(m.group(1)) * scale
            if 0.7 * id_mm <= d <= 1.02 * id_mm:
                return round(d, 4)
    return round(id_mm / 1.07, 4)


def params(family, title, table, row, scale, num):
    p = {}
    for name, aliases in ALIASES.items():
        for a in aliases:
            v = num(row.get(a))
            if v is not None and v > 0:
                p[name] = v if name == "teeth" else round(v * scale, 4)
                break
    if "od" not in p and "width" in row and num(row.get("width")) and "id" in p:
        p["od"] = round(p["id"] + 2 * num(row["width"]) * scale, 4)  # coil washers list wire width
    if not p.get("id") or not p.get("od") or p["od"] <= p["id"]:
        return None
    if not p.get("h"):
        p["h"] = round((p["od"] - p["id"]) * (0.18 if family == "conical_washer" else 0.12), 4)
    p["d"] = _thread(row, p["id"], scale)
    t = title.lower()
    if family == "toothed_washer":
        p["teeth"] = int(p.get("teeth") or 10)
        p["internal"] = int("internal" in t or "type j" in t or "type a" in t and "type a j" not in t)
    else:
        p.pop("teeth", None)
    if family == "plain_washer" and "chamfer" in t:
        p["chamfer"] = 1
    if family == "square_washer":
        taper = re.match(r"\s*([0-9.]+)\s*%", str(row.get("taper") or ""))
        p["taper"] = float(taper.group(1)) / 100 if taper else 0.0
    return p
