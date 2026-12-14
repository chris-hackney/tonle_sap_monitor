"""Daily water balance of Tonle Sap Lake after Kummu et al. (2014), built from the gauges now available.

    dV = Q_TSR + Q_TRIB + Q_PREC - Q_EVAP + residual            (all km3/day; + = into the lake)

  V, A      lake volume and area from the Kompong Luong level (Eqs. 2-3, erratum applied)
  Q_TSR     Tonle Sap River flow from the three-gauge model already on this site
  Q_TRIB    tributaries: rating curves (Table S2) on stage gauges, scaled from the gauged to the whole catchment
            (Eq. 8), minus the flooded part (Eq. 9, Table S3). Catchments without a usable gauge get the median
            specific discharge of the gauged ones.
  Q_PREC    mean rain over the available rain gauges x lake area (Eq. 10)
  Q_EVAP    pan-evaporation climatology x lake area (Eq. 11)
  residual  everything else: overland Mekong exchange, groundwater, and all errors in the terms above
"""
import csv, json
from calendar import monthrange
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean, median

import wb_params as P
import wb_fetch

SEC_PER_DAY = 86400.0
M3_PER_KM3 = 1e9
COMPLETE_DAYS = 350          # a hydrological year with fewer balanced days is shown but flagged partial


def _read_flows(path):
    out = {}
    with Path(path).open(newline="") as f:
        for r in csv.DictReader(f):
            if r["wl_kl"] and r["q_m3s"]:
                out[r["date"]] = (float(r["wl_kl"]), float(r["q_m3s"]))
    return out


def hydro_year(d):
    """Kummu's hydrological year runs 1 May - 30 April and is named for the year it starts in."""
    return d.year if d.month >= 5 else d.year - 1


def day_balance(wl, q_tsr, rain_mm, month, days_in_month, levels, wbc):
    """One day's terms in km3, or None if no tributary gauge is available."""
    area = P.lake_area_km2(wl)
    sc = 1e-6                                           # mm over km2 -> km3
    gauged = {}
    for name, (key, fn) in P.RATINGS.items():
        h = levels.get(key)
        if h is None:
            continue
        a_tot, a_obs = P.CATCHMENTS[name]
        gauged[name] = fn(h, wl) * a_tot / a_obs        # Eq. 8: whole-catchment discharge, m3/s
    if not gauged:
        return None
    spec = [g / P.CATCHMENTS[n][0] for n, g in gauged.items()]
    if wbc.get("transfer_method", "median") == "area_weighted":
        ref = sum(gauged.values()) / sum(P.CATCHMENTS[n][0] for n in gauged)
    else:
        ref = median(spec)
    fac = wbc.get("ungauged_factor", 1.0)
    trib, trib_g, per = 0.0, 0.0, {}
    for name, (a_tot, _) in P.CATCHMENTS.items():
        is_g = name in gauged
        q_tot = gauged[name] if is_g else ref * a_tot * fac
        q = q_tot * (a_tot - P.flooded_area_km2(name, wl)) / a_tot      # Eq. 9
        v = q * SEC_PER_DAY / M3_PER_KM3
        per[name] = v
        trib += v
        trib_g += v if is_g else 0.0
    return {
        "area": area, "volume": P.lake_volume_km3(wl),
        "tsr": q_tsr * SEC_PER_DAY / M3_PER_KM3,
        "trib": trib, "trib_gauged": trib_g, "per": per,
        "prec": rain_mm * area * sc,
        "evap": P.EVAP_MM_MONTH[month - 1] / days_in_month * area * sc,
    }


