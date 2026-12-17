"""Phase 0 probe: one basic ScrapeOps request per marketplace.

Basic requests only: no render_js, residential, premium, bypass, mobile.
Usage: python scripts/probe.py            (dry run: prints plan, spends nothing)
       python scripts/probe.py --run      (spends credits, max len(TARGETS))
       python scripts/probe.py --usage    (free account usage check)
"""
import json, os, sys, time, pathlib, datetime
import html as _html
import urllib.parse, urllib.request, urllib.error

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw" / "probe"
ENDPOINT = "https://proxy.scrapeops.io/v1/"
USAGE = "https://backend.scrapeops.io/v1/proxy/account/usage"
MAX_REQUESTS = 15
BASIC_COST = 1  # docs: base 1 credit for a normal domain

TARGETS = [
    ("ebay", "https://www.ebay.com/sch/i.html?_nkw=nutribullet+600"),
    ("mercari", "https://www.mercari.com/search/?keyword=nutribullet%20600"),
    ("poshmark", "https://poshmark.com/search?query=nutribullet%20600"),
    ("offerup", "https://offerup.com/search?q=nutribullet%20600"),
    ("craigslist_ny", "https://newyork.craigslist.org/search/sss?query=nutribullet+600"),
    ("amazon", "https://www.amazon.com/s?k=nutribullet+600"),
    ("walmart", "https://www.walmart.com/search?q=nutribullet+600"),
]


def load_env():
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    key = os.environ.get("SCRAPEOPS_API_KEY")
    if not key:
        sys.exit("SCRAPEOPS_API_KEY not set")
    cap = os.environ.get("SCRAPEOPS_CREDIT_CAP")
    conc = int(os.environ.get("SCRAPEOPS_CONCURRENCY", "1"))
    return key, (int(cap) if cap else None), conc


def get(url, timeout):
    try:
        with urllib.request.urlopen(urllib.request.Request(url), timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:  # never echo the URL (it holds the key)
        return None, type(e).__name__.encode()


def usage(key):
    st, body = get(USAGE + "?" + urllib.parse.urlencode({"api_key": key}), 30)
    try:
        d = json.loads(body)
        d = d.get("results", d)  # live API nests fields under "results"
        return {k: d.get(k) for k in ("plan_api_credits", "used_api_credits",
                                       "plan_max_concurrency", "active_concurrency")}
    except Exception:
        return {"status": st}


def main():
    key, cap, conc = load_env()
    targets = TARGETS[:MAX_REQUESTS]
    if "--usage" in sys.argv:
        print(json.dumps(usage(key)))
        return
    if "--run" not in sys.argv:
        print(f"DRY RUN. cap={cap} concurrency={conc} requests={len(targets)} "
              f"max_cost~{len(targets) * BASIC_COST}")
        for name, u in targets:
            print(" ", name, u)
        return
    if cap is None:
        sys.exit("SCRAPEOPS_CREDIT_CAP not set: refusing to spend credits")
    OUT.mkdir(parents=True, exist_ok=True)
    spent, log = 0, []
    for name, target in targets:  # sequential on purpose: 7 requests
        if spent + BASIC_COST > cap:
            print(f"STOP: next request would exceed cap ({spent}/{cap})")
            break
        params = {"api_key": key, "url": target, "json_response": "true"}
        t0 = time.time()
        st, body = get(ENDPOINT + "?" + urllib.parse.urlencode(params), 130)
        rec = {"site": name, "target_url": target, "proxy_status": st,
               "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
               "scrapeops_params": {"json_response": "true"},  # key omitted
               "seconds": round(time.time() - t0, 1)}
        try:
            d = json.loads(body)
            # observed: json_response body arrives HTML-escaped (&lt;html&gt;)
            html = _html.unescape(d.get("body") or "")
            rec.update(credits=d.get("sops_api_credits"), target_status=d.get("status_code"),
                       successful=d.get("successful"), final_url=d.get("url"),
                       bytes=len(html.encode("utf-8")))
            (OUT / f"{name}.html").write_text(html, encoding="utf-8")
        except Exception:
            rec.update(credits=None, bytes=len(body))
            (OUT / f"{name}.err.txt").write_bytes(body[:5000])
        # docs: billed only on 200/404
        c = rec.get("credits")
        spent += c if isinstance(c, (int, float)) else (BASIC_COST if st in (200, 404) else 0)
        log.append(rec)
        print(json.dumps({k: rec.get(k) for k in
                          ("site", "proxy_status", "target_status", "credits", "bytes", "seconds")}))
    (OUT / "probe_log.json").write_text(json.dumps(log, indent=2), encoding="utf-8")
    print(f"TOTAL credits (approx) {spent} / cap {cap}")


if __name__ == "__main__":
    main()
