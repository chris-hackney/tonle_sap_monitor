# Tonle Sap River flow monitor

A static GitHub Pages site showing the direction, magnitude and timing of flow between the Mekong
(Phnom Penh) and Tonle Sap Lake. A scheduled GitHub Action scrapes three gauges, puts them on the
Ha Tien datum, applies the slide-3 equations and commits fresh CSV/JSON that the site reads.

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

## Set-up

1. Create a repo, push this folder.
2. **Settings → Pages**: deploy from branch `main`, folder `/docs`.
3. **Settings → Actions → General → Workflow permissions**: Read and write.
4. **Actions → Update data → Run workflow**. Open the run's `scraped-html` artifact if a gauge parses 0 rows.

## Two things you must check before trusting the output

**1. Datum.** I could not verify what datum each gauge page reports in, so `config.json` ships with
`offset_to_hatien_m: 0.0` and `datum_verified: false` for all three, and the site shows a warning until you
change that. Look up each gauge's zero-level / datum on the MRC and DHRW station metadata, set
`offset_to_hatien_m` (metres to *add* to the reported level to reach Ha Tien), then set `datum_verified: true`.
Offsets are applied when flows are computed, so changing them re-bases the whole history on the next run.

**2. Parser.** The scraper tries (a) any HTML table with a date column and a "level" column, then (b) chart
data embedded in `<script>` tags. It was tested on mock markup, not the live pages (my build environment could
not reach them). If the first run reports `parsed 0 readings`, run
`python scraper/scrape.py --save-html`, open `scraper/debug/<code>.html`, and adjust
`extract_table_rows` / `extract_script_rows` in `scraper/scrape.py`. If dates read as day/month, set
`"date_dayfirst": true`.

## Historical data (Excel or CSV)

The gauge pages only show recent readings, so history comes from your own files. Put them in a `raw/` folder
(git-ignored) and, from the repo folder:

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
