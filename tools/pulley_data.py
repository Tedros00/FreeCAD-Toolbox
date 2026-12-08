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


# Metric curved-tooth belts. The Toolbox has no data for them and their makers' groove drawings
# are not published here, so these pulleys are APPROXIMATE. Sources:
#   pitch line offset (PLD): Pfeifer Industries diameter charts (HTD); GT2 values as used by the
#     droftarts / Kekht OpenSCAD pulley script
#   groove depth and opening: the same script (its tooth figures; only the numbers are used)
#   belt widths: Texas Belting and RCT tables; GT2 3 and 5 mm widths are assumed
#   smallest pulleys: Pfeifer charts (HTD); GT2 chosen here
#   flange sizes and face widths: chosen here
METRIC = {
    # section: (pitch, PLD, groove depth, groove opening, smallest pulley, belt widths)
    "GT2": {"2mm": (2.0, 0.254, 0.764, 1.494, 10, (6, 9)),
            "3mm": (3.0, 0.381, 1.169, 2.31, 12, (6, 9, 15)),
            "5mm": (5.0, 0.5715, 1.969, 3.952, 14, (9, 15, 25))},
    "HTD": {"3M": (3.0, 0.381, 1.289, 2.27, 9, (6, 9, 15)),
            "5M": (5.0, 0.5715, 2.199, 3.781, 13, (9, 15, 25)),
            "8M": (8.0, 0.6858, 3.607, 6.603, 14, (20, 30, 50, 85))},
}
# 8 mm HTD pulleys that the chart lists slightly oversize
OVERSIZE = {"8M": {28: 70.08, 29: 72.62, 30: 75.13, 31: 77.65, 32: 80.16, 33: 82.68}}


def metric(profile):
    """[(size label, params)] of one metric profile."""
    out = []
    for label, (pitch, pld, depth, opening, smallest, widths) in METRIC[profile].items():
        p = {"profile": "round", "pitch": pitch, "d": pitch, "std": "ISO", "offset": round(2 * pld, 4),
             "min_teeth": smallest, "groove_h": depth, "groove_w": opening,
             "radius_top": round(0.05 * pitch, 3),
             "flange_angle": 17.0, "flange_t": round(max(1.0, 0.4 * depth), 2),
             "flange_h": round(max(1.0, 0.85 * depth), 2),
             "outside": {str(z): od for z, od in OVERSIZE.get(label, {}).items()},
             "widths": [[f"{w}", float(w), round(w + 1.0 + 0.02 * w, 2), round(w + 3.0 + 0.03 * w, 2)]
                        for w in widths]}
        out.append((label, p))
    return out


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
