"""Phase 4 paid steps (each has its own credit cap, all count against phase4 = 5000 and the project cap).
  python scripts/phase4.py items       eBay item pages missing for whole/unclear listings + Poshmark cannot_tell rows
  python scripts/phase4.py coverage    10 extra eBay queries, then item pages for the new whole/unclear listings (cap 600)
  python scripts/phase4.py craigslist  20 US metros x 2 queries (cap 100)
Basic requests only. The Mercari test is in scripts/mercari.py.
"""
import csv, json, math, pathlib, sys
from collections import Counter
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core import item, match as M, parsers as P
from core.fetch import CapReached
from core.runner import CL_Q, METROS, Run, EBAY_PARALLEL, EBAY_Q, ebay_url

ROOT = pathlib.Path(__file__).resolve().parent.parent
EXTRA_Q = ["nutribullet pro", "magic bullet nutribullet", "nb-101b", "nbr-0801", "nutribullet 8 piece",
           "nutribullet 12 piece", "nutri bullet 600w", "nutribullet 900w", "nutribullet nb-201", "nutribullet nb-101s"]


def undated(r):
    return [x[0] for x in r.con.execute("SELECT listing_id FROM listings WHERE platform='ebay' AND item_checked_at IS NULL "
                                        "AND COALESCE(status,'live')<>'gone' AND (label LIKE 'whole_unit%' OR label='unclear')")]


def fetch_items(r, ids, purpose):
    old = dict(r.con.execute("SELECT listing_id, label FROM listings WHERE platform='ebay'"))
    n = 0
    for i in range(0, len(ids), 50):  # batches, so a stop leaves a consistent DB
        n += len(r.check_ebay_items(ids[i:i + 50], purpose))
        print(f"  item pages {n}/{len(ids)}, step credits {r.run_credits}", flush=True)
    new = {a: (b, c) for a, b, c in r.con.execute("SELECT listing_id, label, listed_at FROM listings WHERE platform='ebay'")}
    return {"fetched": n, "dated": sum(bool(new[i][1]) for i in ids),
            "moves": dict(Counter(f"{old[i]}->{new[i][0]}" for i in ids if old[i] != new[i][0]))}


def items():
    r = Run("p4_items", phase="phase4", step="p4_items", step_cap=300)
    out = {}
    try:
        out["ebay"] = fetch_items(r, undated(r), "dates_p4")
        ct = [x for x in csv.DictReader((ROOT / "data/handcheck_v2_claude.csv").open(encoding="utf-8"))
              if x["true_label"] == "cannot_tell"]
        out["cannot_tell_rows"] = dict(Counter(x["platform"] for x in ct))
        ids = [x["listing_id"] for x in ct if x["platform"] == "poshmark"]
        res = Counter()
        for rec in r.f.fetch_many([(f"https://poshmark.com/listing/{i}", "poshmark_item", None, i) for i in ids], 5):
            if rec.get("cap_reached"):
                raise CapReached(rec["cap_reached"])
            sp = item.poshmark_item(rec.get("html"))
            t, c, old = r.con.execute("SELECT title, condition, label FROM listings WHERE platform='poshmark' AND listing_id=?",
                                      (rec["label"],)).fetchone()
            new = M.label_with_specifics(t, c, sp)
            res[f"{old}->{new[0]}" + ("" if sp else " (no code/wattage in description)")] += 1
            r.con.execute("UPDATE listings SET label=?, matched_model=?, label_reason=?, tier=?, match_basis=?, item_checked_at=?, "
                          "specifics_json=? WHERE platform='poshmark' AND listing_id=?",
                          (*new, M.tier_of(new[0], new[2]), M.basis_of(new[0], new[2]), rec["fetched_at"],
                           json.dumps(sp) if sp else None, rec["label"]))
        r.con.commit()
        out["poshmark"] = dict(res)
    except CapReached as e:
        out["stopped"] = str(e)
    finally:
        r.finish()
    out["credits"] = r.run_credits
    print(json.dumps(out, indent=1))


