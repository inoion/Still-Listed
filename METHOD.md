# StillListed: method note

Recall: CPSC 27-122, Capital Brands Nutribullet 600 and 900 series personal blenders. Announced 2026-12-10. About 31.5M US units, sold March 2012 to November 2026 for $65–$120.
Status of all numbers: **AI page-reviewed, with a 22-row human spot-check (see Known limits).** Labels come from rules (matcher v6).

## Current counts

A snapshot dated 2026-12-16 (`data/export/snapshot_2026-12-16`), labelled with matcher v6. Whole 600/900 listings only. One search sweep saw 512 of the 614 listings counted (83%); the other 102 were confirmed by opening their listing pages. The counts are a floor, not an exact total. "Still listed" is not a claim that selling the product is illegal.

**Reporting rule:** the headline counts listings seen in the latest complete search sweep of their platform (complete = every search page loaded, not every listing found), plus listings the sweep missed whose own page showed them for sale afterwards ("confirmed live by item page"). "Not seen this time" and "gone" are shown apart and are not in the headline.

| Group | Still listed (headline) | Of these, listed on or after Dec 10 | Seen in the sweep | Confirmed live by item page | Not seen this time | Gone (all sweeps) |
|---|---|---|---|---|---|---|
| Tier A: exact recall code | 367 | 19 | 299 | 68 | 2 | 12 |
| Tier B: wattage wording or alias of a listed code | 217 | 14 | 184 | 33 | 2 | 10 |
| Unconfirmed alias (NB-WL088, NB-BX001) | 30 | 0 | 29 | 1 | 0 | 1 |
| Total | 614 | 33 | 512 | 102 | 4 | 23 |

### Search results vary between sweeps

eBay reported about 5,900 results across the three searches on 2026-12-15 and about 5,000 on 2026-12-16, and some pages repeated listings (329 of the 2,682 `nutribullet 600` rows). **A listing missing from one search sweep is therefore not evidence that it was removed.**

The 2026-12-16 sweep missed 123 tracked listings. We opened the page of each one the same day (`scripts/check_not_seen.py`):

| Result | eBay | Poshmark | Amazon | Total |
|---|---|---|---|---|
| Still for sale: counted, tagged "confirmed live by item page" | 101 | 0 | 1 | 102 |
| Page says it sold: marked gone | 10 | 1 | 0 | 11 |
| Page says it ended, no sale shown: marked gone | 4 | 0 | 0 | 4 |
| Page no longer exists (404): marked gone | 2 | 0 | 0 | 2 |
| Page active but out of stock: not counted, not gone | 3 | 0 | 0 | 3 |
| No clear listing page after one retry: not counted, not gone | 1 | 0 | 0 | 1 |

So 102 of the 123 (83%) were still for sale. Differences between daily counts mostly reflect search results and counting rules, so they should not be read as listings removed because of the recall. An ended page does not always say whether the item sold, so "ended" can include sales.

## What we claim

- Allowed: a recalled model is **"still listed"** for sale on a platform, as of a sweep date.
- Not allowed: "illegal", "banned", or any claim that a seller broke the law. The CPSC notice has no stop-sale instruction to sellers. The remedy is a free replacement cup for damaged rims.
- Counts are **listings, not units**. A listing can offer more than one unit, and one unit can be listed twice.
- A listing that is "gone" was not seen in two complete sweeps in a row. On eBay we confirm this with one item-page check that shows it ended or sold. A listing is also marked gone when an item-page check after a missed sweep shows it ended, sold or no longer existing. "Gone" does not mean removed because of the recall.

## Sources

