"""ScrapeOps fetch layer: basic requests, credit ledger, hard cap, raw storage.

Paid options are refused here. Single exception, approved by the user for Phase 4: JS rendering on Mercari,
max 600 credits in total (PAID_OK).
The API key is never written to disk or printed.
"""
import datetime, hashlib, html as _html, json, os, pathlib, threading, time
import urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
LEDGER = ROOT / "data" / "credits_ledger.jsonl"
ENDPOINT = "https://proxy.scrapeops.io/v1/"
PHASE_CAPS = {"phase1": 1000, "phase2": 900, "phase3": 150, "daily": 2000, "phase4": 5000}  # user instructions in chat; .env value is used only if lower
DEFAULT_PHASE_CAP = 900
PRE_LEDGER_CREDITS = 7  # Phase 0 probes, logged in data/raw/probe/probe_log.json (before the ledger existed)
PAID_OK = {"render_js_cheap": 5, "render_js": 10}  # documented credits per request; Mercari only
MERCARI_PAID_CAP = 600
FORBIDDEN = {"render_js", "render_js_cheap", "residential", "premium", "bypass", "mobile",
             "llm_extract", "auto_extract", "js_scenario", "screenshot",
             "wait", "wait_for", "scroll"}  # docs: wait/wait_for/scroll switch on the 10-credit headless browser


class CapReached(Exception):
    pass


def load_env():
    f = ROOT / ".env"
    if f.exists():
        for line in f.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    if not os.environ.get("SCRAPEOPS_API_KEY"):
        raise SystemExit("SCRAPEOPS_API_KEY not set")
    cap = os.environ.get("SCRAPEOPS_CREDIT_CAP")
    if not cap:
        raise SystemExit("SCRAPEOPS_CREDIT_CAP not set: refusing to spend credits")
    conc = os.environ.get("SCRAPEOPS_CONCURRENCY") or os.environ.get("CONCURRENCY") or "1"
    return int(cap), int(conc)


