"""Freeze today's data for publishing. No requests, no credits.

  python scripts/snapshot.py [YYYY-MM-DD] [--replace]  -> data/export/snapshot_<date>/

Copies the CSV exports and the spot-check result, and writes summary.json with the headline counts.
An existing snapshot is never changed unless --replace is given. The dashboard is built from the newest snapshot.
"""
import datetime, json, pathlib, shutil, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core import db

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXPORT = ROOT / "data" / "export"
args = [a for a in sys.argv[1:] if not a.startswith("--")]
day = datetime.date.fromisoformat(args[0]).isoformat() if args else datetime.date.today().isoformat()
out = EXPORT / f"snapshot_{day}"
if out.exists() and "--replace" not in sys.argv:
    sys.exit(f"{out.name} already exists; use --replace to overwrite it")
con = db.connect()
db.export_csv(con)
out.mkdir(parents=True, exist_ok=True)
for n in ("listings.csv", "observations.csv", "runs.csv", "counts.csv"):
    shutil.copyfile(EXPORT / n, out / n)
for n in ("spotcheck_result.json",):  # coverage_result.json is not published: its estimate is no longer used
    if (ROOT / "data" / n).exists():
        shutil.copyfile(ROOT / "data" / n, out / n)
one = lambda sql, *a: con.execute(sql, a).fetchone()[0]
run, started, notes = con.execute("SELECT run_id, started_at, notes FROM runs WHERE kind IN ('daily','full') "
                                  "AND finished_at IS NOT NULL ORDER BY run_id DESC LIMIT 1").fetchone()
notes = json.loads(notes or "{}")
c = db.headline_counts(con)
pick = lambda k: {g: c[g][k] for g in db.GROUPS}
sweeps = dict(con.execute("SELECT platform, run_id FROM latest_sweep"))


def ebay_pages(r):  # eBay's own result totals, and rows repeated across pages, per query
    return {q: {"results_shown_by_ebay": int(t or 0), "rows": n} for q, t, n in con.execute(
        "SELECT query, MAX(total_shown), SUM(items_parsed) FROM pages WHERE run_id=? AND platform='ebay' GROUP BY 1", (r,))}


prev = one("SELECT MAX(run_id) FROM runs WHERE kind IN ('daily','full') AND run_id<? AND json_extract(notes,'$.complete.ebay')=1", sweeps["ebay"])
day_of = lambda r: one("SELECT substr(started_at,1,10) FROM runs WHERE run_id=?", r)
summary = {"snapshot_date": day,
           "last_run": {"run_id": run, "started_at": started, "ebay_complete": bool(notes.get("complete", {}).get("ebay")),
                        "ebay_missing_pages": notes.get("ebay_missing_pages", [])},
           "latest_complete_sweep": sweeps,
           "counts": pick("headline"), "total": c["total"]["headline"],
           **{k: {**pick(k), "total": c["total"][k]} for k in ("seen_in_latest_sweep", "confirmed_live_by_item_page",
              "headline_listed_on_or_after_2026-12-10", "not_seen_this_time", "gone")},
           "item_page_checks": {f"{p}: {s}": n for p, s, n in con.execute(
               "SELECT platform, CASE WHEN confirmed AND NOT seen THEN 'confirmed live' ELSE status || ' (not counted)' END, COUNT(*) "
               "FROM headline WHERE NOT seen GROUP BY 1, 2")},
           "ebay_search": {day_of(r): ebay_pages(r) for r in (prev, sweeps["ebay"]) if r}}
(out / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
print(f"wrote {out.relative_to(ROOT)}\n" + json.dumps(summary, indent=1))
