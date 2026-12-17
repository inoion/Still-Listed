"""Re-run logic: full sweep and new-only sweep, status tracking, item checks.

Statuses (eBay, Poshmark = full-coverage platforms):
  live           seen in the latest complete sweep
  not_seen_once  missing from 1 complete sweep
  gone           missing from 2 complete sweeps in a row (eBay: confirmed by 1 item-page check)
Craigslist (daily run): same statuses, but only when all 40 pages loaded; no page check before "gone".
Amazon/Walmart are top-pages-only checks, so a miss there is 'not_in_top_results', never 'gone'.
"""
import json, math, urllib.parse
from core.fetch import Fetcher, CapReached
from core import db, item, match as M, parsers as P

LABEL_VERSION = "v6"
EBAY_Q = ["nutribullet 600", "nutribullet 900", "nutribullet pro 900"]
POSH_Q = EBAY_Q
LIGHT_Q = ["nutribullet 600", "nutribullet 900"]
# Craigslist: 20 US metros x 2 queries = 40 credits
METROS = ["newyork", "losangeles", "chicago", "houston", "phoenix", "philadelphia", "sanantonio", "sandiego", "dallas",
          "sfbay", "seattle", "denver", "washingtondc", "boston", "atlanta", "miami", "detroit", "minneapolis",
          "tampa", "portland"]
CL_Q = ["nutribullet", "nutri bullet"]
EBAY_MAX_PAGES, POSH_MAX_PAGES = 20, 10
EBAY_PARALLEL = 5          # big pages: dropped downloads are billed
FULL_COVERAGE = ("ebay", "poshmark")


def ebay_url(q, pg):
    return "https://www.ebay.com/sch/i.html?" + urllib.parse.urlencode(
        {"_nkw": q, "_ipg": 240, "_sop": 10, **({"_pgn": pg} if pg > 1 else {})})


def posh_url(q, cursor=None):
    return "https://poshmark.com/search?" + urllib.parse.urlencode(
        {"query": q, **({"max_id": cursor} if cursor else {})}, quote_via=urllib.parse.quote)


