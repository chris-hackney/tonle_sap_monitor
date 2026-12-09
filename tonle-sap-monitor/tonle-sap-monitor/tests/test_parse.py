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