class Fetcher:
    def __init__(self, phase="phase1", step=None, step_cap=None):
        env_cap, self.concurrency = load_env()
        self.cap = min(env_cap, PHASE_CAPS.get(phase, DEFAULT_PHASE_CAP))
        self.project_cap = env_cap  # SCRAPEOPS_CREDIT_CAP = project total across all phases
        self.phase, self.step, self.step_cap = phase, step, step_cap
        self.lock = threading.Lock()
        self.inflight = 0
        self.paid_inflight = 0
        self.mercari_spent = self._ledger_sum(platform="mercari")
        self.warned = False
        self.spent = self._ledger_sum(phase=phase)
        self.project_spent = self._ledger_sum() + PRE_LEDGER_CREDITS
        self.step_spent = self._ledger_sum(phase=phase, step=step) if step else 0

    @staticmethod
    def _ledger_sum(**match):
        tot = 0
        if LEDGER.exists():
            for line in LEDGER.read_text(encoding="utf-8").splitlines():
                r = json.loads(line)
                if all(r.get(k) == v for k, v in match.items()):
                    tot += r.get("credits") or 0
        return tot

    def _reserve(self, est=1, paid=False):
        with self.lock:
            if paid and self.mercari_spent + self.paid_inflight + est > MERCARI_PAID_CAP:
                raise CapReached(f"Mercari paid cap {MERCARI_PAID_CAP} reached (spent {self.mercari_spent})")
            if self.project_spent + self.inflight + est > self.project_cap:
                raise CapReached(f"project cap {self.project_cap} reached (spent {self.project_spent})")
            if self.spent + self.inflight + est > self.cap:
                raise CapReached(f"cap {self.cap} reached (spent {self.spent})")
            if self.step_cap is not None and self.step_spent + self.inflight + est > self.step_cap:
                raise CapReached(f"step cap {self.step_cap} reached (spent {self.step_spent})")
            self.inflight += est
            self.paid_inflight += est if paid else 0

    def fetch(self, url, platform, extra=None, label=None):
        """Return dict(html, status, credits, raw_path, ...). Raises CapReached."""
        extra = dict(extra or {})
        bad = FORBIDDEN & set(extra)
        paid = bool(bad)
        if paid and not (platform == "mercari" and self.phase == "phase4" and len(bad & set(PAID_OK)) == 1
                         and bad - set(PAID_OK) <= ({"wait"} if "render_js" in bad else set())
                         and urllib.parse.urlsplit(url).hostname == "www.mercari.com"):
            raise ValueError(f"paid option refused without approval: {bad}")
        est = PAID_OK[next(iter(bad & set(PAID_OK)))] if paid else 1
        self._reserve(est, paid)
        params = {"api_key": os.environ["SCRAPEOPS_API_KEY"], "url": url, "json_response": "true", **extra}
        t0 = time.time()
        status, body = None, b""
        try:
            with urllib.request.urlopen(ENDPOINT + "?" + urllib.parse.urlencode(params), timeout=130) as r:
                status, body = r.status, r.read()
        except urllib.error.HTTPError as e:
            status, body = e.code, e.read()
        except Exception as e:  # never echo the request URL (it holds the key)
            status, body = None, type(e).__name__.encode()
        rec = {"phase": self.phase, "step": self.step, "platform": platform, "label": label,
               "url": url, "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
               "proxy_status": status, "scrapeops_params": {k: v for k, v in params.items() if k != "api_key"},
               "seconds": round(time.time() - t0, 1)}
        page = ""
        try:
            d = json.loads(body)
            page = _html.unescape(d.get("body") or "")  # body arrives HTML-escaped
            rec.update(credits=d.get("sops_api_credits"), target_status=d.get("status_code"),
                       final_url=d.get("url"), bytes=len(page.encode("utf-8")))
        except Exception:
            rec.update(credits=None, bytes=len(body), error=body[:300].decode("utf-8", "replace"))
        if rec.get("credits") is None:  # docs: billed only on 200/404
            if status is None:
                # client-side drop (e.g. IncompleteRead): observed 2026-12-14 that these ARE billed
                rec["credits"], rec["credits_source"] = est, "assumed_billed_client_error"
            else:
                rec["credits"] = est if status in (200, 404) else 0
                rec["credits_source"] = "inferred_from_status"
        else:
            rec["credits_source"] = "sops_api_credits"
        day = rec["fetched_at"][:10]
        h = hashlib.sha1(url.encode()).hexdigest()[:12]
        d_out = RAW / day / platform
        d_out.mkdir(parents=True, exist_ok=True)
        stem = f"{time.strftime('%H%M%S')}_{h}"
        if page:
            (d_out / f"{stem}.html").write_text(page, encoding="utf-8")
        (d_out / f"{stem}.meta.json").write_text(json.dumps(rec, indent=1), encoding="utf-8")
        rec["raw_path"] = str((d_out / f"{stem}.html").relative_to(ROOT)) if page else None
        with self.lock:
            self.inflight -= est
            if paid:
                self.paid_inflight -= est
            if platform == "mercari":
                self.mercari_spent += rec["credits"]
            self.spent += rec["credits"]
            self.step_spent += rec["credits"]
            self.project_spent += rec["credits"]
            LEDGER.parent.mkdir(parents=True, exist_ok=True)
            with LEDGER.open("a", encoding="utf-8") as f:
                f.write(json.dumps({k: rec.get(k) for k in ("phase", "step", "platform", "label", "url",
                        "fetched_at", "proxy_status", "target_status", "credits", "credits_source",
                        "bytes", "raw_path")}) + "\n")
            if not self.warned and self.spent >= 0.8 * self.cap:
                self.warned = True
                print(f"WARNING: {self.spent}/{self.cap} credits used (>=80%)", flush=True)
        rec["html"] = page
        return rec

    def fetch_many(self, jobs, max_workers=None):
        """jobs: list of (url, platform, extra, label). Stops issuing at cap."""
        out = []
        workers = max(1, min(max_workers or self.concurrency, self.concurrency, len(jobs) or 1))

        def one(j):
            try:
                return self.fetch(*j)
            except CapReached as e:
                return {"url": j[0], "platform": j[1], "label": j[3], "cap_reached": str(e)}
        with ThreadPoolExecutor(workers) as ex:
            out = list(ex.map(one, jobs))
        return out
