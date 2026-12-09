#!/usr/bin/env python3
"""Back-fill historical water levels from an Excel (.xls/.xlsx) or CSV file.

    python scraper/import_history.py PP_history.xls --station PP
    python scraper/import_history.py PP_history.xls --station PP --list-sheets
    python scraper/import_history.py file.xlsx --station KL --sheet "Daily" --date-col A --level-col C

The date and level columns are auto-detected and printed so you can sanity-check them; override with
--date-col / --level-col (column letter like C, 1-based number, or header text) if the guess is wrong.
Values are stored as *reported*; the datum offset in config.json is applied when flows are computed.
Re-running is safe: readings are keyed on (timestamp, station).
"""
import argparse, json, re, sys
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scraper"))
import scrape  # noqa: E402
import compute  # noqa: E402

LEVEL_HINT = re.compile(r"water|level|\bwl\b|stage|height|m\b", re.I)


def read_raw(path, sheet):
    p = Path(path)
    if p.suffix.lower() in (".csv", ".txt"):
        return pd.read_csv(p, header=None, dtype=object, encoding="utf-8-sig")
    return pd.read_excel(p, sheet_name=sheet if sheet is not None else 0, header=None)


def col_index(spec, df):
    if spec is None:
        return None
    if re.fullmatch(r"[A-Za-z]{1,2}", spec):  # Excel letter
        n = 0
        for ch in spec.upper():
            n = n * 26 + ord(ch) - 64
        return n - 1
    if spec.isdigit():
        return int(spec) - 1
    for i in range(df.shape[1]):  # header text anywhere in first 15 rows
        if any(str(v).strip().lower() == spec.lower() for v in df.iloc[:15, i]):
            return i
    sys.exit(f"Could not find column '{spec}'")


def to_dates(series, dayfirst):
    if pd.api.types.is_datetime64_any_dtype(series):
        return series
    s = series.astype(str).str.strip()
    out = pd.to_datetime(s, errors="coerce", dayfirst=dayfirst, format="mixed")
    return out


def detect(df, dayfirst, lo, hi):
    best_date, best_n = None, 0
    for i in range(df.shape[1]):
        col = df.iloc[:, i]
        if pd.api.types.is_numeric_dtype(col):
            continue
        d = to_dates(col, dayfirst)
        n = int(d.notna().sum())
        if n > best_n:
            best_date, best_n = i, n
    if best_date is None or best_n < 5:
        sys.exit("No date column found. Use --date-col.")
    cands = []
    dates = to_dates(df.iloc[:, best_date], dayfirst)
    first = dates.first_valid_index()
    for i in range(df.shape[1]):
        if i == best_date:
            continue
        v = pd.to_numeric(df.iloc[:, i], errors="coerce")
        ok = v[dates.notna()]
        if ok.notna().mean() < 0.6:
            continue
        inrange = ok.between(lo, hi).mean()
        header = " ".join(str(x) for x in df.iloc[max(0, first - 2):first, i])
        score = inrange + (0.5 if LEVEL_HINT.search(header) else 0)
        cands.append((score, i))
    if not cands:
        sys.exit("No numeric level column found. Use --level-col.")
    return best_date, max(cands)[1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--station", required=True, choices=["PP", "PK", "KL"])
    ap.add_argument("--sheet", default=None, help="sheet name or 0-based index (default: first)")
    ap.add_argument("--list-sheets", action="store_true")
    ap.add_argument("--date-col")
    ap.add_argument("--level-col")
    ap.add_argument("--dayfirst", action="store_true", help="dates are DD/MM/YYYY when written as text")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    if a.list_sheets:
        for i, n in enumerate(pd.ExcelFile(a.file).sheet_names):
            print(i, n)
        return
    sheet = a.sheet
    if sheet is not None and sheet.isdigit():
        sheet = int(sheet)
    cfg = json.loads((ROOT / "config.json").read_text())
    lo, hi = cfg["min_plausible_level_m"], cfg["max_plausible_level_m"]
    df = read_raw(a.file, sheet)
    dc, lc = col_index(a.date_col, df), col_index(a.level_col, df)
    if dc is None or lc is None:
        adc, alc = detect(df, a.dayfirst, lo, hi)
        dc = adc if dc is None else dc
        lc = alc if lc is None else lc

    dates = to_dates(df.iloc[:, dc], a.dayfirst)
    levels = pd.to_numeric(df.iloc[:, lc], errors="coerce")
    ok = dates.notna() & levels.notna() & levels.between(lo, hi) & (dates > "1900-01-01") & (dates < pd.Timestamp.now() + pd.Timedelta(days=1))
    dropped = int((dates.notna() & levels.notna()).sum() - ok.sum())
    d, v = dates[ok], levels[ok]
    if d.empty:
        sys.exit("No usable rows. Check --date-col / --level-col / --dayfirst.")
    print(f"{a.station}: using date column {dc + 1}, level column {lc + 1}")
    print(f"  {len(d)} rows, {d.min():%Y-%m-%d} to {d.max():%Y-%m-%d}; level min {v.min():.2f} max {v.max():.2f} mean {v.mean():.2f} m"
          + (f"; {dropped} implausible rows skipped" if dropped else ""))
    print("  first rows:", [(f"{x:%Y-%m-%d}", round(float(y), 2)) for x, y in list(zip(d, v))[:3]])
    if a.dry_run:
        return
    store = scrape.load_readings()
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for x, y in zip(d, v):
        key = (x.strftime("%Y-%m-%d %H:%M"), a.station)
        store[key] = {"datetime": key[0], "station": a.station, "raw_level_m": f"{float(y):.3f}",
                      "source_url": f"import:{Path(a.file).name}", "fetched_at": now}
    scrape.save_readings(store)
    compute.build(cfg, scrape.READINGS, scrape.DATA, {}, now)
    print("  saved; flows.csv and summary.json rebuilt.")


if __name__ == "__main__":
    main()
