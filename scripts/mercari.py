"""Mercari probe. JS rendering is a paid option the user approved for Mercari only (max 600 credits, enforced in fetch.py).
  python scripts/mercari.py test [render_js]   ONE search request, render_js_cheap unless render_js is given
                                               (render_js adds wait=10000, same 10 credits per the docs)
"""
import json, pathlib, re, sys, urllib.parse
from collections import Counter
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from bs4 import BeautifulSoup
from core.fetch import Fetcher

opt = "render_js" if "render_js" in sys.argv else "render_js_cheap"
f = Fetcher("phase4", step="p4_mercari", step_cap=600)
url = "https://www.mercari.com/search/?" + urllib.parse.urlencode({"keyword": "nutribullet 900"})
r = f.fetch(url, "mercari", {opt: "true", **({"wait": "10000"} if opt == "render_js" else {})}, f"test|{opt}")
h = r.get("html") or ""
s = BeautifulSoup(h, "lxml")
print(json.dumps({"option": opt, "proxy_status": r["proxy_status"], "target_status": r.get("target_status"), "credits": r["credits"],
                  "credits_source": r["credits_source"], "bytes": r["bytes"], "seconds": r["seconds"], "error": r.get("error"),
                  "page_title": s.title.get_text()[:80] if s.title else None, "raw": r["raw_path"],
                  "item_links": len({a["href"] for a in s.select('a[href*="/item/m"]')}),
                  "testids": Counter(e["data-testid"] for e in s.select("[data-testid]")).most_common(15),
                  "text": s.get_text(" ", strip=True)[:200]}, indent=1, ensure_ascii=False))
