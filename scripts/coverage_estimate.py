"""eBay coverage estimate (no credits). Two-sample capture-recapture, Chapman estimator, same-day samples:
  sample 1 = whole units seen by the standard 3 queries in the complete full/daily run of the same day
  sample 2 = whole units seen by the 10 extra queries (data/coverage_sightings.json)
The two query sets share words ("nutribullet", "900"...), so the samples are NOT independent. That makes the
estimate too low if anything, and a listing that matches none of the words cannot be counted at all.
"""
import json, pathlib, sqlite3
ROOT = pathlib.Path(__file__).resolve().parent.parent
c = sqlite3.connect(ROOT / "data" / "stilllisted.sqlite")
d = json.loads((ROOT / "data" / "coverage_sightings.json").read_text(encoding="utf-8"))
run, day = c.execute("SELECT run_id, substr(started_at,1,10) FROM runs WHERE kind IN ('daily','full') AND finished_at IS NOT NULL "
                     "AND json_extract(notes,'$.complete.ebay')=1 AND substr(started_at,1,10)=(SELECT substr(started_at,1,10) FROM runs WHERE run_id=?) "
                     "ORDER BY run_id DESC LIMIT 1", (d["run_id"],)).fetchone()
s1 = {x[0] for x in c.execute("SELECT listing_id FROM observations WHERE run_id=? AND platform='ebay'", (run,))}
s2 = set().union(*map(set, d["sightings"].values()))
out = {"standard_run": run, "date": day}
for name, cond in (("all", ""), ("A", " AND tier='A'"), ("B", " AND tier='B'")):
    w = {x[0] for x in c.execute("SELECT listing_id FROM listings WHERE platform='ebay' AND label LIKE 'whole_unit%' "
                                 "AND COALESCE(status,'live')<>'gone'" + cond)}
    a, b = s1 & w, s2 & w
    m = len(a & b)
    est = (len(a) + 1) * (len(b) + 1) / (m + 1) - 1
    out[name] = {"standard": len(a), "extra": len(b), "both": m, "only_extra": len(b - a), "only_standard": len(a - b),
                 "union": len(a | b), "estimate": round(est), "standard_share": round(len(a) / est, 3)}
(ROOT / "data" / "coverage_result.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
print(json.dumps(out, indent=1))
