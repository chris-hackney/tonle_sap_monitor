#!/usr/bin/env python3
"""Scrape MRC / DHRW-Cambodia gauge pages, append to docs/data/readings.csv,
then rebuild flows.csv and summary.json.

    python scraper/scrape.py              # scrape + rebuild
    python scraper/scrape.py --save-html  # also dump each page to scraper/debug/ (use this
                                          # first if a parse returns 0 rows)
    python scraper/scrape.py --no-fetch   # rebuild outputs from the stored CSV only
"""
import argparse, csv, json, os, re, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from dateutil import parser as dtparse

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
import compute  # noqa: E402
import wb_fetch  # noqa: E402
import waterbalance  # noqa: E402

DATA = ROOT / "docs" / "data"
READINGS = DATA / "readings.csv"
FIELDS = ["date", "station", "raw_level_m"]
UA = {"User-Agent": "tonle-sap-monitor/1.0 (research dashboard; github actions)"}

ISO_RE = re.compile(r"^\s*(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{1,2}):(\d{2}))?")
NUM_RE = re.compile(r"^\s*(-?\d+(?:[.,]\d+)?)\s*(?:m)?\s*$", re.I)
DATE_HINT = re.compile(r"\d{1,4}[-/. ](?:\d{1,2}|[A-Za-z]{3})[-/. ]\d{2,4}")


def parse_dt(text, dayfirst):
    text = text.strip()
    m = ISO_RE.match(text)
    try:
        if m:
            y, mo, d, h, mi = m.groups()
            return datetime(int(y), int(mo), int(d), int(h or 0), int(mi or 0))
        if not DATE_HINT.search(text):
            return None
        return dtparse.parse(text, dayfirst=dayfirst, default=datetime(2000, 1, 1)).replace(tzinfo=None)
    except (ValueError, OverflowError):
        return None


def parse_num(text):
    m = NUM_RE.match(text.replace("\xa0", " "))
    return float(m.group(1).replace(",", ".")) if m else None


def extract_table_rows(soup, dayfirst):
    """Find (datetime, level) pairs in any HTML table."""
    out = []
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        level_col = None
        for tr in rows:
            cells = [c.get_text(" ", strip=True) for c in tr.find_all(["th", "td"])]
            if not cells:
                continue
            if level_col is None and any(re.search(r"water\s*level|level|\bwl\b", c, re.I) for c in cells):
                for i, c in enumerate(cells):
                    if re.search(r"water\s*level|level|\bwl\b", c, re.I):
                        level_col = i
                        break
                continue
            dt, dt_i = None, None
            for i, c in enumerate(cells):
                dt = parse_dt(c, dayfirst)
                if dt:
                    dt_i = i
                    break
            if not dt:
                continue
            val = None
            if level_col is not None and level_col < len(cells):
                val = parse_num(cells[level_col])
            if val is None:
                for c in cells[dt_i + 1:]:
                    val = parse_num(c)
                    if val is not None:
                        break
            if val is not None:
                out.append((dt, val))
    return out


JS_ISO = re.compile(r"""["']?(\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2})?)["']?\s*,\s*(-?\d+(?:\.\d+)?)""")
JS_UTC = re.compile(r"Date\.UTC\(\s*(\d{4})\s*,\s*(\d{1,2})\s*,\s*(\d{1,2})(?:\s*,\s*(\d{1,2}))?(?:\s*,\s*(\d{1,2}))?[^)]*\)\s*,\s*(-?\d+(?:\.\d+)?)")


JS_DMY = re.compile(r"""["'](\d{1,2}[-/]\d{1,2}[-/]\d{4}(?:[ T]\d{1,2}:\d{2})?)["']\s*,\s*(-?\d+(?:\.\d+)?)""")
JS_NEWDATE = re.compile(r"new\s+Date\(\s*(\d{4})\s*,\s*(\d{1,2})\s*,\s*(\d{1,2})(?:\s*,\s*(\d{1,2}))?(?:\s*,\s*(\d{1,2}))?[^)]*\)\s*,\s*(-?\d+(?:\.\d+)?)")


