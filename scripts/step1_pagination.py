"""Phase 1 step 1: pagination tests. Step cap 15 credits. Basic requests only."""
import json, pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core.fetch import Fetcher, CapReached
from core import parsers as P

ROOT = pathlib.Path(__file__).resolve().parent.parent
f = Fetcher(phase="phase1", step="step1", step_cap=15)
posh0 = P.poshmark_search((ROOT / "data/raw/probe/poshmark.html").read_text(encoding="utf-8"))
tests = [
    ("ebay_A_ipg240", "ebay", "https://www.ebay.com/sch/i.html?_nkw=nutribullet+600&_ipg=240"),
    ("ebay_B_cat_ipg240_new", "ebay", "https://www.ebay.com/sch/133704/i.html?_nkw=nutribullet+600&_ipg=240&_sop=10"),
    ("ebay_C_cat_ipg240_new_p2", "ebay", "https://www.ebay.com/sch/133704/i.html?_nkw=nutribullet+600&_ipg=240&_sop=10&_pgn=2"),
    ("posh_p2_maxid", "poshmark", "https://poshmark.com/search?query=nutribullet%20600&max_id=" + posh0["next_max_id"]),
    ("ebay_item", "ebay_item", "https://www.ebay.com/itm/227551799888"),
]
res = {}
for label, plat, url in tests:
    try:
        r = f.fetch(url, plat, label=label)
    except CapReached as e:
        print("STOP:", e); break
    h = r["html"]
    out = {"status": r.get("target_status"), "credits": r["credits"], "bytes": r.get("bytes")}
    if plat == "ebay":
        p = P.ebay_search(h)
        out.update(total=p["total_text"], items=len(p["items"]), has_next=p["has_next"],
                   ids=[i["listing_id"] for i in p["items"]][:3])
        m = re.search(r'(?i)(Best Match|Time: newly listed|Newly listed|Ending soonest)', h)
        out["sort_text_seen"] = m.group(1) if m else None
        out["title_tag"] = (re.search(r"<title>([^<]{0,80})", h) or [None, None])[1]
    elif plat == "poshmark":
        p = P.poshmark_search(h)
        ids0 = {i["listing_id"] for i in posh0["items"]}
        out.update(total=p["total"], items=len(p["items"]),
                   overlap_with_p1=len(ids0 & {i["listing_id"] for i in p["items"]}),
                   next_cursor=bool(p["next_max_id"]))
    res[label] = out
    print(label, json.dumps(out), flush=True)
(ROOT / "data/step1_results.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
print("step1 credits:", f.step_spent, "| phase1 total:", f.spent, "/", f.cap)
