# StillListed

**StillListed finds recalled products that are still listed for sale on resale marketplaces, and tracks them over time.**

The first case is CPSC recall 27-122 (December 10, 2026): about 31.5 million Nutribullet 600 and 900 series personal blenders. StillListed searched eBay, Poshmark and 20 Craigslist metros, checked the top Amazon and Walmart results, and counted the whole recalled blenders it found.

![Dashboard overview: headline counts and how the count is made](docs/images/dashboard-overview.png)

> **The data is a snapshot dated 2026-12-16.**
> "Still listed" is not a claim that selling the product is illegal. The CPSC notice gives sellers no stop-sale instruction, and this project does not say any seller broke a law.

---

## Contents

- [Results](#results)
- [How it works](#how-it-works)
- [What is counted](#what-is-counted)
- [The dashboard](#the-dashboard)
- [The data files](#the-data-files)
- [Run it yourself](#run-it-yourself)
- [Project layout](#project-layout)
- [Limits](#limits)
- [Privacy](#privacy)
- [License](#license)

---

## Results

Snapshot dated 2026-12-16. Whole recalled 600W/900W blenders only. Counts are **listings, not units**.

| Group | Still listed | Listed on or after Dec 10 |
|---|---:|---:|
| **Tier A**: exact recall code (the lead number) | **367** | 19 |
| **Tier B**: 600W/900W wording or an alias of a listed code | **217** | 14 |
| **Unconfirmed alias**: NB-WL088 or NB-BX001 only, counted apart | **30** | 0 |
| **Total** | **614** | **33** |

**Coverage:** one search sweep saw 512 of the 614 listings counted (83%); the other 102 were confirmed by opening their listing pages. The counts are a floor, not an exact total.

![614 still listed by tier: seen in the sweep plus confirmed on the listing page](docs/images/chart-headline.png)

Four more listings could not be confirmed and are shown apart as "not seen this time". 23 tracked listings have ended or sold since tracking began ("gone"). Neither group is in the totals above.

Full numbers, sources and rules: **[METHOD.md](METHOD.md)**.

---

## How it works

![How a listing is found, labelled and counted](docs/images/how-it-works.svg)

1. **Recall list.** The 3 model numbers and 184 SKUs from the recall site are stored in `config/recall_nutribullet.yaml`.
2. **Search sweep.** The same searches run on every platform: `nutribullet 600`, `nutribullet 900` and `nutribullet pro 900`. On eBay and Poshmark every results page is read; on the others, only the first page. A sweep counts as *complete* when every search page loaded. That doesn't mean every listing was found.
3. **Label.** Rules read the title and the listing details (model, MPN, wattage, what is included). Each listing gets one label: whole blender, base only, part or accessory, other model, or unclear. Every label is stored with its reason.
4. **Tier.** Whole blenders are sorted by the strength of the evidence (see below).
5. **Seen or not.** Search results vary from one sweep to the next, so a listing missing from a sweep is **not** taken as removed.
6. **Item-page check.** Each listing the sweep missed gets one request for its own page. If that page shows it is still for sale, it is counted as *confirmed live by item page*. If the page shows it ended, sold or no longer exists, it is marked *gone*. If the page is out of stock or doesn't load, the listing stays *not seen this time*.

Why this step exists: the same three eBay searches reported about 5,900 results on 2026-12-15 and about 5,000 a day later, with repeated rows on some pages. When the 2026-12-16 sweep missed 123 tracked listings, 102 of them were still for sale.

![Same eBay searches, one day apart](docs/images/chart-ebay-results.png)

![What happened to the 123 listings the sweep missed](docs/images/chart-missed-listings.png)

---

## What is counted

Only **whole recalled blenders** go into the headline. Bases alone, bundles of parts, cups, blades and other Nutribullet models are labelled but not counted.

| Tier | Evidence | Example |
|---|---|---|
| **A** | A recall SKU or model code in the title or item details | `NB9-0901AW`, `NBR-0601WM`, `NB-101B`, `NB-201` |
| **B** | 600W/900W wording, or an alias of a listed code | "Nutribullet Pro 900W", `NB-101S`, `RNB9-…` |
| **Unconfirmed alias** | Only a retail code that is not on the recall list | `NB-WL088`, `NB-BX001` |

"Listed on or after Dec 10" uses the eBay listing start date and the Poshmark first-published date. Craigslist, Amazon and Walmart show no date.

---

## The dashboard

`dashboard/index.html` is one file with the data built in. Open it in any browser; it works offline and makes no network requests.

**Charts for each tier:** listings by platform and model, and listed before or after the recall.

![Tier A charts](docs/images/tier-a-charts.png)

**Every counted listing**, with filters for platform, model and tier, a title search, and links to the original listings:

![Table of counted listings](docs/images/listings-table.png)

---

## The data files

Everything published is in `data/export/`. `snapshot_2026-12-16/` is frozen; the dashboard is built from it.

| File | One row per | Useful columns |
|---|---|---|
| `counts.csv` | group (Tier A, Tier B, unconfirmed, total) | `headline`, `seen_in_latest_sweep`, `confirmed_live_by_item_page`, `not_seen_this_time`, `gone` |
| `listings.csv` | listing found (all labels) | `platform`, `listing_id`, `title`, `url`, `label`, `tier`, `label_reason`, `listed_at`, `status`, `headline_group`, `presence` |
| `observations.csv` | sighting of a listing in a sweep | `run_id`, `listing_id`, `price`, `seen_at`, `query`, `page` |
| `runs.csv` | sweep or check run | `kind`, `started_at`, `pages_fetched`, `credits` |
| `pages.csv` | search page loaded | `query`, `page`, `items_parsed`, `total_shown` |
| `snapshot_*/summary.json` | snapshot | all headline numbers in one place |
| `snapshot_*/spotcheck_result.json` | human spot-check | rows compared and agreement |

To get the headline from `listings.csv`, keep rows whose `presence` is `seen in latest sweep` or `confirmed live by item page`, then group by `headline_group`.

---

## Run it yourself

You only need this to collect new data. The published dashboard and CSV files work without it.

**Requirements**

- Python 3.12 (other 3.x versions are likely fine, not tested)
- An API key for a scraping proxy. The code sends its requests through the ScrapeOps Proxy API (basic requests only, no JavaScript rendering). The fetch code is in `core/fetch.py`, if you want to use a different service.

**Setup**

```bash
git clone https://github.com/inoion/Still-Listed.git
cd Still-Listed
pip install -r requirements.txt
cp .env.example .env        # then fill in .env (it is ignored by git)
```

**Settings in `.env`**

| Variable | Meaning |
|---|---|
| `SCRAPEOPS_API_KEY` | Your own proxy API key. `.env` is in `.gitignore`, so the key is never committed. |
| `SCRAPEOPS_CREDIT_CAP` | The most requests the project may ever spend. Required: nothing runs without it. |
| `SCRAPEOPS_CONCURRENCY` | How many requests may run at once. Large eBay pages are always limited to 5. |

A variable already set in your environment takes priority over the same one in `.env`.

**Commands**

| Command | What it does | Requests used |
|---|---|---|
| `python scripts/rerun.py daily` | Full search sweep of all platforms, at most once a day | ≈ 50–90, never more than 150 a day |
| `python scripts/complete_sweep.py` | Retry eBay pages that failed in today's sweep | 1 per page |
| `python scripts/check_not_seen.py` | Open the page of each listing the sweep missed | 1 per listing |
| `python scripts/snapshot.py` | Freeze today's data into `data/export/snapshot_<date>/` | none |
| `python scripts/build_dashboard.py` | Rebuild the dashboard from the newest snapshot | none |
| `python scripts/relabel.py --dry` | Test the label rules on your local database | none |

A typical day is: `rerun.py daily`, then `check_not_seen.py`, `snapshot.py` and `build_dashboard.py`.

Every request is logged in `data/credits_ledger.jsonl`. Hard limits in the code stop a run before it goes over the cap. The working database `data/stilllisted.sqlite` is created on the first run and is not published.

---

## Project layout

```
config/       recall model numbers and SKUs, observed code aliases
core/         fetching, page parsing, label rules, database
scripts/      the commands above
dashboard/    index.html (built, works offline)
data/export/  published CSV files and frozen snapshots
docs/images/  pictures used in this README
METHOD.md     full method: sources, rules, every count and its limits
```

Not published: `.env`, raw downloaded pages (`data/raw/`), the working database and the request log.

---

## Limits

- **Search results vary between sweeps.** eBay reported about 5,900 results across the three searches on 2026-12-15 and about 5,000 on 2026-12-16, and some pages repeated listings. That is why each missed listing gets an item-page check.
- **Labels come from rules,** so some are wrong. A human spot-checked 22 rows, and 21 agreed with the AI page review. Most of those rows were picked because they were hard, so this is not the accuracy of all listings.
- **Only some platforms.** Amazon and Walmart are top results only. Craigslist covers 20 metros, first page only. Mercari, OfferUp and Facebook Marketplace are not covered.
- **Listings that none of the search words match** are not counted at all.
- **Gone does not mean removed because of the recall.** It means the listing page says it ended or sold, or no longer exists.
- **eBay start dates:** whether eBay resets the start date when a seller relists an item is not confirmed, so "listed on or after Dec 10" may include relists.
- **Unconfirmed aliases:** the NB-WL088 and NB-BX001 codes come from listings, not from the recall site, so those listings are kept apart.

---

## Privacy

- No seller names, usernames or profile links are stored or published.
- For Amazon and Walmart only the seller **type** is kept (retailer or third party).
- Poshmark descriptions are not stored, only the model codes and wattages found in them.
- Raw downloaded pages stay on the machine that ran the sweep and are never published.

---

## License

[MIT](LICENSE) © 2026 inoion
