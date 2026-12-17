"""Item-page parsers. eBay fields CONFIRMED on 1 live listing (2026-12-14); ended/sold markers NOT CONFIRMED.
No seller names or IDs are returned.
"""
import json, re
from bs4 import BeautifulSoup

KEEP_SPECS = {"Model", "MPN", "Brand", "Type", "Wattage", "Power", "Condition",
              "Components Included", "Series", "Product Line", "Color"}


def ebay_item(html, listing_id):
    out = {"start_date": None, "end_date": None, "listing_status": None, "ended": None,
           "sold": None, "specifics": {}, "parsed": bool(html)}
    if not html:
        return out
    m = re.search(r'"listingId":"%s"[^{}]{0,300}?"startDate":\{"value":"([^"]+)"' % re.escape(str(listing_id)), html)
    if not m:  # fallback: first startDate object on page
        m = re.search(r'"startDate":\{"value":"([^"]+)"', html)
    out["start_date"] = m.group(1) if m else None
    m = re.search(r'"endDate":\{"value":"([^"]+)"', html)
    out["end_date"] = m.group(1) if m else None
    m = re.search(r'"listingStatus":"([A-Z_]+)"', html)
    out["listing_status"] = m.group(1) if m else None
    low = html.lower()
    # NOT CONFIRMED markers for ended/sold pages; refined once we observe one
    out["ended"] = (out["listing_status"] not in (None, "ACTIVE")) or ("this listing was ended" in low) \
        or ("this listing has ended" in low) or ("bidding has ended" in low)
    out["sold"] = bool(re.search(r"(?i)this (item|listing) (was )?sold|\"soldOut\":true|\bsold on\b", html)) if out["ended"] else False
    s = BeautifulSoup(html, "lxml")
    for c in s.select("[data-testid=ux-layout-section-evo] .ux-layout-section-evo__col"):
        l = c.select_one("dt.ux-labels-values__labels")
        v = c.select_one("dd.ux-labels-values__values")
        if l and v:
            k = l.get_text(" ", strip=True).rstrip(":")
            if k in KEEP_SPECS:
                val = v.get_text(" ", strip=True)
                if k == "Condition":
                    val = val.split(":")[0]
                out["specifics"][k] = val[:120]
    return out


def ebay_state(html, info, target_status=None):
    """live | ended | sold | not_buyable | failed. Markers confirmed on stored pages 2026-12-16 (150 live, 10 ended).
    live needs all three: ACTIVE, in stock, and a buy, cart, offer or bid button. "ended" may hide a sale:
    eBay does not always say whether an ended listing sold."""
    if target_status == 404:
        return "ended"
    if not html or not info["listing_status"]:
        return "failed"
    if info["ended"]:
        return "sold" if info["sold"] else "ended"
    stock = set(re.findall(r"schema\.org/(InStock|LimitedAvailability|OutOfStock|SoldOut)", html))
    button = re.search(r"x-(bin|atc|offer|bid)-action", html)
    return "live" if button and stock and not stock & {"OutOfStock", "SoldOut"} else "not_buyable"


def poshmark_state(html, target_status=None):
    if target_status == 404:
        return "ended"
    stock = set(re.findall(r"schema\.org/(InStock|OutOfStock|SoldOut)", html or ""))
    return "live" if stock == {"InStock"} else "sold" if stock and "InStock" not in stock else "failed"


def amazon_state(html):
    s = BeautifulSoup(html or "", "lxml")
    if not s.select_one("#productTitle"):
        return "failed"
    a = s.select_one("#availability")
    if a and re.search(r"(?i)unavailable|out of stock", a.get_text(" ", strip=True)):
        return "not_buyable"
    return "live" if s.select_one("#add-to-cart-button, #buy-now-button") else "not_buyable"


def amazon_seller_type(html):
    """Default third_party (user rule, Phase 3). 'retailer' only when the merchant line explicitly says
    "sold by Amazon" (NOT CONFIRMED: no such page seen yet). The seller name is never returned."""
    s = BeautifulSoup(html or "", "lxml")
    if s.select_one("#sellerProfileTriggerId"):
        return "third_party"
    txt = " ".join(e.get_text(" ", strip=True) for e in s.select(
        "#merchant-info, [offer-display-feature-name=desktop-merchant-info], #tabular-buybox"))
    if re.search(r"(?i)sold by\s+amazon(\.com)?\b", txt):
        return "retailer"
    return "third_party"


def amazon_brand_model(html):
    """Brand and model fields from an Amazon product page (byline + product-detail tables)."""
    s = BeautifulSoup(html or "", "lxml")
    out = {}
    by = s.select_one("#bylineInfo")
    if by:
        out["byline"] = by.get_text(" ", strip=True)[:80]
    for tr in s.select("#productOverview_feature_div tr, #productDetails_techSpec_section_1 tr, "
                       "#productDetails_detailBullets_sections1 tr, #poExpander tr"):
        th, td = tr.select_one("th, td.a-span3"), tr.select_one("td.a-span9, td:not(.a-span3)")
        if th and td:
            k = th.get_text(" ", strip=True)
            if re.search(r"(?i)brand|model|manufacturer|wattage|part number", k):
                out[k] = td.get_text(" ", strip=True)[:80]
    for li in s.select("#detailBullets_feature_div li"):
        t = li.get_text(" ", strip=True)
        m = re.match(r"(?i)(brand|manufacturer|item model number|model name)\s*[:\u200f\u200e ]+(.*)", t)
        if m:
            out[m.group(1)] = re.sub(r"^[\s:\u200f\u200e]+", "", m.group(2))[:80]
    out["title"] = (s.select_one("#productTitle").get_text(" ", strip=True)[:120]
                    if s.select_one("#productTitle") else None)
    return out


def walmart_seller_type(seller_name):
    """Default third_party; 'retailer' only when the seller is Walmart.com itself."""
    if seller_name and seller_name.strip().lower() in ("walmart.com", "walmart"):
        return "retailer"
    return "third_party"


def poshmark_item(html):
    """Recall codes / wattage found in the Poshmark description, shaped like eBay specifics.
    Only the matched codes and wattages are kept, never the description text (it can hold personal details)."""
    from core import match as M
    s = BeautifulSoup(html or "", "lxml")
    d = s.select_one(".listing__description, [class*=listing__description]")
    txt = d.get_text(" ", strip=True) if d else ""
    if not txt:
        m = s.select_one('meta[property="og:description"], meta[name=description]')
        txt = (m.get("content") or "") if m else ""
    txt = M.normalise(txt)
    codes = sorted({m.group(0) for m in M.CODE_FIND_RE.finditer(txt)})
    watts = sorted({m.group(1) for m in M.SPEC_W_RE.finditer(txt)})
    out = {}
    if codes:
        out["Model"] = ", ".join(codes)
    if watts:
        out["Power"] = ", ".join(w + " W" for w in watts)
    if out:
        out["source"] = "poshmark description"
    return out
