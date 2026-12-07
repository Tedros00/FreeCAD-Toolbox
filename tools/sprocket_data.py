"""Chain tables from the Toolbox DB (used by build_db.py).

Size params (mm): pitch, roller (dia), tooth_w (single strand tooth width), tooth_wn (width per
strand when several), transverse (strand spacing), strands, plate_w, relief, groove_w,
guide_center, std (bore table), d (= pitch, to pick a default size).
"""

FAMILIES = {"roller_sprocket", "strand_sprocket", "silent_sprocket"}


def classify(category, subcategory, title, columns):
    if "power" not in category.lower():
        return None
    sub = subcategory.lower()
    if "sprocket" not in sub and "chain" not in sub:
        return None
    c = {x.lower() for x in columns}
    if "silent" in title.lower():
        return "silent_sprocket"
    if "strands_avail" in c:
        return "strand_sprocket"
    return "roller_sprocket" if "pitch" in c else None


def sizes(rows, prefix, units, num):
    scale = 25.4 if units == "in" else 1.0
    out, seen = [], set()
    for d in rows:
        label = str(d.get("size") or "").strip()
        pitch = num(d.get("pitch"))
        if not label or not pitch or label in seen:
            continue

        def get(*names):
            for a in names:
                v = num(d.get(a))
                if v:
                    return round(v * scale, 4)
            return None

        pitch = round(pitch * scale, 4)
        width = get("width", "inwidth", "thickness") or round(0.6 * pitch, 4)
        p = {"pitch": pitch, "d": pitch, "std": prefix,
             "roller": get("diameter", "rolrdia") or round(0.45 * pitch, 4)}
        single = get("tooth_wid", "fw1")
        if "thickness" in d and not single:
            single = width  # silent and detachable chain tables give the sprocket thickness
        p["tooth_w"] = single or round(0.93 * width - 0.006 * 25.4 * (units == "in"), 4)
        if "strands_avail" in d:
            p["tooth_wn"] = get("fw23") or round(0.9 * width, 4)
        for key, names in (("transverse", ("transv_pitch",)), ("plate_w", ("plate_wid", "chainht")),
                           ("relief", ("side_relief", "chamfer_wid")), ("groove_w", ("grvwidth",))):
            v = get(*names)
            if v:
                p[key] = v
        strands = num(d.get("num_strands"))
        if strands:
            p["strands"] = int(strands)
        if str(d.get("guidetype", "")).lower() == "center":
            p["guide_center"] = 1
        seen.add(label)
        out.append((pitch, label, p))
    return [(label, p) for _, label, p in sorted(out, key=lambda x: (x[0], x[1]))]
