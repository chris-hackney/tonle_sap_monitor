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

DATA = ROOT / "docs" / "data"
READINGS = DATA / "readings.csv"
FIELDS = ["datetime", "station", "raw_level_m", "source_url", "fetched_at"]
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


def extract_script_rows(soup):
    """Fallback: chart data embedded in <script> blocks (Highcharts/Chart.js style)."""
    out = []
    for s in soup.find_all("script"):
        t = s.string or s.get_text() or ""
        for ds, v in JS_ISO.findall(t):
            dt = parse_dt(ds, False)
            if dt:
                out.append((dt, float(v)))
        for y, mo, d, h, mi, v in JS_UTC.findall(t):
            try:  # Date.UTC months are 0-based
                out.append((datetime(int(y), int(mo) + 1, int(d), int(h or 0), int(mi or 0)), float(v)))
            except ValueError:
                pass
    return out


def find_datum_note(soup):
    text = soup.get_text(" ", strip=True)
    hits = re.findall(r"[^.]{0,60}(?:datum|zero gauge|gauge zero|MSL|Hon Dau|Ha Tien)[^.]{0,80}", text, re.I)
    return hits[:3]


def fetch(url, retries=3):
    verify = os.environ.get("MRC_VERIFY_SSL", "1") != "0"
    last = None
    for i in range(retries):
        try:
            r = requests.get(url, headers=UA, timeout=40, verify=verify)
            r.raise_for_status()
            return r.text
        except requests.RequestException as e:
            last = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"fetch failed for {url}: {last}")


def load_readings():
    if not READINGS.exists():
        return {}
    with READINGS.open(newline="") as f:
        return {(r["datetime"], r["station"]): r for r in csv.DictReader(f)}


def save_readings(store):
    DATA.mkdir(parents=True, exist_ok=True)
    rows = sorted(store.values(), key=lambda r: (r["datetime"], r["station"]))
    with READINGS.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)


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

    if not args.no_fetch:
        for code, st in cfg["stations"].items():
            try:
                html = fetch(st["url"])
            except RuntimeError as e:
                print(f"[{code}] {e}", file=sys.stderr)
                status[code] = {"ok": False, "error": str(e)}
                continue
            if args.save_html:
                (ROOT / "scraper" / "debug").mkdir(exist_ok=True)
                (ROOT / "scraper" / "debug" / f"{code}.html").write_text(html)
            soup = BeautifulSoup(html, "lxml")
            rows = extract_table_rows(soup, cfg["date_dayfirst"]) or extract_script_rows(soup)
            horizon = datetime.now() + timedelta(days=1)
            rows = [(d, v) for d, v in rows if lo <= v <= hi and datetime(1900, 1, 1) < d < horizon]
            new = 0
            for dt, v in rows:
                key = (dt.strftime("%Y-%m-%d %H:%M"), code)
                if key not in store:
                    new += 1
                store[key] = {"datetime": key[0], "station": code, "raw_level_m": f"{v:.3f}",
                              "source_url": st["url"], "fetched_at": now}
            note = find_datum_note(soup)
            print(f"[{code}] {st['name']}: parsed {len(rows)} readings, {new} new. Datum text: {note}")
            status[code] = {"ok": bool(rows), "parsed": len(rows), "new": new, "datum_text": note}
            if not rows:
                print(f"[{code}] WARNING: nothing parsed - rerun with --save-html and adjust the parser.", file=sys.stderr)
        save_readings(store)

    compute.build(cfg, store_path=READINGS, out_dir=DATA, scrape_status=status, generated_at=now)
    # Fail the workflow only if every station returned nothing and we tried to fetch
    if status and not any(s.get("ok") for s in status.values()):
        sys.exit(1)


if __name__ == "__main__":
    main()
