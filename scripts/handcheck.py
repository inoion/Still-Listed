"""Hand-check sample and scoring. No requests, no credits.

  python scripts/handcheck.py export [--force]  -> data/handcheck_v3_human.csv (refuses to overwrite filled labels)
  python scripts/handcheck.py score             -> score data/handcheck_v3_human.csv
  python scripts/handcheck.py score <other.csv> -> score another file (data/<stem>_result.json)

Only the v3 human file, fully filled in, writes data/handcheck_result.json. Since Phase 5 the dashboard's provisional
marks are cleared by the recorded human spot-check (data/spotcheck_result.json), not by this script.

Sample (v3), labels from matcher v4, population = listings not marked gone:
  G1  every v2 row where the fixed matcher and the self-review disagree       (taken with certainty)
  G2  every self-review cannot_tell row still unresolved                      (taken with certainty)
  G3  random 50 whole-unit and 25 other v2 rows where both agree
  G4  random 10 whole-unit and 8 other listings first seen after the v2 sample was drawn (v2 could not include them)
Weight = v2 stratum weight x (group size / rows taken), then scaled so that whole Tier A, whole Tier B and the rest
add up to today's listing counts, separately for old and new listings.

true_label values: whole_unit_600, whole_unit_900, base_only, part_or_accessory, bundle, other_model, unclear,
                   cannot_tell (page gone or not enough info; left out of the error rates).
"""
import csv, datetime, json, pathlib, random, sqlite3, sys
from collections import Counter, defaultdict
ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "handcheck_v3_human.csv"
REVIEW = ROOT / "data" / "handcheck_v2_claude.csv"
SEED = 20261217
N_AGREE = {"whole_unit": 50, "rest": 25}
N_NEW = {"whole_unit": 10, "rest": 8}
VALID_TRUE = {"whole_unit_600", "whole_unit_900", "base_only", "part_or_accessory", "bundle", "other_model",
              "unclear", "cannot_tell"}
COLS = ["sample_id", "sample_group", "population", "stratum", "platform", "listing_id", "url", "title", "condition", "price",
        "auto_label", "tier", "match_basis", "matched_model", "label_reason", "status", "stratum_size",
        "rows_in_stratum", "stratum_weight", "true_label", "notes"]


def export(force=False):
    if OUT.exists() and not force:
        filled = [r for r in csv.DictReader(OUT.open(encoding="utf-8-sig")) if r["true_label"].strip()]
        if filled:
            sys.exit(f"{OUT.name} already has {len(filled)} true_label values; use --force to overwrite")
    con = sqlite3.connect(ROOT / "data" / "stilllisted.sqlite")
    cur = {(r[0], r[1]): r for r in con.execute("""SELECT l.platform, l.listing_id, l.url, l.title, l.condition,
        (SELECT price FROM observations o WHERE o.platform=l.platform AND o.listing_id=l.listing_id
         ORDER BY run_id DESC LIMIT 1), l.label, l.tier, l.match_basis, l.matched_model, l.label_reason, l.status, l.first_seen
        FROM listings l WHERE COALESCE(l.status,'live') <> 'gone'""")}
    cut = con.execute("SELECT MAX(finished_at) FROM runs WHERE run_id<=3").fetchone()[0]  # v2 sample drawn after run 3
    rnd = random.Random(SEED)
    pop = lambda r: "whole_unit" if r[6].startswith("whole_unit") else "rest"
    cell = lambda r: ("new" if r[12] > cut else "old") + "|" + (f"whole_{r[7]}" if pop(r) == "whole_unit" else "rest")
    picked, agree, gone = [], defaultdict(list), 0   # picked: (group, row, weight before scaling)
    for v in csv.DictReader(REVIEW.open(encoding="utf-8")):
        r = cur.get((v["platform"], v["listing_id"]))
        if not r:
            gone += 1
            continue
        w, mine = float(v["stratum_weight"]), v["true_label"].strip()
        if mine == "cannot_tell":
            resolved = r[6] != v["auto_label"] and r[6] != "unclear"
            if resolved:
                agree[pop(r)].append((r, w))  # settled by new item data; can still be drawn at random
            else:
                picked.append(("G2", r, w))
        elif mine != r[6]:
            picked.append(("G1", r, w))
        else:
            agree[pop(r)].append((r, w))
    for k, rows in agree.items():
        n = min(N_AGREE[k], len(rows))
        picked += [("G3", r, w * len(rows) / n) for r, w in rnd.sample(sorted(rows, key=lambda x: x[0][:2]), n)]
    for k in N_NEW:
        rows = sorted((r for r in cur.values() if r[12] > cut and pop(r) == k), key=lambda r: r[:2])
        n = min(N_NEW[k], len(rows))
        picked += [("G4", r, len(rows) / n) for r in rnd.sample(rows, n)]
    size, have, taken = Counter(cell(r) for r in cur.values()), Counter(), Counter()
    for _, r, w in picked:
        have[cell(r)] += w
        taken[cell(r)] += 1
    empty = [c for c in size if not taken[c]]
    if empty:  # e.g. no new Tier A row drawn: fold into the matching old cell
        print("note: no sampled row in", empty, "- counted with the same group of old listings")
        for c in empty:
            size["old|" + c.split("|")[1]] += size.pop(c)
    rnd.shuffle(picked)
    with OUT.open("w", newline="", encoding="utf-8-sig") as f:
        w_ = csv.writer(f)
        w_.writerow(COLS)
        for i, (g, r, w) in enumerate(picked, 1):
            c = cell(r)
            w_.writerow([i, g, pop(r), c, *r[:7], r[7] or "", r[8] or "", r[9] or "", r[10], r[11], size[c], taken[c],
                         round(w * size[c] / have[c], 3), "", ""])
    print(f"wrote {len(picked)} rows to {OUT.relative_to(ROOT)}; groups {dict(Counter(p[0] for p in picked))}; "
          f"v2 rows skipped because gone: {gone}; population {sum(size.values())}; cells {dict(size)}")