| Source | Used for | Access |
|---|---|---|
| CPSC notice (cpsc.gov, recall 27-122) | hazard, remedy, dates, price, identifiers | read 2026-12-14 |
| Recall site, Full SKU Listing (600-900w-blenderrecall.expertinquiry.com/fullskulisting) | 3 model numbers, 184 SKUs (`config/recall_nutribullet.yaml`) | read in a browser 2026-12-14 (the page needs JavaScript) |
| eBay search + item pages | listings, price, condition, start date, item specifics | ScrapeOps basic requests |
| Poshmark search | listings, price, condition, first published date | ScrapeOps basic requests |
| Craigslist search | listings, price (20 metros) | ScrapeOps basic requests |
| Amazon, Walmart search (+ Amazon item pages for seller type) | light check of top results | ScrapeOps basic requests |

All requests were basic, except two approved Mercari tests with JS rendering (15 credits). No residential proxy, premium or bypass. No logins.

## Queries and coverage

- eBay: `nutribullet 600`, `nutribullet 900`, `nutribullet pro 900`. 240 results per page (`_ipg=240`), newest first (`_sop=10`), no category filter, every page up to 20 per query. eBay shows a rounded total ("1,900+"), so we follow the next link to the end. Before Dec 15 the sweep trusted the total and stopped one page short on `nutribullet 900`.
- Poshmark: the same 3 queries, following the `max_id` cursor to the end (up to 10 pages).
- Amazon, Walmart: `nutribullet 600`, `nutribullet 900`, page 1 only. These are top results, not full coverage. A listing missing there is marked `not_in_top_results`, never `gone`.
- Listings are de-duplicated by (platform, listing ID).

- Craigslist: `nutribullet` and `nutri bullet` in 20 big US metros, first page only. Part of the daily run (40 credits) since Phase 5. If all 40 pages load, a listing not seen once becomes `not_seen_once`, twice `gone` (no page check). No listing dates.

**Not covered:** Mercari (tested 2026-12-15: `render_js_cheap` returned a page with no listings loaded, `render_js` returned 403 Forbidden; stopped), OfferUp, Facebook Marketplace, and other retailers named in the notice (Target, Best Buy, Home Depot, and others).

### Coverage

One search sweep saw 512 of the 614 listings counted (83%); the other 102 were confirmed by opening their listing pages. The counts are a floor, not an exact total. Listings that none of our search words match, and platforms we do not cover, are not counted at all. An earlier capture-recapture estimate from same-day extra searches on 2026-12-15 (`scripts/coverage_estimate.py`) is not used as a coverage figure.

## Labels

Each listing gets one label and a recorded reason (`label_reason`).

| Label | Meaning | In headline? |
|---|---|---|
| whole_unit_600 / whole_unit_900 | a complete recalled 600W / 900W blender | **yes** |
| base_only | motor base without cups or blades, matching a recalled code or wattage | no |
| bundle | a lot of bases/parts, or a lot with no recall code or wattage, or a mixed-brand bundle | no |
| part_or_accessory | cups, blades, gaskets, lids, other parts | no |
| other_model | a non-recalled Nutribullet (700W, 1000W+, Flex, Flip, Go, Juicer, Baby Food, Triple Prep, Pro 1000, SmartSense, NBF-, NB-207...) or another brand, including Ninja | no |
| unclear | Nutribullet with no wattage, series or recall code, or conflicting signals | no |

