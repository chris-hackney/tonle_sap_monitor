(function () {
  "use strict";
  var SILT = "#B0601D", LAKE = "#1B6B8A";
  var state = { rows: [], summary: null, days: 90, flowChart: null, levelChart: null, seasonChart: null, annualChart: null, barsChart: null, wb: null, wbMonthly: null, wbShares: null, longFlow: null };

  var fmtInt = function (n) { return n == null ? "–" : Math.round(n).toLocaleString("en-GB"); };
  var fmt = function (n, d) { return n == null ? "–" : Number(n).toFixed(d == null ? 2 : d); };
  var fmtDate = function (s) {
    if (!s) return "–";
    var d = new Date(s + "T00:00:00Z");
    return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  };
  var el = function (id) { return document.getElementById(id); };
  function parseCSV(text) {
    var lines = text.trim().split(/\r?\n/);
    if (lines.length < 2) return [];
    var head = lines[0].split(",");
    return lines.slice(1).map(function (l) {
      var c = l.split(","), o = {};
      head.forEach(function (h, i) {
        var v = c[i];
        o[h] = v === "" || v === undefined ? null : (h === "date" || h === "direction" ? v : parseFloat(v));
      });
      return o;
    });
  }

  function load() {
    return Promise.all([
      fetch("data/flows_display.csv", { cache: "no-cache" }).then(function (r) {
        return r.ok ? r.text() : fetch("data/flows.csv", { cache: "no-cache" }).then(function (r2) { return r2.ok ? r2.text() : ""; });
      }),
      fetch("data/summary.json", { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; }),
      fetch("data/waterbalance.json", { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
    ]).then(function (res) {
      state.rows = res[0] ? parseCSV(res[0]) : [];
      state.summary = res[1];
      state.wb = res[2];
      render();
    }).catch(function () { empty("The data files could not be loaded."); });
  }

  function empty(msg) {
    el("headline").textContent = "No gauge data yet";
    el("subline").textContent = msg || "Run the scraper (python scraper/scrape.py) or the “Update data” GitHub Action to fetch the first readings.";
  }

  function render() {
    var s = state.summary;
    if (!s || s.empty || !s.latest) { empty(); return; }
    var dn = s.reference_datum === "MSL" ? "Levels relative to mean sea level (MSL)" : "Levels on the " + s.reference_datum + " datum";
    document.querySelectorAll(".datum-name").forEach(function (n) { n.textContent = dn; });
    document.querySelectorAll(".datum-short").forEach(function (n) { n.textContent = s.reference_datum; });
    renderHero(s); renderBanner(s); renderCharts(); renderTrends(s); renderLongTerm(s); renderYears(s); renderWB();
    renderLongFlow();
    var built = new Date(s.generated_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
    el("stamp").textContent = "Latest complete day: " + fmtDate(s.latest.date) + ". Page data rebuilt " + built + ".";
    el("asof").textContent = "Observations to " + fmtDate(s.latest.date) + "  ·  page data rebuilt " + built;
    if (s.baseline) {
      document.querySelectorAll(".bl-label").forEach(function (n) { n.textContent = s.baseline.start_year + "–" + s.baseline.end_year; });
      document.querySelectorAll(".rc-label").forEach(function (n) { n.textContent = "the years from " + s.baseline.recent_start_year; });
    }
  }

  function renderHero(s) {
    var L = s.latest, dir = L.direction, hero = el("hero");
    hero.setAttribute("data-dir", dir);
    var head = dir === "in" ? "Water is flowing into Tonle Sap Lake" :
               dir === "out" ? "The lake is draining back to the Mekong" : "The river is at slack water";
    el("headline").textContent = head;
    var q = Math.abs(L.q_m3s);
    var run = s.current_run;
    el("subline").textContent = "Modelled flow of " + fmtInt(q) + " m³/s on " + fmtDate(L.date) +
      (run ? ". This direction has held since " + fmtDate(run.since) + " (" + run.days + (run.days === 1 ? " day)." : " days).") : ".");

    var st = [["PP", 70, "start", L.wl_pp], ["PK", 480, "middle", L.wl_pk], ["KL", 890, "end", L.wl_kl]];
    var g = el("nodes"), html = "";
    st.forEach(function (n) {
      var name = s.stations[n[0]].name;
      html += '<text class="node-label" x="' + n[1] + '" y="38" text-anchor="' + n[2] + '">' + name + "</text>" +
              '<text class="node-val" x="' + n[1] + '" y="72" text-anchor="' + n[2] + '">' + fmt(n[3]) + ' <tspan class="node-unit">m</tspan></text>' +
              '<circle class="node-dot" cx="' + n[1] + '" cy="120" r="11"/>';
    });
    html += '<text class="node-unit" x="70" y="172" text-anchor="start">Mekong confluence</text>' +
            '<text class="node-unit" x="890" y="172" text-anchor="end">Lake gauge</text>';
    if (dir === "in" || dir === "out") {
      var x1 = dir === "in" ? 300 : 660, x2 = dir === "in" ? 660 : 300;
      html += '<line x1="' + x1 + '" y1="196" x2="' + x2 + '" y2="196" stroke="' + (dir === "in" ? SILT : LAKE) +
              '" stroke-width="4" marker-end="url(#head-' + dir + ')"/>' +
              '<text class="node-unit" x="480" y="222" text-anchor="middle">' + (dir === "in" ? "into the lake" : "out of the lake") + "</text>";
    }
    g.innerHTML = html;

    var chg = s.change_7d_m3s, last = s.reversals.length ? s.reversals[s.reversals.length - 1] : null;
    var facts = [
      ["Discharge", (L.q_m3s > 0 ? "+" : L.q_m3s < 0 ? "−" : "") + fmtInt(q) + " m³/s", "positive = into the lake"],
      ["Level difference", fmt(L.gradient_m) + " m", "Phnom Penh minus Kompong Luong"],
      ["Change over 7 days", chg == null ? "–" : (chg > 0 ? "+" : chg < 0 ? "−" : "") + fmtInt(Math.abs(chg)) + " m³/s", "signed discharge"],
      ["Last reversal", last ? fmtDate(last.date) : "None recorded", last ? "to " + (last.to === "in" ? "inflow" : "outflow") : "in the stored record"]
    ];
    el("facts").innerHTML = facts.map(function (f) {
      return "<div><dt>" + f[0] + "</dt><dd>" + f[1] + "<small>" + f[2] + "</small></dd></div>";
    }).join("");
  }

  function renderBanner(s) {
    var msgs = [];
    if (s.reference_datum !== "MSL" && !s.msl_to_hatien_verified) msgs.push("<p><strong>Datum check needed.</strong> Levels are the gauge readings plus each gauge’s zero height above MSL, with no MSL-to-Ha Tien conversion applied (currently " +
      fmt(s.msl_to_hatien_m) + " m). Confirm the conversion and set <code>msl_to_hatien_m</code> and <code>msl_to_hatien_verified</code> in <code>config.json</code>.</p>");
    var failed = Object.keys(s.scrape_status || {}).filter(function (k) { return s.scrape_status[k].ok === false; })
      .map(function (k) { return s.stations[k].name; });
    if (failed.length) msgs.push("<p><strong>Last update missed a gauge.</strong> No new readings from " + failed.join(", ") + ".</p>");
    var b = el("banner");
    b.hidden = !msgs.length; b.innerHTML = msgs.join("");
  }

  function slice(days) {
    var rows = state.rows;
    if (days > 0 && rows.length) {
      var end = new Date(rows[rows.length - 1].date + "T00:00:00Z").getTime() - days * 864e5;
      rows = rows.filter(function (r) { return new Date(r.date + "T00:00:00Z").getTime() >= end; });
    }
    // Long ranges: average into ~1,500 buckets so the charts stay quick and readable
    var MAXPTS = 1500, step = Math.ceil(rows.length / MAXPTS);
    if (step <= 1) return rows;
    var keys = ["wl_pp", "wl_pk", "wl_kl", "q_m3s"], out = [];
    for (var i = 0; i < rows.length; i += step) {
      var chunk = rows.slice(i, i + step), o = { date: chunk[0].date };
      keys.forEach(function (k) {
        var v = chunk.map(function (r) { return r[k]; }).filter(function (x) { return x != null; });
        o[k] = v.length ? v.reduce(function (a, b) { return a + b; }, 0) / v.length : null;
      });
      out.push(o);
    }
    return out;
  }

  function flowCfg(rows) {
    var labels = rows.map(function (r) { return r.date; });
    var xopt = { ticks: { maxTicksLimit: 9, maxRotation: 0 }, grid: { display: false } };
    var data = { labels: labels, datasets: [{
      label: "Discharge (m³/s)", data: rows.map(function (r) { return r.q_m3s; }), borderWidth: 1.5, pointRadius: 0, tension: 0.2, spanGaps: false,
      fill: { target: "origin", above: "rgba(176,96,29,.30)", below: "rgba(27,107,138,.30)" },
      segment: { borderColor: function (c) { return (c.p0.parsed.y + c.p1.parsed.y) >= 0 ? SILT : LAKE; } }
    }] };
    var options = {
      responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
      plugins: { legend: { display: false }, tooltip: { callbacks: { label: function (c) {
        var v = c.parsed.y; return v == null ? "no data" : (v >= 0 ? "Into lake: " : "Out of lake: ") + fmtInt(Math.abs(v)) + " m³/s"; } } } },
      scales: { x: xopt, y: { title: { display: true, text: "m³/s (+ into lake)" }, grid: { color: "#D5DEDD" } } }
    };
    return { data: data, options: options };
  }

  function renderLongFlow() {
    var rows = slice(0), fc = flowCfg(rows);
    el("flowNote").textContent = state.rows.length > rows.length ? "Daily values are averaged into about 1,500 points so the chart stays readable." : "";
    upsert("longFlow", "longFlowChart", { type: "line", data: fc.data, options: fc.options });
  }

  function renderCharts() {
    var rows = slice(state.days), labels = rows.map(function (r) { return r.date; });
    Chart.defaults.font.family = '"Public Sans", system-ui, sans-serif';
    Chart.defaults.color = "#44585C";
    var xopt = { ticks: { maxTicksLimit: 9, maxRotation: 0 }, grid: { display: false } };

    var fc = flowCfg(rows);
    if (state.flowChart) { state.flowChart.data = fc.data; state.flowChart.update(); }
    else state.flowChart = new Chart(el("flowChart"), { type: "line", data: fc.data, options: fc.options });

    var mk = function (label, key, color) { return { label: label, data: rows.map(function (r) { return r[key]; }),
      borderColor: color, backgroundColor: color, borderWidth: 1.6, pointRadius: 0, tension: 0.2 }; };
    var ld = { labels: labels, datasets: [
      mk("Phnom Penh Port", "wl_pp", "#5A4A8F"), mk("Prek Kdam", "wl_pk", "#12262B"), mk("Kompong Luong", "wl_kl", "#2F8F6B")] };
    var lopts = {
      responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
      plugins: { legend: { position: "top", align: "start", labels: { boxWidth: 12, usePointStyle: true } },
        tooltip: { callbacks: { label: function (c) { return c.dataset.label + ": " + fmt(c.parsed.y) + " m"; } } } },
      scales: { x: xopt, y: { title: { display: true, text: "Level, m (" + (state.summary && state.summary.reference_datum || "MSL") + ")" }, grid: { color: "#D5DEDD" } } }
    };
    if (state.levelChart) { state.levelChart.data = ld; state.levelChart.update(); }
    else state.levelChart = new Chart(el("levelChart"), { type: "line", data: ld, options: lopts });
  }

  function renderTrends(s) {
    var rows = s.trends.map(function (t) {
      var sgn = t.mean_q < 0 ? -1 : 1, strengthening = t.slope_q_per_day == null ? null : sgn * t.slope_q_per_day > 0;
      var word = t.slope_q_per_day == null ? "not enough data" :
        Math.abs(t.slope_q_per_day) < 5 ? "steady" : (strengthening ? "strengthening" : "weakening");
      var dir = t.mean_q > 0 ? "inflow" : t.mean_q < 0 ? "outflow" : "slack";
      return '<tr><td>Last ' + t.days + ' days: mean flow</td><td>' + fmtInt(Math.abs(t.mean_q)) + " m³/s " + dir + "</td></tr>" +
             "<tr><td>Last " + t.days + " days: trend</td><td>" + word +
             (t.slope_q_per_day == null ? "" : " (" + (t.slope_q_per_day > 0 ? "+" : "−") + fmtInt(Math.abs(t.slope_q_per_day)) + " m³/s per day)") + "</td></tr>";
    }).join("");
    el("trendTable").querySelector("tbody").innerHTML = rows || '<tr><td colspan="2">Not enough data yet.</td></tr>';

    var rev = s.reversals.slice().reverse().slice(0, 6).map(function (e) {
      return "<tr><td>" + fmtDate(e.date) + "</td><td>" + (e.to === "in" ? "Turned to inflow" : "Turned to outflow") + "</td></tr>";
    }).join("");
    el("revTable").querySelector("tbody").innerHTML = rev || '<tr><td colspan="2">No reversals in the stored record yet.</td></tr>';
  }


  var doyLabel = function (d) {
    return new Date(Date.UTC(2001, 0, Math.round(d))).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
  };
  var doyOf = function (dateStr) {
    var d = new Date(dateStr + "T00:00:00Z"), m = d.getUTCMonth(), day = d.getUTCDate();
    if (m === 1 && day === 29) day = 28;
    return Math.round((Date.UTC(2001, m, day) - Date.UTC(2001, 0, 1)) / 864e5) + 1;
  };
  function upsert(key, canvasId, cfg) {
    if (state[key]) { state[key].destroy(); }
    state[key] = new Chart(el(canvasId), cfg);
  }

  function renderLongTerm(s) {
    var sec = el("seasonSec"), sea = s.seasonal;
    if (!sea || !sea.doy || !sea.doy.length) { sec.hidden = true; return; }
    sec.hidden = false;
    var first = s.first_date.slice(0, 4), lastY = s.latest.date.slice(0, 4);
    var maxYears = Math.max.apply(null, sea.n_years);
    el("seasonNote").textContent = "Based on " + fmtDate(s.first_date) + " onward: up to " + maxYears + " years for each date of the year.";

    var labels = sea.doy.map(doyLabel);
    var cur = {};
    state.rows.forEach(function (r) { if (r.date.slice(0, 4) === lastY && r.q_m3s != null) cur[doyOf(r.date)] = r.q_m3s; });
    var grid = { color: "#D5DEDD" };
    upsert("seasonChart", "seasonChart", { type: "line",
      data: { labels: labels, datasets: [
        { label: "10th percentile", data: sea.q_p10, borderWidth: 0, pointRadius: 0, fill: false },
        { label: "Typical range (10th–90th)", data: sea.q_p90, borderWidth: 0, pointRadius: 0, backgroundColor: "rgba(68,88,92,.18)", fill: "-1" },
        { label: "Median year", data: sea.q_p50, borderColor: "#44585C", borderWidth: 2, pointRadius: 0, tension: .25 },
        { label: lastY, data: sea.doy.map(function (d) { return cur[d] == null ? null : cur[d]; }), borderColor: SILT, borderWidth: 2.2, pointRadius: 0, tension: .2, spanGaps: false }
      ] },
      options: { responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
        plugins: { legend: { position: "top", align: "start", labels: { boxWidth: 12, filter: function (i) { return i.text !== "10th percentile"; } } },
          tooltip: { filter: function (i) { return i.dataset.label !== "10th percentile"; }, callbacks: { label: function (c) { return c.dataset.label + ": " + fmtInt(c.parsed.y) + " m³/s"; } } } },
        scales: { x: { ticks: { maxTicksLimit: 12, maxRotation: 0 }, grid: { display: false } }, y: { title: { display: true, text: "m³/s (+ into lake)" }, grid: grid } } } });

    var full = s.annual.filter(function (a) { return a.days_with_data >= 330; });
    el("annualChart").parentNode.hidden = full.length < 2;
    if (full.length >= 2) upsert("annualChart", "annualChart", { type: "bar",
      data: { labels: full.map(function (a) { return a.year; }), datasets: [
        { label: "Into lake", data: full.map(function (a) { return a.inflow_km3; }), backgroundColor: SILT },
        { label: "Out of lake", data: full.map(function (a) { return a.outflow_km3; }), backgroundColor: LAKE }] },
      options: { responsive: true, maintainAspectRatio: false,
        plugins: { legend: { position: "top", align: "start", labels: { boxWidth: 12 } }, tooltip: { callbacks: { label: function (c) { return c.dataset.label + ": " + fmt(c.parsed.y, 1) + " km³"; } } } },
        scales: { x: { ticks: { maxTicksLimit: 10, maxRotation: 0 }, grid: { display: false } }, y: { title: { display: true, text: "km³ per year" }, grid: grid } } } });
    renderBars(s);

    var L = s.long_term || {};
    var rows = [
      ["Turn to inflow (start)", L.to_in_days_per_yr, "days", 1, true],
      ["Turn to outflow (end)", L.to_out_days_per_yr, "days", 1, true],
      ["Length of inflow season", L.season_days_per_yr, "days", 1, false],
      ["Water into the lake each year", L.inflow_km3_per_yr, "km³", 1, false],
      ["Water out of the lake each year", L.outflow_km3_per_yr, "km³", 1, false],
      ["Peak inflow", L.peak_inflow_m3s_per_yr, "m³/s", 0, false]
    ].filter(function (r) { return r[1]; });
    el("ltTable").querySelector("thead").innerHTML = "<tr><th>Measure</th><th>Change per decade (Sen’s slope, 95% CI)</th><th>Kendall’s τ</th><th>p</th><th>p, autocorrelation-adjusted</th><th>Result</th><th>Years</th></tr>";
    el("ltTable").querySelector("tbody").innerHTML = rows.map(function (r) {
      var f = r[1], sg = function (v) { return (v > 0 ? "+" : v < 0 ? "−" : "") + fmt(Math.abs(v), r[3]); };
      var sig = isSig(f), perDec = f.slope * 10;
      var word = sig && Math.abs(perDec) < 0.05 * (r[2] === "m³/s" ? 100 : 1) ? "negligible change" : sig ? (r[4] ? (perDec > 0 ? "later" : "earlier") : (perDec > 0 ? "increasing" : "decreasing")) : "no significant trend";
      return '<tr class="' + (sig ? "" : "weak") + '"><td>' + r[0] + "</td><td>" + sg(perDec) + " " + r[2] + " (" + sg(f.ci_low * 10) + " to " + sg(f.ci_high * 10) + ")</td><td>" +
        (f.tau < 0 ? "−" : "") + fmt(Math.abs(f.tau), 2) + "</td><td>" + pText(f.p) + "</td><td>" + pText(f.p_adj) + "</td><td>" + word + "</td><td>" + f.n + "</td></tr>";
    }).join("") || '<tr><td colspan="7">Need at least 8 complete years of data.</td></tr>';
    el("ltNote").textContent = "Mann–Kendall is a rank-based test for a steady rise or fall; Sen’s slope is the median of all year-to-year slopes, so a single odd year has little pull. A trend is called significant only if both p-values are below 0.05, the second allowing for year-to-year persistence (Hamed and Rao, 1998). Six measures are tested here and no allowance is made for that, so treat a borderline p as suggestive. With 20 to 30 years a non-significant result does not show that nothing is changing, only that the record cannot tell. Year-to-year swings from El Niño and La Niña add scatter, and a shift in a gauge’s zero would look like a trend.";

    el("ltHeading").textContent = "Trend since " + (s.first_date || "").slice(0, 4) + " (Mann–Kendall and Sen’s slope)";
    renderBaseline(s);
  }


  // El Niño during the flood season (May–July through October–December seasons).
  // Value = highest NOAA CPC Oceanic Niño Index (ERSST v6) in that window, for years in which an
  // episode (>= +0.5 C for 5+ overlapping seasons) covered at least 3 of those 6 seasons.
  // 2026 is provisional (October–December not yet published). Edit here if NOAA revises the table.
  var EL_NINO = { 2002: 1.2, 2004: 0.6, 2006: 0.9, 2009: 1.3, 2015: 2.5, 2018: 1.0, 2023: 1.9, 2026: 2.7 };
  var MONTH_DOY = [1, 32, 60, 91, 121, 152, 182, 213, 244, 274, 305, 335];

  function pText(p) { return p == null ? "–" : p < 0.001 ? "<0.001" : fmt(p, 3); }
  function pEq(p) { return p < 0.001 ? "p < 0.001" : "p = " + fmt(p, 3); }
  function isSig(f) { return f && Math.max(f.p, f.p_adj) < 0.05; }

  function trendPhrase(f, noun, up, down) {
    if (!f) return null;
    var perDec = f.slope * 10, pm = Math.max(f.p, f.p_adj);
    if (!isSig(f)) return noun + " shows no significant trend (Mann–Kendall " + pEq(pm) + ")";
    if (Math.abs(perDec) < 0.05) return noun + " has a consistent but tiny drift, under 0.1 days per decade (" + pEq(pm) + ")";
    return noun + " is " + fmt(Math.abs(perDec), 1) + " days " + (perDec > 0 ? up : down) + " per decade (Sen’s slope, " + pEq(pm) + ")";
  }

  function renderBars(s) {
    var sec = el("barsChart").parentNode, timing = s.reversal_timing || [];
    var y0 = parseInt((s.first_date || "2000").slice(0, 4), 10), y1 = parseInt(s.latest.date.slice(0, 4), 10);
    var byYear = {}; timing.forEach(function (t) { byYear[t.year] = t; });
    var open = s.current_run && s.current_run.direction === "in";
    var latestDoy = doyOf(s.latest.date);
    var yrs = [], bars = [], info = [];
    for (var y = y0; y <= y1; y++) {
      var t = byYear[y], ongoing = false, st = null, en = null;
      if (t && t.to_in_doy) {
        st = t.to_in_doy; en = t.to_out_doy;
        if (!en && (t.ongoing || (y === y1 && open))) { en = latestDoy; ongoing = true; }
      }
      yrs.push(String(y));
      bars.push(st && en ? [st, en] : null);
      info.push({ year: y, start: st, end: en, ongoing: ongoing, startDate: t && t.to_in, endDate: t && t.to_out,
                  edgeGap: !!(t && (t.start_ok === false || (t.end_ok === false && !ongoing))) });
    }
    sec.hidden = info.every(function (i) { return !i.start; });
    if (sec.hidden) return;
    var starts = info.filter(function (i) { return i.start; }).map(function (i) { return i.start; });
    var ends = info.filter(function (i) { return i.end; }).map(function (i) { return i.end; });
    var xmin = Math.floor((Math.min.apply(null, starts) - 10) / 10) * 10, xmax = Math.ceil((Math.max.apply(null, ends) + 35) / 10) * 10;

    var L = s.long_term || {}, parts = [
      trendPhrase(L.to_in_days_per_yr, "the switch to inflow", "later", "earlier"),
      trendPhrase(L.to_out_days_per_yr, "the switch back to outflow", "later", "earlier"),
      trendPhrase(L.season_days_per_yr, "the inflow season", "longer", "shorter")].filter(Boolean);
    el("barsSummary").textContent = parts.length
      ? "Mann–Kendall trend tests over " + y0 + "–" + y1 + ": " + parts.join("; ") + ". Each bar is the longest unbroken spell of inflow in that year, so brief early or late reversals are left out."
      : "Each bar is the longest unbroken spell of inflow in that year, so brief early or late reversals are left out.";

    var plugin = {
      id: "seasonExtras",
      beforeDatasetsDraw: function (chart) {
        var ys = chart.scales.y, a = chart.chartArea, ctx = chart.ctx, step = ys.height / chart.data.labels.length;
        ctx.save();
        chart.data.labels.forEach(function (lab, i) {
          var pk = EL_NINO[lab]; if (pk == null) return;
          ctx.fillStyle = "rgba(178,42,32," + (0.09 + 0.26 * Math.min(pk, 2.7) / 2.7).toFixed(3) + ")";
          ctx.fillRect(a.left, ys.getPixelForValue(i) - step / 2, a.right - a.left, step);
        });
        ctx.restore();
      },
      afterDatasetsDraw: function (chart) {
        var xs = chart.scales.x, ys = chart.scales.y, ctx = chart.ctx;
        ctx.save();
        ctx.font = "11px 'Public Sans', sans-serif"; ctx.fillStyle = "#44585C"; ctx.textBaseline = "middle";
        info.forEach(function (d, i) {
          if (!d.start || !d.end) return;
          ctx.fillText((d.end - d.start) + " d" + (d.ongoing && chart.width > 520 ? " so far" : d.ongoing ? "*" : ""), xs.getPixelForValue(d.end) + 6, ys.getPixelForValue(i));
        });
        var Lt = (s.long_term || {});
        [[Lt.to_in_days_per_yr, "start"], [Lt.to_out_days_per_yr, "end"]].forEach(function (k) {
          var f = k[0]; if (!f) return;
          var idx = []; info.forEach(function (d, i) { if (d[k[1]] && !(k[1] === "end" && d.ongoing)) idx.push(i); });
          if (idx.length < 2) return;
          var i0 = idx[0], i1 = idx[idx.length - 1];
          ctx.beginPath(); ctx.setLineDash([6, 4]); ctx.lineWidth = 1.8;
          ctx.strokeStyle = isSig(f) ? "#12262B" : "rgba(18,38,43,.35)";
          ctx.moveTo(xs.getPixelForValue(f.slope * (y0 + i0) + f.intercept), ys.getPixelForValue(i0));
          ctx.lineTo(xs.getPixelForValue(f.slope * (y0 + i1) + f.intercept), ys.getPixelForValue(i1));
          ctx.stroke();
        });
        ctx.restore();
      }
    };

    upsert("barsChart", "barsChart", { type: "bar", plugins: [plugin],
      data: { labels: yrs, datasets: [{
        label: "Inflow season", data: bars, barPercentage: 0.72, categoryPercentage: 1, borderSkipped: false, borderRadius: 2,
        backgroundColor: info.map(function (d) { return d.ongoing ? "#E3BE96" : SILT; }),
        borderColor: SILT, borderWidth: info.map(function (d) { return d.ongoing ? 1.5 : 0; }) }] },
      options: { indexAxis: "y", responsive: true, maintainAspectRatio: false,
        plugins: { legend: { display: false }, tooltip: { callbacks: {
          title: function (c) {
            var y = c[0].label, pk = EL_NINO[y];
            return y + (pk != null ? "  ·  El Niño year (peak ONI +" + fmt(pk, 1) + " °C" + (y == y1 ? ", provisional" : "") + ")" : "");
          },
          label: function (c) {
            var d = info[c.dataIndex];
            if (!d.start) return "No complete season in the data";
            var gap = d.edgeGap ? " (start or end sits at a data gap, so left out of the statistics)" : "";
            if (!d.end) return "Turned to inflow " + doyLabel(d.start) + "; end not found" + gap;
            return (d.ongoing ? "Inflow since " : "Inflow ") + doyLabel(d.start) + (d.ongoing ? ", still flowing in at " : " to ") + doyLabel(d.end) + " (" + (d.end - d.start) + " days" + (d.ongoing ? " so far)" : ")") + gap;
          } } } },
        scales: {
          x: { type: "linear", min: xmin, max: xmax, grid: { color: "#D5DEDD" },
            afterBuildTicks: function (sc) {
              var narrow = sc.chart.width < 520, k = 0;
              sc.ticks = MONTH_DOY.filter(function (v) { return v >= xmin && v <= xmax; })
                .filter(function () { return !narrow || (k++ % 2 === 0); }).map(function (v) { return { value: v }; }); },
            ticks: { callback: function (v) { return doyLabel(v); }, maxRotation: 0 } },
          y: { type: "category", grid: { display: false }, ticks: { autoSkip: false, font: { size: 11 } } } } } });
  }


  var BASE_COL = "#5C7A8A";
  var MEASURES = [
    { key: "start", label: "Turns to inflow (start)", kind: "date", fit: "to_in_days_per_yr", canvas: "baseStart", pos: "later", neg: "earlier", noun: "the switch to inflow" },
    { key: "end", label: "Turns to outflow (end)", kind: "date", fit: "to_out_days_per_yr", canvas: "baseEnd", pos: "later", neg: "earlier", noun: "the switch back to outflow" },
    { key: "duration", label: "Inflow season length", kind: "days", fit: "season_days_per_yr", canvas: "baseDuration", pos: "longer", neg: "shorter", noun: "the inflow season" },
    { key: "inflow_km3", label: "Water into the lake (km³ per year)", kind: "km3", pos: "higher", neg: "lower" },
    { key: "outflow_km3", label: "Water out of the lake (km³ per year)", kind: "km3", pos: "higher", neg: "lower" },
    { key: "peak_inflow_m3s", label: "Peak inflow (m³/s)", kind: "m3s", pos: "higher", neg: "lower" }
  ];
  function fmtVal(kind, x, d) {
    if (x == null) return "–";
    return kind === "date" ? doyLabel(x) : kind === "days" ? fmt(x, d == null ? 1 : d) + " d" : kind === "km3" ? fmt(x, 1) : fmtInt(x);
  }
  function fmtDelta(kind, x, d) {
    var u = kind === "date" || kind === "days" ? " d" : kind === "km3" ? " km³" : " m³/s";
    var dec = d == null ? (kind === "m3s" ? 0 : 1) : d;
    var zero = Math.abs(x) < 0.5 * Math.pow(10, -dec);          // rounds to 0.0: show no sign
    return (zero ? "" : x > 0 ? "+" : "−") + fmt(Math.abs(x), dec) + u;
  }

  function renderBaseline(s) {
    var bc = s.baseline_comparison, B = s.baseline, hist = s.season_history || [];
    var blk = el("h-base").parentNode, panels = el("basePanels");
    if (!bc || !B) { el("h-base").hidden = true; el("baseSummary").hidden = true; panels.hidden = true; el("cmpTable").parentNode.hidden = true; el("cmpNote").hidden = true; el("cmpCoverage").hidden = true; el("cpTable").parentNode.hidden = true; el("cpNote").hidden = true; return; }
    var main = bc.start, ok = main && main.enough;
    var lastY = hist.length ? hist[hist.length - 1].year : B.recent_start_year;
    var baseLbl = main && main.baseline ? main.baseline.years[0] + "–" + main.baseline.years[1] : B.start_year + "–" + B.end_year;
    el("lgBase").textContent = "Baseline years (" + B.start_year + "–" + B.end_year + ")";
    el("lgRecent").textContent = "Comparison years (" + B.recent_start_year + " onward)";
    el("h-base").textContent = "Recent years against the " + B.start_year + "–" + B.end_year + " baseline";
    var dispY = parseInt((s.first_date || String(B.recent_start_year)).slice(0, 4), 10);
    el("lgSen").textContent = "Sen’s-slope trend, " + dispY + " onward (as in the trend table)";

    // ---- summary sentence
    if (!ok) {
      el("baseSummary").textContent = "There are not enough well-observed seasons before " + B.recent_start_year + " (at least " + B.min_years + " are needed) to build a baseline yet.";
      panels.hidden = true;
    } else {
      panels.hidden = false;
      var bits = MEASURES.slice(0, 3).map(function (m) {
        var c = bc[m.key]; if (!c || !c.shift) return null;
        var sh = c.shift, sig = c.shift.p < 0.05;
        if (!sig) return m.noun + " is not significantly different (p = " + (sh.p < 0.001 ? "<0.001" : fmt(sh.p, 2)) + ")";
        return m.noun + " is " + fmt(Math.abs(sh.shift), 1) + " days " + (sh.shift > 0 ? m.pos : m.neg) + " (95% CI " + fmtDelta("days", sh.ci_low) + " to " + fmtDelta("days", sh.ci_high) + ")";
      }).filter(Boolean);
      el("baseSummary").textContent = "Compared with " + baseLbl + " (" + main.baseline.n + " well-observed seasons), the years since " + B.recent_start_year +
        " (" + main.recent.n + " seasons) show: " + bits.join("; ") + ". Each dot is one year; the shaded band is the baseline’s normal range.";
    }

    // ---- panels
    if (ok) MEASURES.slice(0, 3).forEach(function (m) {
      var c = bc[m.key]; if (!c || !c.baseline) return;
      var fit = (s.long_term || {})[m.fit], pts = { base: [], recent: [], mid: [] };
      hist.forEach(function (h) {
        var v = h[m.key]; if (v == null) return;
        (h.year >= B.start_year && h.year <= B.end_year ? pts.base : h.year >= B.recent_start_year ? pts.recent : pts.mid).push({ x: h.year, y: v });
      });
      var bm = c.baseline.mean, bsd = c.baseline.sd || 0;
      var plugin = {
        id: "baseDraw_" + m.key,
        beforeDatasetsDraw: function (chart) {
          var xs = chart.scales.x, ys = chart.scales.y, a = chart.chartArea, ctx = chart.ctx;
          ctx.save();
          ctx.fillStyle = "rgba(92,122,138,.20)";
          var top = ys.getPixelForValue(bm + bsd), bot = ys.getPixelForValue(bm - bsd);
          ctx.fillRect(a.left, top, a.right - a.left, bot - top);
          ctx.setLineDash([6, 4]); ctx.strokeStyle = BASE_COL; ctx.lineWidth = 1.5;
          ctx.beginPath(); ctx.moveTo(a.left, ys.getPixelForValue(bm)); ctx.lineTo(a.right, ys.getPixelForValue(bm)); ctx.stroke();
          ctx.setLineDash([2, 3]); ctx.strokeStyle = "#9FB0B2";
          [B.start_year - 0.5, B.recent_start_year - 0.5].forEach(function (yr) { var xv = xs.getPixelForValue(yr); ctx.beginPath(); ctx.moveTo(xv, a.top); ctx.lineTo(xv, a.bottom); ctx.stroke(); });
          var cp = (s.changepoints || {})[m.key];
          if (cp) {
            var xc = xs.getPixelForValue(cp.year - 0.5), sigCp = cp.p < 0.05;
            ctx.setLineDash(sigCp ? [] : [5, 4]); ctx.strokeStyle = sigCp ? "#B3261E" : "rgba(179,38,30,.45)"; ctx.lineWidth = sigCp ? 1.8 : 1.3;
            ctx.beginPath(); ctx.moveTo(xc, a.top); ctx.lineTo(xc, a.bottom); ctx.stroke();
          }
          ctx.restore();
        },
        afterDatasetsDraw: function (chart) {
          var cp = (s.changepoints || {})[m.key];
          if (cp) {                           // label drawn last so no data point hides it
            var c2 = chart.ctx, a2 = chart.chartArea, xc = chart.scales.x.getPixelForValue(cp.year - 0.5), sigCp = cp.p < 0.05;
            var label = sigCp ? "change point " + cp.year : "best candidate " + cp.year + " (p = " + (cp.p < 0.001 ? "<0.001" : fmt(cp.p, 2)) + ", not significant)";
            c2.save(); c2.font = "600 11px 'Public Sans', sans-serif"; c2.textBaseline = "top";
            var tw = c2.measureText(label).width, right = xc + tw + 12 > a2.right, bx = right ? xc - tw - 10 : xc + 3;
            c2.fillStyle = sigCp ? "#B3261E" : "#8A5A57"; c2.textAlign = "left"; c2.fillText(label, bx + 4, a2.top - 15); c2.restore();
          }
          if (!fit) return;
          var xs = chart.scales.x, ys = chart.scales.y, ctx = chart.ctx;
          var x0 = dispY, x1 = lastY;
          ctx.save(); ctx.lineWidth = 2.4; ctx.strokeStyle = isSig(fit) ? "#12262B" : "rgba(18,38,43,.35)";
          ctx.beginPath(); ctx.moveTo(xs.getPixelForValue(x0), ys.getPixelForValue(fit.slope * x0 + fit.intercept));
          ctx.lineTo(xs.getPixelForValue(x1), ys.getPixelForValue(fit.slope * x1 + fit.intercept)); ctx.stroke(); ctx.restore();
        }
      };
      var dot = function (label, data, col) { return { label: label, data: data, backgroundColor: col, borderColor: col, pointRadius: 3.6, pointHoverRadius: 5 }; };
      upsert("base_" + m.key, m.canvas, { type: "scatter", plugins: [plugin],
        data: { datasets: [dot("Baseline", pts.base, BASE_COL), dot("Between", pts.mid, "#9FB0B2"), dot("Recent", pts.recent, SILT)] },
        options: { responsive: true, maintainAspectRatio: false, layout: { padding: { top: 18 } },
          plugins: { legend: { display: false }, tooltip: { callbacks: { label: function (c) { return c.raw.x + ": " + fmtVal(m.kind, c.raw.y, 0); } } } },
          scales: {
            x: { type: "linear", min: Math.floor((B.start_year - 5) / 5) * 5 - 1, max: lastY + 2, grid: { display: false },
              ticks: { stepSize: 10, callback: function (v) { return v % 10 === 0 ? v : ""; }, maxRotation: 0 } },
            y: { grace: "8%", grid: { color: "#D5DEDD" }, ticks: { precision: 0, callback: function (v) { return m.kind === "date" ? doyLabel(v) : v; } },
              title: { display: true, text: m.kind === "date" ? "date" : "days" } } } } });
    });

    // ---- comparison table
    el("cmpTable").querySelector("thead").innerHTML = "<tr><th>Measure</th><th>Baseline</th><th>Comparison, " + B.recent_start_year + " onward</th><th>Shift (recent − baseline), 95% CI</th><th>Mann–Whitney p</th><th>Recent years beyond the baseline 10–90% range</th><th>Trend within the baseline, per decade</th></tr>";
    var unsteady = [];
    el("cmpTable").querySelector("tbody").innerHTML = MEASURES.map(function (m) {
      var c = bc[m.key];
      if (!c || !c.baseline || !c.recent) return '<tr class="weak"><td>' + m.label + '</td><td colspan="6">Not enough data</td></tr>';
      var cell = function (p, yrs) {
        return '<span style="white-space:nowrap">' + fmtVal(m.kind, p.mean) + (p.sd == null ? "" : " ± " + fmt(p.sd, m.kind === "m3s" ? 0 : 1) + (m.kind === "date" || m.kind === "days" ? " d" : "")) + "</span>" +
          "<small>n = " + p.n + (yrs ? ", " + p.years[0] + "–" + p.years[1] : "") + "</small>";
      };
      if (!c.enough) return '<tr class="weak"><td>' + m.label + "</td><td>" + cell(c.baseline, true) + "</td><td>" + cell(c.recent, true) + '</td><td colspan="4">Too few years in one period (need ' + B.min_years + ")</td></tr>";
      var sh = c.shift, sig = sh.p < 0.05;
      var word = sig ? (sh.shift > 0 ? m.pos : m.neg) : "no significant shift";
      var exp = (0.1 * c.recent.n).toFixed(1);
      var bt = c.baseline_trend, btxt = "–";
      if (bt) {
        var per = bt.slope * 10;
        btxt = fmtDelta(m.kind, per) + " (p = " + (Math.max(bt.p, bt.p_adj) < 0.001 ? "<0.001" : fmt(Math.max(bt.p, bt.p_adj), 2)) + ")";
        if (isSig(bt)) unsteady.push(m.label);
      }
      return "<tr><td>" + m.label + "</td><td>" + cell(c.baseline, true) + "</td><td>" + cell(c.recent, false) + '</td><td class="' + (sig ? "sig" : "") + '">' +
        fmtDelta(m.kind, sh.shift) + "<small>" + fmtDelta(m.kind, sh.ci_low).replace(/ .*$/, "") + " to " + fmtDelta(m.kind, sh.ci_high).replace(/ .*$/, "") + "; " + word + "</small></td><td>" +
        (sh.p < 0.001 ? "<0.001" : fmt(sh.p, 3)) + "</td><td>" + c.recent_above_p90 + " above, " + c.recent_below_p10 + " below<small>about " + exp + " of each expected by chance</small></td><td>" + btxt + "</td></tr>";
    }).join("");

    var have = {}; hist.forEach(function (h) { if (h.duration != null) have[h.year] = true; });
    var miss = function (a, b) { var o = []; for (var y = a; y <= b; y++) if (!have[y]) o.push(y); return o; };
    var mb = miss(B.start_year, B.end_year), mr = miss(B.recent_start_year, lastY);
    var list = function (a) { return a.length ? a.join(", ") : "none"; };
    el("cmpCoverage").textContent = "Years without a fully observed season (left out of the statistics): baseline " + B.start_year + "–" + B.end_year + ": " + list(mb) +
      " (" + (B.end_year - B.start_year + 1 - mb.length) + " of " + (B.end_year - B.start_year + 1) + " years usable); comparison " + B.recent_start_year + "–" + lastY + ": " + list(mr) + ".";

    // ---- Pettitt change-point table
    var cps = s.changepoints || {}, sigInBase = [];
    el("cpTable").querySelector("thead").innerHTML = "<tr><th>Measure</th><th>Most likely change point<small>first year of the new level</small></th><th>Pettitt p</th><th>Average before</th><th>Average after</th><th>Change</th><th>Years tested</th></tr>";
    el("cpTable").querySelector("tbody").innerHTML = MEASURES.map(function (m) {
      var c = cps[m.key];
      if (!c) return '<tr class="weak"><td>' + m.label + '</td><td colspan="6">Fewer than 10 observed years</td></tr>';
      var sig = c.p < 0.05, diff = c.after.mean - c.before.mean;
      if (sig && c.year > B.start_year && c.year <= B.end_year) sigInBase.push(m.label + " (" + c.year + ")");
      return '<tr class="' + (sig ? "" : "weak") + '"><td>' + m.label + '</td><td class="' + (sig ? "sig" : "") + '">' + c.year +
        '<small>' + (sig ? "supported" : "best candidate only, not significant") + '</small></td><td>' + (c.p < 0.001 ? "<0.001" : fmt(c.p, 3)) + "</td><td>" +
        fmtVal(m.kind, c.before.mean) + "<small>n = " + c.before.n + ", to " + c.last_before + "</small></td><td>" + fmtVal(m.kind, c.after.mean) +
        "<small>n = " + c.after.n + ", from " + c.year + "</small></td><td>" + fmtDelta(m.kind, diff) + "</td><td>" + c.n + "<small>" + c.first_year + "–" + c.last_year + "</small></td></tr>";
    }).join("");
    el("cpNote").textContent = "The Pettitt test finds the one year at which a series is most likely to have stepped to a new level, using ranks only, so it needs no normal distribution. It always names a candidate year, so only a small p-value (below 0.05) supports a real shift. It looks for a single abrupt step: a steady drift can also trigger it, and it assumes the years are independent. The p-value is the standard approximation. It uses every well-observed year on record, not only the baseline and comparison years." +
      (sigInBase.length ? " Caution: a significant change point falls inside your baseline period for " + sigInBase.join(", ") + ", so the baseline spans two different levels for those measures; a baseline ending before that year would be cleaner." : "");

    el("cmpNote").textContent = "Baseline: seasons from " + B.start_year + "–" + B.end_year + " in which both the start and the end were observed, so years with gaps near the reversals are left out. " +
      "Shift is the Hodges–Lehmann estimate, the median of every recent-minus-baseline difference, and p is from a Mann–Whitney test; neither assumes a normal distribution. " +
      "‘Beyond the baseline range’ counts recent years above the baseline’s 90th or below its 10th percentile. " +
      (unsteady.length ? "Caution: the baseline itself shows a significant trend for " + unsteady.join(", ") + ", so it is not a steady reference for those measures. " : "") +
      "A baseline is a reference period, not a record free of change: the first large upstream dams on the Mekong were commissioned from the 1990s, so the baseline may already carry some of that signal, and older gauge records may differ in practice, datum or quality. The comparison years start after the baseline ends so the two samples do not overlap. Six measures are tested without correction for multiple tests.";
  }


  // ---------------- lake water budget ----------------
  var WB_MONTHS = [5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3, 4];
  var MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var WB_COL = { tsr_in: "#B0601D", trib: "#3E8E6A", prec: "#7FB2D6", resid_in: "#9AA7A9", tsr_out: "#1B6B8A", evap: "#C8A24A", resid_out: "#B7C0C2" };
  var WB_LAB = { tsr_in: "Tonle Sap River, in", trib: "Tributaries", prec: "Rain on the lake", resid_in: "Unexplained, in", tsr_out: "Tonle Sap River, out", evap: "Evaporation", resid_out: "Unexplained, out" };

  function wbPeriod(w, sel) {
    if (sel === "avg") {
      var cl = w.climatology || [], tot = {};
      ["tsr_in", "tsr_out", "trib", "prec", "evap", "resid_in", "resid_out", "dv"].forEach(function (k) {
        tot[k] = cl.reduce(function (a, c) { return a + (c[k] || 0); }, 0);
      });
      return { totals: tot, months: WB_MONTHS.map(function (m) { var c = cl.filter(function (x) { return x.m === m; })[0]; return c || null; }) };
    }
    var y = parseInt(sel, 10), a = (w.annual || []).filter(function (x) { return x.year === y; })[0];
    return { totals: a, months: WB_MONTHS.map(function (m) { var c = (w.monthly || []).filter(function (x) { return x.year === y && x.m === m; })[0]; return c || null; }) };
  }

  function renderWB() {
    var w = state.wb, sec = el("wbSec");
    var none = !w || w.empty || !(w.annual || []).length;
    el("wbEmpty").hidden = !none; el("wbDataBlock").hidden = !w || !(w.series || []).length;
    if (none) { sec.hidden = true; if (w && (w.series || []).length) renderWBTables(w, true); return; }
    sec.hidden = false;
    var sel = el("wbYear"), prev = sel.value, full = w.complete_years || [];
    if (!sel.options.length) {
      var opts = [];
      if (full.length) opts.push(["avg", "Average of complete years (" + full[0] + "–" + (full[full.length - 1] + 1) + ")"]);
      w.annual.slice().reverse().forEach(function (a) { opts.push([String(a.year), a.label + (a.complete ? "" : " (partial: " + a.days + " days)")]); });
      sel.innerHTML = opts.map(function (o) { return '<option value="' + o[0] + '">' + o[1] + "</option>"; }).join("");
      sel.value = full.length ? "avg" : opts[0][0];
      sel.addEventListener("change", drawWB);
    } else if (prev) sel.value = prev;
    drawWB();
    renderWBTables(w);
  }

  function drawWB() {
    var w = state.wb, per = wbPeriod(w, el("wbYear").value), grid = { color: "#D5DEDD" };
    var labels = WB_MONTHS.map(function (m) { return MONTH_NAMES[m - 1]; });
    var val = function (k, sign) { return per.months.map(function (c) { return c ? sign * c[k] : null; }); };
    var ds = [["tsr_in", 1], ["trib", 1], ["prec", 1], ["resid_in", 1], ["tsr_out", -1], ["evap", -1], ["resid_out", -1]].map(function (d) {
      return { type: "bar", label: WB_LAB[d[0]], data: val(d[0], d[1]), backgroundColor: WB_COL[d[0]], stack: "s", borderWidth: 0 };
    });
    ds.push({ type: "line", label: "Change in lake volume", data: per.months.map(function (c) { return c ? c.dv : null; }), borderColor: "#12262B", backgroundColor: "#12262B",
      borderWidth: 2.2, pointRadius: 3, tension: 0.25, spanGaps: false, order: 0 });
    upsert("wbMonthly", "wbMonthly", { type: "bar", data: { labels: labels, datasets: ds },
      options: { responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
        plugins: { legend: { display: false }, tooltip: { callbacks: { label: function (c) { return c.dataset.label + ": " + (c.parsed.y == null ? "no data" : fmt(Math.abs(c.parsed.y), 2) + " km³" + (c.parsed.y < 0 && c.dataset.type !== "line" ? " (out)" : "")); } } } },
        scales: { x: { stacked: true, grid: { display: false } }, y: { stacked: true, grid: grid, title: { display: true, text: "km³ per month (+ into the lake)" } } } } });

    var t = per.totals, inK = ["tsr_in", "trib", "prec", "resid_in"], outK = ["tsr_out", "evap", "resid_out"];
    var totIn = inK.reduce(function (a, k) { return a + t[k]; }, 0), totOut = outK.reduce(function (a, k) { return a + t[k]; }, 0);
    var mk = function (k, side) { return { label: WB_LAB[k], data: [side === 0 ? t[k] : 0, side === 1 ? t[k] : 0], backgroundColor: WB_COL[k], stack: "x", borderWidth: 0 }; };
    upsert("wbShares", "wbShares", { type: "bar", data: { labels: ["Water in (" + fmt(totIn, 1) + " km³)", "Water out (" + fmt(totOut, 1) + " km³)"],
        datasets: inK.map(function (k) { return mk(k, 0); }).concat(outK.map(function (k) { return mk(k, 1); })) },
      options: { indexAxis: "y", responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false },
        tooltip: { callbacks: { label: function (c) { var tot = c.dataIndex === 0 ? totIn : totOut; return c.parsed.x ? c.dataset.label + ": " + fmt(c.parsed.x, 1) + " km³ (" + fmt(100 * c.parsed.x / tot, 0) + "%)" : null; } } } },
        scales: { x: { stacked: true, grid: grid, title: { display: true, text: "km³" } }, y: { stacked: true, grid: { display: false } } } } });
  }

  function renderWBTables(w, coverageOnly) {
    var ref = w.reference || {};
    if (coverageOnly) { fillSeriesTable(w); return; }
    el("wbAnnual").querySelector("thead").innerHTML = "<tr><th>Year (May–Apr)</th><th>Days</th><th>River in</th><th>Tributaries</th><th>Rain</th><th>Unexpl. in</th><th>Total in</th><th>River out</th><th>Evap.</th><th>Unexpl. out</th><th>Total out</th><th>Volume change</th><th>Net unexplained, % of inflow</th></tr>";
    var rows = w.annual.slice().reverse().map(function (a) {
      var ti = a.tsr_in + a.trib + a.prec + a.resid_in, to = a.tsr_out + a.evap + a.resid_out;
      return '<tr class="' + (a.complete ? "" : "part") + '"><td>' + a.year + (a.complete ? "" : "*") + "</td><td>" + a.days + "</td><td>" + fmt(a.tsr_in, 1) + "</td><td>" + fmt(a.trib, 1) + "</td><td>" + fmt(a.prec, 1) +
        "</td><td>" + fmt(a.resid_in, 1) + "</td><td><strong>" + fmt(ti, 1) + "</strong></td><td>" + fmt(a.tsr_out, 1) + "</td><td>" + fmt(a.evap, 1) + "</td><td>" + fmt(a.resid_out, 1) +
        "</td><td><strong>" + fmt(to, 1) + "</strong></td><td>" + (a.dv > 0 ? "+" : "") + fmt(a.dv, 1) + "</td><td>" + (a.resid_pct_of_inflow == null ? "–" : fmt(a.resid_pct_of_inflow, 0) + "%") + "</td></tr>";
    });
    rows.push('<tr class="ref"><td>' + (ref.label || "Reference") + '</td><td>–</td><td>' + fmt(ref.tsr_in, 1) + "</td><td>" + fmt(ref.trib, 1) + "</td><td>" + fmt(ref.prec, 1) + "</td><td>" + fmt(ref.ovr_in, 1) +
      " (overland)</td><td>" + fmt(ref.total_in, 1) + "</td><td>" + fmt(ref.tsr_out, 1) + "</td><td>" + fmt(ref.evap, 1) + "</td><td>" + fmt(ref.ovr_out, 1) + " (overland)</td><td>" + fmt(ref.total_out, 1) +
      "</td><td>–</td><td>" + fmt(ref.balance, 1) + " km³ gap</td></tr>");
    el("wbAnnual").querySelector("tbody").innerHTML = rows.join("");
    el("wbAnnualNote").textContent = "All values in km³ per year. * = partial year, excluded from averages. Net unexplained is the unexplained inflow minus the unexplained outflow, as a share of the explained inflow (river plus tributaries plus rain). The reference row is the published 1997–2004 mean, where overland flow came from a hydrodynamic model; its last cell is the paper’s own inflow-minus-outflow gap, not a comparable quantity.";

    el("wbCatch").querySelector("thead").innerHTML = "<tr><th>Catchment</th><th>Source of flow</th><th>Area (km²)</th><th>Mean flow to the lake (km³/yr)</th></tr>";
    el("wbCatch").querySelector("tbody").innerHTML = (w.catchments || []).map(function (c) {
      return "<tr><td>" + c.name + "</td><td>" + (c.status === "gauged" ? "Stage gauge at " + c.gauge + " and rating curve" : "Not gauged here: estimated from the other catchments") + "</td><td>" + fmtInt(c.area) + "</td><td>" + (c.trib_km3_yr == null ? "–" : fmt(c.trib_km3_yr, 2)) + "</td></tr>";
    }).join("");

    var d = w.diagnostics || {}, items = [];
    var rain = d.rain_mm_per_year || {}, rv = Object.keys(rain).filter(function (k) { return rain[k] != null; });
    if (rv.length) items.push("Rain gauges, mean per year: " + rv.map(function (k) { return k + " " + fmtInt(rain[k]) + " mm"; }).join("; ") + ". Kummu et al. used 1,290 mm per year for the lake.");
    if (d.mean_net_residual_km3_yr != null) items.push("Mean net unexplained flow in complete years: " + (d.mean_net_residual_km3_yr > 0 ? "+" : "") + fmt(d.mean_net_residual_km3_yr, 1) + " km³ per year (positive = the budget needs more water in than the terms supply). Kummu et al. found about 5.5 km³ per year of inflow in excess of outflow and put overland flow at 2.5 km³ each way.");
    if (d.implied_ungauged_factor != null && d.implied_ungauged_factor > 0) items.push("Tributary flow from ungauged catchments would need to be " + fmt(d.implied_ungauged_factor, 2) + " times the current estimate for the mean unexplained term to be zero. A value far from 1 points to a problem in some term, not only in the ungauged runoff.");
    var cs = (w.catchments || []).filter(function (c) { return c.trib_km3_yr != null; }), ct = cs.reduce(function (a, c) { return a + c.trib_km3_yr; }, 0);
    if (ct > 0) {
      var top = cs.slice().sort(function (a, b) { return b.trib_km3_yr - a.trib_km3_yr; }).slice(0, 3);
      items.push("Tributary flow into the lake averages " + fmt(ct, 1) + " km³ per year in complete years (Kummu et al. 1997–2004: 29.1 km³ in Table III). Largest shares: " +
        top.map(function (c) { return c.name + " " + fmt(100 * c.trib_km3_yr / ct, 0) + "%"; }).join(", ") +
        ". Kummu et al. found Sen about 32% and Chinit, Sangker, Pursat and Baribor 10% or more each, with the rest below 1 km³ per year." +
        (100 * top[0].trib_km3_yr / ct > 40 ? ' <span class="warn">One catchment dominates, which usually means a gauge reading or rating is off for it.</span>' : ""));
    }
    var wl = d.wl_min_max || {}, wk = Object.keys(wl);
    if (wk.length) items.push("Lake level at Kompong Luong in the last complete year (" + wk[wk.length - 1] + "): " + wl[wk[wk.length - 1]][0] + " to " + wl[wk[wk.length - 1]][1] + " m. Kummu et al. found 1.2–1.5 m at the driest time and 6.9–10.4 m at the peak.");
    el("wbChecks").innerHTML = items.map(function (t) { return "<li>" + t + "</li>"; }).join("");

    fillSeriesTable(w);
  }

  function fillSeriesTable(w) {
    el("wbSeries").querySelector("thead").innerHTML = "<tr><th>Series</th><th>Type</th><th>First day</th><th>Latest day</th><th>Days stored</th></tr>";
    el("wbSeries").querySelector("tbody").innerHTML = (w.series || []).map(function (x) {
      return '<tr class="' + (x.ok ? "" : "weak") + '"><td>' + x.name + (x.river ? " (" + x.river + ")" : "") + "</td><td>" + (x.kind === "level" ? "stage" : "rainfall") + "</td><td>" + (x.first ? fmtDate(x.first) : "–") + "</td><td>" + (x.last ? fmtDate(x.last) : "–") +
        "</td><td>" + x.days + (x.ok ? "" : " (last fetch failed)") + "</td></tr>";
    }).join("");
  }

  function renderYears(s) {
    var t = el("yearTable");
    t.querySelector("thead").innerHTML = "<tr><th>Year</th><th>Days with data</th><th>Inflow km³</th><th>Outflow km³</th><th>Net to lake km³</th><th>Peak inflow m³/s</th><th>Peak outflow m³/s</th></tr>";
    t.querySelector("tbody").innerHTML = s.annual.slice().reverse().map(function (a) {
      return "<tr><td>" + a.year + "</td><td>" + a.days_with_data + "</td><td>" + fmt(a.inflow_km3, 1) + "</td><td>" + fmt(a.outflow_km3, 1) +
        "</td><td>" + (a.net_km3 > 0 ? "+" : "") + fmt(a.net_km3, 1) + "</td><td>" + fmtInt(a.peak_inflow_m3s) + " <small>" + (a.peak_inflow_date ? fmtDate(a.peak_inflow_date) : "") +
        "</small></td><td>" + fmtInt(a.peak_outflow_m3s) + " <small>" + (a.peak_outflow_date ? fmtDate(a.peak_outflow_date) : "") + "</small></td></tr>";
    }).join("");
  }

  document.querySelectorAll(".range button").forEach(function (b) {
    b.addEventListener("click", function () {
      document.querySelectorAll(".range button").forEach(function (x) { x.classList.remove("on"); });
      b.classList.add("on");
      state.days = parseInt(b.getAttribute("data-days"), 10);
      if (state.rows.length) renderCharts();
    });
  });


  // ---------------- tabs ----------------
  var TAB_IDS = ["current", "balance", "trends", "methods"];
  function resizeCharts() {
    if (!window.Chart || !Chart.instances) return;
    Object.keys(Chart.instances).forEach(function (k) { try { Chart.instances[k].resize(); } catch (e) { /* chart already destroyed */ } });
  }
  function showTab(id, updateHash) {
    if (TAB_IDS.indexOf(id) < 0) id = "current";
    TAB_IDS.forEach(function (t) {
      var on = t === id, b = el("tab-" + t);
      b.setAttribute("aria-selected", on ? "true" : "false");
      b.tabIndex = on ? 0 : -1;
      el("panel-" + t).hidden = !on;
    });
    if (updateHash && location.hash !== "#" + id) history.replaceState(null, "", "#" + id);
    var top = el("mast").offsetHeight;
    if (window.scrollY > top) window.scrollTo(0, top);
    resizeCharts();          // charts drawn while their tab was hidden need a size
  }
  document.querySelectorAll("[data-tab]").forEach(function (b) {
    b.addEventListener("click", function () { showTab(b.getAttribute("data-tab"), true); });
    b.addEventListener("keydown", function (e) {
      var i = TAB_IDS.indexOf(b.getAttribute("data-tab")), n = null;
      if (e.key === "ArrowRight") n = (i + 1) % TAB_IDS.length;
      else if (e.key === "ArrowLeft") n = (i + TAB_IDS.length - 1) % TAB_IDS.length;
      else if (e.key === "Home") n = 0;
      else if (e.key === "End") n = TAB_IDS.length - 1;
      if (n != null) { e.preventDefault(); showTab(TAB_IDS[n], true); el("tab-" + TAB_IDS[n]).focus(); }
    });
  });
  document.querySelectorAll("[data-tab-link]").forEach(function (a) {
    a.addEventListener("click", function (e) { e.preventDefault(); showTab(a.getAttribute("data-tab-link"), true); });
  });
  document.querySelectorAll(".jump").forEach(function (a) {
    a.addEventListener("click", function (e) { e.preventDefault(); var t = el(a.getAttribute("data-target")); if (t) t.scrollIntoView(); });
  });
  window.addEventListener("hashchange", function () { showTab(location.hash.slice(1), false); });
  showTab(TAB_IDS.indexOf(location.hash.slice(1)) >= 0 ? location.hash.slice(1) : "current", false);

  load();
})();
