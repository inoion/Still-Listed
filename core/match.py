"""Title (+ eBay item specifics) -> label for recalled Nutribullet 600/900 listings.

Labels: whole_unit_600, whole_unit_900, base_only, part_or_accessory, bundle, other_model, unclear.
Returns (label, matched_model, reason). Rules are heuristics (NOT CONFIRMED until hand-check).

Reason prefixes carry the evidence basis (see basis_of):
  "recalled SKU/model in title|item specifics (...)"  -> exact code on the CPSC/recall-site list  -> Tier A
  "alias (recall-list base) ..."                       -> listed base code, unlisted suffix        -> Tier B
  "alias (observed, NOT CONFIRMED) ..."                -> retail code seen with one wattage in our data -> Tier B
  "wattage/series ..." / "wattage ... in item specifics" -> 600/900 wording only                    -> Tier B
A " [bundle_extras]" suffix marks a whole unit sold with extra items.
A " [series_no_noun]" suffix marks a title that names only the series ("Nutribullet Pro 900"), with no accessory word.
A " [code_no_noun]" suffix (v6) marks the same for a bare title backed by a code or wattage ("Nutribullet RNB9-0401AW Pro").
Tier B listings with basis alias_observed (NB-WL088, NB-BX001) are reported apart as "unconfirmed alias".
"""
import pathlib, re, unicodedata
import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((ROOT / "config" / "recall_nutribullet.yaml").read_text(encoding="utf-8"))
_ALIAS_FILE = ROOT / "config" / "aliases_nutribullet.yaml"
ALIAS_CFG = yaml.safe_load(_ALIAS_FILE.read_text(encoding="utf-8")) if _ALIAS_FILE.exists() else {}


def _norm_code(s):
    return re.sub(r"[^A-Z0-9]", "", (s or "").upper())


# ---- code tables -------------------------------------------------------------------------------
SKU = {}  # normalised exact code -> (series, spelling on the recall site)
for _series, _skus in CFG["identifiers"]["skus"].items():
    for _s in _skus:
        SKU[_norm_code(_s)] = ("600" if _series.startswith("600") else "900", _s)
for _series, _models in CFG["identifiers"]["model_numbers"].items():
    for _m in _models:
        SKU[_norm_code(_m)] = ("600" if _series.startswith("600") else "900", _m)

_BASE_RE = re.compile(r"^(NBR\d{4}|NB9\d{4}|NBU\d{4}|NB101|NB201)(?!\d)")
_base = {}
for _k, (_s, _) in SKU.items():
    _m = _BASE_RE.match(_k)
    if _m:
        _base.setdefault(_m.group(1), set()).add(_s)
BASE = {k: next(iter(v)) for k, v in _base.items() if len(v) == 1}  # base code -> series (from the 184 list)

OBSERVED = {_norm_code(a["code"]): (str(a["series"]), a["code"])
            for a in (ALIAS_CFG.get("observed_aliases") or [])}

# NB-style code, allowed to be glued to the word before it ("BlenderNB-101B")
CODE_FIND_RE = re.compile(
    r"(?i)(NBR|NB9|NBU|NB)[\s-]{0,2}((?:[A-Z]{1,3}[\s-]?)?\d(?:[0-9A-Z()]|-(?=[0-9A-Z]))*)")
SPLIT_CODE_RE = re.compile(r"(?i)\bNB\s?-?\s?(\d{1,3}) (\d{1,3}[A-Z]?)\b")  # "NB-10 1B"


def lookup_code(raw):
    """-> (kind, series, display). kind: sku | alias_recall | alias_observed | unknown."""
    n = _norm_code(raw)
    parts = re.split(r"-", raw.upper())
    for i in range(len(parts), 0, -1):  # also try with trailing "-xx" chunks removed
        cand = _norm_code("-".join(parts[:i]))
        if cand in SKU:
            return "sku", SKU[cand][0], SKU[cand][1]
    m = _BASE_RE.match(n)
    if m and m.group(1) in BASE:
        return "alias_recall", BASE[m.group(1)], raw.strip()
    for key, (s, disp) in OBSERVED.items():
        if n.startswith(key) and not n[len(key):len(key) + 1].isdigit():
            return "alias_observed", s, disp
    return "unknown", None, raw.strip()


