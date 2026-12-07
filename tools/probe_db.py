"""Explore the copied SolidWorks Toolbox database (read-only)."""
import re
import sqlite3
import sys
from collections import Counter

db = sys.argv[1]
con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
names = [r[0] for r in con.execute("select name from sqlite_master where type='table'")]

kinds = Counter()
other = []
for n in names:
    m = re.match(r"^([A-Za-z]+)_(DATA|CFG)_", n, re.I)
    if m:
        kinds[(m.group(1).upper(), m.group(2).upper())] += 1
    else:
        other.append(n)

print("tables:", len(names))
print("prefix/kind counts:")
for k, v in sorted(kinds.items()):
    print("  ", k, v)
print("other tables:", len(other))
for n in sorted(other)[:80]:
    cols = [r[1] for r in con.execute(f'pragma table_info("{n}")')]
    cnt = con.execute(f'select count(*) from "{n}"').fetchone()[0]
    print("  ", n, cnt, cols[:12])

pat = sys.argv[2] if len(sys.argv) > 2 else None
if pat:
    print("\nTables matching", pat)
    for n in sorted(names):
        if re.search(pat, n, re.I):
            cols = [r[1] for r in con.execute(f'pragma table_info("{n}")')]
            cnt = con.execute(f'select count(*) from "{n}"').fetchone()[0]
            print("  ", n, cnt, cols[:20])
