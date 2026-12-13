"""Turn stored gauge readings into datum-aligned levels, flows, trends and a summary."""
import csv, json
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean

from model import compute_row
from trend_stats import mann_kendall, mann_whitney, hodges_lehmann, period_stats, pettitt

SECONDS_PER_DAY = 86400
MIN_RUN_DAYS = 3  # a direction change must persist this long to count as a reversal


def station_offset(cfg, code):
    """Metres to add to a gauge's reported level (above its zero gauge) to reach the Ha Tien datum:
    zero-gauge height above MSL, plus the MSL-to-Ha Tien conversion."""
    conv = cfg["msl_to_hatien_m"] if cfg.get("reference_datum", "Ha Tien") == "Ha Tien" else 0.0
    return cfg["stations"][code]["zero_gauge_above_msl_m"] + conv


def daily_levels(readings_path, cfg):
    """Daily mean level per station, shifted onto the Ha Tien datum."""
    acc = defaultdict(lambda: defaultdict(list))
    with Path(readings_path).open(newline="") as f:
        for r in csv.DictReader(f):
            off = station_offset(cfg, r["station"])
            day = (r.get("date") or r.get("datetime"))[:10]
            acc[day][r["station"]].append(float(r["raw_level_m"]) + off)
    return {d: {s: round(mean(v), 3) for s, v in st.items()} for d, st in acc.items()}


def build_rows(levels, slack):
    rows = []
    for d in sorted(levels):
        st = levels[d]
        row = {"date": d, "wl_pp": st.get("PP"), "wl_pk": st.get("PK"), "wl_kl": st.get("KL")}
        if all(row[k] is not None for k in ("wl_pp", "wl_pk", "wl_kl")):
            row.update(compute_row(row["wl_pp"], row["wl_pk"], row["wl_kl"], slack))
        else:
            row.update({"gradient_m": None, "F": None, "direction": None, "q_m3s": None, "pk_clipped": False})
        rows.append(row)
    return rows


def reversals(rows):
    """Dates when the flow direction switched and then held for >= MIN_RUN_DAYS days."""
    seq = [(r["date"], r["direction"]) for r in rows if r["direction"] in ("in", "out")]
    runs = []
    for d, dirn in seq:
        if runs and runs[-1]["dir"] == dirn:
            runs[-1]["n"] += 1
            runs[-1]["last"] = d
        else:
            runs.append({"dir": dirn, "start": d, "last": d, "n": 1})
    # merge short flickers into their neighbours
    merged = []
    for r in runs:
        if r["n"] < MIN_RUN_DAYS and merged:
            merged[-1]["last"] = r["last"]
            merged[-1]["n"] += r["n"]
        elif merged and merged[-1]["dir"] == r["dir"]:
            merged[-1]["last"] = r["last"]
            merged[-1]["n"] += r["n"]
        else:
            merged.append(dict(r))
    events = [{"date": r["start"], "to": r["dir"]} for r in merged[1:]]
    return events, merged


def _slope(points):
    """Least-squares slope of (day_index, value) pairs, per day."""
    n = len(points)
    if n < 3:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    mx, my = sum(xs) / n, sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs)
    return None if den == 0 else sum((x - mx) * (y - my) for x, y in points) / den


def window_trend(rows, days):
    valid = [r for r in rows if r["q_m3s"] is not None]
    if not valid:
        return None
    end = datetime.strptime(valid[-1]["date"], "%Y-%m-%d")
    start = end - timedelta(days=days)
    win = [r for r in valid if datetime.strptime(r["date"], "%Y-%m-%d") > start]
    pts = [((datetime.strptime(r["date"], "%Y-%m-%d") - start).days, r["q_m3s"]) for r in win]
    s = _slope(pts)
    return {
        "days": days,
        "n": len(win),
        "mean_q": round(mean(r["q_m3s"] for r in win), 0),
        "slope_q_per_day": None if s is None else round(s, 1),
        "slope_gradient_per_day": None if len(win) < 3 else round(_slope(
            [((datetime.strptime(r["date"], "%Y-%m-%d") - start).days, r["gradient_m"]) for r in win]), 4),
    }


