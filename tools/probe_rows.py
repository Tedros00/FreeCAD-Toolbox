"""Print sample rows from named tables of the copied Toolbox DB (read-only)."""
import sqlite3
import sys

db = sys.argv[1]
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
limit = 400
for spec in sys.argv[2:]:
    t, _, n = spec.partition(":")
    n = int(n) if n else 8
    cols = [r[1] for r in con.execute(f'pragma table_info("{t}")')]
    print(f"\n== {t} ({con.execute(f'select count(*) from \"{t}\"').fetchone()[0]} rows)")
    print(" | ".join(cols))
    for row in con.execute(f'select * from "{t}" limit {n}'):
        print(" | ".join(str(v)[:60] for v in row))
