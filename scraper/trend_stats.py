"""Non-parametric trend statistics for annual series: Mann-Kendall test, Sen's slope with a
95% confidence interval, and the Hamed & Rao (1998) correction for serial correlation.
Pure Python (no numpy/scipy) so the scheduled GitHub Action stays light."""
import math
from collections import Counter
from statistics import mean, median, stdev

Z975 = 1.959963984540054


def _norm_sf(z):
    return 0.5 * math.erfc(z / math.sqrt(2))


def _z_score(s, var):
    if var <= 0:
        return 0.0
    if s > 0:
        return (s - 1) / math.sqrt(var)
    if s < 0:
        return (s + 1) / math.sqrt(var)
    return 0.0


def _var_s(y):
    """Variance of Mann-Kendall S with the tie correction."""
    n = len(y)
    ties = Counter(y).values()
    return (n * (n - 1) * (2 * n + 5) - sum(t * (t - 1) * (2 * t + 5) for t in ties)) / 18.0


def _ranks(v):
    """Average ranks (1-based), ties share the mean rank."""
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def _acf(v, nlags):
    m = sum(v) / len(v)
    d = [a - m for a in v]
    den = sum(a * a for a in d)
    if den == 0:
        return [1.0] + [0.0] * nlags
    return [sum(d[i] * d[i + k] for i in range(len(d) - k)) / den for k in range(nlags + 1)]


def mann_kendall(xs, ys, min_n=8):
    """Mann-Kendall trend test plus Sen's slope (per x unit; xs are years).

    Returns None if there are fewer than min_n valid points. Keys:
      n, tau, s, z, p            Mann-Kendall (tie-corrected, continuity-corrected)
      p_adj                      p after Hamed & Rao autocorrelation correction
      slope, ci_low, ci_high     Sen's slope and its 95% CI
      intercept                  Sen's intercept (median of y - slope * x)
    """
    pts = sorted(((x, y) for x, y in zip(xs, ys) if y is not None), key=lambda p: p[0])
    n = len(pts)
    if n < min_n:
        return None
    x = [p[0] for p in pts]
    y = [p[1] for p in pts]

    s = 0
    slopes = []
    for i in range(n - 1):
        for j in range(i + 1, n):
            d = y[j] - y[i]
            s += (d > 0) - (d < 0)
            if x[j] != x[i]:
                slopes.append(d / (x[j] - x[i]))
    var = _var_s(y)
    z = _z_score(s, var)
    p = 2 * _norm_sf(abs(z))
    n0 = n * (n - 1) / 2
    n1 = sum(t * (t - 1) / 2 for t in Counter(y).values())
    tau = s / math.sqrt((n0 - n1) * n0) if n0 > n1 else 0.0

    slopes.sort()
    big_n = len(slopes)
    sen = median(slopes)
    c = Z975 * math.sqrt(var)
    lo = slopes[max(0, min(big_n - 1, int(round((big_n - c) / 2)) - 1))]
    hi = slopes[max(0, min(big_n - 1, int(round((big_n + c) / 2))))]
    intercept = median([b - sen * a for a, b in zip(x, y)])  # Sen's line: y = intercept + slope * x

    # Hamed & Rao (1998): inflate/deflate Var(S) by the effective-sample-size factor
    ranks = _ranks([round(b - sen * (a - x[0]), 9) for a, b in zip(x, y)])  # rounding: exact ties stay ties
    rho = _acf(ranks, n - 1)
    bound = Z975 / math.sqrt(n)
    sni = sum((n - k) * (n - k - 1) * (n - k - 2) * rho[k] for k in range(1, n) if abs(rho[k]) > bound)
    n_ns = max(1 + 2.0 / (n * (n - 1) * (n - 2)) * sni, 0.05)
    p_adj = 2 * _norm_sf(abs(_z_score(s, var * n_ns)))

    return {"n": n, "tau": round(tau, 3), "s": s, "z": round(z, 3), "p": round(p, 4), "p_adj": round(p_adj, 4),
            "slope": round(sen, 4), "ci_low": round(lo, 4), "ci_high": round(hi, 4), "intercept": round(intercept, 3)}


