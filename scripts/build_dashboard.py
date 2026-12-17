"""Build dashboard/index.html from the newest data/export/snapshot_<date>: one static file, data inline, no external requests.
  python scripts/build_dashboard.py [YYYY-MM-DD]
Every headline number is marked "provisional" until data/spotcheck_result.json exists. That file is written only after
the user's spot-check replies are recorded: {"checked": n, "agreement": 0-1}. AI reviews never clear the marks.
"""
import csv, datetime, json, pathlib, sqlite3, statistics, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "dashboard" / "index.html"
RECALL_DATE = "2026-12-10"


def q(con, sql, *a):
    return con.execute(sql, a).fetchall()


def open_snapshot():
    """Load the frozen CSV files into an in-memory database."""
    exp = ROOT / "data" / "export"
    if len(sys.argv) > 1:
        snap = exp / f"snapshot_{sys.argv[1]}"
    else:
        snap = max(exp.glob("snapshot_*"), default=None)
    if not snap or not snap.exists():
        sys.exit("no snapshot found; run scripts/snapshot.py first")
    con = sqlite3.connect(":memory:")
    num = {"price": "REAL", "run_id": "INTEGER", "pages_fetched": "INTEGER", "credits": "INTEGER"}
    for t in ("listings", "observations", "runs"):
        with (snap / f"{t}.csv").open(encoding="utf-8", newline="") as f:
            rd = csv.reader(f)
            head = next(rd)
            con.execute(f"CREATE TABLE {t} ({', '.join(c + ' ' + num.get(c, 'TEXT') for c in head)})")
            con.executemany(f"INSERT INTO {t} VALUES ({','.join('?' * len(head))})", ([v if v != "" else None for v in r] for r in rd))
    con.execute("CREATE INDEX ix ON observations(platform, listing_id, run_id)")
    return con, snap