def run(cfg, data_dir, status=None, generated_at=""):
    wbc = cfg.get("waterbalance")
    data_dir = Path(data_dir)
    if not wbc:
        return None
    flows = _read_flows(data_dir / "flows.csv") if (data_dir / "flows.csv").exists() else {}
    store = wb_fetch.load_store(data_dir)
    scfg = wbc["series"]
    levels, rains = defaultdict(dict), defaultdict(dict)
    for (d, k), (v, n) in store.items():
        s = scfg.get(k)
        if not s:
            continue
        if s["kind"] == "level":
            levels[k][d] = v + s.get("level_offset_m", 0.0)
        else:
            rains[k][d] = v
    rain_days = sorted({d for v in rains.values() for d in v})
    out = {"generated_at": generated_at, "series": [], "annual": [], "monthly": [], "climatology": [], "catchments": [],
           "reference": P.KUMMU_REFERENCE, "diagnostics": {}, "notes": [], "empty": True}
    for k, s in scfg.items():
        d = sorted(dd for (dd, kk) in store if kk == k)
        st = (status or {}).get(k, {})
        out["series"].append({"key": k, "name": s["name"], "kind": s["kind"], "river": s.get("river"),
                              "catchment": s.get("catchment"), "first": d[0] if d else None, "last": d[-1] if d else None,
                              "days": len(d), "ok": st.get("ok", bool(d)), "error": st.get("error")})
    if not rain_days or not flows:
        (data_dir / "waterbalance.json").write_text(json.dumps(out, indent=1))
        return out

    w_rain = {k: scfg[k].get("weight", 1.0) for k in rains}
    rows, prev = [], None
    for ds in sorted(d for d in flows if d >= rain_days[0]):
        wl, q = flows[ds]
        date = datetime.strptime(ds, "%Y-%m-%d")
        rv = [(rains[k][ds], w_rain[k]) for k in rains if ds in rains[k]]
        lv = {k: v[ds] for k, v in levels.items() if ds in v}
        if not rv:
            prev = None
            continue
        rain = sum(v * w for v, w in rv) / sum(w for _, w in rv)
        b = day_balance(wl, q, rain, date.month, monthrange(date.year, date.month)[1], lv, wbc)
        if b is None:
            prev = None
            continue
        dv = None
        if prev and (date - prev[0]).days == 1:
            dv = b["volume"] - prev[1]
        prev = (date, b["volume"])
        if dv is None:
            continue
        b.update({"date": ds, "wl": wl, "dv": dv, "rain_mm": rain, "n_rain": len(rv), "n_trib": len(lv)})
        b["resid"] = dv - (b["tsr"] + b["trib"] + b["prec"] - b["evap"])
        rows.append(b)
    out["empty"] = not rows
    if not rows:
        (data_dir / "waterbalance.json").write_text(json.dumps(out, indent=1))
        return out

    # ---- daily CSV (for researchers; the page reads the JSON)
    names = list(P.CATCHMENTS)
    with (data_dir / "waterbalance_daily.csv").open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["date", "wl_kl_m", "area_km2", "volume_km3", "dV_km3", "tsr_km3", "trib_km3", "trib_gauged_km3",
                    "prec_km3", "evap_km3", "residual_km3", "rain_mm", "n_rain_gauges", "n_trib_gauges"] + ["trib_" + n for n in names])
        for r in rows:
            w.writerow([r["date"], f"{r['wl']:.3f}", f"{r['area']:.0f}", f"{r['volume']:.3f}", f"{r['dv']:.4f}", f"{r['tsr']:.4f}",
                        f"{r['trib']:.4f}", f"{r['trib_gauged']:.4f}", f"{r['prec']:.4f}", f"{r['evap']:.4f}", f"{r['resid']:.4f}",
                        f"{r['rain_mm']:.2f}", r["n_rain"], r["n_trib"]] + [f"{r['per'][n]:.5f}" for n in names])

    # ---- aggregate to hydrological years and months
    comp = ["tsr_in", "tsr_out", "trib", "trib_gauged", "prec", "evap", "resid_in", "resid_out", "dv"]
    def split(r):
        return {"tsr_in": max(r["tsr"], 0), "tsr_out": max(-r["tsr"], 0), "trib": r["trib"], "trib_gauged": r["trib_gauged"],
                "prec": r["prec"], "evap": r["evap"], "resid_in": max(r["resid"], 0), "resid_out": max(-r["resid"], 0), "dv": r["dv"]}
    yr, mo = defaultdict(lambda: defaultdict(float)), defaultdict(lambda: defaultdict(float))
    ycount, mcount = defaultdict(int), defaultdict(int)
    per_y = defaultdict(lambda: defaultdict(float))
    for r in rows:
        d = datetime.strptime(r["date"], "%Y-%m-%d")
        hy = hydro_year(d)
        for k, v in split(r).items():
            yr[hy][k] += v
            mo[(hy, d.month)][k] += v
        for n, v in r["per"].items():
            per_y[hy][n] += v
        ycount[hy] += 1
        mcount[(hy, d.month)] += 1
    net_resid = lambda x: x["resid_in"] - x["resid_out"]
    for hy in sorted(yr):
        y = yr[hy]
        tot_in = y["tsr_in"] + y["trib"] + y["prec"] + y["resid_in"]
        out["annual"].append({"year": hy, "label": f"May {hy} – Apr {hy + 1}", "days": ycount[hy], "complete": ycount[hy] >= COMPLETE_DAYS,
                              **{k: round(y[k], 3) for k in comp}, "resid_net": round(net_resid(y), 3),
                              "total_in": round(tot_in, 3), "resid_pct_of_inflow": round(100 * net_resid(y) / (y["tsr_in"] + y["trib"] + y["prec"]), 1)
                              if (y["tsr_in"] + y["trib"] + y["prec"]) else None})
    for (hy, m) in sorted(mo, key=lambda t: (t[0], (t[1] - 5) % 12)):
        out["monthly"].append({"year": hy, "m": m, "days": mcount[(hy, m)], "complete": mcount[(hy, m)] >= monthrange(hy if m >= 5 else hy + 1, m)[1] - 1,
                               **{k: round(mo[(hy, m)][k], 3) for k in comp}})
    full = [a["year"] for a in out["annual"] if a["complete"]]
    for m in [5, 6, 7, 8, 9, 10, 11, 12, 1, 2, 3, 4]:
        sel = [mo[(hy, m)] for hy in full if (hy, m) in mo]
        if sel:
            out["climatology"].append({"m": m, "n": len(sel), **{k: round(mean(s[k] for s in sel), 3) for k in comp}})
    out["first_day"], out["last_day"] = rows[0]["date"], rows[-1]["date"]
    out["complete_years"] = full

    # ---- catchment table and diagnostics
    last = {k: max(v) for k, v in levels.items() if v}
    for n, (a_tot, a_obs) in P.CATCHMENTS.items():
        key = P.RATINGS.get(n, (None,))[0]
        has = key in levels and bool(levels[key])
        sel = [per_y[hy][n] for hy in full]
        out["catchments"].append({
            "name": n, "area": a_tot, "observed_area": a_obs, "status": "gauged" if has else "transferred",
            "gauge": scfg[key]["name"] if has else None,
            "trib_km3_yr": round(mean(sel), 2) if sel else None})
    out["diagnostics"]["rain_mm_per_year"] = {}
    for k in rains:
        by = defaultdict(lambda: [0.0, 0])
        for d, v in rains[k].items():
            dd = datetime.strptime(d, "%Y-%m-%d")
            by[hydro_year(dd)][0] += v
            by[hydro_year(dd)][1] += 1
        full_y = [v[0] for hy, v in by.items() if v[1] >= 330]
        out["diagnostics"]["rain_mm_per_year"][scfg[k]["name"]] = round(mean(full_y)) if full_y else None
    if full:
        ung = mean(max(0.0, yr[hy]["trib"] - yr[hy]["trib_gauged"]) for hy in full)
        mres = mean(net_resid(yr[hy]) for hy in full)
        out["diagnostics"]["mean_net_residual_km3_yr"] = round(mres, 2)
        out["diagnostics"]["mean_transferred_trib_km3_yr"] = round(ung, 2)
        # A multiplier on the transferred (ungauged) tributary flow that would drive the mean residual to zero.
        # Residual falls by (trib_transferred / f0) per unit increase in the factor, so f* = f0 * (1 + resid / transferred).
        f0 = wbc.get("ungauged_factor", 1.0)
        fstar = f0 * (1 + mres / ung) if ung > 0.5 else None
        out["diagnostics"]["implied_ungauged_factor"] = round(fstar, 2) if (fstar is not None and fstar > 0) else None
        out["diagnostics"]["wl_min_max"] = {str(hy): [round(min(r["wl"] for r in rows if hydro_year(datetime.strptime(r["date"], "%Y-%m-%d")) == hy), 2),
                                                      round(max(r["wl"] for r in rows if hydro_year(datetime.strptime(r["date"], "%Y-%m-%d")) == hy), 2)] for hy in full}
    (data_dir / "waterbalance.json").write_text(json.dumps(out, indent=1))
    return out
