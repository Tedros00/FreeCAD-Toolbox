"""Build FCToolbox's own database from the copied SolidWorks Toolbox DB.

* Imports the whole Toolbox catalogue (every part type, so the browser shows everything).
* Imports sizes and lengths, normalised to mm and to one parameter vocabulary, for every
  part type whose family has a FreeCAD generator.
* Writes data quality notes for values the generator has to clamp.

Usage: python -I tools/build_db.py <swbrowser.sqlite> <fctoolbox.sqlite> [<ToolboxStandards.xml>]
"""
import json
import os
import re
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bearing_data  # noqa: E402
import washer_data  # noqa: E402
import fastener_data  # noqa: E402
import gear_data  # noqa: E402
import sprocket_data  # noqa: E402
import pulley_data  # noqa: E402

SRC, DST = sys.argv[1], sys.argv[2]

STANDARD_NAMES = {
    "AI": "ANSI Inch", "AM": "ANSI Metric", "AS": "AS", "BSI": "BSI", "CISC": "CISC",
    "DIN": "DIN", "GB": "GB", "IS": "IS", "ISO": "ISO", "JIS": "JIS", "KS": "KS", "MIL": "MIL",
    "PMI": "PEM Inch", "PMM": "PEM Metric", "SKF": "SKF", "TFI": "Torrington Inch",
    "TFM": "Torrington Metric", "UNI": "Unistrut", "WTI": "Truarc",
}
INCH = {"AI", "MIL", "PMI", "TFI", "WTI"}
IN = 25.4

# ---------------------------------------------------------------- family definitions
# Each family: how to recognise its part types, and how to map size-table columns to the
# generator's parameter names. Aliases are matched case-insensitively.
FAMILIES = {
    "socket_head_cap_screw": {
        "match": lambda r: (re.search(r"SHCS|HEX_SOCKET_S_1420|HSHCS", r["data_table"] or "", re.I)
                            and r["template"]
                            and not re.search(r"pillar|set", r["title"], re.I)),
        "params": {
            "d": ["diameter"],
            "pitch": ["pitch"],
            "dk": ["head_dia", "head_diameter"],
            "k": ["head_ht", "head_length", "head_height", "head_thickness"],
            "s": ["hex_size", "socket_width", "head_diameter_inscribed", "hex_key_size"],
            "t": ["key_eng1", "socket_depth", "slot_depth", "hex_length"],
            "r_top": ["head_top_radius", "head_radius"],
            "r_fillet": ["head_fillet_radius", "radius_under_head", "radius"],
            "head_side_ht": ["head_side_ht"],
            "head_ch_ht": ["head_ch_ht"],
            "pilot_dia": ["pilot_dia"],
            "pilot_depth": ["pilot_dep"],
            "cbore_dia": ["cbore_dia"],
            "cbore_depth": ["cbore_depth"],
        },
        "required": ["d", "dk", "k", "s"],
    },
}

src = sqlite3.connect(f"file:{SRC}?mode=ro", uri=True)
TABLES = {r[0].lower(): r[0] for r in src.execute("select name from sqlite_master where type='table'")}


def real(name):
    return TABLES.get(name.lower()) if name else None


def cols(t):
    return [r[1] for r in src.execute(f'pragma table_info("{t}")')]


def resolve(prefix, ref):
    if not ref:
        return None
    ref = ref.strip()
    return real(f"{prefix}_{ref[1:]}") if ref.startswith("+") else real(ref)


def num(v):
    if v is None:
        return None
    try:
        return float(str(v).strip())
    except ValueError:
        return None


# ---------------------------------------------------------------- catalogue
catalogue = []
prefixes = sorted({m.group(1) for t in TABLES.values()
                   if (m := re.match(r"^([A-Za-z]+)_Categories$", t, re.I))})