def build():
    con, snap = open_snapshot()
    rows = q(con, """SELECT l.platform, l.listing_id, l.title, l.url, l.label, l.tier, l.matched_model, l.label_reason,
                 l.label_source, l.listed_at, l.listed_at_source, l.condition, l.seller_type, l.status, l.first_seen, l.last_seen, l.match_basis, l.presence,
                 (SELECT price FROM observations o WHERE o.platform=l.platform AND o.listing_id=l.listing_id
                  ORDER BY run_id DESC LIMIT 1)
                 FROM listings l""")
    keys = ["platform", "listing_id", "title", "url", "label", "tier", "model", "reason", "label_source", "listed_at",
            "listed_at_source", "condition", "seller_type", "status", "first_seen", "last_seen", "basis", "presence", "price"]
    L = [dict(zip(keys, r)) for r in rows]
    whole = [x for x in L if (x["label"] or "").startswith("whole_unit") and x["presence"] in ("seen in latest sweep", "confirmed live by item page")]
    for x in whole:
        x["series"] = "600W" if x["label"].endswith("600") else "900W"
        x["when"] = ("after" if x["listed_at"] and x["listed_at"][:10] >= RECALL_DATE else
                     "before" if x["listed_at"] else "unknown")
    plats = ["ebay", "poshmark", "craigslist", "amazon", "walmart"]
    def spread(v):
        v = sorted(v)
        if not v:
            return None
        qs = statistics.quantiles(v, n=4) if len(v) >= 4 else [v[0], statistics.median(v), v[-1]]
        return {"n": len(v), "min": v[0], "q1": qs[0], "med": statistics.median(v), "q3": qs[-1], "max": v[-1]}

    def stats(sub):
        cnt = lambda **k: sum(all(x[a] == v for a, v in k.items()) for x in sub)
        return {"n": len(sub), "after": cnt(when="after"), "dated": len(sub) - cnt(when="unknown"),
                "by_pm": {p: {m: cnt(platform=p, series=m) for m in ("600W", "900W")} for p in plats},
                "by_when": {p: {w: cnt(platform=p, when=w) for w in ("before", "after", "unknown")} for p in plats},
                "prices": {f"{p}|{m}": spread([x["price"] for x in sub if x["platform"] == p and x["series"] == m and x["price"]])
                           for p in plats for m in ("600W", "900W")}}
    # unconfirmed alias = Tier B listings resolved only by NB-WL088 / NB-BX001; kept out of the Tier B count
    for x in whole:
        x["tier"] = "B alias" if x["tier"] == "B" and (x["basis"] or "").startswith("alias_observed") else x["tier"]
    tiers = {t: stats([x for x in whole if x["tier"] == t]) for t in ("A", "B", "B alias")}
    BASES = [("sku_title", "A", "Recall SKU/model code in title"),
             ("sku_item_specifics", "A", "Recall SKU/model code in eBay item specifics"),
             ("alias_recall_list", "B", "Alias: listed base code with unlisted suffix or R- prefix (NB-101S, RNB9-, RNBR-)"),
             ("alias_observed", "B alias", "Unconfirmed alias: retail code seen with one wattage (NB-WL088, NB-BX001)"),
             ("wattage_title", "B", "600W/900W or series wording in title"),
             ("wattage_item_specifics", "B", "600W/900W in eBay item specifics or the listing description")]
    basis = [{"key": k, "tier": t, "desc": d, "n": sum(1 for x in whole if (x["basis"] or "").split("+")[0] == k)} for k, t, d in BASES]
    labels = {}
    for x in L:
        labels.setdefault(x["label"], {p: 0 for p in plats})[x["platform"]] += 1
    statuses = {}
    for x in L:
        if (x["label"] or "").startswith("whole_unit"):
            statuses.setdefault(x["status"] or "live", {p: 0 for p in plats})[x["platform"]] += 1
    conflicts = sum("+spec_conflict" in (x["basis"] or "") for x in whole)
    J = lambda n: json.loads((snap / n).read_text(encoding="utf-8")) if (snap / n).exists() else None
    runs = q(con, "SELECT run_id, kind, started_at, pages_fetched, credits FROM runs ORDER BY run_id")
    spot = J("spotcheck_result.json")
    data = {
        "built_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="minutes"),
        "recall_date": RECALL_DATE, "snapshot": J("summary.json"),
        "provisional": not spot,
        "spotcheck": spot, "conflicts": conflicts,
        "plats": plats, "tiers": tiers,
        "labels": labels, "statuses": statuses, "basis": basis,
        "runs": [dict(zip(["run_id", "kind", "started_at", "pages", "credits"], r)) for r in runs],
        "table": [{k: x[k] for k in ("platform", "series", "tier", "title", "price", "listed_at", "when", "condition",
                                     "seller_type", "url", "reason", "first_seen", "presence")} for x in whole],
    }
    html = TEMPLATE.replace("/*DATA*/null", json.dumps(data).replace("</", "<\\/"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(html, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)} from {snap.name}: {len(whole)} whole units counted, {len(html)//1024} KB")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:">
<title>StillListed: recalled Nutribullet 600/900 blenders still listed</title>
<style>
.viz-root{color-scheme:light;--surface-1:#fff;--surface-2:#f6f6f4;--text-primary:#191919;--text-secondary:#666;--grid:#e4e4e1;--border:#d6d6d2;
 --s600:#257de0;--s900:#f47230;--before:#6a4ce2;--after:#00b894;--unknown:#b8b8b4;--warn-bg:#fff4d6;--warn-ink:#6b4a00}
@media (prefers-color-scheme:dark){:root:where(:not([data-theme="light"])) .viz-root{color-scheme:dark;--surface-1:#191919;--surface-2:#222;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333;--border:#3a3a3a;
 --s600:#338ced;--s900:#e76624;--before:#9887ef;--after:#00a888;--unknown:#5c5c5c;--warn-bg:#3a2f12;--warn-ink:#f2d58a}}
:root[data-theme="dark"] .viz-root{color-scheme:dark;--surface-1:#191919;--surface-2:#222;--text-primary:#efefef;--text-secondary:#9c9c9c;--grid:#333;--border:#3a3a3a;
 --s600:#338ced;--s900:#e76624;--before:#9887ef;--after:#00a888;--unknown:#5c5c5c;--warn-bg:#3a2f12;--warn-ink:#f2d58a}
*{box-sizing:border-box}body{margin:0;background:#fff}@media (prefers-color-scheme:dark){body{background:#191919}}
.viz-root{font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--surface-1);color:var(--text-primary);min-height:100vh;padding:24px;max-width:1180px;margin:0 auto}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:0 0 4px}h2.sec{font-size:19px;margin:24px 0 2px}h3{font-size:14px;margin:0 0 4px}.sub{color:var(--text-secondary);margin:0 0 16px}
.banner{background:var(--warn-bg);color:var(--warn-ink);border-radius:8px;padding:10px 14px;margin:12px 0 20px;font-weight:600}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-bottom:20px}
.tile{background:var(--surface-2);border-radius:10px;padding:14px 16px}.tile .n{font-size:32px;font-weight:700;font-variant-numeric:tabular-nums}
.tile .l{color:var(--text-secondary)}.prov{display:inline-block;font-size:11px;color:var(--warn-ink);background:var(--warn-bg);border-radius:4px;padding:1px 6px;margin-top:4px}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(460px,100%),1fr));gap:16px;margin-bottom:16px}
.card{min-width:0;overflow-x:auto;background:var(--surface-2);border-radius:10px;padding:16px}.note{color:var(--text-secondary);font-size:12px;margin:6px 0 0}
.legend{display:flex;gap:14px;font-size:12px;color:var(--text-secondary);margin:6px 0 8px}.sw{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px;vertical-align:-1px}
svg text{fill:var(--text-primary);font-size:12px}svg .ax{fill:var(--text-secondary);font-size:11px}
table{border-collapse:collapse;width:100%;font-size:12.5px;font-variant-numeric:tabular-nums}th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--grid)}
th{color:var(--text-secondary);font-weight:600;cursor:pointer;user-select:none}td.r,th.r{text-align:right}
details{margin-top:8px}summary{cursor:pointer;color:var(--text-secondary);font-size:12px}
.controls{display:flex;gap:10px;align-items:center;margin:8px 0}select,input{background:var(--surface-1);color:var(--text-primary);border:1px solid var(--border);border-radius:6px;padding:4px 8px}
#tip{position:fixed;pointer-events:none;background:var(--surface-1);color:var(--text-primary);border:1px solid var(--border);border-radius:6px;padding:6px 9px;font-size:12px;box-shadow:0 2px 8px rgba(0,0,0,.15);display:none;z-index:9}
a{color:inherit}.scroll{max-height:520px;overflow:auto}
</style></head>
<body><div class="viz-root">
<h1>Recalled Nutribullet 600/900 blenders still listed for sale</h1>
<p class="sub">CPSC recall 27-122 (Dec 10, 2026). <span id="asof"></span> Counts are listings, not units. "Still listed" is not a claim that selling the product is illegal.</p>
<div class="banner" id="banner"></div>
<div class="tiles" id="tiles"></div>
<div class="card" style="margin-bottom:16px"><h2>How the count is made</h2><div id="seen"></div><p class="note" id="seennote"></p></div>
<h2 class="sec">Tier A: exact recall code</h2><p class="note" style="margin:0 0 10px">A recall SKU or model code from the 184-SKU list is in the title or the item specifics.</p>
<div class="grid2">
 <div class="card"><h3>Listings by platform and model</h3><div class="legend"><span><i class="sw" style="background:var(--s600)"></i>600W</span><span><i class="sw" style="background:var(--s900)"></i>900W</span></div><div id="c1A"></div><details><summary>Table view</summary><div id="t1A"></div></details></div>
 <div class="card"><h3>Listed before vs after the recall (Dec 10)</h3><div class="legend"><span><i class="sw" style="background:var(--before)"></i>Before Dec 10</span><span><i class="sw" style="background:var(--after)"></i>On/after Dec 10</span><span><i class="sw" style="background:var(--unknown)"></i>Date unknown</span></div><div id="c2A"></div><details><summary>Table view</summary><div id="t2A"></div></details></div>
 <div class="card"><h3>Asking price spread</h3><div class="legend"><span><i class="sw" style="background:var(--s600)"></i>600W</span><span><i class="sw" style="background:var(--s900)"></i>900W</span><span>bar = middle half, tick = median, line = min to max</span></div><div id="c3A"></div><details><summary>Table view</summary><div id="t3A"></div></details></div>
