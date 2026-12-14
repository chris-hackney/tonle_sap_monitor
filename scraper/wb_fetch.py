"""Fetch the lake-catchment series (tributary stage gauges, rain gauges) from the MRC time-series API and keep
one daily value per series in docs/data/wb_readings.csv.

  level series -> daily MEAN of the readings that day
  rain series  -> daily SUM of the readings that day (mode "increment": each reading is the rain in that step;
                  mode "cumulative": readings are a running total, differenced; a fall means a gauge reset)

Rain days with fewer than 80% of the expected readings are dropped (a partial day would understate rain).
After the first backfill only the most recent days are requested, to be kind to the server.
"""
import csv, json
from datetime import datetime, timedelta, timezone
from pathlib import Path

FIELDS = ["date", "series", "value", "n"]
LEVEL_RANGE = (-5.0, 30.0)
RAIN_MAX_STEP = 300.0          # mm in a single reading; larger is treated as a fault


def store_path(data_dir):
    return Path(data_dir) / "wb_readings.csv"


def load_store(data_dir):
    p, out = store_path(data_dir), {}
    if p.exists():
        with p.open(newline="") as f:
            for r in csv.DictReader(f):
                out[(r["date"], r["series"])] = (float(r["value"]), int(r["n"]))
    return out


def save_store(data_dir, store):
    p = store_path(data_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(FIELDS)
        for (d, k), (v, n) in sorted(store.items()):
            w.writerow([d, k, f"{v:.4f}", n])


def aggregate(pairs, kind, steps_per_day, mode="increment"):
    """[(local datetime, value)] -> {date: (value, n)}."""
    pairs = sorted(pairs)
    days = {}
    if kind == "level":
        for t, v in pairs:
            if LEVEL_RANGE[0] <= v <= LEVEL_RANGE[1]:
                days.setdefault(t.strftime("%Y-%m-%d"), []).append(v)
        return {d: (sum(v) / len(v), len(v)) for d, v in days.items()}
    inc = []
    if mode == "cumulative":
        for (t0, v0), (t1, v1) in zip(pairs, pairs[1:]):
            if v1 >= v0 and v1 - v0 <= RAIN_MAX_STEP:
                inc.append((t1, v1 - v0))
    else:
        inc = [(t, v) for t, v in pairs if 0 <= v <= RAIN_MAX_STEP]
    for t, v in inc:
        days.setdefault(t.strftime("%Y-%m-%d"), []).append(v)
    need = max(1, int(round(0.8 * steps_per_day)))
    return {d: (sum(v), len(v)) for d, v in days.items() if len(v) >= need}


def _iso(dt):
    return dt.strftime("%Y-%m-%dT00:00:00.000Z")


def update(cfg, fetch, extract, data_dir, log=print):
    """Fetch every configured series. `fetch(url, api=True)` and `extract(payload, tz, unit)` are the helpers
    from scrape.py. Returns {series_key: status dict}."""
    wb = cfg.get("waterbalance") or {}
    series = wb.get("series") or {}
    if not series:
        return {}
    store = load_store(data_dir)
    status = {}
    today = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    for key, s in series.items():
        url = wb["api_base"] + s["id"]
        try:
            have = sorted(d for (d, k) in store if k == key)
            if have:
                sd = datetime.strptime(have[-1], "%Y-%m-%d").replace(tzinfo=timezone.utc) - timedelta(days=5)
                text = fetch(f"{url}?sd={_iso(sd)}&ed={_iso(today)}", api=True)
            else:
                first = json.loads(fetch(url, api=True))           # default window; tells us minDate
                mn = (first.get("minDate") or "")[:10]
                start = max(mn, wb.get("start", "1900-01-01")) if mn else wb.get("start", "1900-01-01")
                sd = datetime.strptime(start, "%Y-%m-%d").replace(tzinfo=timezone.utc)
                try:
                    text = fetch(f"{url}?sd={_iso(sd)}&ed={_iso(today)}", api=True)
                except RuntimeError as e:
                    log(f"[{key}] wide request failed ({e}); using the default window instead")
                    text = json.dumps(first)
            pairs = extract(json.loads(text), cfg["timezone"], cfg.get("api_timestamp_unit", "ms"))
            agg = aggregate(pairs, s["kind"], s.get("steps_per_day", 1), s.get("mode", wb.get("rain_mode", "increment")))
            new = 0
            for d, (v, n) in agg.items():
                old = store.get((d, key))
                if old is None or n >= old[1]:       # never replace a fuller day with a partial one
                    new += old is None
                    store[(d, key)] = (v, n)
            days = sorted(d for (d, k) in store if k == key)
            status[key] = {"ok": True, "name": s["name"], "kind": s["kind"], "readings": len(pairs), "new_days": new,
                           "first": days[0] if days else None, "last": days[-1] if days else None, "days": len(days)}
            log(f"[{key}] {s['name']} ({s['kind']}): {len(pairs)} readings -> {len(agg)} days, {new} new; stored {len(days)} days")
        except (RuntimeError, ValueError, KeyError) as e:
            status[key] = {"ok": False, "name": s["name"], "kind": s["kind"], "error": str(e)[:200]}
            log(f"[{key}] {s['name']}: FAILED {e}")
    save_store(data_dir, store)
    return status