class Run:
    def __init__(self, kind, phase="phase3", step=None, step_cap=None):
        self.f = Fetcher(phase=phase, step=step or f"rerun_{kind}", step_cap=step_cap)
        if step is None:
            self.f.step_spent = 0  # per-run count; a named step (e.g. daily_2026-12-15) keeps its ledger total
        self.step_start = self.f.step_spent
        self.con = db.connect()
        self.kind = kind
        self.run_id = db.start_run(self.con, M.CFG["recall_id"], kind)
        self.seen = {p: set() for p in ("ebay", "poshmark", "amazon", "walmart", "craigslist", "mercari")}
        self.complete = {p: True for p in FULL_COVERAGE}
        self.cl_complete = False  # set by craigslist() when every metro page loaded
        self.new = {p: [] for p in self.seen}
        self.known = {(p, l) for p, l in self.con.execute("SELECT platform, listing_id FROM listings")}

    # ---------- ingest ----------
    def ingest(self, platform, query, page, rec, parsed):
        db.add_page(self.con, self.run_id, platform, query, page, rec, parsed)
        if not parsed["items"] and platform in FULL_COVERAGE:
            self.complete[platform] = False
        for it in parsed["items"]:
            key = (platform, it["listing_id"])
            lab = M.label_title(it["title"], it.get("condition"))
            prev = self.con.execute("SELECT specifics_json FROM listings WHERE platform=? AND listing_id=?",
                                    key).fetchone()
            if prev and prev[0]:  # re-apply stored item specifics (no new request)
                lab = M.label_with_specifics(it["title"], it.get("condition"), json.loads(prev[0]), lab)
            db.upsert_listing(self.con, self.run_id, platform, it, lab, query, page, LABEL_VERSION)
            self.con.execute("""UPDATE listings SET tier=?, match_basis=?, status='live', missed_sweeps=0,
                                seller_type=COALESCE(?, seller_type),
                                listed_at_source=CASE WHEN ? IS NOT NULL AND listed_at_source IS NULL
                                                      THEN ? ELSE listed_at_source END
                                WHERE platform=? AND listing_id=?""",
                             (M.tier_of(lab[0], lab[2]), M.basis_of(lab[0], lab[2]), it.get("seller_type"), it.get("listed_at"),
                              f"{platform} first_published_at", *key))
            self.seen[platform].add(it["listing_id"])
            if key not in self.known:
                self.known.add(key)
                self.new[platform].append(it["listing_id"])
        self.con.commit()
        return parsed

    def _failed(self, platform, r):
        if r.get("cap_reached"):
            raise CapReached(r["cap_reached"])
        if not r.get("html"):
            if platform in FULL_COVERAGE:
                self.complete[platform] = False
            return True
        return False

    # ---------- sweeps ----------
    def ebay_full(self):
        firsts = self.f.fetch_many([(ebay_url(q, 1), "ebay", None, f"{q}|1") for q in EBAY_Q], max_workers=EBAY_PARALLEL)
        jobs = []
        for q, r in zip(EBAY_Q, firsts):
            if self._failed("ebay", r):
                continue
            p = self.ingest("ebay", q, 1, r, P.ebay_search(r["html"]))
            n = math.ceil((p["total"] or 0) / 240)
            if n > EBAY_MAX_PAGES:
                self.complete["ebay"] = False
            jobs += [(ebay_url(q, pg), "ebay", None, f"{q}|{pg}") for pg in range(2, min(n, EBAY_MAX_PAGES) + 1)]
        last = {q: (1, True) for q, r in zip(EBAY_Q, firsts) if r.get("html")}
        for r in self.f.fetch_many(jobs, max_workers=EBAY_PARALLEL):
            q, pg = r["label"].split("|")
            if self._failed("ebay", r):
                continue
            p = self.ingest("ebay", q, int(pg), r, P.ebay_search(r["html"]))
            if int(pg) >= last[q][0]:
                last[q] = (int(pg), p["has_next"])
        for q, (pg, more) in last.items():
            self.ebay_tail(q, pg, more)

    def ebay_tail(self, q, pg, more):
        """eBay's shown total is rounded ("1,900+"), so follow the next link past the computed last page."""
        ids = set()
        while more and pg < EBAY_MAX_PAGES:
            pg += 1
            r = self.f.fetch(ebay_url(q, pg), "ebay", label=f"{q}|{pg}")
            if self._failed("ebay", r):
                return ids
            p = self.ingest("ebay", q, pg, r, P.ebay_search(r["html"]))
            ids |= {i["listing_id"] for i in p["items"]}
            more = p["has_next"] and bool(p["items"])
        if more:
            self.complete["ebay"] = False
        return ids

    def ebay_new_only(self):
        for q in EBAY_Q:
            for pg in range(1, EBAY_MAX_PAGES + 1):
                r = self.f.fetch(ebay_url(q, pg), "ebay", label=f"{q}|{pg}")
                if self._failed("ebay", r):
                    break
                before = len(self.new["ebay"])
                p = self.ingest("ebay", q, pg, r, P.ebay_search(r["html"]))
                if not p["items"] or len(self.new["ebay"]) == before or not p["has_next"]:
                    break  # first fully-known page reached

    def posh(self, new_only=False):
        for q in POSH_Q:
            cursor = None
            for pg in range(1, POSH_MAX_PAGES + 1):
                r = self.f.fetch(posh_url(q, cursor), "poshmark", label=f"{q}|{pg}")
                if self._failed("poshmark", r):
                    break
                before = len(self.new["poshmark"])
                p = self.ingest("poshmark", q, pg, r, P.poshmark_search(r["html"]))
                cursor = p["next_max_id"]
                if not cursor or not p["items"]:
                    break
                if new_only and len(self.new["poshmark"]) == before:
                    break
                if pg == POSH_MAX_PAGES and cursor:
                    self.complete["poshmark"] = False

    def light(self, pages=1):
        jobs = []
        for q in LIGHT_Q:
            qq = urllib.parse.quote_plus(q)
            for pg in range(1, pages + 1):
                sfx = f"&page={pg}" if pg > 1 else ""
                jobs.append((f"https://www.amazon.com/s?k={qq}{sfx}", "amazon", None, f"{q}|{pg}"))
                jobs.append((f"https://www.walmart.com/search?q={qq}{sfx}", "walmart", None, f"{q}|{pg}"))
        for r in self.f.fetch_many(jobs, max_workers=4):
            if self._failed(r["platform"], r):
                continue
            q, pg = r["label"].split("|")
            parser = P.amazon_search if r["platform"] == "amazon" else P.walmart_search
            self.ingest(r["platform"], q, int(pg), r, parser(r["html"]))

    def craigslist(self):
        jobs = [(f"https://{m}.craigslist.org/search/sss?query={q.replace(' ', '+')}", "craigslist", None, f"{m}|{q}")
                for m in METROS for q in CL_Q]
        ok = 0
        for r in self.f.fetch_many(jobs, max_workers=10):
            if self._failed("craigslist", r):
                continue
            m, q = r["label"].split("|")
            p = P.craigslist_search(r["html"])
            self.ingest("craigslist", f"{m}: {q}", 1, r, p)
            ok += not p["errors"]
        self.cl_complete = ok == len(jobs)
        return f"{ok}/{len(jobs)} pages"

    # ---------- statuses ----------
    def update_statuses(self):
        out = {}
        for plat in FULL_COVERAGE:
            if not self.complete[plat] or self.kind not in ("full", "daily"):
                out[plat] = "skipped (sweep incomplete or new-only)"
                continue
            miss = [r[0] for r in self.con.execute(
                # only listings a standard query has found before: coverage-test finds are not expected here
                "SELECT listing_id FROM listings l WHERE platform=? AND COALESCE(status,'live')<>'gone' AND EXISTS "
                "(SELECT 1 FROM observations o WHERE o.platform=l.platform AND o.listing_id=l.listing_id "
                "AND o.query IN (?,?,?))", (plat, *EBAY_Q))
                if r[0] not in self.seen[plat]]
            for lid in miss:
                self.con.execute("UPDATE listings SET missed_sweeps=COALESCE(missed_sweeps,0)+1, "
                                 "status=CASE WHEN COALESCE(missed_sweeps,0)+1>=2 THEN 'gone_pending_check' "
                                 "ELSE 'not_seen_once' END WHERE platform=? AND listing_id=?", (plat, lid))
            out[plat] = f"{len(miss)} missing"
        if self.cl_complete:
            miss = [r[0] for r in self.con.execute("SELECT listing_id FROM listings WHERE platform='craigslist' "
                                                   "AND COALESCE(status,'live')<>'gone'") if r[0] not in self.seen["craigslist"]]
            for lid in miss:
                self.con.execute("UPDATE listings SET missed_sweeps=COALESCE(missed_sweeps,0)+1, "
                                 "status=CASE WHEN COALESCE(missed_sweeps,0)+1>=2 THEN 'gone' ELSE 'not_seen_once' END "
                                 "WHERE platform='craigslist' AND listing_id=?", (lid,))
            out["craigslist"] = f"{len(miss)} missing"
        else:
            out["craigslist"] = "skipped (not swept, or a page failed)"
        for plat in ("amazon", "walmart"):
            for (lid,) in self.con.execute("SELECT listing_id FROM listings WHERE platform=?", (plat,)).fetchall():
                self.con.execute("UPDATE listings SET status=? WHERE platform=? AND listing_id=?",
                                 ("live" if lid in self.seen[plat] else "not_in_top_results", plat, lid))
        self.con.execute("UPDATE listings SET status='gone' WHERE platform='poshmark' AND status='gone_pending_check'")
        self.con.commit()
        return out

    def check_ebay_items(self, ids, purpose):
        jobs = [(f"https://www.ebay.com/itm/{lid}", "ebay_item", None, lid) for lid in ids]
        res = []
        for r in self.f.fetch_many(jobs, max_workers=EBAY_PARALLEL):
            if r.get("cap_reached"):
                raise CapReached(r["cap_reached"])
            info = item.ebay_item(r.get("html") or "", r["label"])
            self.con.execute("INSERT INTO item_checks VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                             ("ebay", r["label"], r.get("fetched_at"), purpose, r.get("target_status"), r.get("credits"),
                              r.get("raw_path"), info["start_date"], info["listing_status"], int(bool(info["ended"])),
                              int(bool(info["sold"])), json.dumps(info["specifics"])))
            page_state = item.ebay_state(r.get("html"), info, r.get("target_status"))
            if page_state == "failed" or (page_state == "not_buyable" and purpose in ("gone_check", "not_seen_check")):
                res.append((r["label"], None, page_state))  # proves nothing: keep the status as it was
                continue
            row = self.con.execute("SELECT title, condition, label, matched_model, label_reason FROM listings "
                                   "WHERE platform='ebay' AND listing_id=?", (r["label"],)).fetchone()
            old = json.loads(self.con.execute("SELECT specifics_json FROM listings WHERE platform='ebay' AND listing_id=?",
                                              (r["label"],)).fetchone()[0] or "{}")
            if info["parsed"] and ("description" in str(old.get("source", "")) or "PageChecked" in old):  # keep facts read from the description
                info["specifics"] = {**{k: old[k] for k in ("Power", "Includes", "PageChecked", "source") if k in old}, **info["specifics"]}
            new = M.label_with_specifics(row[0], row[1], info["specifics"], tuple(row[2:])) if info["parsed"] else tuple(row[2:])
            ended = bool(info["ended"]) or r.get("target_status") == 404
            if purpose in ("gone_check", "not_seen_check"):
                status = "gone" if ended else "live"
                state = ("sold" if info["sold"] else "ended") if ended else "active_not_in_search"
            else:
                status, state = ("gone" if ended else "live"), (("sold" if info["sold"] else "ended") if ended else None)
            self.con.execute("""UPDATE listings SET listed_at=COALESCE(?, listed_at),
                listed_at_source=CASE WHEN ? IS NOT NULL THEN 'ebay item startDate' ELSE listed_at_source END,
                specifics_json=COALESCE(?, specifics_json), item_checked_at=?, label=?, matched_model=?, label_reason=?,
                tier=?, match_basis=?, label_source=CASE WHEN ? THEN 'item_specifics' ELSE label_source END,
                status=?, ended_state=COALESCE(?, ended_state),
                missed_sweeps=CASE WHEN ?='live' THEN 0 ELSE missed_sweeps END
                WHERE platform='ebay' AND listing_id=?""",
                (info["start_date"], info["start_date"], json.dumps(info["specifics"]) if info["parsed"] else None,
                 r.get("fetched_at"), new[0], new[1], new[2], M.tier_of(new[0], new[2]), M.basis_of(new[0], new[2]), new != tuple(row[2:]),
                 status, state, status, r["label"]))
            if purpose in ("gone_check", "not_seen_check") and not ended:
                self.con.execute("UPDATE listings SET confirmed_live_at=? WHERE platform='ebay' AND listing_id=?",
                                 (r.get("fetched_at"), r["label"]))
            res.append((r["label"], status, state))
        self.con.commit()
        return res

    def amazon_seller_types(self):
        ids = [r[0] for r in self.con.execute("SELECT listing_id FROM listings WHERE platform='amazon' "
                                             "AND label LIKE 'whole_unit%' AND seller_type IS NULL")]
        for lid in ids:
            r = self.f.fetch(f"https://www.amazon.com/dp/{lid}", "amazon_item", label=lid)
            st = item.amazon_seller_type(r.get("html"))
            self.con.execute("UPDATE listings SET seller_type=? WHERE platform='amazon' AND listing_id=?",
                             (st or "unknown", lid))
        self.con.commit()
        return len(ids)

    @property
    def run_credits(self):
        return self.f.step_spent - self.step_start

    def finish(self):
        db.finish_run(self.con, self.run_id)
        self.con.execute("UPDATE runs SET credits=?, notes=? WHERE run_id=?",
                         (self.run_credits, json.dumps({"new": {k: len(v) for k, v in self.new.items()},
                                                          "complete": self.complete}), self.run_id))
        self.con.commit()
        db.export_csv(self.con)