def coverage():
    r = Run("p4_coverage", phase="phase4", step="p4_coverage", step_cap=600)
    out, sight = {"queries": {}}, {}
    known = {x[0] for x in r.con.execute("SELECT listing_id FROM listings WHERE platform='ebay'")}
    try:
        firsts = r.f.fetch_many([(ebay_url(q, 1), "ebay", None, f"{q}|1") for q in EXTRA_Q], EBAY_PARALLEL)
        jobs = []
        for q, rec in zip(EXTRA_Q, firsts):
            sight[q] = set()
            if r._failed("ebay", rec):
                out["queries"][q] = "first page failed"; continue
            p = r.ingest("ebay", q, 1, rec, P.ebay_search(rec["html"]))
            sight[q] |= {i["listing_id"] for i in p["items"]}
            n = min(math.ceil((p["total"] or 0) / 240), 20)
            out["queries"][q] = {"total": p["total"], "pages": n}
            jobs += [(ebay_url(q, pg), "ebay", None, f"{q}|{pg}") for pg in range(2, n + 1)]
        print(f"page 1 done, {len(jobs)} more search pages", flush=True)
        for i in range(0, len(jobs), 25):
            for rec in r.f.fetch_many(jobs[i:i + 25], EBAY_PARALLEL):
                q, pg = rec["label"].split("|")
                if r._failed("ebay", rec):
                    out["queries"][q]["failed_pages"] = out["queries"][q].get("failed_pages", 0) + 1; continue
                p = r.ingest("ebay", q, int(pg), rec, P.ebay_search(rec["html"]))
                sight[q] |= {x["listing_id"] for x in p["items"]}
            print(f"  search pages {min(i+25,len(jobs))}/{len(jobs)}, credits {r.run_credits}", flush=True)
        for q in EXTRA_Q:
            n, more = r.con.execute("SELECT page, items_parsed >= 240 FROM pages WHERE run_id=? AND query=? ORDER BY page DESC LIMIT 1",
                                    (r.run_id, q)).fetchone()
            if n > 1 and more:
                sight[q] |= r.ebay_tail(q, n, True)
        out["items"] = fetch_items(r, undated(r), "dates_p4_coverage")
    except CapReached as e:
        out["stopped"] = str(e)
    finally:
        r.finish()
        (ROOT / "data" / "coverage_sightings.json").write_text(json.dumps(
            {"run_id": r.run_id, "known_before": sorted(known), "sightings": {k: sorted(v) for k, v in sight.items()}}), encoding="utf-8")
    whole = {x[0] for x in r.con.execute("SELECT listing_id FROM listings WHERE platform='ebay' AND label LIKE 'whole_unit%' "
                                         "AND COALESCE(status,'live')<>'gone'")}
    allq = set().union(*sight.values())
    for q, ids in sight.items():
        if isinstance(out["queries"][q], dict):
            out["queries"][q].update(listings=len(ids), whole=len(ids & whole), new_whole=len((ids & whole) - known))
    out.update(listings_seen=len(allq), whole_seen=len(allq & whole), whole_already_known=len(allq & whole & known),
               whole_new=len((allq & whole) - known), whole_known_not_seen=len((whole & known) - allq), credits=r.run_credits)
    print(json.dumps(out, indent=1))


def craigslist():
    r = Run("p4_craigslist", phase="phase4", step="p4_craigslist", step_cap=100)
    jobs = [(f"https://{m}.craigslist.org/search/sss?query={q.replace(' ', '+')}", "craigslist", None, f"{m}|{q}")
            for m in METROS for q in CL_Q]
    stat, out = Counter(), {}
    try:
        for rec in r.f.fetch_many(jobs, 10):
            if rec.get("cap_reached"):
                raise CapReached(rec["cap_reached"])
            m, q = rec["label"].split("|")
            p = P.craigslist_search(rec.get("html") or "")
            stat[f"status {rec.get('target_status')}" + (" parsed" if not p["errors"] else f" {p['errors'][0]}")] += 1
            r.ingest("craigslist", f"{m}: {q}", 1, rec, p)
    except CapReached as e:
        out["stopped"] = str(e)
    finally:
        r.finish()
    out.update(pages=dict(stat), unique_listings=r.con.execute("SELECT COUNT(*) FROM listings WHERE platform='craigslist'").fetchone()[0],
               labels=dict(r.con.execute("SELECT label||COALESCE(' '||tier,''), COUNT(*) FROM listings WHERE platform='craigslist' GROUP BY 1")),
               credits=r.run_credits)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    {"items": items, "coverage": coverage, "craigslist": craigslist}.get(sys.argv[1] if len(sys.argv) > 1 else "",
                                                                        lambda: sys.exit(__doc__))()