def extract_script_rows(soup, dayfirst=True):
    """Fallback: chart data embedded in <script> blocks (Highcharts/Chart.js style)."""
    out = []
    for s in soup.find_all("script"):
        t = s.string or s.get_text() or ""
        for ds, v in JS_ISO.findall(t):
            dt = parse_dt(ds, False)
            if dt:
                out.append((dt, float(v)))
        for ds, v in JS_DMY.findall(t):
            dt = parse_dt(ds, dayfirst)
            if dt:
                out.append((dt, float(v)))
        for y, mo, d, h, mi, v in JS_NEWDATE.findall(t):
            try:  # JS months are 0-based
                out.append((datetime(int(y), int(mo) + 1, int(d), int(h or 0), int(mi or 0)), float(v)))
            except ValueError:
                pass
        for y, mo, d, h, mi, v in JS_UTC.findall(t):
            try:  # Date.UTC months are 0-based
                out.append((datetime(int(y), int(mo) + 1, int(d), int(h or 0), int(mi or 0)), float(v)))
            except ValueError:
                pass
    return out


TEXT_READING = re.compile(
    r"Water\s+level\s+on\s+(\d{4}-\d{2}-\d{2})\s+at\s+(\d{1,2}):(\d{2})\s*(AM|PM)?\s*=\s*(-?\d+(?:\.\d+)?)\s*m", re.I)
ZERO_GAUGE = re.compile(r"Zero\s+gauge(?:\s+height)?[^=]{0,60}=\s*(-?\d+(?:\.\d+)?)\s*m", re.I)


def extract_text_reading(soup):
    """MRC station pages print the latest reading as a sentence:
    'Water level on 2026-12-07 at 07:00 AM = 3.12 m' (metres above the gauge zero)."""
    text = soup.get_text(" ", strip=True)
    out = []
    for ds, h, mi, ap, v in TEXT_READING.findall(text):
        h = int(h)
        if ap.upper() == "PM" and h < 12:
            h += 12
        if ap.upper() == "AM" and h == 12:
            h = 0
        y, mo, d = (int(x) for x in ds.split("-"))
        out.append((datetime(y, mo, d, h, int(mi)), float(v)))
    return out


def find_zero_gauge(soup):
    """Zero-gauge height above MSL as printed on the page, or None."""
    m = ZERO_GAUGE.search(soup.get_text(" ", strip=True))
    return float(m.group(1)) if m else None


def script_diagnostics(soup):
    """Short log of what the page's scripts contain, to help write a parser for chart-only pages."""
    lines = []
    for i, sc in enumerate(soup.find_all("script")):
        t = sc.string or sc.get_text() or ""
        src = sc.get("src")
        if src:
            lines.append(f"  script[{i}] src={src}")
        elif len(t) > 200 and re.search(r"data|series|chart|Date|visualization|ajax|getJSON|fetch", t, re.I):
            urls = sorted(set(re.findall(r"[\w./-]+\.(?:php|json|csv)[^\s'\"]*", t)))[:6]
            lines.append(f"  script[{i}] {len(t)} chars; urls={urls}; starts: {' '.join(t[:240].split())}")
    return lines


def _find_pairs(obj):
    """Depth-first search of parsed JSON for the first list of [timestamp, value] pairs
    (or {"x": ts, "y": value} point objects)."""
    if isinstance(obj, list):
        pts = [x for x in obj if isinstance(x, dict) and isinstance(x.get("x"), (int, float)) and "y" in x]
        if pts and len(pts) >= 0.8 * len(obj):
            return [[p["x"], p["y"]] for p in pts if p["y"] is None or isinstance(p["y"], (int, float))]
        pairs = [x for x in obj if isinstance(x, (list, tuple)) and len(x) >= 2
                 and isinstance(x[0], (int, float)) and (x[1] is None or isinstance(x[1], (int, float)))]
        if len(pairs) >= 1 and len(pairs) >= 0.8 * len(obj):
            return pairs
        for x in obj:
            r = _find_pairs(x)
            if r:
                return r
    elif isinstance(obj, dict):
        for k in ("data", "series", "values", "points"):
            if k in obj:
                r = _find_pairs(obj[k])
                if r:
                    return r
        for v in obj.values():
            r = _find_pairs(v)
            if r:
                return r
    return None