Order of rules (matcher v6, `core/match.py`). Symbols (®, ™) and unicode variants are removed first:
1. **Brand:** the title must say Nutribullet / NutriBullet / Nutri Bullet ("Magic Bullet" alone is not enough). Any title with "Ninja" is `other_model` (e.g. "Ninja ... Nutri Bullet BL451-30"). On eBay a brand-less title can pass if the item-specifics Brand is Nutribullet.
2. **Codes:** spaces and hyphens are stripped, and codes glued to a word are split off ("BlenderNB-101B", "NB-10 1B" → NB101B).
3. base-only: kept only with a recalled code or 600W/900W. Bases of other models are `other_model`; bases with no code or wattage are `unclear`; "Motor Base Gear", pads and "No Motor Base" are parts. Then hard part cues (replacement, compatible, fits, "for Nutribullet", gaskets, "cups only"...).
4. Soft part words (lid, lids, cup, cups, blade, manual) do **not** override a blender/base word plus a recall code or one wattage. "Nutribullet 600W Blender with Lid and Cups" is a whole unit.
5. Bundles: "bundle"/"lot" with a unit noun plus a recall code or wattage is a whole unit, marked `[bundle_extras]` in the reason. A pure lot of bases or parts stays `bundle`.
6. Named non-recalled lines (Flex, Flip, Go, Juicer, Baby Food, Triple Prep, Pro 1000, SmartSense, NBF-, NB-207) are `other_model`, not `unclear`. Exception: "Blender Juicer 600 Watt" is the 600 under an old marketing name.
7. Recall code (exact or alias), then other-model cues, then 600/900 wording.
8. **Whole-unit gate:** a whole unit must name the unit (blender, extractor, system, set, or "N-piece") in the title, or in eBay's Type / Components Included fields. "Blender cup" and "cup set" do not count. A title that says "only" (except "only few uses" and similar) is never a whole unit. **Exception (v5):** a title that names only the series ("Nutribullet Pro 900", "Pro® 900", "Nutribullet 600", "900 series") and has no accessory word, "base" or "motor" counts, tagged `series_no_noun`. **Bare titles (v6):** a title with no unit noun and no accessory word ("Nutribullet RNB9-0401AW Pro") also counts when a boxed-set code (NB9-, NBR-, also with an R- prefix) or a 600W/900W wattage backs it **and** the listing page was checked (`PageChecked` in the stored item details), tagged `code_no_noun`. Without a page check it stays `unclear`. NB-101 and NB-201 do not qualify, because they are printed on the base and the listing may be a base alone.
9. Conflicting codes in eBay item specifics: if the wattage agrees with one recalled series, the whole unit is kept and `match_basis` gets `+spec_conflict`.
   **Accessory override (v5):** a cup, lid, blade, ring, handle, jar or similar word in the title beats the model code, unless the title shows the unit is there: base/motor, set or N pieces, "with" or "+" before the accessory, tested/working, one wattage, or a full retail code (NB9-0901AW). NB-101 and NB-201 do not count as that sign, because they are printed on the base and cup sellers quote them. eBay Type "Replacement ..." always wins. Doubtful titles become `unclear`. "No cups" is `base_only`.
10. Typo codes ("N8-1018") are not guessed.
11. **Title conflicts:** if the title wattage and the code disagree (e.g. "Pro 900W" + NBR-0801, a 600 code), the label is `unclear` and the reason says why.

On eBay, item specifics (MPN, Model, Power, Components Included) refine `unclear` and whole-unit labels. They never override a part, base, bundle or other-model label, because part listings often name the compatible model. One exception (v6): "food processor" in the title gives way to an exact recall code in MPN or Model. A wattage read from the listing description is stored as `Power` with a `source` note. If the title says "base only" but the description's contents list (stored as `Includes`) names the base plus cups or blades, the contents list wins. "Nutribullet Pro" without a wattage stays `unclear`, since a 1000W Pro exists.

### Code aliases (`match_basis` column)

- **Exact recall code** (`sku_title`, `sku_item_specifics`): one of the 184 SKUs or 3 model numbers, after normalising.
- **Recall-list base alias** (`alias_recall_list`): a listed base code with an unlisted suffix (NBR-1201M → NBR-1201 → 600W), NB-101S/NB-201S, and R-prefixed refurbished codes (RNB9-, RNBR-). The 184-SKU list itself is the alias table: every NBR- code is 600W, every NB9- code is 900W.
- **Observed alias** (`alias_observed`, NOT CONFIRMED): retail/box codes that are not on the recall list but appear in our listings with one wattage. NB-WL088 → 600W (26 of 30 listings with a wattage cue say 600W) and NB-BX001 → 600W (12 of 12). The table and its evidence are in `config/aliases_nutribullet.yaml` (rebuild: `python scripts/build_aliases.py`, rule: ≥ 8 listings, ≥ 80% agreement).
- An alias plus a different wattage in the title is `unclear`.