def annual(rows):
    by = defaultdict(list)
    for r in rows:
        if r["q_m3s"] is not None:
            by[r["date"][:4]].append(r)
    out = []
    for y, rs in sorted(by.items()):
        inflow = sum(r["q_m3s"] for r in rs if r["q_m3s"] > 0) * SECONDS_PER_DAY / 1e9
        outflow = -sum(r["q_m3s"] for r in rs if r["q_m3s"] < 0) * SECONDS_PER_DAY / 1e9
        ins = [r for r in rs if r["q_m3s"] > 0]
        outs = [r for r in rs if r["q_m3s"] < 0]
        out.append({
            "year": int(y),
            "days_with_data": len(rs),
            "inflow_km3": round(inflow, 2),
            "outflow_km3": round(outflow, 2),
            "net_km3": round(inflow - outflow, 2),
            "peak_inflow_m3s": round(max((r["q_m3s"] for r in ins), default=0)),
            "peak_inflow_date": max(ins, key=lambda r: r["q_m3s"])["date"] if ins else None,
            "peak_outflow_m3s": round(-min((r["q_m3s"] for r in outs), default=0)),
            "peak_outflow_date": min(outs, key=lambda r: r["q_m3s"])["date"] if outs else None,
        })
    return out


def _pct(vals, p):
    v = sorted(vals)
    if not v:
        return None
    k = (len(v) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def _doy(date_str):
    """Day of year on a 365-day calendar (29 Feb folds onto 28 Feb)."""
    d = datetime.strptime(date_str, "%Y-%m-%d")
    md = (d.month, d.day)
    if md == (2, 29):
        md = (2, 28)
    return datetime(2001, *md).timetuple().tm_yday


def seasonal(rows, half_window=7, min_years=3):
    """Climatology by day of year: median and 10-90% range of Q and lake level,
    pooling +/- half_window days across all years to smooth it."""
    by = defaultdict(lambda: {"q": [], "kl": []})
    years = defaultdict(set)
    for r in rows:
        if r["q_m3s"] is None:
            continue
        k = _doy(r["date"])
        by[k]["q"].append(r["q_m3s"])
        by[k]["kl"].append(r["wl_kl"])
        years[k].add(r["date"][:4])
    out = {"doy": [], "q_p50": [], "q_p10": [], "q_p90": [], "kl_p50": [], "kl_p10": [], "kl_p90": [], "n_years": []}
    for k in range(1, 366):
        q, kl, ny = [], [], set()
        for dk in range(k - half_window, k + half_window + 1):
            kk = (dk - 1) % 365 + 1
            q += by[kk]["q"]; kl += by[kk]["kl"]; ny |= years[kk]
        if len(ny) < min_years:
            continue
        out["doy"].append(k)
        for name, vals in (("q", q), ("kl", kl)):
            for tag, p in (("p50", .5), ("p10", .1), ("p90", .9)):
                out[f"{name}_{tag}"].append(round(_pct(vals, p), 2 if name == "kl" else 0))
        out["n_years"].append(len(ny))
    return out


GAP_DAYS = 5  # consecutive readings further apart than this are not treated as one continuous run


def _d(s):
    return datetime.strptime(s, "%Y-%m-%d")


def direction_runs(rows):
    """Unbroken spells of one flow direction. A spell is broken by a change of direction or by a data gap
    longer than GAP_DAYS. Spells shorter than MIN_RUN_DAYS are absorbed into the spell before them (flicker)."""
    runs = []
    for r in rows:
        if r["direction"] not in ("in", "out"):
            continue  # slack or missing days are transparent
        if runs and runs[-1]["dir"] == r["direction"] and (_d(r["date"]) - _d(runs[-1]["last"])).days <= GAP_DAYS:
            runs[-1]["last"] = r["date"]
            runs[-1]["n"] += 1
        else:
            runs.append({"dir": r["direction"], "start": r["date"], "last": r["date"], "n": 1})
    merged = []
    for r in runs:
        prev = merged[-1] if merged else None
        touching = prev is not None and (_d(r["start"]) - _d(prev["last"])).days <= GAP_DAYS
        if touching and (r["n"] < MIN_RUN_DAYS or prev["dir"] == r["dir"]):
            prev["last"] = r["last"]
            prev["n"] += r["n"]
        else:
            merged.append(dict(r))
    return merged


def season_timing(rows, min_days=20):
    """Per calendar year, the LONGEST unbroken spell of inflow: start = first day of that spell,
    end = the day the flow turned back to outflow. Short-lived early or late reversals are ignored.
    A completed spell shorter than min_days is not treated as the season (the year is left blank).
    A spell that is still running at the end of the data is returned with ongoing=True."""
    runs = direction_runs(rows)
    last_date = max((r["date"] for r in rows if r["direction"] in ("in", "out")), default=None)
    best = {}
    for i, r in enumerate(runs):
        if r["dir"] != "in":
            continue
        nxt = runs[i + 1] if i + 1 < len(runs) else None
        prv = runs[i - 1] if i > 0 else None
        # the start is "observed" only if we saw the outflow that preceded it, without a data gap
        start_ok = bool(prv and prv["dir"] == "out" and (_d(r["start"]) - _d(prv["last"])).days <= GAP_DAYS)
        if nxt and nxt["dir"] == "out" and (_d(nxt["start"]) - _d(r["last"])).days <= GAP_DAYS:
            end, ongoing, end_ok = nxt["start"], False, True
        elif nxt is None and r["last"] == last_date:
            end, ongoing, end_ok = None, True, False
        else:
            end, ongoing, end_ok = r["last"], False, False  # spell ended at a data gap: end not observed
        length = ((_d(end) if end else _d(r["last"])) - _d(r["start"])).days
        if not ongoing and length < min_days:
            continue
        y = r["start"][:4]
        if y not in best or length > best[y]["len"]:
            best[y] = {"start": r["start"], "end": end, "ongoing": ongoing, "len": length,
                       "start_ok": start_ok, "end_ok": end_ok}
    out = []
    for y, v in sorted(best.items()):
        out.append({"year": int(y), "to_in": v["start"], "to_in_doy": _doy(v["start"]),
                    "to_out": v["end"], "to_out_doy": _doy(v["end"]) if v["end"] else None,
                    "ongoing": v["ongoing"], "start_ok": v["start_ok"], "end_ok": v["end_ok"],
                    "inflow_season_days": v["len"] if v["end"] else None})
    return out


def timing_series(timing):
    """Per-year values that were actually observed: a start counts only if the preceding outflow was seen,
    an end only if the turn back to outflow was seen, a duration only if both were."""
    return {
        "start": [(x["year"], x["to_in_doy"]) for x in timing if x["to_in_doy"] and x["start_ok"]],
        "end": [(x["year"], x["to_out_doy"]) for x in timing if x["to_out_doy"] and x["end_ok"]],
        "duration": [(x["year"], x["inflow_season_days"]) for x in timing
                     if x["inflow_season_days"] and x["start_ok"] and x["end_ok"]],
    }


def annual_series(annual_rows):
    full = [a for a in annual_rows if a["days_with_data"] >= 330]   # complete years only
    return {"inflow_km3": [(a["year"], a["inflow_km3"]) for a in full],
            "outflow_km3": [(a["year"], a["outflow_km3"]) for a in full],
            "peak_inflow_m3s": [(a["year"], a["peak_inflow_m3s"]) for a in full]}


def _mk(series):
    return mann_kendall([y for y, _ in series], [v for _, v in series])


def long_term(annual_rows, timing):
    """Mann-Kendall trend tests with Sen's slope (per year) over the displayed period."""
    ts, an = timing_series(timing), annual_series(annual_rows)
    return {
        "years_used": [y for y, _ in an["inflow_km3"]],
        "inflow_km3_per_yr": _mk(an["inflow_km3"]),
        "outflow_km3_per_yr": _mk(an["outflow_km3"]),
        "peak_inflow_m3s_per_yr": _mk(an["peak_inflow_m3s"]),
        "to_in_days_per_yr": _mk(ts["start"]),
        "to_out_days_per_yr": _mk(ts["end"]),
        "season_days_per_yr": _mk(ts["duration"]),
    }


def compare_periods(series, base_years, recent_years, min_n=8):
    """Compare a baseline period with a recent period for one yearly series [(year, value)].
    Reports each period's mean/SD, the Hodges-Lehmann shift (recent - baseline) with 95% CI,
    a Mann-Whitney p-value, how many recent years fall beyond the baseline 10th-90th percentile range,
    and the trend within the baseline itself (a check that the baseline is steady)."""
    b = [(y, v) for y, v in series if base_years[0] <= y <= base_years[1]]
    r = [(y, v) for y, v in series if recent_years[0] <= y <= recent_years[1]]
    bv, rv = [v for _, v in b], [v for _, v in r]
    out = {"baseline": period_stats(bv), "recent": period_stats(rv), "enough": len(bv) >= min_n and len(rv) >= min_n}
    if b:
        out["baseline"]["years"] = [b[0][0], b[-1][0]]
    if r:
        out["recent"]["years"] = [r[0][0], r[-1][0]]
    out["shift"] = None
    if out["enough"]:
        hl = hodges_lehmann(bv, rv)
        hl.update({"mean_diff": round(out["recent"]["mean"] - out["baseline"]["mean"], 2), "p": round(mann_whitney(bv, rv), 4)})
        out["shift"] = hl
        out["recent_above_p90"] = sum(1 for v in rv if v > out["baseline"]["p90"])
        out["recent_below_p10"] = sum(1 for v in rv if v < out["baseline"]["p10"])
        out["baseline_trend"] = _mk(b)
    return out


def write_flows(rows, path):
    cols = ["date", "wl_pp", "wl_pk", "wl_kl", "gradient_m", "F", "direction", "q_m3s"]
    with Path(path).open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cols)
        for r in rows:
            w.writerow(["" if r[c] is None else r[c] for c in cols])