for p in prefixes:
    P = p.upper()
    if P not in STANDARD_NAMES:
        continue  # mould-component catalogues used only by Hole Wizard
    cat_t, typ_t = real(f"{p}_Categories"), real(f"{p}_Types")
    ccols = cols(cat_t)
    cat_rows = src.execute(f'select * from "{cat_t}"').fetchall()
    for crow in cat_rows:
        c = dict(zip(ccols, crow))
        if str(c.get("IsToolbox", 1)) == "0":
            continue  # Hole Wizard definitions, not parts
        tt = real(c["TypeID"])
        if not tt:
            continue
        tcols = cols(tt)
        if not {"ID", "Title", "Filename", "DataTable"}.issubset(tcols):
            continue
        subnames = {r[0]: r[1] for r in src.execute(f'select ID, Name from "{typ_t}"')}
        for trow in src.execute(f'select * from "{tt}"'):
            t = dict(zip(tcols, trow))
            if not t.get("Filename"):
                continue
            catalogue.append({
                "prefix": P,
                "standard": STANDARD_NAMES[P],
                "category": c["Name"],
                "cat_order": c.get("OrderID") or 0,
                "subcategory": subnames.get(t["ID"], ""),
                "title": t["Title"],
                "template": t["Filename"],
                "data_table": resolve(p, t.get("DataTable")),
                "config_table": resolve(p, t.get("ConfigurationTable")),
                "src_prefix": p,
                "enabled": t.get("enabled", 1),
            })


def length_table(r):
    cfg = r["config_table"]
    if not cfg or "AltDataSource" not in cols(cfg):
        return None
    for (alt,) in src.execute(f'select distinct AltDataSource from "{cfg}"'):
        cand = resolve(r["src_prefix"], alt) if alt else None
        if cand and re.search(r"length|_LD$", cand, re.I):
            return cand
    return None


def thread_minor(r, base_size, pitch_src):
    """Minor diameter from <prefix>_DATA_Thrd when available (in source units)."""
    t = real(f"{r['src_prefix']}_DATA_Thrd")
    if not t:
        return None
    c = {x.lower(): x for x in cols(t)}
    if "size" not in c or "thd_minor" not in c:
        return None
    rows = src.execute(f'select * from "{t}" where "{c["size"]}" = ?', (base_size,)).fetchall()
    names = cols(t)
    best = None
    for row in rows:
        d = {k.lower(): v for k, v in zip(names, row)}
        tpu = num(d.get("tpu"))
        if pitch_src is not None and tpu is not None and abs(tpu - pitch_src) > 1e-6:
            continue
        best = num(d.get("thd_minor"))
        break
    return best


def add_plain_sizes(pid, family, data, r, units):
    """Bearings and washers have a single Size choice and no length table."""
    dt = r["data_table"]
    names = [c.lower() for c in cols(dt)]
    scale = IN if units == "in" else 1.0
    out = []
    for row in src.execute(f'select * from "{dt}"'):
        d = dict(zip(names, row))
        if str(d.get("enabled", 1)) == "0":
            continue
        prm = data.params(family, r["title"], dt, d, scale, num)
        if prm is None:
            qa.append(f"{pid} {d.get('size')}: incomplete dimensions, skipped")
            continue
        base = str(d.get("size")).strip()
        if "sid" in prm and not (prm["d"] + (prm["od"] - prm["d"]) / 4 < prm["sid"] < prm["od"]):
            qa.append(f"{pid} {base}: implausible raceway diameter SID {prm['sid']} (generator derives it)")
        if data is bearing_data:
            key = (prm["d"], prm["od"], prm["w"], base)
        else:
            key = (prm["id"], prm["od"], prm["h"], base)
        out.append((key, base, prm))
    seen = {}
    for j, ((bore, od, w, _), base, prm) in enumerate(sorted(out, key=lambda x: x[0])):
        label = f"{base} ({bore:.4g}x{od:.4g}x{w:.4g})"
        seen[label] = seen.get(label, 0) + 1
        if seen[label] > 1:
            label = f"{label} #{seen[label]}"
        dst.execute("insert into sizes values (?,?,?,?,?)", (pid, label, base, j, json.dumps(prm)))
    if not out:
        dst.execute("update part_types set family = null where id = ?", (pid,))
    return len(out)


