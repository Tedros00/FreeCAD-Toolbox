"""Gear module tables, shaft bores and keyways from the Toolbox DB (used by build_db.py).

Size params: m (module, mm), add / ded (addendum and dedendum factors), bl (backlash, mm),
std (standard prefix, for the bore table), d (= m, used to pick a default size).
"""

FAMILIES = {"spur_gear", "helical_gear", "internal_gear", "rack_gear", "bevel_gear", "bevel_pinion", "miter_gear"}


def classify(category, subcategory, title):
    if "power" not in category.lower() or subcategory.lower() != "gears":
        return None  # tie bars, sprockets and pulleys are handled elsewhere
    t = title.lower()
    if "internal" in t:
        return "internal_gear"
    if "rack" in t:
        return "rack_gear"
    if "miter" in t:
        return "miter_gear"
    if "bevel" in t:
        return "bevel_pinion" if "(pinion)" in t else "bevel_gear"
    if "helical" in t:
        return "helical_gear"
    return "spur_gear" if "spur" in t else None


def sizes(rows, prefix, units, num):
    """[(label, params)] sorted by module. units "in": SIZE is the diametral pitch."""
    out = []
    for d in rows:
        value = num(d.get("size")) or num(d.get("module_value")) or num(d.get("module"))
        if not value:
            continue
        if units == "in":
            m, label, scale = 25.4 / value, f"{value:g} DP", 25.4
        else:
            m, label, scale = value, f"{value:g}", 1.0
        prm = {"m": round(m, 5), "d": round(m, 5), "std": prefix,
               "add": num(d.get("addendumfactor")) or 1.0,
               "ded": num(d.get("dedendumfactor")) or 1.25,
               "bl": round((num(d.get("backlash")) or 0.0) * scale, 4)}
        out.append((m, label, prm))
    seen, result = set(), []
    for _, label, prm in sorted(out, key=lambda x: x[0]):
        if label not in seen:
            seen.add(label)
            result.append((label, prm))
    return result


def bores(prefix, real, rows_of, units, num):
    """[(bore, keyway width, keyway depth)] in mm for a standard."""
    scale = 25.4 if units == "in" else 1.0
    bore_table = real(f"{prefix}_DATA_PT_GEAR_BORE_SIZES")
    if not bore_table:
        return []
    keys = {}
    key_table = real(f"{prefix}_DATA_PT_GEAR_KEYWAY_SQR_RECT")
    if key_table:
        for d in rows_of(key_table):
            b, w, t = num(d.get("bore_dia")), num(d.get("key_width")), num(d.get("t2_dim")) or num(d.get("t_dim"))
            if b and w and t:
                if t > b / 2:  # inch tables give bore + depth
                    t = t - b
                keys.setdefault(round(b * scale, 3), (round(w * scale, 3), round(t * scale, 3)))
    out = {}
    for d in rows_of(bore_table):
        b = num(d.get("bore_dia"))
        if b:
            b = round(b * scale, 3)
            w, t = keys.get(b, (0.0, 0.0))
            out[b] = (b, w, t)
    return [out[b] for b in sorted(out)]
