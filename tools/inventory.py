"""Build an inventory of every Toolbox part type from the copied SolidWorks Toolbox DB.

Writes research/inventory.csv (one row per part type) and research/inventory.md (summary).
A "family" groups part types whose size tables share the same geometric columns, i.e. types
that one FreeCAD generator could serve.

Usage: python -I tools/inventory.py <swbrowser.sqlite> <out_dir>
"""
import csv
import os
import re
import sqlite3
import sys
from collections import defaultdict

NON_GEOM = {"enabled", "key", "sortorder", "sort", "name to match", "xxtpu", "size_desig",
            "show_additional_comment", "drivetypes", "holelocation", "holediameter",
            "cbore_dia", "cbore_depth", "head_clearance", "cbore_innerdia"}

db, out_dir = sys.argv[1], sys.argv[2]
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
tables = {r[0].lower(): r[0] for r in con.execute("select name from sqlite_master where type='table'")}


def real(name):
    return tables.get(name.lower())


def cols(t):
    return [r[1] for r in con.execute(f'pragma table_info("{t}")')]


def count(t):
    return con.execute(f'select count(*) from "{t}"').fetchone()[0]


def resolve(prefix, ref):
    """'+DATA_X' -> '<PREFIX>_DATA_X' (case-insensitive lookup)."""
    if not ref:
        return None
    ref = ref.strip()
    if ref.startswith("+"):
        return real(f"{prefix}_{ref[1:]}")
    return real(ref)


prefixes = sorted({m.group(1) for t in tables.values()
                   if (m := re.match(r"^([A-Za-z]+)_Categories$", t, re.I))})

rows = []
for p in prefixes:
    cat_t = real(f"{p}_Categories")
    typ_t = real(f"{p}_Types")
    if not cat_t or not typ_t:
        continue
    cats = {r[0]: r[1] for r in con.execute(f'select TypeID, Name from "{cat_t}"')}
    subtypes = {}
    for r in con.execute(f'select ID, Name, CategoryID from "{typ_t}"'):
        subtypes[r[0]] = (r[1], r[2])
    for type_table_id, cat_name in cats.items():
        tt = real(type_table_id)
        if not tt:
            continue
        c = cols(tt)
        need = {"ID", "Title", "Filename", "DataTable", "ConfigurationTable"}
        if not need.issubset(set(c)):
            continue
        sel = "ID, Title, Filename, DataTable, ConfigurationTable, enabled"
        for (sid, title, fname, data_ref, cfg_ref, enabled) in con.execute(f'select {sel} from "{tt}"'):
            data_t = resolve(p, data_ref)
            cfg_t = resolve(p, cfg_ref)
            sizes = count(data_t) if data_t else 0
            geom = sorted(c2.lower() for c2 in cols(data_t) if c2.lower() not in NON_GEOM) if data_t else []
            # length table referenced from the config table, if any
            len_t, lengths = None, 0
            if cfg_t and "AltDataSource" in cols(cfg_t):
                for (alt,) in con.execute(f'select distinct AltDataSource from "{cfg_t}"'):
                    cand = resolve(p, alt) if alt else None
                    if cand and re.search(r"length", cand, re.I):
                        len_t, lengths = cand, count(cand)
                        break
            sub_name = subtypes.get(sid, ("", ""))[0]
            rows.append({
                "standard_prefix": p,
                "category": cat_name,
                "subcategory": sub_name,
                "title": title,
                "template": fname,
                "data_table": data_t or "",
                "config_table": cfg_t or "",
                "length_table": len_t or "",
                "sizes": sizes,
                "size_length_rows": lengths,
                "enabled": enabled,
                "geom_signature": "|".join(geom),
            })

os.makedirs(out_dir, exist_ok=True)
with open(os.path.join(out_dir, "inventory.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

# Families: identical geometric signature within the same category
fam = defaultdict(list)
for r in rows:
    if r["geom_signature"]:
        fam[(r["category"].lower(), r["geom_signature"])].append(r)

by_cat = defaultdict(lambda: [0, 0, 0])
for r in rows:
    k = r["category"]
    by_cat[k][0] += 1
    by_cat[k][1] += r["sizes"]
    by_cat[k][2] += r["size_length_rows"]
fam_by_cat = defaultdict(int)
for (cat, _), members in fam.items():
    fam_by_cat[cat] += 1

with open(os.path.join(out_dir, "inventory.md"), "w", encoding="utf-8") as f:
    f.write("# Toolbox inventory\n\n")
    f.write(f"- Part types: **{len(rows)}** across {len(prefixes)} standards/catalogues\n")
    f.write(f"- Exact-schema families (upper bound on generators): **{len(fam)}**\n")
    f.write(f"- Size rows: {sum(r['sizes'] for r in rows)}, size x length rows: "
            f"{sum(r['size_length_rows'] for r in rows)}\n\n")
    f.write("| Category | Part types | Size rows | Size x length rows | Schema families |\n|---|---|---|---|---|\n")
    for k in sorted(by_cat, key=lambda k: -by_cat[k][0]):
        a, b, c = by_cat[k]
        f.write(f"| {k} | {a} | {b} | {c} | {fam_by_cat[k.lower()]} |\n")
    f.write("\nStandards/catalogues: " + ", ".join(prefixes) + "\n")
    f.write("\nSee inventory.csv for every part type, its template, data table and length table.\n")

print(len(rows), "types;", len(fam), "schema families")
for k in sorted(by_cat, key=lambda k: -by_cat[k][0]):
    print(f"  {k}: {by_cat[k][0]} types, {fam_by_cat[k.lower()]} families")
