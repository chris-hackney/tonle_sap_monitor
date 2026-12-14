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

## Display window, logo and photos

- **Display window:** the repo keeps the full record (`docs/data/flows.csv`, from 1960), but the website reads
  `flows_display.csv` and builds its statistics (typical year, trends, yearly totals, reversal dates) from
  `display_start` in `config.json` (currently `2000-01-01`). Change that date to show more or less history.
- **Logo:** put the Newcastle University logo at `docs/assets/newcastle-logo.svg` (or `.png`). It sits on a white
  plate in the header, so either the full-colour or the reversed version works. If the file is missing the
  logo slot hides itself. Use the University's brand-approved files.
- **Photos:** the header and "river that runs both ways" photos are Jorge Láscar's Wikimedia Commons images
  (CC BY 2.0, credited on the page). They load from Commons by default. For reliability, download them and save as
  `docs/assets/lake-hero.jpg` and `docs/assets/lake-village.jpg` (local copies are used first). Replace them with
  your own photos if you prefer, and update the credit lines in `index.html`.
- **Inflow-season bars:** each year shows the longest unbroken spell of inflow (direction changes lasting under
  3 days are treated as flicker, and a data gap of more than 5 days breaks a spell). A completed spell shorter than
  `min_season_days` (20) is not drawn as the season. An unfinished spell is shown as still under way.
- **El Niño years:** the list is `EL_NINO` near the top of the season chart code in `docs/app.js` (from NOAA CPC's
  ONI table). Edit it if NOAA revises its record; 2026 is provisional.

## Trend statistics

The long-term table uses the **Mann–Kendall test** (rank-based, no normality assumption, tie-corrected) with
**Sen's slope** and its 95% confidence interval, in `scraper/trend_stats.py`. A p-value adjusted for serial
correlation (Hamed & Rao 1998) is reported alongside, and a trend counts as significant only if both are below 0.05.
The code is pure Python and was checked against `pymannkendall` and `scipy.stats.theilslopes`. The season chart's dashed
lines are Sen's lines. Descriptive statistics (mean, median, SD, earliest/latest, first-vs-last ten years) are computed
for start, end and duration. The six measures are tested without a multiple-comparison correction.

## Baseline comparison

`config.json` sets two non-overlapping periods: the **baseline** (`baseline_start`, `baseline_end`; currently
1990-01-01 to 2010-12-31) and the **comparison** years (`recent_start`, currently 2011-01-01 onward; it is pushed to the
year after the baseline ends if it would overlap). Season start, end and duration are worked out for **every** year on
record, and a year contributes to a statistic only if that quantity was actually observed: a start counts only if the
outflow before it was seen without a data gap, an end only if the turn back to outflow was seen. Each period is
summarised (mean, SD, percentiles) and compared with the Hodges-Lehmann shift (median of all recent-minus-baseline
differences) with a 95% CI and a Mann-Whitney test. The page also lists the years left out for data gaps, counts
comparison years beyond the baseline's 10th-90th percentile range, and tests for a trend *within* the baseline as a
steadiness check. At least `min_baseline_years` (8) well-observed years are needed in each period. To try another
baseline, edit those three dates and re-run **Update data**; nothing else needs to change.

## Change-point test

A Pettitt test (`pettitt` in `scraper/trend_stats.py`) is run on each full-record series of well-observed years and
reported on the page, with a solid red line on the figure where p < 0.05 (a faint dashed line marks a best candidate that is not significant). It names the year the series most likely stepped to a
new level, and warns if a significant change point falls inside the baseline period (in which case pick a baseline that
ends before it). It looks for one abrupt step, assumes independent years, and uses the standard p-value approximation.
Checked against `pyhomogeneity` on 200 random series (identical change-point years and p-values).

## Lake water budget

`scraper/waterbalance.py` implements Kummu et al. (2014): dV = Q_TSR + Q_TRIB + Q_PREC - Q_EVAP + unexplained, daily, in km3.
Inputs are the three-gauge Tonle Sap River flow, the Kompong Luong level, seven tributary stage gauges and eight rain
gauges (series ids in `config.json` under `waterbalance`; fetched by `scraper/wb_fetch.py`, stored as one daily value per
series in `docs/data/wb_readings.csv`). Outputs: `waterbalance.json` (read by the page) and `waterbalance_daily.csv`.
The "unexplained" term is a residual: overland Mekong-floodplain exchange, groundwater and every error in the other terms.

Known problems in the source paper's supplement, handled in `scraper/wb_params.py` (read its comments):
Eq. 2 needs the erratum (137.40, not 1.374); the printed Sangker and Mongol Borey rating curves return negative flow so those
catchments are treated as ungauged; Sisophon's top rating segment is garbled so the middle power law is extended; the Sreng
and Sangker flooded-area curves disagree with Table S1 and are rescaled to it. Evaporation is the paper's monthly pan-evaporation
average (digitised from its Fig. 3C), a placeholder for station or reanalysis data. Tributary gauge zeros are unknown, so stage
is used as reported; if a gauge needs shifting set `level_offset_m` for it. `ungauged_factor` scales flow transferred to
ungauged catchments; the page reports the factor that would zero the mean unexplained term.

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