def find_codes(text):
    out = []
    text = text or ""
    for m in CODE_FIND_RE.finditer(text):
        hit = lookup_code(m.group(0))
        i = m.start()
        if hit[0] == "sku" and i > 0 and text[i - 1] == "R" and (i == 1 or not text[i - 2].isalpha()):
            hit = ("alias_recall", hit[1], "R" + m.group(0).strip())  # RNB9-/RNBR- refurb prefix: Tier B (user rule)
        out.append(hit)
    for m in SPLIT_CODE_RE.finditer(text or ""):
        joined = f"NB{m.group(1)}{m.group(2)}"
        hit = lookup_code(joined)
        if hit[0] != "unknown":
            out.append(hit)
    return out


def normalise(text):
    """Symbols and unicode variants out of the way before matching: "Pro\u00ae 900" -> "Pro 900"."""
    t = re.sub("[\u00ae\u2122\u00a9\u2120\u200b-\u200f\ufeff]", "", text or "")
    t = unicodedata.normalize("NFKC", t)
    t = re.sub("[\u2010-\u2015\u2212]", "-", t)
    return re.sub(r"\s+", " ", t).strip()


# ---- wording -------------------------------------------------------------------------------------
NINJA_RE = re.compile(r"(?i)\bninja\b")
BRAND_RE = re.compile(r"(?i)nutri\s?-?bullet")
W600_RE = re.compile(r"(?i)\b600\s?-?\s?(w|watts?)\b|\b600\s?series\b|\bnutribullet\s?600\b")
W900_RE = re.compile(r"(?i)\b900\s?-?\s?(w|watts?)\b|\b900\s?series\b|\bpro\s?900\b|\bnutribullet\s?900\b")
OTHER_W_RE = re.compile(r"(?i)\b(?!(?:600|900)(?!\d))\d{3,4}\s?-?\s?(w|watts?)\b")
# Named non-recalled lines: always other_model unless an exact recalled code is also present
DEF_OTHER_RE = re.compile(
    r"(?i)\b(flex|flip(?![\s-]?top)|juicer|baby food|baby bullet|triple prep|pro\s?1000|smart\s?sense|"
    r"nutri\s?bullet\s?go|go (portable|cordless|blender)|portable blender|NBF[\s-]?\d+[A-Z]*|NB[\s-]?20[4-9]|NB[\s-]?30\d|NB2-S?\d+|NB5-\d+[A-Z]*|NB[JPCG][\s-]?\d+[A-Z]*|"
    r"(?:250|500|700|800|1000|1200|1500|1700)\s?series)\b")
# Generic other-model cues: other_model alone, unclear when 600/900 is also present
OTHER_MODEL_RE = re.compile(
    r"(?i)\b(ultra|turbo|rx|select|balance|pro\s?\+|pro plus|smart touch|immersion|food processor|"
    r"NB30\d{3}|NB50\d+|NBPB\d+|NB10\d{3}|NB20\d{3}|NBY\d+|ZNBF\d+|MBR\d+|MBF\d+)\b|pro\s?\+")
# Hard part cues: the item is FOR a Nutribullet, never one
PART_HARD_RE = re.compile(
    r"(?i)\breplacement\b|\bcompatible\b|\bfits\b|\bfit (for )?(the |all )?(nutri|nb|600|900)|"
    r"\bfor (the )?(nutri\s?-?bullet|nb-?\d|600w?|900w?|magic bullet)|"
    r"\bfor parts\b|\brepuestos?\b|\bcuchillas?\b|\bparts only\b|\bspare\b|\bgaskets?\b|\bseals?\b|\bbushings?\b|\bshock pads?\b|"
    r"\bsealing rings?\b|\bgears?\b|\bcups? only\b|\bblades? only\b|\blids? only\b|\bnot working\b|"
    r"\btamper\b|\bplunger\b|\b(travel |storage )?bag\b|\bcase\b|\bdecals?\b|\bstickers?\b|"
    r"\bholder\b|\brack\b|\borganizer\b|\bcover only\b|"
    r"(?<!safe )(?<!safe-)(?<!all )(?<!with )\bparts\b(?!\s+included)|\b\d+\s?-?(pack|pk)\b(?!.*\bblenders\b)")
