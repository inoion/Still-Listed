"""Build config/aliases_nutribullet.yaml: retail/packaging codes (e.g. NB-WL088D-23) that are NOT on the
184-SKU recall list but appear in our listings next to one wattage only. No requests, no credits.

Rule: code family = 'NB' + up to 3 letters + 3 digits (NB-WL088D-23 -> NBWL088). Count listings whose title
(or item specifics) give exactly one of 600W/900W, or another wattage. Keep a family when >= 8 such listings
and >= 80% agree on one series. Every observed alias is NOT CONFIRMED (not on the recall site) -> Tier B only.
Recall-list base codes (NBR-0801x, NB9-1301x, NB-101S, NB-201S) are built in match.py from the 184 list itself.
"""
import json, pathlib, re, sqlite3, sys
from collections import defaultdict
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core import match as M

M.OBSERVED = {}  # derive from scratch
MIN_N, MIN_AGREE = 8, 0.80
FAM_RE = re.compile(r"^(NB[A-Z]{0,3}\d{3})")

con = sqlite3.connect(ROOT / "data" / "stilllisted.sqlite")
ev = defaultdict(lambda: {"600": 0, "900": 0, "other_w": 0, "listings": 0})
for title, spec in con.execute("SELECT title, specifics_json FROM listings"):
    s = json.loads(spec) if spec else {}
    txt = title + " " + " ".join(str(s.get(k, "")) for k in ("MPN", "Model", "Series"))
    fams = set()
    for kind, _, disp in M.find_codes(txt):
        if kind == "unknown":
            f = FAM_RE.match(M._norm_code(disp))
            if f and not (M.DEF_OTHER_RE.search(disp) or M.OTHER_MODEL_RE.search(f.group(1))):
                fams.add(f.group(1))
    if not fams:
        continue
    w = M._title_watts(title) | {m.group(1) for m in M.SPEC_W_RE.finditer(str(s.get("Wattage", "")) + " " + str(s.get("Power", "")))
                                 if m.group(1) in ("600", "900")}
    other = M.OTHER_W_RE.search(title)
    for f in fams:
        ev[f]["listings"] += 1
        if other and not w:
            ev[f]["other_w"] += 1
        elif len(w) == 1:
            ev[f][next(iter(w))] += 1

keep = []
for fam, e in sorted(ev.items(), key=lambda kv: -kv[1]["listings"]):
    n = e["600"] + e["900"] + e["other_w"]
    if n < MIN_N:
        continue
    s = "600" if e["600"] >= e["900"] else "900"
    agree = e[s] / n
    if agree >= MIN_AGREE:
        keep.append({"code": fam, "series": s, "status": "NOT CONFIRMED (not on recall site; observed in listings)",
                     "evidence": {"listings_with_code": e["listings"], "with_600W": e["600"], "with_900W": e["900"],
                                  "with_other_wattage": e["other_w"], "agreement": round(agree, 2)}})
    print(f"{fam:10} n={n:3} 600={e['600']:3} 900={e['900']:3} other={e['other_w']:2} -> "
          f"{'KEEP ' + s if agree >= MIN_AGREE else 'drop'} ({agree:.0%})")

out = ROOT / "config" / "aliases_nutribullet.yaml"
header = ("# Observed code aliases. Built by scripts/build_aliases.py from stored listings (no credits).\n"
          "# NOT CONFIRMED: none of these codes is on the CPSC/recall-site 184-SKU list.\n"
          "# Listings resolved through them are Tier B and marked 'alias (observed, NOT CONFIRMED)'.\n"
          f"# Rule: >= {MIN_N} listings with one wattage cue, >= {int(MIN_AGREE*100)}% agreeing.\n")
import yaml
out.write_text(header + yaml.safe_dump({"observed_aliases": keep}, sort_keys=False), encoding="utf-8")
print(f"kept {len(keep)} -> {out.relative_to(ROOT)}")
