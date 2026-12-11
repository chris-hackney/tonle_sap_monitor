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