def add_lengths(pid, r, scale):
    lt = length_table(r)
    if not lt:
        qa.append(f"{pid}: no length table found")
        return 0
    ll = {c.lower(): c for c in cols(lt)}
    lcol, tcol, scol = ll.get("length"), ll.get("thread_length"), ll.get("size")
    if not (lcol and scol):
        return 0
    q = f'select "{scol}", "{lcol}", {f"{chr(34)}{tcol}{chr(34)}" if tcol else "NULL"}'
    q += f', {chr(34) + ll["enabled"] + chr(34) if "enabled" in ll else 1} from "{lt}"'
    count = 0
    for s, L, b, en in src.execute(q):
        if str(en) == "0" or num(L) is None:
            continue
        bmm = round(num(b) * scale, 4) if num(b) is not None else None
        dst.execute("insert into lengths values (?,?,?,?)", (pid, str(s).strip(), round(num(L) * scale, 4), bmm))
        count += 1
    return count


def rows_of(table):
    names = [c.lower() for c in cols(table)]
    for row in src.execute(f'select * from "{table}"'):
        d = dict(zip(names, row))
        if str(d.get("enabled", 1)) != "0":
            yield d


_iso_heads = {}


def iso_heads():
    """d -> (across flats, head height) from ISO 4014/4017, for tables that omit them."""
    if not _iso_heads:
        for name in ("ISO_DATA_BS_HBOLT4017", "ISO_DATA_BS_HBOLT4014"):
            for d in rows_of(real(name)):
                _iso_heads[round(num(d["diameter"]), 2)] = (num(d["width_flats"]), num(d["head_ht"]))
    return _iso_heads


def store_sizes(pid, rows, units):
    """rows: [(label, base, params)]; duplicate labels get their pitch appended."""
    seen = {}
    for label, _, _ in rows:
        seen[label] = seen.get(label, 0) + 1
    used = set()
    for j, (label, base, prm) in enumerate(rows):
        if seen[label] > 1:
            label = f"{label}-{25.4 / prm['pitch']:.3g}" if units == "in" else f"{label}x{prm['pitch']:g}"
        while label in used:
            label += "*"
        used.add(label)
        dst.execute("insert into sizes values (?,?,?,?,?)", (pid, label, base, j, json.dumps(prm)))
    if not rows:
        dst.execute("update part_types set family = null where id = ?", (pid,))
    return len(rows)


def add_bolt_sizes(pid, r, units):
    rows = []
    for d in rows_of(r["data_table"]):
        prm = fastener_data.bolt_params(r["title"], d, IN if units == "in" else 1.0, units, num, iso_heads())
        base = str(d.get("size")).strip()
        if prm is None:
            qa.append(f"{pid} {base}: incomplete dimensions, skipped")
            continue
        rows.append((str(d.get("size_desig") or base).strip(), base, prm))
    return store_sizes(pid, rows, units)


def add_nut_sizes(pid, family, r, units):
    rows = []
    for d in rows_of(r["data_table"]):
        prm = fastener_data.nut_params(family, r["title"], d, IN if units == "in" else 1.0, units, num)
        base = str(d.get("size")).strip()
        if prm is None:
            qa.append(f"{pid} {base}: incomplete dimensions, skipped")
            continue
        if prm.pop("derived", None):
            qa.append(f"{pid} {base}: table has no nut height, derived from the diameter")
        rows.append((str(d.get("size_desig") or base).strip(), base, prm))
    rows.sort(key=lambda x: (x[2]["d"], -x[2]["pitch"]))  # coarse pitch first
    return store_sizes(pid, rows, units)


# ---------------------------------------------------------------- build destination
os.makedirs(os.path.dirname(os.path.abspath(DST)), exist_ok=True)  # data/ is not in git
if os.path.exists(DST):
    os.remove(DST)
dst = sqlite3.connect(DST)
dst.executescript("""
create table meta(key text primary key, value text);
create table part_types(
    id text primary key, standard text, prefix text, category text, cat_order integer,
    subcategory text, title text, template text, family text, units text,
    source_table text, sort integer);
create table sizes(
    part_type text, size text, base_size text, sort integer, params text,
    primary key(part_type, size));
create table lengths(part_type text, base_size text, length real, thread_length real);
create index lengths_idx on lengths(part_type, base_size);
""")

