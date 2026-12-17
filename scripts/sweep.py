"""Phase 1 step 4: first full sweep. Basic requests only. De-dup by (platform, listing_id)."""
import math, pathlib, sys, urllib.parse
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core.fetch import Fetcher, CapReached
from core import parsers as P, match as M, db

LABEL_VERSION = "v1"
EBAY_Q = ["nutribullet 600", "nutribullet 900", "nutribullet pro 900"]
POSH_Q = EBAY_Q
LIGHT_Q = ["nutribullet 600", "nutribullet 900"]
EBAY_MAX_PAGES, POSH_MAX_PAGES, LIGHT_PAGES = 20, 10, 2

f = Fetcher(phase="phase1", step="step4")
con = db.connect()
run = db.start_run(con, M.CFG["recall_id"], "first_sweep", "phase1 step4")
stats = {}


def ingest(platform, query, page, rec, parsed):
    db.add_page(con, run, platform, query, page, rec, parsed)
    for it in parsed["items"]:
        db.upsert_listing(con, run, platform, it, M.label_title(it["title"], it.get("condition")),
                          query, page, LABEL_VERSION)
    con.commit()
    s = stats.setdefault(platform, {"pages": 0, "items": 0, "zero_item_pages": 0})
    s["pages"] += 1
    s["items"] += len(parsed["items"])
    if not parsed["items"]:
        s["zero_item_pages"] += 1


def ebay_url(q, pg):
    return ("https://www.ebay.com/sch/i.html?" +
            urllib.parse.urlencode({"_nkw": q, "_ipg": 240, "_sop": 10, **({"_pgn": pg} if pg > 1 else {})}))


try:
    # eBay: page 1 of each query, then the rest concurrently
    firsts = f.fetch_many([(ebay_url(q, 1), "ebay", None, f"{q}|1") for q in EBAY_Q])
    jobs = []
    for q, r in zip(EBAY_Q, firsts):
        if r.get("cap_reached"):
            raise CapReached(r["cap_reached"])
        p = P.ebay_search(r["html"])
        ingest("ebay", q, 1, r, p)
        n = min(EBAY_MAX_PAGES, math.ceil((p["total"] or 0) / 240))
        print(f"ebay '{q}': total {p['total_text']} -> {n} pages", flush=True)
        jobs += [(ebay_url(q, pg), "ebay", None, f"{q}|{pg}") for pg in range(2, n + 1)]
    for r in f.fetch_many(jobs):
        if r.get("cap_reached"):
            print("STOP:", r["cap_reached"]); continue
        q, pg = r["label"].split("|")
        ingest("ebay", q, int(pg), r, P.ebay_search(r["html"]))

    # Poshmark: cursor pages, sequential per query, queries in parallel would complicate; keep simple
    for q in POSH_Q:
        cursor, pg = None, 1
        while pg <= POSH_MAX_PAGES:
            url = "https://poshmark.com/search?" + urllib.parse.urlencode(
                {"query": q, **({"max_id": cursor} if cursor else {})}, quote_via=urllib.parse.quote)
            r = f.fetch(url, "poshmark", label=f"{q}|{pg}")
            p = P.poshmark_search(r["html"])
            ingest("poshmark", q, pg, r, p)
            if pg == 1:
                print(f"poshmark '{q}': total {p['total']} (exact {p.get('total_exact')})", flush=True)
            cursor = p["next_max_id"]
            if not cursor or not p["items"]:
                break
            pg += 1

    # Light check: Amazon + Walmart, 2 pages each
    light = []
    for q in LIGHT_Q:
        for pg in range(1, LIGHT_PAGES + 1):
            qq = urllib.parse.quote_plus(q)
            light.append((f"https://www.amazon.com/s?k={qq}" + (f"&page={pg}" if pg > 1 else ""), "amazon", None, f"{q}|{pg}"))
            light.append((f"https://www.walmart.com/search?q={qq}" + (f"&page={pg}" if pg > 1 else ""), "walmart", None, f"{q}|{pg}"))
    for r in f.fetch_many(light):
        if r.get("cap_reached"):
            print("STOP:", r["cap_reached"]); continue
        q, pg = r["label"].split("|")
        parser = P.amazon_search if r["platform"] == "amazon" else P.walmart_search
        ingest(r["platform"], q, int(pg), r, parser(r["html"]))
except CapReached as e:
    print("STOP:", e)
finally:
    db.finish_run(con, run)
    db.export_csv(con)
    print("run", run, "stats", stats)
    print("step4 credits:", f.step_spent, "| phase1 total:", f.spent, "/", f.cap)
