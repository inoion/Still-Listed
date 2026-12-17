"""Clean layer: SQLite + CSV export. No seller names or seller IDs are stored."""
import csv, datetime, pathlib, sqlite3

ROOT = pathlib.Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "stilllisted.sqlite"
EXPORT = ROOT / "data" / "export"

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id INTEGER PRIMARY KEY AUTOINCREMENT,
  recall_id TEXT, kind TEXT, started_at TEXT, finished_at TEXT,
  pages_fetched INTEGER DEFAULT 0, credits INTEGER DEFAULT 0, parse_errors INTEGER DEFAULT 0, notes TEXT);
CREATE TABLE IF NOT EXISTS pages (            -- link from clean layer to raw layer
  run_id INTEGER, platform TEXT, query TEXT, page INTEGER, url TEXT, fetched_at TEXT,
  target_status INTEGER, credits INTEGER, raw_path TEXT, items_parsed INTEGER, total_shown REAL, errors TEXT);
CREATE TABLE IF NOT EXISTS listings (
  platform TEXT, listing_id TEXT, title TEXT, url TEXT,
  first_seen TEXT, last_seen TEXT, listed_at TEXT, condition TEXT,
  label TEXT, matched_model TEXT, label_reason TEXT, label_version TEXT,
  PRIMARY KEY (platform, listing_id));
CREATE TABLE IF NOT EXISTS observations (
  run_id INTEGER, platform TEXT, listing_id TEXT, price REAL, status TEXT, seen_at TEXT, query TEXT, page INTEGER,
  PRIMARY KEY (run_id, platform, listing_id));
"""


MIGRATIONS = {  # listings columns added in Phase 2
    "tier": "TEXT", "status": "TEXT DEFAULT 'live'", "missed_sweeps": "INTEGER DEFAULT 0",
    "ended_state": "TEXT", "seller_type": "TEXT", "specifics_json": "TEXT",
    "item_checked_at": "TEXT", "label_source": "TEXT DEFAULT 'title'", "listed_at_source": "TEXT",
    "confirmed_live_at": "TEXT",  # Phase 10: last time an item page showed it for sale after a sweep missed it
    "match_basis": "TEXT"}  # Phase 3: sku_title | sku_item_specifics | alias_recall_list | alias_observed | wattage_*

# Reporting rule: the headline counts whole units seen in the latest complete sweep of their platform, plus those the
# sweep missed but whose own item page showed them for sale after that sweep started (confirmed live by item page).
# A sweep is complete when every page loaded: eBay/Poshmark per the run notes, Craigslist 40 pages, Amazon/Walmart 2 each.
VIEWS = """
DROP VIEW IF EXISTS headline;
DROP VIEW IF EXISTS latest_sweep;
CREATE VIEW latest_sweep AS
  WITH r AS (SELECT run_id, notes FROM runs WHERE kind IN ('daily','full') AND finished_at IS NOT NULL),
  n AS (SELECT run_id, platform, COUNT(DISTINCT query || '|' || page) k FROM pages WHERE COALESCE(errors,'')='' GROUP BY 1, 2)
  SELECT 'ebay' platform, MAX(run_id) run_id FROM r WHERE json_extract(notes,'$.complete.ebay')=1
  UNION ALL SELECT 'poshmark', MAX(run_id) FROM r WHERE json_extract(notes,'$.complete.poshmark')=1
  UNION ALL SELECT 'craigslist', MAX(run_id) FROM n JOIN r USING (run_id) WHERE platform='craigslist' AND k>=40
  UNION ALL SELECT 'amazon', MAX(run_id) FROM n JOIN r USING (run_id) WHERE platform='amazon' AND k>=2
  UNION ALL SELECT 'walmart', MAX(run_id) FROM n JOIN r USING (run_id) WHERE platform='walmart' AND k>=2;
CREATE VIEW headline AS
  SELECT h.*, (seen OR confirmed) counted FROM (SELECT l.platform, l.listing_id, l.status, l.missed_sweeps, l.listed_at,
    CASE WHEN l.tier='B' AND COALESCE(l.match_basis,'') LIKE 'alias_observed%' THEN 'unconfirmed_alias'
         ELSE 'tier_' || l.tier END grp,
    EXISTS (SELECT 1 FROM latest_sweep s JOIN observations o ON o.run_id=s.run_id AND o.platform=s.platform
            WHERE s.platform=l.platform AND o.listing_id=l.listing_id) seen,
    COALESCE(l.confirmed_live_at > (SELECT started_at FROM latest_sweep s JOIN runs USING (run_id) WHERE s.platform=l.platform), 0) confirmed
  FROM listings l WHERE l.label LIKE 'whole_unit%' AND COALESCE(l.status,'live')<>'gone') h;
