import sys, math
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
from model import flux_index, q_in, q_out, compute_row

def test_flux_index():
    assert math.isclose(flux_index(4.0, 8.0, 7.0), 4 ** 1.2, rel_tol=1e-9)

def test_equations():
    f = 10.0
    assert math.isclose(q_in(f), -15.0467 * 100 + 859.839 * 10 - 782.264)
    assert math.isclose(q_out(f), 8.784 * 100 + 434.465 * 10 + 167.151)

def test_direction_and_sign():
    assert compute_row(9, 6, 7)["q_m3s"] > 0 and compute_row(9, 6, 7)["direction"] == "in"
    assert compute_row(5, 6, 7)["q_m3s"] < 0 and compute_row(5, 6, 7)["direction"] == "out"
    assert compute_row(7, 6, 7.01)["direction"] == "slack"

def test_inflow_floor():
    assert q_in(0.1) == 0.0


def test_display_window(tmp_path):
    import csv, json
    from compute import build
    cfg = json.load(open(Path(__file__).resolve().parent.parent / "config.json"))
    cfg["display_start"] = "2000-01-01"
    rp = tmp_path / "readings.csv"
    with rp.open("w", newline="") as f:
        w = csv.writer(f); w.writerow(["date", "station", "raw_level_m"])
        for d in ("1999-12-31", "2000-01-01", "2000-01-02"):
            for st, v in (("PP", 5), ("PK", 4), ("KL", 6)):
                w.writerow([d, st, v])
    build(cfg, rp, tmp_path, {}, "now")
    full = (tmp_path / "flows.csv").read_text().splitlines()
    disp = (tmp_path / "flows_display.csv").read_text().splitlines()
    assert full[1].startswith("1999-12-31") and disp[1].startswith("2000-01-01")
    assert json.load(open(tmp_path / "summary.json"))["first_date"] == "2000-01-01"


def _rows(spans, start="2007-01-01", end="2007-12-31"):
    """spans: list of (first_day, last_day, direction); everything else 'out'."""
    from datetime import date, timedelta
    d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    out, d = [], d0
    while d <= d1:
        dirn = "out"
        for a, b, x in spans:
            if date.fromisoformat(a) <= d <= date.fromisoformat(b):
                dirn = x
        out.append({"date": d.isoformat(), "direction": dirn, "q_m3s": 1.0})
        d += timedelta(days=1)
    return out

def test_longest_inflow_ignores_short_early_blip():
    from compute import season_timing
    rows = _rows([("2007-03-10", "2007-03-14", "in"), ("2007-06-01", "2007-11-09", "in")])
    t = season_timing(rows)[0]
    assert t["to_in"] == "2007-06-01" and t["to_out"] == "2007-11-10" and not t["ongoing"]

def test_flicker_inside_season_does_not_split_it():
    from compute import season_timing
    rows = _rows([("2007-06-01", "2007-08-01", "in"), ("2007-08-02", "2007-08-03", "out"), ("2007-08-04", "2007-11-09", "in")])
    t = season_timing(rows)[0]
    assert t["to_in"] == "2007-06-01" and t["to_out"] == "2007-11-10"

def test_data_gap_breaks_a_run():
    from compute import season_timing
    rows = [r for r in _rows([("2007-06-01", "2007-11-09", "in")]) if not ("2007-08-01" <= r["date"] <= "2007-08-20")]
    t = season_timing(rows)[0]
    assert t["to_in"] == "2007-08-21" and t["to_out"] == "2007-11-10"   # longer piece after the gap wins

def test_open_season_is_ongoing():
    from compute import season_timing
    t = season_timing(_rows([("2007-06-01", "2007-12-31", "in")]))[0]
    assert t["ongoing"] and t["to_out"] is None


def test_mann_kendall_matches_reference_values():
    # Expected values produced with pymannkendall (original_test, hamed_rao_modification_test) for this series
    from trend_stats import mann_kendall
    y = [151, 153, 150, 152, 155, 154, 156, 153, 157, 158, 156, 160, 159, 158, 162, 161, 163, 160, 165, 164]
    m = mann_kendall(list(range(2000, 2000 + len(y))), y)
    assert m["s"] == 152
    assert abs(m["p"] - 0.0) < 2e-4
    assert abs(m["p_adj"] - 0.0) < 0.01
    assert abs(m["slope"] - 0.7029) < 1e-3
    assert m["ci_low"] <= m["slope"] <= m["ci_high"]

def test_mann_kendall_edge_cases():
    from trend_stats import mann_kendall, describe
    assert mann_kendall([2000, 2001, 2002], [1, 2, 3]) is None            # too few points
    flat = mann_kendall(list(range(2000, 2012)), [5] * 12)
    assert flat["p"] == 1.0 and flat["slope"] == 0
    up = mann_kendall(list(range(2000, 2015)), list(range(15)))
    assert up["tau"] == 1.0 and up["slope"] == 1.0 and up["p"] < 0.001
    gap = mann_kendall([2000, 2001, 2003, 2004, 2005, 2007, 2008, 2009, 2010], [1, 2, 4, 5, 6, 8, 9, 10, 11])
    assert abs(gap["slope"] - 1.0) < 1e-9                                  # slope uses the real year spacing
    d = describe([(2000 + i, 100 + i) for i in range(20)])
    assert d["mean"] == 109.5 and d["min_year"] == 2000 and d["last_mean"] - d["first_mean"] == 10