# Soft part cues: a lid/cup/blade word; overridden by a blender/base word plus recalled code or wattage
PART_SOFT_RE = re.compile(
    r"(?i)\blids?\b(?! included)|\bto-go lid|\bblade (assembly|base)\b|\bextractor blades?\b|\bcross blades?\b|"
    r"\bemulsifying blades?\b|\bblender (cups?|blades?|jars?|pitcher|parts?|lids?)\b|"
    r"\brecipe book\b|\bmanual\b|\bcookbook\b")
PART_WORD_RE = re.compile(r"(?i)\b(cups?|blades?|mugs?|tumblers?|cup set|pitcher|jar)\b")
WHOLE_CUE_RE = re.compile(
    r"(?i)\b(blender|blenders|system|nutrient extractor|nutrition extractor|personal blender|"
    r"\d+\s?-?\s?(pc|pcs|piece|pieces)|set|complete|with (base|motor)|motor base (and|w/|with)|base\s?(&|and|\+|w/)\s?cups?)\b")
BLENDER_BASE_RE = re.compile(r"(?i)\b(blenders?|base|motor|(nutrient|nutrition) extractor)\b")
BASE_ONLY_RE = re.compile(
    r"(?i)\b(motor |power )?base only\b|\bonly (the )?(motor )?base\b|\bbase motor (only|part)\b|"
    r"\bmotor only\b|\b(blender )?unit only\b|"
    r"\bmotor base\b(?!.*\b(cups?|blades?|set|pieces?|pcs?|with|w/|&|and|\+|accessor(y|ies)|extractor)\b)")
NO_BASE_RE = re.compile(r"(?i)\b(no|without|not included:?) (the )?(motor |power )?base\b")
BASE_PART_RE = re.compile(r"(?i)\b(motor )?base (drive )?(gears?|couplings?|pads?|shock pads?|bushings?|seals?|feet)\b|\bdrive gear\b|\brubber pads?\b")
# "only" that says the item is incomplete; "only few uses" / "used only once" are fine
ONLY_RE = re.compile(r"(?i)(?<!used )\bonly\b(?! (a )?(one left|few|used|once|twice|tested|opened|\d+ (times?|uses?)))")
# A whole unit must name the unit itself. "blender cup", "extractor blade" and "cup set" do not.
_PW = r"(?:cups?|blades?|jars?|lids?|pitchers?|parts?|rings?|gaskets?|accessor(?:y|ies)|attachments?)"
UNIT_RE = re.compile(r"(?i)\b(blenders?|extractors?|systems?)\b(?!\s+" + _PW + r"\b)|(?<!cup )(?<!blade )(?<!lid )\bsets?\b(?! of)|"
                     r"\b\d+\s?-?\s?(pc|pcs|pieces?|piezas)\b")  # "13 Pcs" = a 13-piece set
PART_TYPE_RE = re.compile(r"(?i)replacement|\b(cups?|lids?|blades?|rings?|gaskets?|jars?|pitcher|parts?|accessor(y|ies))\b")
BUNDLE_RE = re.compile(
    r"(?i)\b(lot of|lot\b|bundle|\d\s?x\s(nutri)?bullet|set of \d (blender|nutribullet)|"
    r"(2|two|3|three) (nutri\s?bullets|blenders))")
MIXED_BUNDLE_RE = re.compile(r"(?i)\b(and|&|\+) (ninja|vitamix|instant pot|air fryer|juicer|toaster|keurig)\b")


def _title_watts(t):
    return {w for w, rx in (("600", W600_RE), ("900", W900_RE)) if rx.search(t)}


