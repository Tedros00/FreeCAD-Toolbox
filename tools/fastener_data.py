"""Classify and normalise Toolbox hex bolt and nut tables (used by build_db.py).

Bolt parameters (mm): d, pitch, s (across flats), k (head height), bh (washer face height),
dw (washer face dia), df / tf (flange dia / thickness), r_fillet, shank_dia.
Nut parameters (mm): d, pitch, s, m (overall height), hex_h (height of the hex part), df / tf,
slot_w / slot_h (slotted, castle), nose_d (castle crown), dome_r (cap).
"""
import re

BOLT_SKIP = re.compile(r"socket|lobular|tapping|forming|drilling|wood|lag |set screw|thumb|shoulder|"
                       r"cross recessed|washer head|indented|waisted", re.I)
NUT_SKIP = re.compile(r"wing|tee|t-nut|t-slot|round nut|eye|lifting|weld|rivet|knurled|tight|"
                      r"lock nut is|insert round", re.I)


def classify(category, subcategory, title, prefix, columns):
    c = {x.lower() for x in columns}
    cat = category.lower()
    text = f"{subcategory} {title}"
    if "bolt" in cat or "screw" in cat:
        if not re.search(r"hex|heavy", text, re.I) or BOLT_SKIP.search(text):
            return None
        return "hex_bolt" if c & {"diameter", "nominal_diameter"} else None
    if "nut" in cat:
        if prefix in ("PMI", "PMM") or NUT_SKIP.search(text):
            return None
        return "square_nut" if "square" in text.lower() else "hex_nut"
    return None


def _first(row, names, scale, num, minimum=0.0):
    for a in names:
        v = num(row.get(a))
        if v is not None and v * scale > minimum:
            return round(v * scale, 4)
    return None


def _pitch(row, units, num):
    v = num(row.get("pitch"))
    if not v:
        return None
    return round(25.4 / v, 4) if units == "in" else v


def _units(row, scale, units, num):
    """A few tables in metric standards hold inch values (AS Unified: 1/4 dia, 28 TPI)."""
    d, pitch = num(row.get("diameter")), num(row.get("pitch"))
    if units == "mm" and d and pitch and d <= 4 and pitch >= 4:
        return 25.4, "in"
    return scale, units


def bolt_params(title, row, scale, units, num, iso_heads):
    scale, units = _units(row, scale, units, num)
    d = _first(row, ["diameter", "nominal_diameter"], scale, num)
    if not d:
        return None
    p = {"d": d, "pitch": _pitch(row, units, num) or round(0.15 * d, 4)}
    s = _first(row, ["width_flats", "wid_flats", "hex_across_flats", "head_diameter_inscribed", "width"],
               scale, num, minimum=d)
    k = _first(row, ["head_ht", "head_height", "head_thickness"], scale, num)
    thin = None
    if k and k < 0.3 * d:  # GB tables: "head thickness" is only the washer face
        thin, k = k, None
    if not s or not k:
        iso = iso_heads.get(round(d, 2))
        s = s or (iso[0] if iso else round(1.6 * d, 3))
        k = k or (iso[1] if iso else round(0.65 * d, 3))
    p["s"], p["k"] = s, k
    bh = _first(row, ["bearing_ht", "bearing_height"], scale, num) or thin
    if bh:
        p["bh"] = bh
    dw = _first(row, ["washer_face_dia", "bearing_dia"], scale, num)
    if dw:
        p["dw"] = dw
    if "flange" in title.lower() or "collar" in title.lower():
        df = _first(row, ["flange_dia", "flange_diameter", "head_diameter"], scale, num, minimum=s)
        p["df"] = df or round(1.45 * s, 3)
        p["tf"] = _first(row, ["flange_thickness"], scale, num) or round(0.15 * d, 3)
    rf = _first(row, ["head_fillet_radius", "head_fillet_rad", "radius", "underhead_fillet_radius"], scale, num)
    if rf:
        p["r_fillet"] = rf
    sd = _first(row, ["shank_dia", "diameter_nothread"], scale, num, minimum=d * 0.99)
    if sd and sd < s:
        p["shank_dia"] = sd
    return p


def nut_params(family, title, row, scale, units, num):
    scale, units = _units(row, scale, units, num)
    d = _first(row, ["diameter", "nominal_diameter"], scale, num)
    if not d:
        return None
    p = {"d": d, "pitch": _pitch(row, units, num) or round(0.15 * d, 4)}
    s = _first(row, ["width_flats", "wid_flats", "flat_to_flat", "short_diameter", "hex_across_flats",
                     "inside_diameter", "width", "square_size"], scale, num, minimum=d)
    total = _first(row, ["overall_ht", "overall_ht12", "thickness2", "nut_height", "thickness", "thick_m",
                         "height", "thickness1", "hex_ht"], scale, num)
    t = title.lower()
    hex_h = _first(row, ["hex_ht", "thickness1", "wren_ht", "hex_height", "hex_thickness"], scale, num)
    base = _first(row, ["base_height", "base_head_height"], scale, num)
    if base:  # KS / GB cap nuts: hex height plus the dome
        dome = _first(row, ["top_radius", "radius"], scale, num) or 0.4 * d
        hex_h, total = base, round(base + dome, 4)
    if not s:
        return None
    if not total or total < 0.35 * d:  # some tables hold no overall height
        total, hex_h, p["derived"] = round((1.0 if "castle" in t or "slotted" in t else 0.8) * d, 4), None, 1
    p["s"], p["m"] = s, total
    if re.search(r"\bcap\b|acorn|dome|lid nut", t):
        p["style"] = "cap"
        p["hex_h"] = hex_h if hex_h and hex_h < total else round(0.55 * total, 4)
        body = _first(row, ["body_dia"], scale, num)
        p["dome_r"] = round(body / 2, 4) if body else \
            _first(row, ["dome_rad", "domerad", "top_radius"], scale, num) or round(0.4 * s, 4)
    elif "castle" in t or "slotted" in t:
        p["style"] = "castle" if "castle" in t else "slotted"
        p["slot_w"] = _first(row, ["slot_wid", "slot_width"], scale, num) or round(0.2 * d, 4)
        slot_h = _first(row, ["slot_ht", "slot_height"], scale, num)
        if not slot_h:
            below = _first(row, ["slot_t_dim"], scale, num)
            slot_h = total - below if below and below < total else 0.35 * total
        p["slot_h"] = round(min(slot_h, 0.55 * total), 4)
        nose = _first(row, ["nose_dia", "top_diameter"], scale, num, minimum=d)
        if nose and nose < s * 1.05:
            p["nose_d"] = nose
    elif "insert" in t:
        p["style"] = "insert"
        p["hex_h"] = hex_h if hex_h and hex_h < total else round(0.72 * total, 4)
    elif "prevailing" in t or "pt nut" in t:
        p["style"] = "torque"
        p["hex_h"] = hex_h if hex_h and hex_h < total else round(0.7 * total, 4)
    if "flange" in t or "collar" in t:
        df = _first(row, ["flange_dia", "flange_diameter", "collar_dia", "outer_diameter", "a_dia"],
                    scale, num, minimum=s)
        p["df"] = df or round(1.45 * s, 3)
        p["tf"] = _first(row, ["flange_thickness", "collar_thickness"], scale, num) or round(0.12 * d, 3)
    return p
