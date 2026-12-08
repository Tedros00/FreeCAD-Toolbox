"""Timing belt pulley tables from the Toolbox DB (used by build_db.py).

The size is the belt section (MXL, XL, L, H, XH, XXH). Params (mm): pitch, groove_angle (between
the flanks, degrees), groove_w (opening at the outside diameter), groove_h, radius_top,
radius_bottom, flange_angle, flange_t, flange_h, outside ({teeth: outside diameter}), widths
([designation, belt width, face width flanged, face width unflanged]), std (bore table),
d (= pitch, to pick a default size).
"""

FAMILIES = {"timing_pulley"}


def classify(data_table):
    return "timing_pulley" if data_table.upper().endswith("_DATA_PT_TBPULLEY") else None


def sizes(data_table, prefix, units, num, rows_of, real):
    scale = 25.4 if units == "in" else 1.0

    def mm(v):
        return round(num(v) * scale, 4)

    widths, outside = {}, {}
    for d in rows_of(real(f"{data_table}_BELTWIDTHS")):
        key = (str(d["size"]).strip(), str(d["designation"]).strip())
        entry = widths.setdefault(key, {"belt": mm(d["belt_width"])})
        entry[str(d["flange"]).strip().lower()] = mm(d["pulley_width"])
    for d in rows_of(real(f"{data_table}_GROOVES")):
        outside.setdefault(str(d["size"]).strip(), {})[int(num(d["number_grvs"]))] = mm(d["diameter"])

    out = []
    for d in rows_of(data_table):
        label = str(d["size"]).strip()
        mine = sorted((w["belt"], name, w) for (size, name), w in widths.items() if size == label)
        if not mine or label not in outside:
            continue
        p = {"pitch": mm(d["pitch"]), "d": mm(d["pitch"]), "std": prefix,
             "groove_angle": num(d["grv_ang"]), "groove_w": mm(d["grv_width"]), "groove_h": mm(d["grv_depth"]),
             "radius_top": mm(d["grv_rad_top"]), "radius_bottom": mm(d["grv_rad_bot"]),
             "flange_angle": num(d["flange_ang"]), "flange_t": mm(d["flange_thickness"]),
             "flange_h": mm(d["flange_ht"]),
             "outside": {str(z): od for z, od in sorted(outside[label].items())},
             "widths": [[name, belt, w.get("flanged") or w.get("unflanged"),
                         w.get("unflanged") or w.get("flanged")] for belt, name, w in mine]}
        out.append((p["pitch"], label, p))
    return [(label, p) for _, label, p in sorted(out, key=lambda x: x[0])]