def _evidence(t):
    codes = find_codes(t)
    exact = {(c[1], c[2]) for c in codes if c[0] == "sku"}
    alias = {(c[1], c[2], c[0]) for c in codes if c[0].startswith("alias")}
    unknown = [c[2] for c in codes if c[0] == "unknown" and len(_norm_code(c[2])) >= 5]
    return exact, alias, unknown, _title_watts(t)


def _conflict(series, watts):
    """Title names only the other series' wattage."""
    return len(watts) == 1 and series not in watts


GLUE_RE = re.compile(r"(?<=[a-z])(?=NB[R9U]?[\s-]{0,2}[A-Z]{0,3}\d)")  # "BlenderNB-101B" -> "Blender NB-101B"


def _label_title_raw(title, condition=None, brand_hint=False):
    t = GLUE_RE.sub(" ", normalise(title))
    if NINJA_RE.search(t):
        return "other_model", None, "Ninja in title (not a Nutribullet)"
    if not BRAND_RE.search(t) and not brand_hint:
        return "other_model", None, "no Nutribullet brand word in title"

    exact, alias, unknown, watts = _evidence(t)
    ex_series = {s for s, _ in exact}
    al_series = {s for s, _, _ in alias}
    ex_txt = ",".join(sorted(d for _, d in exact))
    evidence = bool(exact or alias or watts)
    flags = []

    if NO_BASE_RE.search(t) and not DEF_OTHER_RE.search(t):
        return "part_or_accessory", ex_txt or None, f"part cue '{NO_BASE_RE.search(t).group(0).strip()}'"
    if BASE_PART_RE.search(t):
        return "part_or_accessory", ex_txt or None, f"part cue '{BASE_PART_RE.search(t).group(0).strip()}'"
    bo = BASE_ONLY_RE.search(t)
    if bo:
        cue = f"base-only cue '{bo.group(0).strip()}'"
        series = ex_series | al_series
        non = DEF_OTHER_RE.search(t) or OTHER_W_RE.search(t) or OTHER_MODEL_RE.search(t)
        if len(series) == 1 or (not series and len(watts) == 1):
            w = next(iter(series or watts))
            return "base_only", ex_txt or f"{w}W", f"{cue}, recalled series {w}"
        if non:
            return "other_model", None, f"{cue} of non-recalled model '{non.group(0).strip()}'"
        return "unclear", None, f"{cue} with no recalled code or wattage"

    hard = PART_HARD_RE.search(t) or re.search(r"(?i)\bpart\b", t) or str(condition or "").lower().startswith(("for parts", "parts only"))
    if hard:
        return "part_or_accessory", ex_txt or None, (f"part cue '{hard.group(0).strip()}'" if hasattr(hard, "group")
                                                     else "condition says for parts")
    only = ONLY_RE.search(t)
    if only and (PART_WORD_RE.search(t) or re.search(r"(?i)accessor(y|ies)|\blids?\b", t)):
        return "part_or_accessory", ex_txt or None, "part cue 'only' with accessory words"
    override = bool(BLENDER_BASE_RE.search(t)) and (len(ex_series | al_series) == 1 or
                                                     (not (ex_series | al_series) and len(watts) == 1))
    soft = PART_SOFT_RE.search(t)
    if soft and not override:
        return "part_or_accessory", ex_txt or None, f"part cue '{soft.group(0).strip()}'"
    if PART_WORD_RE.search(t) and not WHOLE_CUE_RE.search(t) and not override:
        return "part_or_accessory", ex_txt or None, f"accessory word '{PART_WORD_RE.search(t).group(0)}' with no whole-unit cue"

    if MIXED_BUNDLE_RE.search(t):
        return "bundle", ex_txt or None, f"mixed-brand bundle ('{MIXED_BUNDLE_RE.search(t).group(0).strip()}')"
    b = BUNDLE_RE.search(t)
    if b:
        if UNIT_RE.search(t) and evidence:
            flags.append("bundle_extras")
        else:
            return "bundle", ex_txt or None, f"bundle cue '{b.group(0).strip()}' without unit noun plus code/wattage"
    sfx = "".join(f" [{f}]" for f in flags)

    d = DEF_OTHER_RE.search(t)
    if d and d.group(0).lower() == "juicer" and (exact or alias or watts or re.search(r"(?i)\bblender", t)):
        d = None  # "Nutrition Extractor Blender Juicer 600 Watt" = the 600 under an old marketing name
    if d and not exact:
        return "other_model", None, f"non-recalled line '{d.group(0).strip()}'"
    ow = OTHER_W_RE.search(t)

    if exact:
        if len(ex_series) > 1:
            return "unclear", ex_txt, "SKUs from both 600 and 900 series"
        s = next(iter(ex_series))
        if d:
            return "unclear", ex_txt, f"recalled code {ex_txt} plus non-recalled line '{d.group(0).strip()}'"
        if _conflict(s, watts):
            return "unclear", ex_txt, f"title says {next(iter(watts))}W but code {ex_txt} is {s} series"
        if ow:
            return "unclear", ex_txt, f"recalled code {ex_txt} plus other wattage '{ow.group(0)}'"
        return f"whole_unit_{s}", ex_txt, f"recalled SKU/model in title ({ex_txt}){sfx}"
    if alias:
        if len(al_series) > 1:
            return "unclear", None, "alias codes from both series"
        s = next(iter(al_series))
        disp = ",".join(sorted({a[1] for a in alias}))
        kinds = {a[2] for a in alias}
        if _conflict(s, watts):
            return "unclear", None, f"title says {next(iter(watts))}W but alias code {disp} maps to {s}"
        if ow:
            return "unclear", None, f"alias code {disp} plus other wattage '{ow.group(0)}'"
        kind = "recall-list base" if "alias_recall" in kinds else "observed, NOT CONFIRMED"
        return f"whole_unit_{s}", f"{s}W", f"alias ({kind}): {disp} -> {s}W{sfx}"
    om = OTHER_MODEL_RE.search(t)
    if (om or ow) and not watts:
        return "other_model", None, f"non-recalled model cue '{(om or ow).group(0)}'"
    if unknown and not watts:
        return "unclear", None, f"NB-style code not on recall list ({unknown[0]})"
    if om or ow:
        return "unclear", None, f"600/900 plus other-model cue '{(om or ow).group(0)}'"
    if len(watts) == 2:
        return "unclear", None, "mentions both 600 and 900"
    if watts == {"600"}:
        return "whole_unit_600", "600W", f"wattage/series 600 ('{W600_RE.search(t).group(0)}'){sfx}"
    if watts == {"900"}:
        return "whole_unit_900", "900W", f"wattage/series 900 ('{W900_RE.search(t).group(0)}'){sfx}"
    if flags:
        return "bundle", None, f"bundle cue '{b.group(0).strip()}' without wattage or code"
    return "unclear", None, "Nutribullet with no wattage, series or recalled code"


