"""Re-run command.
  python scripts/rerun.py full       all search sweeps + status update + gone checks
  python scripts/rerun.py new-only   newest-first, stop at first fully-known page
  python scripts/rerun.py daily      = full, at most once per calendar day, daily credit limit 150, includes Craigslist (40 credits)
                                     (add --force to run a second time on the same day; the 150 limit still holds)
Basic requests only. Credits logged per run (runs.credits) and per request (data/credits_ledger.jsonl).
Limits enforced in code: the project cap SCRAPEOPS_CREDIT_CAP (.env) across all phases; full/new-only also count
against the Phase 3 limit (150); daily runs count against their own day (150 per day). Not scheduled.
"""
import datetime, json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core.fetch import CapReached
from core.runner import Run

DAILY_LIMIT = 150
args = sys.argv[1:]
mode = args[0] if args else ""
if mode not in ("full", "new-only", "daily"):
    sys.exit(__doc__)

if mode == "daily":
    today = datetime.date.today().isoformat()
    from core import db
    con = db.connect()
    done = con.execute("SELECT COUNT(*) FROM runs WHERE kind='daily' AND finished_at IS NOT NULL "
                       "AND substr(started_at,1,10)=?", (today,)).fetchone()[0]
    con.close()
    if done and "--force" not in args:
        sys.exit(f"a daily run already finished today ({today}); use --force to run again")
    r = Run("daily", phase="daily", step=f"daily_{today}", step_cap=DAILY_LIMIT)
else:
    r = Run("full" if mode == "full" else "new_only", phase="phase3")
summary = {"run_id": r.run_id, "mode": mode}
try:
    if mode in ("full", "daily"):
        r.ebay_full(); r.posh(); r.light(pages=1)
        if mode == "daily":
            summary["craigslist"] = r.craigslist()
        summary["statuses"] = r.update_statuses()
        pending = [x[0] for x in r.con.execute(
            "SELECT listing_id FROM listings WHERE platform='ebay' AND status='gone_pending_check'")]
        summary["gone_checks"] = len(r.check_ebay_items(pending, "gone_check")) if pending else 0
    else:
        r.ebay_new_only(); r.posh(new_only=True); r.light(pages=1)
    new_items = [x[0] for x in r.con.execute(
        "SELECT listing_id FROM listings WHERE platform='ebay' AND item_checked_at IS NULL "
        "AND (label LIKE 'whole_unit%' OR label='unclear')")]
    summary["new_ebay_item_checks"] = len(r.check_ebay_items(new_items, "dates_new")) if new_items else 0
    summary["amazon_seller_checks"] = r.amazon_seller_types()
except CapReached as e:
    summary["stopped"] = str(e)
finally:
    r.finish()
    summary.update(new={k: len(v) for k, v in r.new.items()}, complete=r.complete,
                   run_credits=r.run_credits, phase=r.f.phase, phase_total=r.f.spent, phase_cap=r.f.cap,
                   project_total=r.f.project_spent, project_cap=r.f.project_cap)
    if mode == "daily":
        summary.update(day_total=r.f.step_spent, day_cap=DAILY_LIMIT)
    print(json.dumps(summary))
