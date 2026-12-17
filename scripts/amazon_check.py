"""Phase 3 step 2: fetch ONE Amazon item page (1 credit, basic request) and report brand/model. No seller name."""
import json, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from core import item
from core.fetch import Fetcher

asin = sys.argv[1]
f = Fetcher(phase="phase3", step="p3_amazon_check", step_cap=1)
r = f.fetch(f"https://www.amazon.com/dp/{asin}", "amazon_item", label=asin)
info = item.amazon_brand_model(r.get("html"))
info.update(asin=asin, status=r.get("target_status"), credits=r.get("credits"),
            seller_type=item.amazon_seller_type(r.get("html")), raw_path=r.get("raw_path"), phase3_spent=f.spent)
print(json.dumps(info, indent=1, ensure_ascii=False))