def tier_of(label, reason):
    """A = exact recall SKU/model code (title or item specifics); B = alias or 600W/900W wording only."""
    if not (label or "").startswith("whole_unit"):
        return None
    return "A" if (reason or "").startswith("recalled SKU/model") else "B"


def basis_of(label, reason):
    r = reason or ""
    if not (label or "").startswith("whole_unit"):
        return None
    return _basis(r) + ("+spec_conflict" if "[spec_conflict" in r else "") + ("+series_no_noun" if "[series_no_noun]" in r else "") + ("+code_no_noun" if "[code_no_noun]" in r else "")


def _basis(r):
    if r.startswith("recalled SKU/model in title"):
        return "sku_title"
    if r.startswith("recalled SKU/model in item specifics"):
        return "sku_item_specifics"
    if r.startswith("alias (recall-list base)"):
        return "alias_recall_list"
    if r.startswith("alias (observed"):
        return "alias_observed"
    if "item specifics" in r or "listing description" in r:
        return "wattage_item_specifics"
    return "wattage_title"


SPEC_W_RE = re.compile(r"(?i)\b(\d{3,4})\s?-?\s?(w|watts?)\b")


def _label_specifics_raw(title, condition, specifics, current):
    """Refine a title label with eBay item specifics. Returns (label, model, reason).
    Changes only unclear / whole_unit_* labels, plus brand-less titles whose Brand specific is Nutribullet."""
    lab, model, why = current
    if not specifics:
        return current
    brand = str(specifics.get("Brand", ""))
    if NINJA_RE.search(brand):
        return ("other_model", None, "item specifics: Brand is Ninja") if lab.startswith(("whole_unit", "unclear")) else current
    if why == "no Nutribullet brand word in title" and BRAND_RE.search(brand):
        current = _label_title_raw(title, condition, brand_hint=True)
        current = (current[0], current[1], current[2] + " (brand from item specifics)")
        lab, model, why = current
    if lab == "other_model" and why.lower() == "non-recalled model cue 'food processor'" and any(
            c[0] == "sku" for c in find_codes(f"{specifics.get('MPN', '')} {specifics.get('Model', '')}")):
        # v6: sellers use "food processor" loosely; an exact recall code in MPN/Model outranks it
        lab, model, why = current = ("unclear", None, "generic 'food processor' wording")
    if lab not in ("unclear", "whole_unit_600", "whole_unit_900") or why.startswith("base-only"):
        return current
    sfx = " [bundle_extras]" if "[bundle_extras]" in (why or "") else ""
    src = "item specifics"
    spec_txt = " ".join(str(specifics.get(k, "")) for k in ("MPN", "Model", "Series", "Product Line"))
    codes = find_codes(spec_txt)
    exact = {(c[1], c[2]) for c in codes if c[0] == "sku"}
    alias = {(c[1], c[2], c[0]) for c in codes if c[0].startswith("alias")}
    watts_spec = {m.group(1) for m in SPEC_W_RE.finditer(
        " ".join(str(specifics.get(k, "")) for k in ("Wattage", "Power", "Model", "Series", "Product Line")))}
    title = normalise(title)
    title_w = _title_watts(title)
    comps = (specifics.get("Components Included") or "").lower()
    other = DEF_OTHER_RE.search(spec_txt) or OTHER_MODEL_RE.search(spec_txt)

    if lab == "unclear" and comps and not re.search(r"blender|base|motor", comps) and re.search(r"cup|blade|lid|jar", comps):
        return "part_or_accessory", None, f"{src}: Components Included='{comps[:30]}'"
    ptype = str(specifics.get("Type", ""))
    if PART_TYPE_RE.search(ptype) and not re.search(r"(?i)blender|maker|mixer|processor", ptype) and not re.search(r"blender|base|motor", comps):
        return "part_or_accessory", None, f"{src}: Type='{ptype[:40]}'"
    # Codes that disagree (with each other, or with the title): keep the series the wattage supports.
    code_series = {f[0] for f in exact | alias}
    title_codes = {c[1] for c in find_codes(title) if c[1]}
    watts_all = title_w | watts_spec
    if len(watts_all) == 1 and watts_all <= {"600", "900"} and not other and len(code_series | title_codes) > 1 \
            and len(title_codes) <= 1:
        w = next(iter(watts_all))
        if not (title_codes and w not in title_codes):
            note = f" [spec_conflict: {','.join(sorted({f[1] for f in exact | alias}))}]"
            if lab == f"whole_unit_{w}":
                return lab, model, why + note
            if lab == "unclear" and not why.startswith(("recalled code", "alias code", "base-only")):
                return f"whole_unit_{w}", f"{w}W", f"wattage/series {w} (title or {src}){sfx}{note}"
    for found, kind in ((exact, "sku"), (alias, "alias")):
        series = {f[0] for f in found}
        if not series:
            continue
        txt = ",".join(sorted({f[1] for f in found}))
        if len(series) > 1:
            return "unclear", None, f"{src}: codes from both series ({txt})"
        s = next(iter(series))
        if _conflict(s, title_w):
            return "unclear", txt, f"title says {next(iter(title_w))}W but {src} code {txt} is {s} series"
        if lab not in ("unclear", f"whole_unit_{s}"):
            return "unclear", txt, f"title says {lab}, {src} say {s} series ({txt})"
        if kind == "sku":
            return f"whole_unit_{s}", txt, f"recalled SKU/model in {src} ({txt}){sfx}"
        if why.startswith(("recalled SKU/model", "alias")):
            return current
        akind = "recall-list base" if any(a[2] == "alias_recall" for a in alias) else "observed, NOT CONFIRMED"
        return f"whole_unit_{s}", f"{s}W", f"alias ({akind}) in {src}: {txt} -> {s}W{sfx}"
    bad_w = {w for w in watts_spec if w not in ("600", "900")}
    if other or bad_w:
        cue = other.group(0) if other else f"{sorted(bad_w)[0]}W"
        if lab == "unclear":
            return "other_model", None, f"{src}: non-recalled model cue '{cue}'"
        return "unclear", None, f"title says {lab}, {src} show '{cue}'"
    if lab == "unclear" and watts_spec in ({"600"}, {"900"}) and not why.startswith(("title says", "recalled code", "alias code")):
        w = next(iter(watts_spec))
        where = "listing description" if "description" in str(specifics.get("source", "")) else src
        return f"whole_unit_{w}", f"{w}W", f"wattage {w}W in {where}{sfx}"
    if lab == "unclear":
        unk = [c[2] for c in codes if c[0] == "unknown"]
        if unk and why.startswith("Nutribullet with no"):
            return "unclear", None, f"{src}: NB-style code not on recall list ({unk[0]})"
    return current



