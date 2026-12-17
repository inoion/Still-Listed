"""Search-page parsers. Selectors were CONFIRMED against fetched HTML on 2026-12-14.
No seller names or seller IDs are returned.
"""
import json, re
from bs4 import BeautifulSoup


def _num(s):
    m = re.search(r"[\d,]+(?:\.\d+)?", s or "")
    return float(m.group(0).replace(",", "")) if m else None


COND_RE = re.compile(r"(?i)^(brand new|new|new \(other\)|open box|pre-owned|used|refurbished|"
                     r"certified|seller refurbished|excellent|very good|good|for parts|parts only)\b")


def _cond(subs):
    x = next((x for x in subs if len(x) <= 30 and COND_RE.search(x)), None)
    return _Txt(x) if x else None


class _Txt:
    def __init__(self, t): self.t = t
    def get_text(self, *a, **k): return self.t


def ebay_search(html):
    s = BeautifulSoup(html, "lxml")
    h = s.select_one(".srp-controls__count-heading")
    total_txt = h.get_text(" ", strip=True) if h else None
    items, errors = [], []
    # eBay serves two layouts (both CONFIRMED 2026-12-14): li.s-item-card and li.s-card
    for li in s.select("ul.srp-results > li[data-listingid]"):
        try:
            if "s-card" in li.get("class", []):
                t = li.select_one(".s-card__title")
                for clip in t.select(".clipped") if t else []:
                    clip.decompose()  # "Opens in a new window or tab"
                title = t.get_text(" ", strip=True) if t else None
                p = li.select_one(".s-card__price")
                subs = [x.get_text(" ", strip=True) for x in li.select(".s-card__subtitle")]
                c = _cond(subs)
            else:
                a = li.select_one("a.su-item-card__title")
                title = a.get_text(" ", strip=True) if a else None
                p = li.select_one(".su-item-card__price")
                c = _cond([x.get_text(" ", strip=True) for x in li.select(".su-item-card__subtitle")])
            lid = li.get("data-listingid")
            if not title or title == "Shop on eBay" or lid == "123456":
                continue  # placeholder card
            items.append({"listing_id": lid, "title": title,
                          "url": f"https://www.ebay.com/itm/{lid}",
                          "price": _num(p.get_text(" ", strip=True)) if p else None,
                          "price_text": p.get_text(" ", strip=True) if p else None,
                          "condition": c.get_text(" ", strip=True) if c else None,
                          "listed_at": None})
        except Exception as e:
            errors.append(f"ebay card: {type(e).__name__}")
    next_a = s.select_one("a.pagination__next")
    return {"total_text": total_txt, "total": _num(total_txt) if total_txt else None,
            "items": items, "errors": errors,
            "has_next": bool(next_a and next_a.get("href"))}


POSH_COND = {"nwt": "New with tags", "ret": "Retail", "ug": "Used/unspecified (code ug)", "not_nwt": "Used"}


def poshmark_search(html):
    m = re.search(r"window\.__INITIAL_STATE__\s*=\s*", html)
    if not m:
        return {"total": None, "items": [], "errors": ["poshmark: no __INITIAL_STATE__"], "next_max_id": None}
    d, _ = json.JSONDecoder().raw_decode(html[m.end():])
    g = d.get("$_search", {}).get("gridData", {})
    items, errors = [], []
    for x in g.get("data", []):
        try:
            items.append({"listing_id": x["id"], "title": x.get("title"),
                          "url": f"https://poshmark.com/listing/{x['id']}",
                          "price": float(x["price_amount"]["val"]) if x.get("price_amount") else x.get("price"),
                          "condition": x.get("condition"),
                          "status": (x.get("inventory") or {}).get("status"),
                          "listed_at": x.get("first_published_at") or x.get("created_at")})
        except Exception as e:
            errors.append(f"poshmark item: {type(e).__name__}")
    more = g.get("more") or {}
    return {"total": g.get("total_listing_count"), "total_exact": more.get("total"),
            "items": items, "errors": errors,
            "next_max_id": more.get("next_max_id") if more.get("is_next_max_id_present") else None}


def amazon_search(html):
    s = BeautifulSoup(html, "lxml")
    m = re.search(r'"totalResultCount":(\d+)', html)
    items, errors = [], []
    for r in s.select("div[data-component-type=s-search-result][data-asin]"):
        try:
            a = r.select_one("a:has(> h2)")
            if not a or not r.get("data-asin"):
                continue
            p = r.select_one(".a-price > .a-offscreen")  # first price = current price
            items.append({"listing_id": r["data-asin"], "title": a.get_text(" ", strip=True),
                          "url": "https://www.amazon.com/dp/" + r["data-asin"],
                          "price": _num(p.get_text()) if p else None,
                          "condition": "Renewed" if "renewed" in a.get_text().lower() else None,
                          "listed_at": None})
        except Exception as e:
            errors.append(f"amazon card: {type(e).__name__}")
    return {"total": int(m.group(1)) if m else None, "items": items, "errors": errors}


def walmart_search(html):
    m = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return {"total": None, "items": [], "errors": ["walmart: no __NEXT_DATA__"]}
    sr = json.loads(m.group(1))["props"]["pageProps"]["initialData"]["searchResult"]
    items, errors, total = [], [], None
    for st in sr.get("itemStacks", []):
        if not (st.get("title") or "").startswith("Results for"):
            continue  # skip carousels and "Other options to consider"
        total = st.get("count") if total is None else total
        for x in st.get("items", []):
            if x.get("__typename") != "Product":
                continue
            try:
                items.append({"listing_id": str(x.get("usItemId") or x.get("id")), "title": x.get("name"),
                              "url": "https://www.walmart.com" + (x.get("canonicalUrl") or "").split("?")[0],
                              "price": x.get("price"),
                              "condition": (x.get("conditionV2") or {}).get("code"),
                              # seller TYPE only; the name is read and discarded
                              "seller_type": ("retailer" if (x.get("sellerName") or "").strip().lower() in ("walmart.com", "walmart")
                                              else "third_party" if x.get("sellerName") else None),
                              "listed_at": None})
            except Exception as e:
                errors.append(f"walmart item: {type(e).__name__}")
    return {"total": total, "items": items, "errors": errors,
            "max_page": (sr.get("paginationV2") or {}).get("maxPage")}


def craigslist_search(html):
    """Static result list Craigslist serves without JavaScript (li.cl-static-search-result)."""
    s = BeautifulSoup(html or "", "lxml")
    items, errors = [], []
    lis = s.select("li.cl-static-search-result")
    if not lis and not s.select_one("ol.cl-static-search-results, .cl-static-search-results"):
        errors.append("craigslist: no static result list")
    for li in lis:
        a = li.select_one("a[href]")
        m = re.search(r"/(\d{8,})\.html", a["href"]) if a else None
        # 2026 layout uses /view/d/<slug>/<id>; keep the last path part as a fallback id
        lid = m.group(1) if m else (a["href"].rstrip("/").split("/")[-1].split("?")[0] if a else None)
        t = li.select_one(".title")
        title = (t.get_text(" ", strip=True) if t else None) or li.get("title")
        if not (lid and title):
            continue
        p = li.select_one(".price")
        items.append({"listing_id": lid, "title": title, "url": a["href"], "listed_at": None, "condition": None,
                      "price": _num(p.get_text()) if p else None})
    return {"total": len(lis), "items": items, "errors": errors}