</div>
<h2 class="sec">Tier B: wattage wording or alias code</h2><p class="note" style="margin:0 0 10px">600W/900W wording only, or an alias of a listed code. NB-101S, NB-201S, RNB9- and RNBR- stay here until the recall site confirms them.</p>
<div class="grid2">
 <div class="card"><h3>Listings by platform and model</h3><div class="legend"><span><i class="sw" style="background:var(--s600)"></i>600W</span><span><i class="sw" style="background:var(--s900)"></i>900W</span></div><div id="c1B"></div><details><summary>Table view</summary><div id="t1B"></div></details></div>
 <div class="card"><h3>Listed before vs after the recall (Dec 10)</h3><div class="legend"><span><i class="sw" style="background:var(--before)"></i>Before Dec 10</span><span><i class="sw" style="background:var(--after)"></i>On/after Dec 10</span><span><i class="sw" style="background:var(--unknown)"></i>Date unknown</span></div><div id="c2B"></div><details><summary>Table view</summary><div id="t2B"></div></details></div>
 <div class="card"><h3>Asking price spread</h3><div class="legend"><span><i class="sw" style="background:var(--s600)"></i>600W</span><span><i class="sw" style="background:var(--s900)"></i>900W</span><span>bar = middle half, tick = median, line = min to max</span></div><div id="c3B"></div><details><summary>Table view</summary><div id="t3B"></div></details></div>
