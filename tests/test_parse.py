import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scraper"))
from bs4 import BeautifulSoup
import scrape

TABLE = """<table><tr><th>Date Time</th><th>Water Level (m)</th><th>Rainfall</th></tr>
<tr><td>2026-12-08 07:00</td><td>5.43</td><td>0</td></tr>
<tr><td>2026-12-07 07:00</td><td>5.51</td><td>2.1</td></tr></table>"""
SCRIPT = "<script>var d=[[Date.UTC(2026,11,8,7,0),5.43],[Date.UTC(2026,11,7,7,0),5.51]];</script>"
ISO = "<script>data=[['2026-12-08 07:00', 5.43],['2026-12-07 07:00', 5.51]]</script>"

def test_table():
    r = scrape.extract_table_rows(BeautifulSoup(TABLE, "lxml"), False)
    assert len(r) == 2 and r[0][1] == 5.43 and r[0][0].day == 8   # picks level, not rainfall

def test_utc_script():
    r = scrape.extract_script_rows(BeautifulSoup(SCRIPT, "lxml"))
    assert [(d.month, d.day) for d, _ in r] == [(12, 8), (12, 7)]

def test_iso_script():
    assert len(scrape.extract_script_rows(BeautifulSoup(ISO, "lxml"))) == 2

def test_dayfirst():
    assert scrape.parse_dt("03/12/2026 07:00", True).month == 12


PAGE = """<h2>Prek Kdam (Tonle Sap)</h2><p>Water level on 2026-12-07 at 07:00 AM = 3.12 m<br>Minimum level = 0.58 m<br>
All levels are above zero gauge<br>(Zero gauge Prek Kdam (Tonle Sap) = 0.08 m above MSL)</p>"""

def test_text_reading_and_zero_gauge():
    soup = BeautifulSoup(PAGE, "lxml")
    r = scrape.extract_text_reading(soup)
    assert len(r) == 1 and r[0][1] == 3.12 and (r[0][0].hour, r[0][0].day) == (7, 7)
    assert scrape.find_zero_gauge(soup) == 0.08

def test_integer_level_and_pm():
    soup = BeautifulSoup("<p>Water level on 2026-12-07 at 01:00 PM = 2 m</p>", "lxml")
    r = scrape.extract_text_reading(soup)
    assert r[0][1] == 2.0 and r[0][0].hour == 13

def test_dhrw_zero_gauge():
    soup = BeautifulSoup("<h2>Water Level Hydrograph of Tonle Sap at Kampong Loung  Zero Gauge Height = 0.64m MSL</h2>", "lxml")
    assert scrape.find_zero_gauge(soup) == 0.64

def test_dmy_and_newdate_scripts():
    s1 = BeautifulSoup("<script>d=[['16-10-2026', 6.1],['17-10-2026', 6.0]]</script>", "lxml")
    assert [(d.month, d.day) for d, _ in scrape.extract_script_rows(s1, True)] == [(10, 16), (10, 17)]
    s2 = BeautifulSoup("<script>rows=[[new Date(2026, 9, 16), 6.1]]</script>", "lxml")
    assert scrape.extract_script_rows(s2)[0][0].month == 10


def test_highcharts_ms_timestamps():
    ms = 1796601600000  # 2026-12-07 00:00 UTC = 07:00 in Phnom Penh
    for payload in ([[ms, 6.1], [ms + 86400000, 6.2]],
                    {"series": [{"name": "WL", "data": [[ms, 6.1], [ms + 86400000, None]]}]},
                    [{"data": [[ms, 6.1]]}]):
        r = scrape.extract_highcharts_json(payload)
        assert r[0][0].hour == 7 and r[0][0].day == 7 and r[0][1] == 6.1


def test_pre_1973_ms_timestamps():
    # 1960-01-01 and 1970-06-01 and 1969-12-31 as ms: small/negative numbers must not be read as seconds
    r = scrape.extract_highcharts_json([[-315619200000, 6.0], [13046400000, 5.0], [-86400000, 4.0]])
    assert [(d.year, d.month) for d, _ in r] == [(1960, 1), (1970, 6), (1969, 12)]


def test_xy_point_objects():
    ms = 1796601600000
    r = scrape.extract_highcharts_json({"series": [{"data": [{"x": ms, "y": 6.1}, {"x": ms + 86400000, "y": None}]}]})
    assert len(r) == 1 and r[0][1] == 6.1

def test_api_sends_chart_key(monkeypatch):
    seen = {}
    class R:
        status_code = 200; reason = "OK"; text = "{}"
    monkeypatch.setenv("MRC_CHART_KEY", "abc")
    monkeypatch.setattr(scrape.requests, "get", lambda url, headers=None, **k: seen.update(headers) or R())
    scrape.fetch("https://x", api=True)
    assert seen["x-mrc-data-portal-chart-key"] == "abc" and seen["Origin"] == "https://portal.mrcmekong.org"


def test_api_url_has_sd_ed(monkeypatch):
    import json as _json
    seen = []
    monkeypatch.setattr(scrape, "fetch", lambda url, retries=3, api=False: seen.append(url) or _json.dumps({"series": [{"data": [[1796601600000, 6.1]]}]}))
    monkeypatch.setattr(scrape, "save_readings", lambda store: None)
    monkeypatch.setattr(scrape, "load_readings", lambda: {})
    monkeypatch.setattr(scrape.compute, "build", lambda *a, **k: None)
    monkeypatch.setattr(scrape.wb_fetch, "update", lambda *a, **k: {})            # never write test data into docs/data
    monkeypatch.setattr(scrape.waterbalance, "run", lambda *a, **k: None)
    monkeypatch.setattr(scrape.sys, "argv", ["scrape.py"])
    scrape.main()
    kl = [u for u in seen if u.endswith("8b3832b237fe4971b5d1abaafe26d0dd") or "8b3832b2" in u][0]
    assert "?sd=1923-04-01T00:00:00.000Z&ed=" in kl and kl.endswith("T00:00:00.000Z")
    assert any("5331c103" in u and "sd=1960-01-01T00:00:00.000Z" in u for u in seen)