def extract_highcharts_json(payload, tz_name="Asia/Phnom_Penh", unit="ms"):
    """Highcharts series: [[x, y], ...] where x is Unix time in milliseconds (UTC).
    Returned datetimes are local (naive) time in tz_name, matching the other gauges."""
    from zoneinfo import ZoneInfo
    tz = ZoneInfo(tz_name)
    out = []
    for x, y in _find_pairs(payload) or []:
        if y is None:
            continue
        secs = x / 1000.0 if unit == "ms" else float(x)  # fixed unit: pre-1973 ms values are small numbers
        out.append((datetime.fromtimestamp(secs, timezone.utc).astimezone(tz).replace(tzinfo=None), float(y)))
    return out


def find_datum_note(soup):
    text = soup.get_text(" ", strip=True)
    hits = re.findall(r"[^.]{0,60}(?:datum|zero gauge|gauge zero|MSL|Hon Dau|Ha Tien)[^.]{0,80}", text, re.I)
    return hits[:3]


API_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-GB,en;q=0.9",
    "Origin": "https://portal.mrcmekong.org",
    "Referer": "https://portal.mrcmekong.org/",
}


def fetch(url, retries=3, api=False):
    """GET a URL. API calls send browser-like headers (Origin/Referer of the MRC portal).
    Errors include the HTTP status and the start of the response body."""
    verify = os.environ.get("MRC_VERIFY_SSL", "1") != "0"
    headers = dict(API_HEADERS) if api else UA
    if api:
        key = os.environ.get("MRC_CHART_KEY", "").strip()
        if key:
            headers["x-mrc-data-portal-chart-key"] = key
        else:
            print("WARNING: MRC_CHART_KEY is not set; the MRC time-series API rejects requests without it.", file=sys.stderr)
    last = None
    for i in range(retries):
        try:
            r = requests.get(url, headers=headers, timeout=90 if api else 40, verify=verify)
            if r.status_code >= 400:
                last = f"HTTP {r.status_code} {r.reason}; body starts: {r.text[:200]!r}"
                if r.status_code in (400, 401, 403, 404):
                    break  # retrying will not help
            else:
                return r.text
        except requests.RequestException as e:
            last = repr(e)
        time.sleep(3 * (i + 1))
    raise RuntimeError(f"fetch failed for {url}: {last}")


def load_readings():
    """Stored daily values, keyed (YYYY-MM-DD, station). Tolerates the older timestamped format."""
    if not READINGS.exists():
        return {}
    store = {}
    with READINGS.open(newline="") as f:
        for r in csv.DictReader(f):
            day = (r.get("date") or r.get("datetime") or "")[:10]
            if day and r.get("station") and r.get("raw_level_m"):
                store[(day, r["station"])] = {"date": day, "station": r["station"], "raw_level_m": r["raw_level_m"]}
    return store


def save_readings(store):
    DATA.mkdir(parents=True, exist_ok=True)
    rows = sorted(store.values(), key=lambda r: (r["date"], r["station"]))
    with READINGS.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def daily_means(rows):
    """[(datetime, level)] -> {'YYYY-MM-DD': mean level} (local calendar day)."""
    acc = {}
    for dt, v in rows:
        acc.setdefault(dt.strftime("%Y-%m-%d"), []).append(v)
    return {d: sum(v) / len(v) for d, v in acc.items()}


