(function () {
  "use strict";
  var SILT = "#B0601D", LAKE = "#1B6B8A";
  var state = { rows: [], summary: null, days: 365, flowChart: null, levelChart: null, seasonChart: null, annualChart: null, timingChart: null };

  var fmtInt = function (n) { return n == null ? "–" : Math.round(n).toLocaleString("en-GB"); };
  var fmt = function (n, d) { return n == null ? "–" : Number(n).toFixed(d == null ? 2 : d); };
  var fmtDate = function (s) {
    if (!s) return "–";
    var d = new Date(s + "T00:00:00Z");
    return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
  };
  var el = function (id) { return document.getElementById(id); };
  var tag = function (dir) {
    var t = dir === "in" ? "Inflow" : dir === "out" ? "Outflow" : "Slack";
    return '<span class="tag ' + dir + '">' + t + "</span>";
  };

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
      fetch("data/flows.csv", { cache: "no-cache" }).then(function (r) { return r.ok ? r.text() : ""; }),
      fetch("data/summary.json", { cache: "no-cache" }).then(function (r) { return r.ok ? r.json() : null; })
    ]).then(function (res) {
      state.rows = res[0] ? parseCSV(res[0]) : [];
      state.summary = res[1];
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
    renderHero(s); renderBanner(s); renderCharts(); renderTrends(s); renderLongTerm(s); renderYears(s); renderTable();
    el("stamp").textContent = "Latest complete day: " + fmtDate(s.latest.date) + ". Page data rebuilt " +
      new Date(s.generated_at).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) + ".";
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
      html += '<line x1="' + x1 + '" y1="196" x2="' + x2 + '" y2="196" stroke="' + (dir === "in" ? SILT : "#6BBAD6") +
              '" stroke-width="4" marker-end="url(#head-' + dir + ')"/>' +
              '<text class="node-unit" x="480" y="222" text-anchor="middle">' + (dir === "in" ? "into the lake" : "out of the lake") + "</text>";
    }
    g.innerHTML = html;

    var chg = s.change_7d_m3s, last = s.reversals.length ? s.reversals[s.reversals.length - 1] : null;
    var facts = [
      ["Discharge", (L.q_m3s > 0 ? "+" : L.q_m3s < 0 ? "−" : "") + fmtInt(q) + " m³/s", "positive = into the lake"],
      ["Level difference", fmt(L.gradient_m) + " m", "Phnom Penh minus Kompong Luong"],
      ["Flux index F", fmt(L.F, 1), "from the slide-3 equation"],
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

  function slice() {
    var rows = state.rows;
    if (state.days > 0 && rows.length) {
      var end = new Date(rows[rows.length - 1].date + "T00:00:00Z").getTime() - state.days * 864e5;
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

  function renderCharts() {
    var rows = slice(), labels = rows.map(function (r) { return r.date; });
    var agg = rows.length && state.rows.length > rows.length && rows.length > 1 ? "averaged" : "";
    el("flowNote").textContent = agg && state.days === 0 ? "Long ranges are averaged into about 1,500 points so the chart stays readable." : "";
    Chart.defaults.font.family = '"Public Sans", system-ui, sans-serif';
    Chart.defaults.color = "#44585C";
    var xopt = { ticks: { maxTicksLimit: 9, maxRotation: 0 }, grid: { display: false } };

    var q = rows.map(function (r) { return r.q_m3s; });
    var fd = { labels: labels, datasets: [{
      label: "Discharge (m³/s)", data: q, borderWidth: 1.5, pointRadius: 0, tension: 0.2, spanGaps: false,
      fill: { target: "origin", above: "rgba(176,96,29,.35)", below: "rgba(27,107,138,.35)" },
      segment: { borderColor: function (c) { return (c.p0.parsed.y + c.p1.parsed.y) >= 0 ? SILT : LAKE; } }
    }] };
    var fopts = {
      responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false },
      plugins: { legend: { display: false }, tooltip: { callbacks: { label: function (c) {
        var v = c.parsed.y; return v == null ? "no data" : (v >= 0 ? "Into lake: " : "Out of lake: ") + fmtInt(Math.abs(v)) + " m³/s"; } } } },
      scales: { x: xopt, y: { title: { display: true, text: "m³/s (+ into lake)" }, grid: { color: "#D5DEDD" } } }
    };
    if (state.flowChart) { state.flowChart.data = fd; state.flowChart.update(); }
    else state.flowChart = new Chart(el("flowChart"), { type: "line", data: fd, options: fopts });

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

    var rev = s.reversals.slice().reverse().slice(0, 12).map(function (e) {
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
    el("seasonNote").textContent = "Record from " + fmtDate(s.first_date) + ": up to " + maxYears + " years for each date of the year.";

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
    var timing = s.reversal_timing || [];
    el("annualChart").parentNode.hidden = full.length < 2;
    el("timingChart").parentNode.hidden = timing.length < 2;
    if (full.length >= 2) upsert("annualChart", "annualChart", { type: "bar",
      data: { labels: full.map(function (a) { return a.year; }), datasets: [
        { label: "Into lake", data: full.map(function (a) { return a.inflow_km3; }), backgroundColor: SILT },
        { label: "Out of lake", data: full.map(function (a) { return a.outflow_km3; }), backgroundColor: LAKE }] },
      options: { responsive: true, maintainAspectRatio: false,
        plugins: { legend: { position: "top", align: "start", labels: { boxWidth: 12 } }, tooltip: { callbacks: { label: function (c) { return c.dataset.label + ": " + fmt(c.parsed.y, 1) + " km³"; } } } },
        scales: { x: { ticks: { maxTicksLimit: 10, maxRotation: 0 }, grid: { display: false } }, y: { title: { display: true, text: "km³ per year" }, grid: grid } } } });
    if (timing.length >= 2) upsert("timingChart", "timingChart", { type: "line",
      data: { labels: timing.map(function (t) { return t.year; }), datasets: [
        { label: "Turns to inflow", data: timing.map(function (t) { return t.to_in_doy; }), borderColor: SILT, backgroundColor: SILT, borderWidth: 1.5, pointRadius: 3 },
        { label: "Turns to outflow", data: timing.map(function (t) { return t.to_out_doy; }), borderColor: LAKE, backgroundColor: LAKE, borderWidth: 1.5, pointRadius: 3 }] },
      options: { responsive: true, maintainAspectRatio: false,
        plugins: { legend: { position: "top", align: "start", labels: { boxWidth: 12 } }, tooltip: { callbacks: { label: function (c) { return c.dataset.label + ": " + (c.parsed.y == null ? "–" : doyLabel(c.parsed.y)); } } } },
        scales: { x: { ticks: { maxTicksLimit: 10, maxRotation: 0 }, grid: { display: false } }, y: { ticks: { callback: function (v) { return doyLabel(v); } }, grid: grid } } } });

    var L = s.long_term || {};
    var rows = [
      ["Turn to inflow (date)", L.to_in_days_per_yr, "days", 1, true],
      ["Turn to outflow (date)", L.to_out_days_per_yr, "days", 1, true],
      ["Length of inflow season", L.season_days_per_yr, "days", 1, false],
      ["Water into the lake each year", L.inflow_km3_per_yr, "km³", 1, false],
      ["Water out of the lake each year", L.outflow_km3_per_yr, "km³", 1, false],
      ["Peak inflow", L.peak_inflow_m3s_per_yr, "m³/s", 0, false]
    ].filter(function (r) { return r[1]; });
    el("ltTable").querySelector("thead").innerHTML = "<tr><th>Measure</th><th>Change per decade</th><th>Direction</th><th>Fit (r²)</th><th>Years</th></tr>";
    el("ltTable").querySelector("tbody").innerHTML = rows.map(function (r) {
      var perDec = r[1].slope * 10, weak = r[1].r2 < 0.2;
      var word = Math.abs(perDec) < 0.05 * (r[2] === "m³/s" ? 100 : 1) ? "no change" :
        r[4] ? (perDec > 0 ? "later" : "earlier") : (perDec > 0 ? "increasing" : "decreasing");
      return '<tr class="' + (weak ? "weak" : "") + '"><td>' + r[0] + "</td><td>" + (perDec > 0 ? "+" : "−") + fmt(Math.abs(perDec), r[3]) + " " + r[2] +
        "</td><td>" + (weak ? "no clear trend" : word) + "</td><td>" + fmt(r[1].r2, 2) + "</td><td>" + r[1].n + "</td></tr>";
    }).join("") || '<tr><td colspan="5">Need at least 5 complete years of data.</td></tr>';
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

  function renderTable() {
    var t = el("dataTable");
    t.querySelector("thead").innerHTML = "<tr><th>Date</th><th>Phnom Penh m</th><th>Prek Kdam m</th><th>Kompong Luong m</th><th>Level difference m</th><th>F</th><th>Direction</th><th>Discharge m³/s</th></tr>";
    t.querySelector("tbody").innerHTML = state.rows.slice(-30).reverse().map(function (r) {
      return "<tr><td>" + fmtDate(r.date) + "</td><td>" + fmt(r.wl_pp) + "</td><td>" + fmt(r.wl_pk) + "</td><td>" + fmt(r.wl_kl) + "</td><td>" +
        fmt(r.gradient_m) + "</td><td>" + fmt(r.F, 1) + "</td><td>" + (r.direction ? tag(r.direction) : "–") + "</td><td>" +
        (r.q_m3s == null ? "–" : (r.q_m3s > 0 ? "+" : "") + fmtInt(r.q_m3s)) + "</td></tr>";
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

  load();
})();