</div>
<h2 class="sec">Tier B: unconfirmed alias</h2><p class="note" style="margin:0 0 10px">Listings matched through the code NB-WL088 or NB-BX001, with no recall code. These codes are not on the 184-SKU list, so these listings are not in the counts above. Some also say 600W.</p>
<div class="card" style="margin-bottom:16px"><div id="talias"></div></div>
<p class="note" style="margin:0 0 16px">Listing date: eBay item-page start date; Poshmark first published date. Craigslist, Amazon and Walmart results show no date.</p>
<div class="grid2">
 <div class="card"><h2>Evidence behind each listing counted</h2><div id="t4b"></div><p class="note" id="confl"></p></div>
 <div class="card"><h2>Coverage</h2><div id="cov"></div></div>
 <div class="card"><h2>All labels (every status)</h2><div id="t5"></div></div>
 <div class="card"><h2>Whole-unit listing status</h2><div id="t6"></div><p class="note">This table counts every status, including gone listings, which are not in the tiles and charts.</p></div>
</div>
<div class="card"><h2>Listings counted</h2>
 <div class="controls"><label>Platform <select id="fp"><option value="">All</option></select></label><label>Model <select id="fm"><option value="">All</option><option>600W</option><option>900W</option></select></label><label>Tier <select id="ft"><option value="">All</option><option>A</option><option>B</option><option value="B alias">B, unconfirmed alias</option></select></label><input id="fs" placeholder="Search title" size="22"><span id="cnt" class="note"></span></div>
 <div class="scroll"><table id="tbl"></table></div></div>
