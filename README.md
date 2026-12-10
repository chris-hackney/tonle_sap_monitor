# Tonle Sap River flow monitor

A static GitHub Pages site showing the direction, magnitude and timing of flow between the Mekong
(Phnom Penh) and Tonle Sap Lake. A scheduled GitHub Action scrapes three gauges, puts them on the
Ha Tien datum, applies the Kummu et al. (2013) equations and commits fresh CSV/JSON that the site reads.

| Gauge | Operator | Code |
|---|---|---|
| Phnom Penh Port | MRC | PP |
| Prek Kdam (Tonle Sap) | MRC | PK |
| Kompong Luong | DHRW Cambodia | KL |

## Model (Kummu et al. 2013, updated to 2026)

```
F     = WL_PK^1.2 * |WL_PP - WL_KL|^0.5
Q_in  = -15.0467 F^2 + 859.839 F - 782.264     (r2 = 0.95)
Q_out =   8.784  F^2 + 434.465 F + 167.151     (r2 = 0.98)
```
Inflow when WL_PP > WL_KL, outflow when lower. Output sign: **+ into the lake, − out of the lake**.
Choices beyond the slide: Q_in is floored at 0 (the polynomial is negative for F < ~0.9); levels within
`slack_threshold_m` of each other are labelled "slack" with Q = 0; daily means are used.

## Data sources and datum

Per gauge, the scraper tries (1) the MRC time-series API (`api_url` in `config.json`, Highcharts JSON with
13-digit millisecond timestamps, record back to 1960), then (2) the station web page (latest reading only).
Everything is stored as one daily mean per gauge in `docs/data/readings.csv`.

Gauges report height above their own zero. Each value is raised by the zero's height above MSL
(`zero_gauge_above_msl_m`: Phnom Penh Port 0, Prek Kdam 0.08, Kompong Luong 0.64) so all three share one
reference, MSL (`reference_datum`). The slide-3 fit used Ha Tien; a constant datum offset leaves the level
difference unchanged but slightly alters the WL_PK^1.2 term. To use Ha Tien instead, set `reference_datum` to
`"Ha Tien"` and `msl_to_hatien_m` to the conversion. Watch for gauge-zero re-surveys over six decades: a step
change in a gauge's record will show up as a false trend.

## Set-up

1. Create a repo, push this folder (GitHub Desktop is easiest; the web uploader drops hidden folders).
2. **Settings → Pages**: deploy from branch `main`, folder `/docs`.
3. **Settings → Actions → General → Workflow permissions**: Read and write.
4. **Actions → Update data → Run workflow**. The log prints, per gauge, the source used, days stored and date range.

## Historical data from Excel or CSV (optional)

The API already returns the full record, so this is only needed for gauges or periods the API lacks. Put the
files in a `raw/` folder (git-ignored) and, from the repo folder:

```
pip install -r requirements.txt -r requirements-import.txt
python scraper/import_history.py raw/PP_history.xls  --station PP --dry-run   # preview what it detects
python scraper/import_history.py raw/PP_history.xls  --station PP
python scraper/import_history.py raw/PK_history.xlsx --station PK
python scraper/import_history.py raw/KL_history.xls  --station KL
```
It auto-detects the date and level columns and prints them with the date range and level min/max, so check
those look right. Overrides: `--sheet`, `--list-sheets`, `--date-col C`, `--level-col D` (letter, number or header
text), `--dayfirst` for DD/MM/YYYY text dates. Out-of-range values (e.g. -999 for missing) are skipped.
Then commit `docs/data/` (`readings.csv`, `flows.csv`, `summary.json`) and push. Re-importing is safe.

Notes: the datum offset in `config.json` applies to imported values too, so make sure the historical files use
the same datum as the gauge pages (or the offset you set). If a file has both an imported and a scraped reading
on the same day, the daily mean of the two is used.

## Local use

```
pip install -r requirements.txt
python scraper/scrape.py            # fetch + rebuild
cd docs && python -m http.server    # view at http://localhost:8000
python -m pytest tests
```
Please check the MRC / DHRW data-use terms before republishing their data.