qa = []
n_sizes = n_lengths = 0
used_ids = set()
for i, r in enumerate(catalogue):
    fam_name = None
    for fname, fdef in FAMILIES.items():
        if r["data_table"] and fdef["match"](r):
            fam_name = fname
            break
    if not fam_name and r["data_table"] and bearing_data.is_bearing_category(r["category"]):
        fam_name = bearing_data.classify(r["title"], r["data_table"], cols(r["data_table"]))
    if not fam_name and r["data_table"] and washer_data.is_washer_category(r["category"]):
        fam_name = washer_data.classify(r["title"], r["subcategory"], cols(r["data_table"]))
    if not fam_name and r["data_table"]:
        fam_name = gear_data.classify(r["category"], r["subcategory"], r["title"])
    if not fam_name and r["data_table"]:
        fam_name = sprocket_data.classify(r["category"], r["subcategory"], r["title"], cols(r["data_table"]))
    if not fam_name and r["data_table"]:
        fam_name = pulley_data.classify(r["data_table"])
    if not fam_name and r["data_table"]:
        fam_name = fastener_data.classify(r["category"], r["subcategory"], r["title"], r["prefix"],
                                          cols(r["data_table"]))
    units = "in" if r["prefix"] in INCH else "mm"
    pid = f"{r['prefix']}:{os.path.splitext(os.path.basename(r['template']))[0]}:{r['data_table'] or i}"
    if pid in used_ids:  # two catalogue entries sharing template and table
        pid = f"{pid}:{i}"
    used_ids.add(pid)
    dst.execute("insert or replace into part_types values (?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, r["standard"], r["prefix"], r["category"], r["cat_order"], r["subcategory"],
                 r["title"], r["template"], fam_name, units, r["data_table"], i))
    if not fam_name:
        continue
    if fam_name in gear_data.FAMILIES | sprocket_data.FAMILIES | pulley_data.FAMILIES:
        if fam_name in pulley_data.FAMILIES:
            rows = pulley_data.sizes(r["data_table"], r["prefix"], units, num, rows_of, real)
        else:
            module = gear_data if fam_name in gear_data.FAMILIES else sprocket_data
            rows = module.sizes(list(rows_of(r["data_table"])), r["prefix"], units, num)
        for j, (label, prm) in enumerate(rows):
            dst.execute("insert into sizes values (?,?,?,?,?)", (pid, label, label, j, json.dumps(prm)))
        n_sizes += len(rows)
        if f"bores:{r['prefix']}" not in {k for (k,) in dst.execute("select key from meta")}:
            table = gear_data.bores(r["src_prefix"], real, rows_of, units, num)
            dst.execute("insert into meta values (?, ?)", (f"bores:{r['prefix']}", json.dumps(table)))
        continue
    if fam_name == "hex_bolt":
        n_sizes += add_bolt_sizes(pid, r, units)
        n_lengths += add_lengths(pid, r, 1.0 if units == "mm" else IN)
        continue
    if fam_name in ("hex_nut", "square_nut"):
        n_sizes += add_nut_sizes(pid, fam_name, r, units)
        continue
    if fam_name not in FAMILIES:
        data = bearing_data if fam_name.endswith("bearing") else washer_data
        n_sizes += add_plain_sizes(pid, fam_name, data, r, units)
        continue

    fdef = FAMILIES[fam_name]
    dt = r["data_table"]
    dcols = cols(dt)
    low = {c.lower(): c for c in dcols}
    scale = IN if units == "in" else 1.0
    rows = src.execute(f'select * from "{dt}"').fetchall()
    labels_seen = {}
    size_rows = []
    for row in rows:
        d = {k.lower(): v for k, v in zip(dcols, row)}
        if str(d.get("enabled", 1)) == "0":
            continue
        base = str(d.get("size")).strip()
        params = {}
        for pname, aliases in fdef["params"].items():
            for a in aliases:
                if a in low and num(d.get(a)) is not None:
                    params[pname] = num(d.get(a))
                    break
        if any(params.get(k) is None for k in fdef["required"]):
            qa.append(f"{pid} {base}: missing required params, skipped")
            continue
        pitch_src = params.get("pitch")
        # unit conversion
        for k in list(params):
            if k == "pitch":
                continue
            params[k] = round(params[k] * scale, 4)
        if pitch_src:
            params["pitch"] = round(IN / pitch_src, 4) if units == "in" else pitch_src
        if "head_side_ht" in params:
            params["head_chamfer"] = round(params["k"] - params.pop("head_side_ht"), 4)
        if "head_ch_ht" in params:
            params["head_chamfer"] = params.pop("head_ch_ht")
        minor = thread_minor(r, base, pitch_src)
        if minor:
            params["d_minor"] = round(minor * scale, 4)
        label = str(d.get("size_desig") or base).strip()
        size_rows.append((label, base, params, pitch_src))
        labels_seen[label] = labels_seen.get(label, 0) + 1

    for j, (label, base, params, pitch_src) in enumerate(size_rows):
        if labels_seen[label] > 1 and pitch_src:
            label = f"{label}-{pitch_src:g}" if units == "in" else f"{label}x{pitch_src:g}"
        # data quality: implausible head top radius
        if params.get("r_top", 0) > 0.08 * params["dk"]:
            qa.append(f"{pid} {label}: head top radius {params['r_top']} > 8% of head dia "
                      f"{params['dk']} (generator clamps it)")
        dst.execute("insert or replace into sizes values (?,?,?,?,?)",
                    (pid, label, base, j, json.dumps(params)))
        n_sizes += 1

    n_lengths += add_lengths(pid, r, scale)