<p class="note" style="margin-top:16px">Wording: these products are "still listed". The CPSC notice gives no stop-sale instruction to sellers, so this page does not call the listings illegal. No seller names are stored. Seller type is shown for Amazon/Walmart only: seller type is "third party" unless the page says sold by Amazon or Walmart. eBay dates are listing start dates; whether a relist resets that date is not confirmed. Craigslist covers 20 US metros only; Amazon and Walmart are top results only. Not covered: Mercari (blocked our requests on Dec 15), OfferUp, Facebook Marketplace.</p>
<div id="runs" class="note"></div>
<div id="tip"></div>
</div>
<script>
const D=/*DATA*/null;
const P={ebay:"eBay",poshmark:"Poshmark",craigslist:"Craigslist",amazon:"Amazon",walmart:"Walmart"};
const PROV=D.provisional?'<div class="prov">provisional, human spot-check pending</div>':'';
const fmt=n=>n==null?"–":n.toLocaleString("en-US");const usd=n=>n==null?"–":"$"+(+n).toFixed(0);
const tip=document.getElementById("tip");
function showTip(e,h){tip.innerHTML=h;tip.style.display="block";tip.style.left=Math.min(e.clientX+12,innerWidth-220)+"px";tip.style.top=(e.clientY+12)+"px"}
function hideTip(){tip.style.display="none"}
function esc(s){return String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]))}
const S=D.snapshot,LR=S.last_run;document.getElementById("asof").textContent="Data: a snapshot dated "+S.snapshot_date+"."+(LR.ebay_complete?"":` The latest eBay sweep was partial${(LR.ebay_missing_pages||[]).length?" (did not load: "+LR.ebay_missing_pages.join(", ")+")":""}, so eBay counts use the last complete sweep before it.`);
const SP=D.spotcheck;document.getElementById("banner").textContent=D.provisional?"Provisional. AI page-reviewed; human spot-check pending.":`AI page-reviewed. Human spot-check: ${SP.checked} listings compared, human and AI agreed on ${SP.agreed} (${(100*SP.agreement).toFixed(0)}%). ${SP.drawn-SP.checked} more of the ${SP.drawn} drawn could not be compared. Most rows were chosen because they were hard, so this is not the accuracy of all listings.`;
const tot=(o)=>Object.values(o).reduce((a,b)=>a+b,0);
const A=D.tiers.A,B=D.tiers.B,U=D.tiers["B alias"];
document.getElementById("tiles").innerHTML=[[A.n,"Tier A listings still listed (exact recall code)"],[A.after,`Tier A listed on/after Dec 10 (of ${fmt(A.dated)} with a date)`],[B.n,"Tier B listings still listed (wattage wording or alias of a listed code)"],[B.after,`Tier B listed on/after Dec 10 (of ${fmt(B.dated)} with a date)`],[U.n,"Unconfirmed alias, counted apart (NB-WL088, NB-BX001)"]]
 .map(([n,l])=>`<div class="tile"><div class="n">${fmt(n)}</div><div class="l">${l}</div>${PROV}</div>`).join("");