def score(path=None):
    path = pathlib.Path(path) if path else OUT
    all_rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    rows = [r for r in all_rows if r["true_label"].strip()]
    if not rows:
        sys.exit(f"no true_label filled in yet in {path.name}")
    bad = sorted({r["true_label"].strip() for r in rows} - VALID_TRUE)
    if bad:
        sys.exit(f"unknown true_label values: {bad}. Allowed: {sorted(VALID_TRUE)}")
    skipped = [r for r in rows if r["true_label"].strip() == "cannot_tell"]
    rows = [r for r in rows if r["true_label"].strip() != "cannot_tell"]
    wt = lambda r: float(r["stratum_weight"])
    hl = lambda l: l.startswith("whole_unit")
    wrong = [r for r in rows if r["true_label"].strip() != r["auto_label"]]
    werr = sum(map(wt, wrong)) / sum(map(wt, rows))
    res = {"file": path.name, "scored_at": datetime.datetime.now().isoformat(timespec="minutes"),
           "filled": len(rows) + len(skipped), "of_rows": len(all_rows), "cannot_tell": len(skipped),
           "checked": len(rows), "raw_error": round(len(wrong) / len(rows), 4), "weighted_error": round(werr, 4)}
    print(f"{path.name}: filled {res['filled']}/{len(all_rows)} (cannot_tell {len(skipped)}); "
          f"raw label error {res['raw_error']:.1%}; weighted {werr:.1%}")

    auto_whole = [r for r in rows if hl(r["auto_label"])]
    if auto_whole:
        ok = lambda r: hl(r["true_label"])
        exact = lambda r: r["true_label"].strip() == r["auto_label"]
        prec = sum(wt(r) for r in auto_whole if ok(r)) / sum(map(wt, auto_whole))
        res.update(whole_checked=len(auto_whole), whole_precision_weighted=round(prec, 4),
                   whole_series_correct_weighted=round(sum(wt(r) for r in auto_whole if exact(r)) / sum(map(wt, auto_whole)), 4),
                   false_whole_unit=sum(not ok(r) for r in auto_whole))
        print(f"whole units: checked {len(auto_whole)}; weighted precision {prec:.1%} "
              f"(right series {res['whole_series_correct_weighted']:.1%}); false whole units {res['false_whole_unit']}")
        for tier in ("A", "B"):
            sub = [r for r in auto_whole if r.get("tier") == tier]
            if sub:
                p = sum(wt(r) for r in sub if ok(r)) / sum(map(wt, sub))
                res[f"tier_{tier}_checked"], res[f"tier_{tier}_precision_weighted"] = len(sub), round(p, 4)
                print(f"  Tier {tier}: checked {len(sub)}; weighted precision {p:.1%}")
        res["est_true_whole_in_auto_whole"] = round(sum(wt(r) for r in auto_whole if ok(r)), 1)
    rest = [r for r in rows if not hl(r["auto_label"])]
    if rest:
        missed = [r for r in rest if hl(r["true_label"])]
        res.update(rest_checked=len(rest), missed_whole_unit=len(missed),
                   est_missed_whole_in_rest=round(sum(map(wt, missed)), 1))
        print(f"rest: checked {len(rest)}; missed whole units {len(missed)} "
              f"(weighted estimate in population: {res['est_missed_whole_in_rest']})")
    if "est_true_whole_in_auto_whole" in res and "est_missed_whole_in_rest" in res:
        res["est_true_whole_total"] = round(res["est_true_whole_in_auto_whole"] + res["est_missed_whole_in_rest"], 1)
        print(f"estimated true whole units (population): {res['est_true_whole_total']} "
              f"(only meaningful when all rows are filled)")
    conf = Counter((r["auto_label"], r["true_label"].strip()) for r in wrong).most_common(8)
    res["top_confusions"] = [f"{a} -> {b}: {n}" for (a, b), n in conf]
    print("top confusions (auto -> true):", "; ".join(res["top_confusions"]) or "none")
    human = path.resolve() == OUT.resolve() and not any("claude" in (r["notes"] or "").lower() for r in all_rows)
    full = res["filled"] == len(all_rows)
    rp = ROOT / "data" / ("handcheck_result.json" if human and full else f"{path.stem}_result.json")
    if human and not full:
        print(f"{len(all_rows) - res['filled']} rows still blank: no final score until every row is filled")
    rp.write_text(json.dumps(res, indent=1), encoding="utf-8")
    print(f"wrote {rp.relative_to(ROOT)}")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["score"]:
        score(args[1] if len(args) > 1 else None)
    elif args[:1] == ["export"]:
        export(force="--force" in args)
    else:
        sys.exit(__doc__)
