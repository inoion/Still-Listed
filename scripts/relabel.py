"""Relabel every stored listing from its title + stored item specifics. No requests, no credits."""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from collections import Counter
from core import db, match as M

VERSION = "v6"
con = db.connect()
moves = Counter()
for pl, lid, t, c, spec, lab0 in con.execute(
        "SELECT platform, listing_id, title, condition, specifics_json, label FROM listings").fetchall():
    base = M.label_title(t, c)
    new = M.label_with_specifics(t, c, json.loads(spec), base) if spec else base
    src = "item_specifics" if new != base else "title"
    con.execute("UPDATE listings SET label=?, matched_model=?, label_reason=?, tier=?, match_basis=?, label_source=?, "
                "label_version=? WHERE platform=? AND listing_id=?",
                (*new, M.tier_of(new[0], new[2]), M.basis_of(new[0], new[2]), src, VERSION, pl, lid))
    if new[0] != lab0:
        if "-v" in sys.argv: print(f"{lab0}->{new[0]} | {pl} | {t} | {new[2]}")
        moves[f"{lab0}->{new[0]}"] += 1
if "--dry" in sys.argv:
    con.rollback()
else:
    con.commit(); db.export_csv(con)
print("label moves:", dict(moves.most_common()))