def store_daily(store, code, rows):
    """Merge readings into the store as daily means; returns (days_stored, new_days). Later data wins."""
    new = 0
    for day, v in daily_means(rows).items():
        if (day, code) not in store:
            new += 1
        store[(day, code)] = {"date": day, "station": code, "raw_level_m": f"{v:.3f}"}
    return len(daily_means(rows)), new


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--save-html", action="store_true")
    ap.add_argument("--no-fetch", action="store_true")
    args = ap.parse_args()
    cfg = json.loads((ROOT / "config.json").read_text())
    lo, hi = cfg["min_plausible_level_m"], cfg["max_plausible_level_m"]
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    store = load_readings()
    status = {}
    wb_status = {}

    if not args.no_fetch:
        horizon = datetime.now() + timedelta(days=1)
        for code, st in cfg["stations"].items():
            rows, used, soup, errors = [], None, None, []
            # 1) the time-series API (full history); 2) the station web page (latest reading)
            if st.get("api_url"):
                try:
                    url = st["api_url"]
                    q = cfg.get("api_query", "")
                    if q:  # e.g. "sd={start}&ed={end}": ISO timestamps, start of record to today
                        start = st.get("api_start") or cfg.get("api_start", "1900-01-01")
                        if len(start) == 10:
                            start += "T00:00:00.000Z"
                        end = datetime.now(timezone.utc).strftime("%Y-%m-%dT00:00:00.000Z")
                        url += ("&" if "?" in url else "?") + q.format(start=start, end=end)
                    text = fetch(url, api=True)
                    rows = extract_highcharts_json(json.loads(text), cfg["timezone"], cfg.get("api_timestamp_unit", "ms"))
                    used = "api"
                    if not rows:
                        errors.append("API returned no [timestamp, value] pairs")
                except (RuntimeError, ValueError) as e:
                    errors.append(f"API: {e}")
            if not rows:
                try:
                    html = fetch(st["url"])
                    if args.save_html:
                        (ROOT / "scraper" / "debug").mkdir(exist_ok=True)
                        (ROOT / "scraper" / "debug" / f"{code}.html").write_text(html)
                    soup = BeautifulSoup(html, "lxml")
                    rows = (extract_text_reading(soup) or extract_table_rows(soup, cfg["date_dayfirst"])
                            or extract_script_rows(soup, True))
                    used = "page"
                    zg = find_zero_gauge(soup)
                    if zg is not None and abs(zg - st["zero_gauge_above_msl_m"]) > 1e-6:
                        print(f"[{code}] WARNING: page says zero gauge = {zg} m MSL but config.json has "
                              f"{st['zero_gauge_above_msl_m']}. Update config.json.", file=sys.stderr)
                except RuntimeError as e:
                    errors.append(f"page: {e}")
            rows = [(d, v) for d, v in rows if lo <= v <= hi and datetime(1900, 1, 1) < d < horizon]
            for e in errors:
                print(f"[{code}] {e}", file=sys.stderr)
            if not rows:
                status[code] = {"ok": False, "error": "; ".join(errors) or "nothing parsed"}
                print(f"[{code}] WARNING: no readings from API or page.", file=sys.stderr)
                if soup is not None:
                    print(f"[{code}] page diagnostics:")
                    for line in script_diagnostics(soup)[:12]:
                        print(line)
                continue
            days, new = store_daily(store, code, rows)
            first, last = min(r[0] for r in rows), max(r[0] for r in rows)
            print(f"[{code}] {st['name']}: {len(rows)} readings via {used} -> {days} days "
                  f"({first:%Y-%m-%d} to {last:%Y-%m-%d}), {new} new")
            status[code] = {"ok": True, "source": used, "days": days, "new": new, "last": f"{last:%Y-%m-%d %H:%M}"}
        save_readings(store)
        try:        # lake-catchment series for the water balance; a failure here never blocks the main update
            wb_status.update(wb_fetch.update(cfg, fetch, extract_highcharts_json, DATA))
        except Exception as e:  # noqa: BLE001
            print(f"water-balance fetch failed: {e}", file=sys.stderr)

    compute.build(cfg, store_path=READINGS, out_dir=DATA, scrape_status=status, generated_at=now)
    try:
        waterbalance.run(cfg, DATA, wb_status, now)
    except Exception as e:  # noqa: BLE001
        print(f"water-balance calculation failed: {e}", file=sys.stderr)
    # Fail the workflow only if every station returned nothing and we tried to fetch
    if status and not any(s.get("ok") for s in status.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
