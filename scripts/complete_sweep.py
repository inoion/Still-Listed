"""Finish the eBay part of today's daily run when some search pages failed. Spends credits (same 150-a-day limit).

  python scripts/complete_sweep.py [--retry "nutribullet 600|6" --tries 3] [--hold-gone]

--retry tries one page that already used up its retry, singly, with a pause between tries.
--hold-gone records a second miss but keeps the listing at not_seen_once, with no item-page check.

Adds to the same run. Failed pages are retried one at a time, at most once each; pages never requested are fetched
at most 5 in parallel. eBay statuses are updated only if every page of every query has loaded. Other platforms are
not swept again, and their missed counts do not change.
"""
import argparse, datetime, json, pathlib, sys, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core import db, parsers as P
from core.fetch import CapReached, Fetcher, LEDGER
from core.runner import EBAY_MAX_PAGES, EBAY_PARALLEL, EBAY_Q, Run, ebay_url

ap = argparse.ArgumentParser()
ap.add_argument("--retry")
ap.add_argument("--tries", type=int, default=3)
ap.add_argument("--hold-gone", action="store_true")
args = ap.parse_args()
RETRY_PAUSE = 20  # seconds
today = datetime.date.today().isoformat()
step = f"daily_{today}"
con = db.connect()
row = con.execute("SELECT run_id, notes FROM runs WHERE kind='daily' AND substr(started_at,1,10)=? "
                  "AND finished_at IS NOT NULL ORDER BY run_id DESC LIMIT 1", (today,)).fetchone()
if not row:
    sys.exit("no finished daily run today")
notes = json.loads(row[1])
if notes["complete"].get("ebay"):
    sys.exit("today's eBay sweep is already complete")

r = Run.__new__(Run)  # reopen the run instead of starting a new one
r.f = Fetcher(phase="daily", step=step, step_cap=150)
r.step_start, r.con, r.kind, r.run_id = 0, con, "daily", row[0]
r.seen = {p: {x[0] for x in con.execute("SELECT listing_id FROM observations WHERE run_id=? AND platform=?", (row[0], p))}
          for p in notes["new"]}
r.known = {(p, l) for p, l in con.execute("SELECT platform, listing_id FROM listings")}
r.new = {p: [] for p in r.seen}
r.complete, r.cl_complete = {"ebay": False, "poshmark": False}, False  # Poshmark/Craigslist: no second status update

ok = {(q, pg) for q, pg in con.execute("SELECT query, page FROM pages WHERE run_id=? AND platform='ebay' AND items_parsed>0", (row[0],))}
tried = {}
for line in LEDGER.read_text(encoding="utf-8").splitlines():
    x = json.loads(line)
    if x["step"] == step and x["platform"] == "ebay":
        tried[x["label"]] = tried.get(x["label"], 0) + 1
last, out, stopped = {}, {"run_id": row[0]}, None
for q, pg, raw in con.execute("SELECT query, page, raw_path FROM pages WHERE run_id=? AND platform='ebay' ORDER BY page", (row[0],)).fetchall():
    f = db.ROOT / (raw or "").replace("\\", "/")
    last[q] = (pg, P.ebay_search(f.read_text(encoding="utf-8"))["has_next"])


def take(rec):
    if rec.get("cap_reached"):
        raise CapReached(rec["cap_reached"])
    q, pg = rec["label"].split("|")
    tried[rec["label"]] = tried.get(rec["label"], 0) + 1
    if rec.get("html"):
        p = r.ingest("ebay", q, int(pg), rec, P.ebay_search(rec["html"]))
        if p["items"]:
            ok.add((q, int(pg)))
        if int(pg) >= last.get(q, (0, True))[0]:
            last[q] = (int(pg), p["has_next"] and bool(p["items"]))
        return p
    print("failed:", rec["label"], "proxy status", rec.get("proxy_status"), flush=True)


def retry_failed():
    for lab in [l for l, n in tried.items() if n == 1 and (l.split("|")[0], int(l.split("|")[1])) not in ok]:
        q, pg = lab.split("|")
        take(r.f.fetch(ebay_url(q, int(pg)), "ebay", label=lab))


try:
    if args.retry:
        q, pg = args.retry.split("|")
        if q not in EBAY_Q or (q, int(pg)) in ok:
            sys.exit("--retry: unknown query, or the page has already loaded")
        for n in range(args.tries):
            if n:
                time.sleep(RETRY_PAUSE)
            print(f"try {n + 1} of {args.tries}: {args.retry}", flush=True)
            take(r.f.fetch(ebay_url(q, int(pg)), "ebay", label=args.retry))
            if (q, int(pg)) in ok:
                break
    retry_failed()
    for q in EBAY_Q:
        while q in last and last[q][1] and last[q][0] < EBAY_MAX_PAGES:
            start = last[q][0] + 1
            todo = [pg for pg in range(start, min(start + EBAY_PARALLEL, EBAY_MAX_PAGES + 1)) if f"{q}|{pg}" not in tried]
            # the first page of each query says how many there are; do not ask far past the end
            total = con.execute("SELECT MAX(total_shown) FROM pages WHERE run_id=? AND platform='ebay' AND query=?", (row[0], q)).fetchone()[0]
            todo = [pg for pg in todo if pg == start or pg <= -(-int(total or 0) // 240)]
            if not todo:
                break
            for rec in r.f.fetch_many([(ebay_url(q, pg), "ebay", None, f"{q}|{pg}") for pg in todo], max_workers=EBAY_PARALLEL):
                take(rec)
            retry_failed()
    missing = [f"{q} page {pg}" for q in EBAY_Q for pg in range(1, last.get(q, (1, True))[0] + 1) if (q, pg) not in ok]
    missing += [f"{q} after page {last[q][0]}" for q in EBAY_Q if q in last and last[q][1]]
    out["missing_pages"] = missing
    r.complete["ebay"] = not missing
    out["statuses"] = r.update_statuses()
    if args.hold_gone:
        out["second_miss_held"] = con.execute("UPDATE listings SET status='not_seen_once' WHERE platform='ebay' "
                                              "AND status='gone_pending_check'").rowcount
        con.commit()
    pending = [x[0] for x in con.execute("SELECT listing_id FROM listings WHERE platform='ebay' AND status='gone_pending_check'")]
    out["gone_checks"] = len(r.check_ebay_items(pending, "gone_check")) if pending else 0
    items = [x[0] for x in con.execute("SELECT listing_id FROM listings WHERE platform='ebay' AND item_checked_at IS NULL "
                                       "AND (label LIKE 'whole_unit%' OR label='unclear')")]
    out["new_item_checks"] = len(r.check_ebay_items(items, "dates_new")) if items else 0
except CapReached as e:
    out["stopped"] = str(e)
finally:
    ebay_ok = r.complete["ebay"]
    added = {k: len(v) for k, v in r.new.items()}
    r.finish()
    con.execute("UPDATE runs SET notes=? WHERE run_id=?", (json.dumps({
        "new": {k: notes["new"][k] + added[k] for k in notes["new"]},
        "complete": {**notes["complete"], "ebay": ebay_ok}, "completed_later": True, "ebay_missing_pages": out.get("missing_pages", [])}), row[0]))
    con.commit()
    db.export_csv(con)
    out.update(new_now=added, ebay_complete=ebay_ok, credits_today=r.f.step_spent, project_total=r.f.project_spent)
    print(json.dumps(out, indent=1))