# ---- v5: accessory words and noun-less series titles ---------------------------------------------
ACC_RE = re.compile(r"(?i)(?<![a-z])(cups?|lids?|blades?|gaskets?|rings?|handles?|pitchers?|mugs?|jars?|tumblers?)\b")
# Accessory wording that blocks a title with no unit noun (user rule, Phase 5)
NO_NOUN_BLOCK_RE = re.compile(r"(?i)(?<![a-z])(cups?|lids?|blades?|gaskets?|rings?|handles?|pitchers?|replacements?|parts?|only|"
                              r"books?|cookbooks?|manuals?|mugs?|jars?|tumblers?|seals?|tampers?|accessor(y|ies)|base|motor)\b")
SERIES_RE = re.compile(r"(?i)\bpro 900\b|\bnutri\s?-?bullet (600|900)\b|\b(600|900) series\b")
NO_CUPS_RE = re.compile(r"(?i)\b(no|without|missing) (the )?cups?\b")
_ACC = r"(?:cups?|lids?|blades?|rings?|handles?|jars?|mugs?|tumblers?|extractors?)"
# Title cues that the unit itself is included
UNIT_CUE_RE = re.compile(r"(?i)\b(base|motor|sets?|complete|system|bundle|lot|\d+\s?-?\s?(pcs?|pieces?)|tested|works|working)\b")
COUNTED_RE = re.compile(r"(?i)\b\d\s?" + _ACC + r"\b.*\b\d\s?(small |large |tall )?" + _ACC + r"\b")
BEFORE_ACC_RE = re.compile(r"(?i)(\bwith\b|\bw\s?/|\bw\b|\+|&|\bplus\b|\bincludes?\b|\bcomes\b)")
RETAIL_SKU_RE = re.compile(r"(?i)NB[R9][\s-]?\d{4}")  # boxed-set code; NB-101/NB-201 are printed on the base, so cup sellers quote them
ACC_HEAD_RE = re.compile(r"(?i)\bblender ((xl|large|small|tall|short|big|handled?|\d+ ?oz\.?) )*" + _ACC + r"$|^\(\d+\).*\bcups?\b")