def describe(pairs, window=10):
    """Descriptive statistics for [(year, value), ...]: mean, median, sample SD, earliest/latest value
    (with year) and the mean of the first and last `window` years on record."""
    pairs = sorted((a, b) for a, b in pairs if b is not None)
    if len(pairs) < 3:
        return None
    vals = [b for _, b in pairs]
    lo = min(pairs, key=lambda p: p[1])
    hi = max(pairs, key=lambda p: p[1])
    out = {"n": len(vals), "mean": round(mean(vals), 1), "median": round(median(vals), 1),
           "sd": round(stdev(vals), 1), "min": lo[1], "min_year": lo[0], "max": hi[1], "max_year": hi[0]}
    if len(pairs) >= 2 * window:
        first, last = pairs[:window], pairs[-window:]
        out.update({"first_mean": round(mean(b for _, b in first), 1), "first_years": [first[0][0], first[-1][0]],
                    "last_mean": round(mean(b for _, b in last), 1), "last_years": [last[0][0], last[-1][0]]})
    return out


def quantile(vals, p):
    """Linear-interpolation quantile (same convention as numpy's default)."""
    v = sorted(vals)
    if not v:
        return None
    k = (len(v) - 1) * p
    lo = int(k)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def mann_whitney(a, b):
    """Two-sided Mann-Whitney U (Wilcoxon rank-sum) test, normal approximation with tie and
    continuity corrections. Returns the p-value, or None if either sample is empty."""
    n, m = len(a), len(b)
    if n == 0 or m == 0:
        return None
    allv = list(a) + list(b)
    ranks = _ranks(allv)
    u1 = sum(ranks[:n]) - n * (n + 1) / 2
    big_n = n + m
    ties = sum(t ** 3 - t for t in Counter(allv).values())
    var = n * m / 12.0 * ((big_n + 1) - ties / (big_n * (big_n - 1)))
    if var <= 0:
        return 1.0
    z = (abs(u1 - n * m / 2.0) - 0.5) / math.sqrt(var)
    return min(1.0, 2 * _norm_sf(max(z, 0.0)))


def hodges_lehmann(a, b):
    """Shift of sample b relative to sample a: the median of all pairwise differences (b_j - a_i), with a
    ~95% confidence interval from the rank-sum distribution (Hollander & Wolfe). Positive = b is higher."""
    n, m = len(a), len(b)
    if n == 0 or m == 0:
        return None
    d = sorted(y - x for x in a for y in b)
    nm = n * m
    c = int(math.floor(nm / 2.0 - Z975 * math.sqrt(nm * (n + m + 1) / 12.0)))
    c = max(c, 1)
    return {"shift": round(median(d), 3), "ci_low": round(d[c - 1], 3), "ci_high": round(d[nm - c], 3)}


def period_stats(vals):
    """n, mean, median, sample SD and 10th/90th percentiles of a list of values."""
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    return {"n": len(vals), "mean": round(mean(vals), 2), "median": round(median(vals), 2),
            "sd": round(stdev(vals), 2) if len(vals) > 1 else None,
            "p10": round(quantile(vals, 0.1), 2), "p90": round(quantile(vals, 0.9), 2)}


def pettitt(xs, ys, min_n=10):
    """Pettitt (1979) change-point test: the single most likely point at which the level of a
    series shifts, using ranks only (no normality assumption). xs are years, ys the values.

    Returns None if fewer than min_n valid points. Keys:
      year           first year of the new level (observation index t+1)
      last_before    last year of the old level
      k, p           test statistic max|U_t| and its approximate p-value, 2*exp(-6K^2/(n^3+n^2))
      before, after  n / mean / median of each segment
    The test always names a candidate year; only a small p supports a real shift. It looks for one
    abrupt step, so a steady trend can also trigger it, and it assumes independent observations."""
    pts = sorted(((x, y) for x, y in zip(xs, ys) if y is not None), key=lambda p: p[0])
    n = len(pts)
    if n < min_n:
        return None
    yr = [p[0] for p in pts]
    y = [p[1] for p in pts]
    best_k, best_t = -1.0, 1
    for t in range(1, n):                      # first t observations vs the rest
        u = 0
        for i in range(t):
            for j in range(t, n):
                d = y[i] - y[j]
                u += (d > 0) - (d < 0)
        if abs(u) > best_k:
            best_k, best_t = abs(u), t
    p = min(1.0, 2.0 * math.exp(-6.0 * best_k ** 2 / (n ** 3 + n ** 2)))
    before, after = y[:best_t], y[best_t:]
    seg = lambda v: {"n": len(v), "mean": round(mean(v), 2), "median": round(median(v), 2)}
    return {"n": n, "k": int(best_k), "p": round(p, 4), "year": yr[best_t], "last_before": yr[best_t - 1],
            "first_year": yr[0], "last_year": yr[-1], "before": seg(before), "after": seg(after)}