"""
GROUPS = ("tier_A", "tier_B", "unconfirmed_alias")


def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    have = {r[1] for r in con.execute("PRAGMA table_info(listings)")}
    for col, typ in MIGRATIONS.items():
        if col not in have:
            con.execute(f"ALTER TABLE listings ADD COLUMN {col} {typ}")
    con.execute("""CREATE TABLE IF NOT EXISTS item_checks (
        platform TEXT, listing_id TEXT, checked_at TEXT, purpose TEXT, target_status INTEGER, credits INTEGER,
        raw_path TEXT, start_date TEXT, listing_status TEXT, ended INTEGER, sold INTEGER, specifics_json TEXT)""")
    con.executescript(VIEWS)
    con.commit()
    return con


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def start_run(con, recall_id, kind, notes=None):
    cur = con.execute("INSERT INTO runs(recall_id, kind, started_at, notes) VALUES (?,?,?,?)",
                      (recall_id, kind, now(), notes))
    con.commit()
    return cur.lastrowid


def finish_run(con, run_id):
    con.execute("""UPDATE runs SET finished_at=?,
        pages_fetched=(SELECT COUNT(*) FROM pages WHERE run_id=?),
        credits=(SELECT COALESCE(SUM(credits),0) FROM pages WHERE run_id=?),
        parse_errors=(SELECT COUNT(*) FROM pages WHERE run_id=? AND errors IS NOT NULL AND errors<>'')
        WHERE run_id=?""", (now(), run_id, run_id, run_id, run_id))
    con.commit()


def add_page(con, run_id, platform, query, page, rec, parsed):
    con.execute("INSERT INTO pages VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, platform, query, page, rec.get("url"), rec.get("fetched_at"), rec.get("target_status"),
                 rec.get("credits"), rec.get("raw_path"), len(parsed.get("items", [])), parsed.get("total"),
                 "; ".join(parsed.get("errors", [])) or None))


def upsert_listing(con, run_id, platform, item, label, query, page, label_version):
    ts = now()
    lab, model, why = label
    con.execute("""INSERT INTO listings(platform, listing_id, title, url, first_seen, last_seen, listed_at, condition,
                     label, matched_model, label_reason, label_version)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(platform, listing_id) DO UPDATE SET
                     title=excluded.title, url=excluded.url, last_seen=excluded.last_seen,
                     listed_at=COALESCE(excluded.listed_at, listings.listed_at),
                     condition=COALESCE(excluded.condition, listings.condition),
                     label=excluded.label, matched_model=excluded.matched_model,
                     label_reason=excluded.label_reason, label_version=excluded.label_version""",
                (platform, item["listing_id"], item["title"], item["url"], ts, ts, item.get("listed_at"),
                 str(item["condition"]) if item.get("condition") is not None else None,
                 lab, model, why, label_version))
    con.execute("""INSERT OR IGNORE INTO observations VALUES (?,?,?,?,?,?,?,?)""",
                (run_id, platform, item["listing_id"], item.get("price"), item.get("status") or "listed",
                 ts, query, page))


def headline_counts(con):
    """Per group and in total. headline = seen in the latest complete sweep + confirmed live by item page. "gone" is the
    number of whole units ever marked gone; it is in no other column."""
    keys = {"headline": "counted", "seen_in_latest_sweep": "seen", "confirmed_live_by_item_page": "confirmed AND NOT seen",
            "headline_listed_on_or_after_2026-12-10": "counted AND substr(listed_at,1,10)>='2026-12-10'",
            "not_seen_this_time": "NOT counted"}
    out = {}
    for g in (*GROUPS, "total"):
        row = con.execute("SELECT " + ", ".join(f"COALESCE(SUM({v}),0)" for v in keys.values())
                          + " FROM headline" + ("" if g == "total" else f" WHERE grp='{g}'")).fetchone()
        out[g] = dict(zip(keys, row))
    gone = dict(con.execute("SELECT CASE WHEN tier='B' AND COALESCE(match_basis,'') LIKE 'alias_observed%' THEN 'unconfirmed_alias' "
                            "ELSE 'tier_' || tier END, COUNT(*) FROM listings WHERE label LIKE 'whole_unit%' AND status='gone' GROUP BY 1"))
    for g in GROUPS:
        out[g]["gone"] = gone.get(g, 0)
    out["total"]["gone"] = sum(gone.values())
    return out


def export_csv(con):
    EXPORT.mkdir(parents=True, exist_ok=True)
    for t in ("runs", "pages", "listings", "observations"):
        cur = con.execute("SELECT l.*, h.grp headline_group, CASE WHEN h.seen THEN 'seen in latest sweep' "
                          "WHEN h.confirmed THEN 'confirmed live by item page' WHEN h.seen=0 THEN 'not seen this time' END "
                          "presence FROM listings l LEFT JOIN headline h USING (platform, listing_id) ORDER BY l.rowid"
                          if t == "listings" else f"SELECT * FROM {t}")
        with (EXPORT / f"{t}.csv").open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow([d[0] for d in cur.description])
            w.writerows(cur)
    counts = headline_counts(con)
    with (EXPORT / "counts.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["group", *counts["total"]])
        w.writerows([g, *v.values()] for g, v in counts.items())