def _accessory_override(current, title, specifics):
    """An accessory word in the title beats a model code (which may only say what the part fits), unless the
    title itself shows the unit is included. Returns a replacement label or None."""
    lab, model, why = current
    sp = specifics or {}
    typ, comps = str(sp.get("Type", "")), str(sp.get("Components Included", ""))
    m = ACC_RE.search(title)
    if re.search(r"(?i)replacement", typ) and m:
        return "part_or_accessory", model, f"accessory word '{m.group(0)}' and Type='{typ[:30]}'; overrides: {why}"
    if not m:
        return None
    watts = {w.group(1) for w in SPEC_W_RE.finditer(title)}
    has_unit = bool(re.search(r"(?i)blender(?! (cup|jar|lid|blade))|base|motor", comps))
    if UNIT_CUE_RE.search(title) or BEFORE_ACC_RE.search(title[:m.start()]) or RETAIL_SKU_RE.search(title) \
            or len(watts) == 1 or (COUNTED_RE.search(title) and has_unit):
        return None
    if ACC_HEAD_RE.search(title) or (comps and not has_unit):
        return "part_or_accessory", model, f"accessory word '{m.group(0)}' with no sign of the unit; overrides: {why}"
    return "unclear", model, f"accessory word '{m.group(0)}' with no sign of the unit in the title; evidence was: {why}"