# crown (face) gears are not in the Toolbox: one entry beside each spur gear, same module / DP list
spurs = dst.execute("select id, standard, prefix, category, cat_order, subcategory, units, sort from part_types "
                    "where family = 'spur_gear'").fetchall()
for sid, standard, prefix, category, cat_order, subcategory, units, sort in spurs:
    pid = f"{prefix}:crown_gear"
    dst.execute("insert into part_types values (?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, standard, prefix, category, cat_order, subcategory, "Crown Gear (Face Gear)", "",
                 "crown_gear", units, None, sort))
    dst.execute("insert into sizes select ?, size, base_size, sort, params from sizes where part_type = ?", (pid, sid))
    n_sizes += dst.execute("select count(*) from sizes where part_type = ?", (pid,)).fetchone()[0]

# metric belt pulleys: not in the Toolbox, approximate dimensions from pulley_data
for k, profile in enumerate(pulley_data.METRIC):
    pid = f"metric:timing_pulley_{profile.lower()}"
    # "ISO" only picks the metric shaft and keyway table
    dst.execute("insert into part_types values (?,?,?,?,?,?,?,?,?,?,?,?)",
                (pid, "Metric Belts", "ISO", "Power Transmission", 0, "Timing Belt Pulleys",
                 f"{profile} Timing Pulley (approximate)", "", "timing_pulley", "mm", None, k))
    for j, (label, prm) in enumerate(pulley_data.metric(profile)):
        dst.execute("insert into sizes values (?,?,?,?,?)", (pid, label, label, j, json.dumps(prm)))
        n_sizes += 1

dst.execute("insert into meta values ('source', ?)", (os.path.basename(SRC),))
dst.execute("insert into meta values ('note', 'Derived from SOLIDWORKS Toolbox data. Personal use only; do not redistribute.')")
dst.commit()

fam_counts = dict(dst.execute("select coalesce(family,'(not ported)'), count(*) from part_types group by 1"))
print("part types:", len(catalogue), fam_counts)
print("sizes:", n_sizes, "lengths:", n_lengths)
qa_path = os.path.join(os.path.dirname(DST), "data_quality.txt")
with open(qa_path, "w", encoding="utf-8") as f:
    f.write("\n".join(qa) + "\n")
print("qa notes:", len(qa), "->", qa_path)
