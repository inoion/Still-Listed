"""Open the item page of every listing the latest complete sweep did not show. One credit per page; failed pages are retried once.

  python scripts/check_not_seen.py [--limit 450]

still for sale  -> status live, counted in the headline and tagged "confirmed live by item page"
ended or sold   -> status gone
anything else   -> status unchanged, stays under "not seen this time"
--limit is the credit limit for the whole day, including today's sweep.
"""
import argparse, collections, datetime, json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core import item
from core.fetch import CapReached
from core.runner import EBAY_PARALLEL, Run

ap = argparse.ArgumentParser()
ap.add_argument("--limit", type=int, default=450)
args = ap.parse_args()
r = Run("not_seen_check", phase="daily", step=f"daily_{datetime.date.today().isoformat()}", step_cap=args.limit)
todo = {(p, i): g for p, i, g in r.con.execute("SELECT platform, listing_id, grp FROM headline WHERE NOT counted")}
label = lambda i: r.con.execute("SELECT label, tier FROM listings WHERE platform=? AND listing_id=?", i).fetchone()
before = {k: label(k) for k in todo}
result, out = {}, {"run_id": r.run_id, "to_check": len(todo)}


def other(platform, ids):
    url = {"poshmark": "https://poshmark.com/listing/%s", "amazon": "https://www.amazon.com/dp/%s"}[platform]
    for i in ids:
        rec = r.f.fetch(url % i, f"{platform}_item", label=i)
        st = item.poshmark_state(rec["html"], rec.get("target_status")) if platform == "poshmark" else item.amazon_state(rec["html"])
        result[platform, i] = st
        if st == "live":
            r.con.execute("UPDATE listings SET status='live', missed_sweeps=0, confirmed_live_at=? WHERE platform=? AND listing_id=?",
                          (rec["fetched_at"], platform, i))
        elif st in ("ended", "sold"):
            r.con.execute("UPDATE listings SET status='gone', ended_state=? WHERE platform=? AND listing_id=?", (st, platform, i))
        r.con.commit()


def check(keys):
    ids = [i for p, i in keys if p == "ebay"]
    for n in range(0, len(ids), 5 * EBAY_PARALLEL):
        for i, status, state in r.check_ebay_items(ids[n:n + 5 * EBAY_PARALLEL], "not_seen_check"):
            result["ebay", i] = state if status is None or status == "gone" else "live"
        print(f"  {min(n + 5 * EBAY_PARALLEL, len(ids))}/{len(ids)} eBay pages, {r.f.step_spent} credits today", flush=True)
    for p in ("poshmark", "amazon"):
        other(p, [i for q, i in keys if q == p])


try:
    check(list(todo))
    failed = [k for k in todo if result.get(k) == "failed"]
    out["retried"] = len(failed)
    if failed:
        check(failed)
except CapReached as e:
    out["stopped"] = str(e)
finally:
    r.finish()
    tab = collections.Counter((k[0], g, result.get(k, "not checked")) for k, g in todo.items())
    out["results"] = {" | ".join(k): n for k, n in sorted(tab.items())}
    out["label_changes"] = {f"{k[0]} {k[1]}": [before[k], label(k)] for k in todo if label(k) != before[k]}
    out.update(run_credits=r.run_credits, credits_today=r.f.step_spent, project_total=r.f.project_spent)
    print(json.dumps(out, indent=1))