## Tiers (whole units only)

- **Tier A:** a recall SKU or model code (e.g. NBR-0601WM, NB9-1301AW, NB-101, NB101B, NB-201) appears in the title or item specifics.
- **Tier B:** an alias code (any kind above) or 600W/900W wording only. NB-101S, NB-201S, RNB9-, RNBR- and observed retail codes stay in Tier B until the recall site confirms them.
- **Unconfirmed alias** (sub-bucket of Tier B): matched through NB-WL088 or NB-BX001 with no recall code (some also say 600W). Shown apart and left out of the Tier A and Tier B counts. In the Phase 5 photos, NB-WL codes are printed beside the warning text on the base, and NB-WL007A-02 was on a 900 Series base, so they may be label part numbers, not models (not confirmed).

## Dates

- eBay: dates are **listing start dates** (item-page `startDate`). 631 of 631 pages fetched in Phase 2 had one. Whether eBay resets the start date when a seller relists an item is **not confirmed**, so "listed after Dec 10" may include relists of older listings. Every eBay whole unit now has a date.
- Poshmark: `first_published_at` from the search page data.
- Craigslist, Amazon, Walmart: no listing date, so these are shown as "unknown".
- Listed after recall = start date on or after 2026-12-10 (UTC).

## Re-runs (`python scripts/rerun.py full | new-only | daily`)