# ---- public entry points: raw label + whole-unit gate --------------------------------------------
def _gate(current, title, specifics=None):
    """A whole unit must name the unit (blender, extractor, system, set / N-piece) in the title,
    or in eBay's Type / Components Included fields. Exception: a series title with no accessory word
    ("Nutribullet Pro 900"), tagged series_no_noun, or (v6) a bare title backed by a code or wattage whose page
    was checked, tagged code_no_noun. Neither applies when Components Included lists parts but no unit."""
    lab, model, why = current
    t = GLUE_RE.sub(" ", normalise(title))
    if lab.startswith("whole_unit") and NO_CUPS_RE.search(t) and not re.search(r"(?i)missing", t):
        return "base_only", model, f"base-only cue '{NO_CUPS_RE.search(t).group(0)}'; evidence was: {why}"
    if lab.startswith("whole_unit"):
        over = _accessory_override(current, t, specifics)
        if over:
            return over
    if lab.startswith("whole_unit") and ONLY_RE.search(normalise(title)):
        return "unclear", model, f"title says 'only' (may be incomplete); evidence was: {why}"
    if not lab.startswith("whole_unit") or UNIT_RE.search(GLUE_RE.sub(" ", normalise(title))):
        return current
    sp = specifics or {}
    typ, comps = str(sp.get("Type", "")), str(sp.get("Components Included", ""))
    if UNIT_RE.search(typ) or re.search(r"(?i)\bblender\b(?! (cup|jar|lid|blade))|\bmotor base\b", comps):
        return lab, model, why + " [unit noun from item specifics]"
    if SERIES_RE.search(t) and not NO_NOUN_BLOCK_RE.search(t):
        return lab, model, why + " [series_no_noun]"
    # NB-101/NB-201 are printed on the base, so a bare title with one of them may be a base alone
    on_base = re.search(r"(?i)NB[\s-]?[12]01", f"{t} {sp.get('MPN', '')} {sp.get('Model', '')}")
    # and any other bare title counts only after someone has opened the page (specifics "PageChecked")
    checked = str(sp.get("PageChecked", "")).startswith("whole unit")
    if checked and not on_base and not NO_NOUN_BLOCK_RE.search(t) and (not comps or re.search(r"(?i)blender|base|motor", comps)):
        return lab, model, why + " [code_no_noun]"
    return "unclear", model, f"no unit noun (blender, extractor, system, set); evidence was: {why}"


def label_title(title, condition=None, brand_hint=False):
    return _gate(_label_title_raw(title, condition, brand_hint), title)


def label_with_specifics(title, condition, specifics, current=None):
    """Title + item specifics, always recomputed from the title (so `current` is not needed)."""
    inc = str((specifics or {}).get("Includes", ""))  # contents list read from the listing description
    if re.search(r"(?i)\bbase\b", inc) and re.search(r"(?i)\b(cups?|blades?)\b", inc) and BASE_ONLY_RE.search(title or ""):
        lab, model, why = label_with_specifics(BASE_ONLY_RE.sub(" ", title), condition, {**specifics, "Includes": "", "Components Included": inc})
        return lab, model, why + " [title says base only, description lists cups/blades]"
    raw = _label_title_raw(title, condition)
    if not specifics:
        return _gate(raw, title)
    return _gate(_label_specifics_raw(title, condition, specifics, raw), title, specifics)
