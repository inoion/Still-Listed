"""Phase 2 step 1: eBay item pages -> startDate, item specifics, relabel. Basic requests, <=5 parallel.
Usage: python scripts/ebay_items.py test      (30 random whole-unit listings)
       python scripts/ebay_items.py rest      (remaining whole units, then unclear)
"""
import json, pathlib, random, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core.fetch import Fetcher, CapReached
from core import db, item, match as M

EBAY_PARALLEL = 5  # big pages: dropped downloads are billed


def checked_ids(con):
    return {r[0] for r in con.execute("SELECT listing_id FROM item_checks WHERE platform='ebay' AND purpose LIKE 'dates%' AND start_date IS NOT NULL")}


def apply(con, lid, rec, purpose):
    info = item.ebay_item(rec.get("html") or "", lid)
    con.execute("INSERT INTO item_checks VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                ("ebay", lid, rec.get("fetched_at"), purpose, rec.get("target_status"), rec.get("credits"),
                 rec.get("raw_path"), info["start_date"], info["listing_status"], int(bool(info["ended"])),
                 int(bool(info["sold"])), json.dumps(info["specifics"])))
    if not info["parsed"]:
        return info, None
    t, c, lab, mod, why = con.execute("SELECT title, condition, label, matched_model, label_reason FROM listings "
                                      "WHERE platform='ebay' AND listing_id=?", (lid,)).fetchone()
    new = M.label_with_specifics(t, c, info["specifics"], (lab, mod, why))
    src = "item_specifics" if new != (lab, mod, why) else None
    con.execute("""UPDATE listings SET listed_at=COALESCE(?, listed_at),
                   listed_at_source=CASE WHEN ? IS NOT NULL THEN 'ebay item startDate' ELSE listed_at_source END,
                   specifics_json=?, item_checked_at=?, label=?, matched_model=?, label_reason=?, tier=?,
                   label_source=COALESCE(?, label_source),
                   status=CASE WHEN ? THEN 'gone' ELSE status END,
                   ended_state=CASE WHEN ? THEN (CASE WHEN ? THEN 'sold' ELSE 'ended' END) ELSE ended_state END
                   WHERE platform='ebay' AND listing_id=?""",
                (info["start_date"], info["start_date"], json.dumps(info["specifics"]), rec.get("fetched_at"),
                 new[0], new[1], new[2], M.tier_of(new[0], new[2]), src,
                 bool(info["ended"]), bool(info["ended"]), bool(info["sold"]), lid))
    return info, (lab, new[0]) if new[0] != lab else None


def run(ids, purpose, step):
    f = Fetcher(phase="phase2", step=step)
    con = db.connect()
    jobs = [(f"https://www.ebay.com/itm/{lid}", "ebay_item", None, lid) for lid in ids]
    got = dated = ended = 0
    changes = {}
    for i in range(0, len(jobs), 50):  # batches so a cap stop leaves a consistent DB
        res = f.fetch_many(jobs[i:i + 50], max_workers=EBAY_PARALLEL)
        stop = False
        for r in res:
            if r.get("cap_reached"):
                stop = True
                continue
            info, ch = apply(con, r["label"], r, purpose)
            got += 1
            dated += bool(info["start_date"])
            ended += bool(info["ended"])
            if ch:
                changes[ch] = changes.get(ch, 0) + 1
        con.commit()
        print(f"  progress {min(i + 50, len(jobs))}/{len(jobs)} fetched={got} dated={dated} credits={f.step_spent}", flush=True)
        if stop:
            print("STOP: credit limit reached"); break
    db.export_csv(con)
    print(json.dumps({"purpose": purpose, "fetched": got, "with_startDate": dated, "ended": ended,
                      "label_changes": {f"{a}->{b}": n for (a, b), n in changes.items()},
                      "step_credits": f.step_spent, "phase2_total": f.spent, "cap": f.cap}))


if __name__ == "__main__":
    con = db.connect()
    done = checked_ids(con)
    whole = [r[0] for r in con.execute("SELECT listing_id FROM listings WHERE platform='ebay' "
                                       "AND label LIKE 'whole_unit%' ORDER BY listing_id")]
    if sys.argv[1] == "test":
        ids = random.Random(20261215).sample([w for w in whole if w not in done], 30)
        run(ids, "dates_test", "p2_step1_test")
    elif sys.argv[1] == "rest":
        rest_whole = [w for w in whole if w not in done]
        unclear = [r[0] for r in con.execute("SELECT listing_id FROM listings WHERE platform='ebay' AND label='unclear' "
                                             "ORDER BY listing_id") if r[0] not in done]
        print(f"rest: {len(rest_whole)} whole units + {len(unclear)} unclear", flush=True)
        run(rest_whole, "dates_whole", "p2_step1_whole")
        run(unclear, "dates_unclear", "p2_step1_unclear")