(()=>{const G=[["tier_A","Tier A"],["tier_B","Tier B"],["unconfirmed_alias","Unconfirmed alias"]],el=document.getElementById("seen");
 const K=["counts","seen_in_latest_sweep","confirmed_live_by_item_page","not_seen_this_time","gone"],H=["Headline (still listed)","Seen in the latest search sweep","Confirmed live by item page","Not seen this time","Gone (all sweeps)"];
 const T={...Object.fromEntries(K.map(k=>[k,S[k].total])),counts:S.total},row=(l,f,b)=>`<tr><td>${b?"<b>"+l+"</b>":l}</td>`+K.map(k=>`<td class="r">${b?"<b>":""}${fmt(f(k))}${b?"</b>":""}</td>`).join("")+"</tr>";
 el.innerHTML='<table><tr><th>Group</th>'+H.map(h=>`<th class="r">${h}</th>`).join("")+"</tr>"+G.map(([g,l])=>row(l,k=>S[k][g])).join("")+row("Total",k=>T[k],true)+"</table>";
 const d=Object.keys(S.ebay_search).sort(),sum=x=>Object.values(S.ebay_search[x]).reduce((a,q)=>a+q.results_shown_by_ebay,0);
 let t="Headline = seen in the latest sweep + confirmed live by item page. Gone = the listing page says it ended or sold, or no longer exists (on Poshmark and Craigslist it can also mean two sweeps in a row missed it); it does not mean it was removed because of the recall.";
 if(d.length>1)t+=` Search results vary between sweeps: eBay reported about ${fmt(Math.round(sum(d[0])/100)*100)} results across the 3 searches on ${d[0]} and about ${fmt(Math.round(sum(d[1])/100)*100)} on ${d[1]}, with repeated rows on some pages. A listing missing from one search sweep is not evidence that it was removed, so we open the page of each one we miss. One search sweep saw ${fmt(S.seen_in_latest_sweep.total)} of the ${fmt(S.total)} listings counted (${Math.round(100*S.seen_in_latest_sweep.total/S.total)}%); the other ${fmt(S.confirmed_live_by_item_page.total)} were confirmed by opening their listing pages. The counts are a floor, not an exact total.`;
 document.getElementById("seennote").textContent=t})();
function nice(max){const raw=max/4,mag=Math.pow(10,Math.floor(Math.log10(raw||1))),st=[1,2,2.5,5,10].map(m=>m*mag).find(x=>x>=raw);return {step:st,top:st*Math.ceil(max/st)}}
function svgEl(w,h){return `<svg viewBox="0 0 ${w} ${h}" width="100%" role="img">`}
// horizontal grouped bars: rows=platforms, keys=series
function hbars(el,rows,keys,colors,names){const W=520,lab=84,rowH=keys.length*16+14,H=rows.length*rowH+24,max0=Math.max(1,...rows.flatMap(r=>keys.map(k=>r.v[k]))),nk=nice(max0),max=nk.top;
 const sx=v=>(W-lab-60)*v/max;let s=svgEl(W,H);
 for(let v=0;v<=max;v+=nk.step){const x=lab+sx(v);s+=`<line x1="${x}" x2="${x}" y1="0" y2="${H-18}" stroke="var(--grid)"/><text class="ax" x="${x}" y="${H-4}" text-anchor="middle">${fmt(v)}</text>`}
 rows.forEach((r,i)=>{const y0=i*rowH+6;s+=`<text x="0" y="${y0+rowH/2}" dominant-baseline="middle">${r.name}</text>`;
  keys.forEach((k,j)=>{const y=y0+j*16,w=Math.max(r.v[k]?2:0,sx(r.v[k]));
   s+=`<g class="hit" data-tip="${esc(r.name+" · "+names[k]+": "+fmt(r.v[k]))}"><rect x="${lab}" y="${y-2}" width="${W-lab}" height="16" fill="transparent"/>${r.v[k]?`<path d="M${lab},${y}h${Math.max(0,w-4)}a4,4 0 0 1 4,4v4a4,4 0 0 1 -4,4h-${Math.max(0,w-4)}z" fill="${colors[k]}"/>`:""}<text x="${lab+w+5}" y="${y+7}" dominant-baseline="middle">${fmt(r.v[k])}</text></g>`})});
 el.innerHTML=s+"</svg>";el.querySelectorAll(".hit").forEach(g=>{g.onmousemove=e=>showTip(e,g.dataset.tip);g.onmouseleave=hideTip})}
