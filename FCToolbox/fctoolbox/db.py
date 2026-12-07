"""Read access to data/fctoolbox.sqlite (all dimensions in mm)."""
import json
import sqlite3
from functools import lru_cache

from . import DB_PATH

_con = None


def con():
    global _con
    if _con is None:
        _con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, check_same_thread=False)
        _con.row_factory = sqlite3.Row
    return _con


def catalogue():
    """All part types, ordered for the browser tree."""
    q = ("select id, standard, category, cat_order, subcategory, title, family from part_types "
         "order by standard, cat_order, category, subcategory, title")
    return [dict(r) for r in con().execute(q)]


@lru_cache(maxsize=None)
def part_type(pid):
    r = con().execute("select * from part_types where id = ?", (pid,)).fetchone()
    return dict(r) if r else None


@lru_cache(maxsize=None)
def sizes(pid):
    """[(size_label, base_size, params)] in table order."""
    q = "select size, base_size, params from sizes where part_type = ? order by sort"
    return [(r["size"], r["base_size"], json.loads(r["params"])) for r in con().execute(q, (pid,))]


def size_params(pid, size):
    for label, base, params in sizes(pid):
        if label == size:
            return base, params
    return None, None


@lru_cache(maxsize=None)
def lengths(pid, base_size):
    """[(length, thread_length)] sorted by length."""
    q = ("select length, thread_length from lengths where part_type = ? and base_size = ? "
         "order by length")
    seen, out = set(), []
    for r in con().execute(q, (pid, base_size)):
        if r["length"] in seen:
            continue
        seen.add(r["length"])
        out.append((r["length"], r["thread_length"]))
    return out


def ported_types():
    q = "select id from part_types where family is not null order by standard, title"
    return [r["id"] for r in con().execute(q)]


def find_type(standard, title_contains):
    q = "select id from part_types where standard = ? and title like ? and family is not null"
    r = con().execute(q, (standard, f"%{title_contains}%")).fetchone()
    return r["id"] if r else None


@lru_cache(maxsize=None)
def bores(standard):
    """Standard shaft diameters of a standard: [(bore, keyway width, keyway depth)] in mm."""
    r = con().execute("select value from meta where key = ?", (f"bores:{standard}",)).fetchone()
    return [tuple(x) for x in json.loads(r[0])] if r else []


def keyway(standard, bore):
    """(width, depth into the hub) for a bore, from the nearest standard shaft size."""
    table = [b for b in bores(standard) if b[1] and b[2]]
    if table:
        best = min(table, key=lambda b: abs(b[0] - bore))
        return best[1], best[2]
    return round(0.25 * bore, 1), round(0.12 * bore, 1)


def fmt_len(v):
    return f"{v:g}"