- full: all sweeps. On eBay and Poshmark, if a sweep is complete, a listing not seen once becomes `not_seen_once`, and twice becomes `gone`. On eBay, a two-times-missing listing gets one item-page check, which records `ended`, `sold`, or `active_not_in_search` (kept live).
- new-only: newest first. It stops at the first page with no new listing IDs. It does not change statuses.
- daily: the same as full, including status updates (before Dec 15 a daily run would have skipped them), at most once per calendar day (`--force` to repeat), with a **daily credit limit of 150** (includes Craigslist) enforced in code. Not scheduled yet.
- `scripts/complete_sweep.py` finishes a daily run whose eBay pages failed. `--hold-gone` records a second miss but keeps the listing at `not_seen_once`.
- `scripts/check_not_seen.py` opens the page of each listing the latest sweep missed, one credit each, and retries failed pages once. "Live" needs an active status, in-stock data and a buy, cart, offer or bid button. A page that fails to load or is out of stock never changes a status.
- All modes: new eBay whole-unit and unclear listings without an item page get one item-page check (date + specifics). New Amazon whole units get one check for seller type.
- Limits in code: project cap `SCRAPEOPS_CREDIT_CAP` (from `.env`) across all phases; Phase 4 5000; Mercari 600; full/new-only count against the Phase 3 limit (150); daily runs against their own day (150). `check_not_seen.py` has its own limit for the day (450, including that day's sweep).

## Privacy

No seller names or IDs are stored. For Amazon and Walmart we store **seller type** only. It is `third_party` unless the page explicitly says it is sold by Amazon or Walmart. None found so far is "retailer sold" (all 9 live whole units rechecked 2026-12-15 from stored pages, the 6 Walmart ones also on the live page). Counts of Amazon + Walmart whole units differ by status: on Dec 14 there were 8 in total, but only 7 were live (1 Amazon listing had dropped out of the top results). The dashboard tiles and charts use the headline rule (see Current counts). For Poshmark descriptions we keep only codes and wattages, not the text. Raw pages are kept locally in `data/raw/` (gitignored) for audit. They contain seller names as the sites show them, and they are not exported.

## Credit use (ScrapeOps)

| Phase | Credits | Notes |
|---|---|---|
| 0 probe | 7 | 7 basic search pages |
| 1 build + first sweep | 53 | includes 4 dropped downloads that were billed and retried |
| 2 dates, re-run tests | 718 | 661 eBay item pages; full re-run 47; new-only 10 |
| 3 matcher fixes, 1 Amazon check | 1 | Amazon B017DFJXXY: Brand NutriBullet, model RNBR-0801, 600 W, reconditioned |
| 4 item pages | 88 | 80 eBay, 8 Poshmark |
| 4 coverage test | 78 | 25 search pages, 53 eBay item pages |
| 4 Craigslist | 40 | 20 metros x 2 queries |
| 4 Mercari | 15 | 1 x 5 (`render_js_cheap`), 1 x 10 (`render_js`) |
| 4 daily run | 49 | 41 search pages, 8 item pages |
| 2026-12-16 daily sweep | 84 | includes retried pages |
| 2026-12-16 item pages of missed listings | 124 | 123 listings, 5 retried; 4 failed first tries were not billed |
| **Total** | **1,257** | Phase 4: 270 |

Costs per run: full re-run ≈ 47 credits (≈ 40 search pages, plus item checks for new listings). New-only ≈ 10 credits. Dropped downloads are billed, so big eBay pages run at most 5 in parallel.

## Known limits

- Labels are rules on titles and item specifics.
- 22 rows spot-checked by a human; 21 agreed with the AI page review. Most rows were chosen because they were hard, and 19 labels were confirmed from pasted text rather than labelled independently, so this is not the accuracy of all listings.
- The last rule fixes came after the human spot check and added 9 listings before the 2026-12-16 run; 1 of those 9 (eBay 276128076513) is held out of the counts because its page does not show what is included.
- NB9-0901S (eBay 358120589675) is counted from its exact recall code and a countertop-blender description, with no parts list; NBR1401 (eBay 276128076513) and spot-check row 59 (eBay 177163492577) are not counted.
- Spot-check details (`data/spotcheck_replies.csv`, `data/spotcheck_result.json`): 25 rows were drawn. The one disagreement is row 36 (the AI said 600W; the user found no wattage). Three rows are left out: 54 and 74 (the AI could not open the Amazon pages) and 59 (not settled).
- Claude reviewed 300 listings from stored data under the previous rules (whole-unit precision about 96%). This is a self-review, not a human or independent check, and the v4 rules were then fixed using it, so it cannot be used to score v4.
- Claude also filled the 145-row v3 sample from stored data, with the rule labels hidden (`data/handcheck_v3_claude.csv`, score in `data/handcheck_v3_claude_result.json`). It did not look at photos. Still a self-review: it never removes the "provisional" marks.
- **Phase 5 AI page review** (2026-12-15): Claude opened the 145 sample listings in Chrome and looked at the photos, specifics and descriptions (`data/handcheck_v3_ai_pages.csv`). 142 pages were readable; Amazon (3) was blocked. 19 rows are `cannot_tell`: the 3 blocked ones and 16 whole blenders with no wattage on the page. Of the v4 whole-unit labels it could judge, 57 of 60 were right; the 3 wrong ones are fixed in v5. v5 scores 59 of 59 on the same rows, but it was tuned on some of them, so that is not an independent score. v5 missed seven whole 600/900 units in the sample. v6 (2026-12-16) fixes six (14, 21, 30, 43, 124, 144) and was tuned on them. Row 36 stays `unclear`: the user also found a whole blender but no wattage and only the typo code. These are unweighted sample counts.
- The v3 review sample: all rows where matcher and self-review disagree (28), all unresolved `cannot_tell` rows (24), 50 whole-unit and 25 other rows where they agree, and 18 listings found after the first sample. `stratum_weight` corrects for this uneven sampling.
- Observed aliases (NB-WL088, NB-BX001) are inferred from listings, not from the recall site.
- eBay's "results" include loose matches, and many are parts. The headline uses whole units only.
- Three sweep days so far, and search results vary between them (see Current counts). Trends need more full re-runs, with item-page checks of the listings each sweep misses.
- eBay ended/sold markers are confirmed on live pages (10 ended listings on 2026-12-15, 1 of them sold; 14 more on 2026-12-16, 10 of them sold).
- The published folder holds the exports and the frozen snapshot. The working database, credit ledger, raw pages and review files named in this note stay local.