function table(el,head,rows,right=[]){el.innerHTML="<table><tr>"+head.map((h,i)=>`<th class="${right.includes(i)?"r":""}">${h}</th>`).join("")+"</tr>"+rows.map(r=>"<tr>"+r.map((c,i)=>`<td class="${right.includes(i)?"r":""}">${c}</td>`).join("")+"</tr>").join("")+"</table>"}
const $=id=>document.getElementById(id);
["A","B"].forEach(t=>{const T=D.tiers[t];
 const rows1=D.plats.map(p=>({name:P[p],v:T.by_pm[p]}));
 hbars($("c1"+t),rows1,["600W","900W"],{"600W":"var(--s600)","900W":"var(--s900)"},{"600W":"600W","900W":"900W"});
 table($("t1"+t),["Platform","600W","900W","Total"],rows1.map(r=>[r.name,fmt(r.v["600W"]),fmt(r.v["900W"]),fmt(r.v["600W"]+r.v["900W"])]),[1,2,3]);
 const rows2=D.plats.map(p=>({name:P[p],v:T.by_when[p]}));
 hbars($("c2"+t),rows2,["before","after","unknown"],{before:"var(--before)",after:"var(--after)",unknown:"var(--unknown)"},{before:"Before Dec 10",after:"On/after Dec 10",unknown:"Date unknown"});
 table($("t2"+t),["Platform","Before","On/after","Unknown"],rows2.map(r=>[r.name,fmt(r.v.before),fmt(r.v.after),fmt(r.v.unknown)]),[1,2,3]);
 prices(t,T.prices)});
// price spread
function prices(t,PR){const items=[];D.plats.forEach(p=>["600W","900W"].forEach(s=>{const v=PR[p+"|"+s];if(v)items.push({p,s,v})}));
 const W=520,lab=150,H=items.length*26+28,nk=nice(Math.max(...items.map(i=>i.v.max),1)),max=nk.top;const sx=v=>lab+(W-lab-20)*v/max;let s=svgEl(W,H);
 for(let v=0;v<=max;v+=nk.step){s+=`<line x1="${sx(v)}" x2="${sx(v)}" y1="0" y2="${H-18}" stroke="var(--grid)"/><text class="ax" x="${sx(v)}" y="${H-4}" text-anchor="middle">$${v}</text>`}
 items.forEach((it,i)=>{const y=i*26+12,c=it.s=="600W"?"var(--s600)":"var(--s900)",v=it.v;
  s+=`<g class="hit" data-tip="${esc(P[it.p]+" "+it.s+" · n="+v.n+" · min "+usd(v.min)+" · median "+usd(v.med)+" · max "+usd(v.max))}"><rect x="${lab}" y="${y-10}" width="${W-lab}" height="22" fill="transparent"/>
  <text x="0" y="${y+1}" dominant-baseline="middle">${P[it.p]} ${it.s} (n=${v.n})</text><line x1="${sx(v.min)}" x2="${sx(v.max)}" y1="${y}" y2="${y}" stroke="${c}" stroke-width="2"/>
  <rect x="${sx(v.q1)}" y="${y-6}" width="${Math.max(2,sx(v.q3)-sx(v.q1))}" height="12" rx="4" fill="${c}"/><line x1="${sx(v.med)}" x2="${sx(v.med)}" y1="${y-8}" y2="${y+8}" stroke="var(--text-primary)" stroke-width="2"/></g>`});
 const el=$("c3"+t);el.innerHTML=s+"</svg>";el.querySelectorAll(".hit").forEach(g=>{g.onmousemove=e=>showTip(e,g.dataset.tip);g.onmouseleave=hideTip});
 table($("t3"+t),["Platform","Model","n","Min","Q1","Median","Q3","Max"],items.map(i=>[P[i.p],i.s,i.v.n,usd(i.v.min),usd(i.v.q1),usd(i.v.med),usd(i.v.q3),usd(i.v.max)]),[2,3,4,5,6,7])}