def test_mann_whitney_and_hodges_lehmann():
    from trend_stats import mann_whitney, hodges_lehmann, quantile
    a = [150, 152, 149, 153, 151, 148, 154, 150, 152, 151, 149, 153]
    b = [154, 156, 153, 157, 155, 152, 158, 154, 156, 155]
    assert abs(mann_whitney(a, b) - 0.0005) < 1e-4          # scipy.stats.mannwhitneyu (asymptotic, continuity)
    hl = hodges_lehmann(a, b)
    assert hl["shift"] == 4.0 and hl["ci_low"] < hl["shift"] < hl["ci_high"]
    assert mann_whitney(a, a) > 0.9 and hodges_lehmann(a, a)["shift"] == 0
    assert abs(quantile([1, 2, 3, 4, 10], 0.9) - 7.6) < 1e-9        # numpy.percentile convention

def test_compare_periods_and_unobserved_edges():
    from compute import compare_periods, timing_series
    base = [(1960 + i, 150 + (i % 3)) for i in range(20)]
    rec = [(2000 + i, 158 + (i % 3)) for i in range(15)]
    c = compare_periods(base + rec, (1960, 1999), (2000, 9999))
    assert c["enough"] and c["shift"]["shift"] == 8 and c["shift"]["p"] < 0.001
    assert c["recent_above_p90"] == 15 and c["recent_below_p10"] == 0
    few = compare_periods(base[:4] + rec, (1960, 1999), (2000, 9999))
    assert not few["enough"] and few["shift"] is None
    timing = [
        {"year": 1990, "to_in_doy": 150, "to_out_doy": 340, "inflow_season_days": 190, "start_ok": False, "end_ok": True},
        {"year": 1991, "to_in_doy": 152, "to_out_doy": None, "inflow_season_days": None, "start_ok": True, "end_ok": False},
        {"year": 1992, "to_in_doy": 151, "to_out_doy": 341, "inflow_season_days": 190, "start_ok": True, "end_ok": True},
    ]
    ts = timing_series(timing)
    assert ts["start"] == [(1991, 152), (1992, 151)] and ts["end"] == [(1990, 340), (1992, 341)] and ts["duration"] == [(1992, 190)]


def test_baseline_and_comparison_periods_do_not_overlap(tmp_path):
    import csv, json
    from compute import build
    cfg = json.load(open(Path(__file__).resolve().parent.parent / "config.json"))
    cfg.update({"baseline_start": "1990-01-01", "baseline_end": "2010-12-31", "recent_start": "2005-01-01", "display_start": "2000-01-01"})
    rp = tmp_path / "readings.csv"
    with rp.open("w", newline="") as f:
        w = csv.writer(f); w.writerow(["date", "station", "raw_level_m"])
        for d in ("2000-01-01", "2000-01-02", "2000-01-03"):
            for st, v in (("PP", 5), ("PK", 4), ("KL", 6)):
                w.writerow([d, st, v])
    build(cfg, rp, tmp_path, {}, "now")
    b = json.load(open(tmp_path / "summary.json"))["baseline"]
    assert (b["start_year"], b["end_year"], b["recent_start_year"]) == (1990, 2010, 2011)   # 2005 is pushed past the baseline end


def test_pettitt_finds_a_step_and_rejects_noise():
    import random
    from trend_stats import pettitt
    random.seed(1)
    yrs = list(range(1980, 2020))
    step = [150 + random.gauss(0, 1.5) + (6 if y >= 2002 else 0) for y in yrs]
    c = pettitt(yrs, step)
    assert c["year"] == 2002 and c["p"] < 0.001 and c["after"]["mean"] - c["before"]["mean"] > 4
    noise = pettitt(yrs, [150 + random.gauss(0, 3) for _ in yrs])
    assert noise["p"] > 0.05
    assert pettitt(yrs[:6], step[:6]) is None                      # too few years
    assert pettitt([1980, 1981, 1983, 1990, 1991, 1992, 1993, 1994, 1995, 1996], [1, 1, 1, 1, 9, 9, 9, 9, 9, 9])["year"] == 1991   # gaps in years are fine

def test_pettitt_matches_reference_values():
    from trend_stats import pettitt
    # Reference from pyhomogeneity.pettitt_test on this series: change point index 5 (0-based), p = 0.0394
    y = [10, 11, 10, 12, 11, 15, 16, 15, 17, 16, 15, 16]
    c = pettitt(list(range(2000, 2012)), y)
    assert c["year"] == 2005 and abs(c["p"] - 0.0394) < 1e-3