def build(cfg, store_path, out_dir, scrape_status, generated_at):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if not Path(store_path).exists():
        summary = {"generated_at": generated_at, "empty": True}
        (out_dir / "summary.json").write_text(json.dumps(summary, indent=1))
        write_flows([], out_dir / "flows.csv")
        return
    levels = daily_levels(store_path, cfg)
    rows = build_rows(levels, cfg["slack_threshold_m"])
    write_flows(rows, out_dir / "flows.csv")           # full record (1960 onward) stays in the repo
    ds = cfg.get("display_start") or ""
    drows = [r for r in rows if r["date"] >= ds] if ds else rows   # what the website shows
    write_flows(drows, out_dir / "flows_display.csv")
    rows_all, rows = rows, drows
    complete = [r for r in rows if r["q_m3s"] is not None]
    events, runs = reversals(rows)
    latest = complete[-1] if complete else None
    prev7 = next((r for r in reversed(complete) if latest and
                  (datetime.strptime(latest["date"], "%Y-%m-%d") - datetime.strptime(r["date"], "%Y-%m-%d")).days >= 7), None)
    cur_run = runs[-1] if runs else None
    summary = {
        "generated_at": generated_at,
        "empty": latest is None,
        "datum": cfg.get("reference_datum", "Ha Tien"),
        "reference_datum": cfg.get("reference_datum", "Ha Tien"),
        "stations": {k: {"name": v["name"], "zero_gauge_above_msl_m": v["zero_gauge_above_msl_m"],
                         "offset_to_hatien_m": round(station_offset(cfg, k), 3)} for k, v in cfg["stations"].items()},
        "msl_to_hatien_m": cfg["msl_to_hatien_m"],
        "msl_to_hatien_verified": cfg["msl_to_hatien_verified"],
        "scrape_status": scrape_status,
        "display_start": ds or None,
        "full_first_date": rows_all[0]["date"] if rows_all else None,
        "first_date": rows[0]["date"] if rows else None,
        "last_date": rows[-1]["date"] if rows else None,
        "n_days": len(rows),
        "n_days_complete": len(complete),
        "latest": latest,
        "change_7d_m3s": None if not (latest and prev7) else round(latest["q_m3s"] - prev7["q_m3s"]),
        "current_run": None if not cur_run else {
            "direction": cur_run["dir"], "since": cur_run["start"],
            "days": (datetime.strptime(latest["date"], "%Y-%m-%d") - datetime.strptime(cur_run["start"], "%Y-%m-%d")).days + 1},
        "trends": [t for t in (window_trend(rows, 7), window_trend(rows, 30)) if t],
        "reversals": events,
        "annual": annual(rows),
        "seasonal": seasonal(rows),
    }
    # Season timing and baseline comparison use the FULL record; the website's charts start at display_start
    season_all = season_timing(rows_all, cfg.get("min_season_days", 20))
    disp_year = int(ds[:4]) if ds else (int(rows[0]["date"][:4]) if rows else 0)
    summary["reversal_timing"] = [t for t in season_all if t["year"] >= disp_year]
    summary["long_term"] = long_term(summary["annual"], summary["reversal_timing"])

    annual_all = annual(rows_all)
    b0, b1 = int(cfg.get("baseline_start", "1900")[:4]), int(cfg.get("baseline_end", str(disp_year - 1))[:4])
    r0 = max(int(cfg.get("recent_start", str(b1 + 1))[:4]), b1 + 1)   # comparison years never overlap the baseline
    min_n = cfg.get("min_baseline_years", 8)
    series = {**timing_series(season_all), **annual_series(annual_all)}
    summary["baseline"] = {"start_year": b0, "end_year": b1, "recent_start_year": r0, "min_years": min_n}
    summary["baseline_comparison"] = {k: compare_periods(v, (b0, b1), (r0, 9999), min_n) for k, v in series.items()}
    # Pettitt change-point test on each full-record series of observed years
    summary["changepoints"] = {k: pettitt([y for y, _ in v], [x for _, x in v]) for k, v in series.items()}
    summary["season_history"] = [{"year": t["year"], "start": t["to_in_doy"] if t["start_ok"] else None,
                                  "end": t["to_out_doy"] if t["end_ok"] else None,
                                  "duration": t["inflow_season_days"] if (t["start_ok"] and t["end_ok"]) else None}
                                 for t in season_all]
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1))