table($("talias"),["Platform","600W","900W","Total"],D.plats.filter(p=>U.by_pm[p]["600W"]+U.by_pm[p]["900W"]).map(p=>[P[p],fmt(U.by_pm[p]["600W"]),fmt(U.by_pm[p]["900W"]),fmt(U.by_pm[p]["600W"]+U.by_pm[p]["900W"])]),[1,2,3]);
table(document.getElementById("t4b"),["Evidence","Tier","Listings"],D.basis.map(b=>[esc(b.desc),b.tier,fmt(b.n)]),[2]);
$("confl").textContent=D.conflicts?`${D.conflicts} listing(s) have conflicting codes in the item specifics; kept because the wattage matches a recalled series.`:"";
$("cov").innerHTML=`<p>One search sweep saw ${fmt(S.seen_in_latest_sweep.total)} of the ${fmt(S.total)} listings counted (${Math.round(100*S.seen_in_latest_sweep.total/S.total)}%); the other ${fmt(S.confirmed_live_by_item_page.total)} were confirmed by opening their listing pages. The counts are a floor, not an exact total.</p><p class="note">Listings that none of our search words match, and platforms we do not cover, are not counted at all.</p>`;
const LO=["whole_unit_600","whole_unit_900","base_only","bundle","part_or_accessory","other_model","unclear"];
table(document.getElementById("t5"),["Label",...D.plats.map(p=>P[p]),"Total"],LO.filter(l=>D.labels[l]).map(l=>[l,...D.plats.map(p=>fmt(D.labels[l][p])),fmt(tot(D.labels[l]))]),[1,2,3,4,5,6]);
table(document.getElementById("t6"),["Status",...D.plats.map(p=>P[p])],Object.entries(D.statuses).map(([s,v])=>[s,...D.plats.map(p=>fmt(v[p]))]),[1,2,3,4,5]);
document.getElementById("runs").textContent="Runs: "+D.runs.map(r=>`#${r.run_id} ${r.kind} ${String(r.started_at).slice(0,10)} (${r.pages} pages, ${r.credits} credits)`).join(" · ");
// listing table
const fp=document.getElementById("fp");D.plats.forEach(p=>fp.insertAdjacentHTML("beforeend",`<option value="${p}">${P[p]}</option>`));
let sortK="listed_at",sortD=-1;const cols=[["platform","Platform"],["series","Model"],["tier","Tier"],["title","Title"],["price","Price"],["listed_at","Listed"],["condition","Condition"],["seller_type","Seller type"],["presence","Found by"]];
function draw(){const f={p:fp.value,m:document.getElementById("fm").value,t:document.getElementById("ft").value,s:document.getElementById("fs").value.toLowerCase()};
 let r=D.table.filter(x=>(!f.p||x.platform==f.p)&&(!f.m||x.series==f.m)&&(!f.t||x.tier==f.t)&&(!f.s||x.title.toLowerCase().includes(f.s)));
 r.sort((a,b)=>{const x=a[sortK]??"",y=b[sortK]??"";return (x>y?1:x<y?-1:0)*sortD});
 document.getElementById("cnt").textContent=r.length+" listings";
 document.getElementById("tbl").innerHTML="<tr>"+cols.map(([k,h])=>`<th data-k="${k}" class="${k=="price"?"r":""}">${h}${k==sortK?(sortD>0?" ▲":" ▼"):""}</th>`).join("")+"</tr>"+
 r.map(x=>`<tr><td>${P[x.platform]}</td><td>${x.series}</td><td>${x.tier||""}</td><td><a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer" title="${esc(x.reason)}">${esc(x.title)}</a></td><td class="r">${usd(x.price)}</td><td>${(x.listed_at||"").slice(0,10)}</td><td>${esc(x.condition??"")}</td><td>${esc(x.seller_type??"")}</td><td>${x.presence=="confirmed live by item page"?"confirmed live by item page":"search sweep"}</td></tr>`).join("");
 document.querySelectorAll("#tbl th").forEach(th=>th.onclick=()=>{const k=th.dataset.k;sortD=k==sortK?-sortD:1;sortK=k;draw()})}
["fp","fm","ft","fs"].forEach(id=>document.getElementById(id).oninput=draw);draw();
</script></body></html>
"""

if __name__ == "__main__":
    build()
