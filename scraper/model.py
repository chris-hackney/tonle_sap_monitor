"""Flow model for the Tonle Sap River (slide 3 of the Tonle Sap Flood Pulse deck,
after Kummu et al. 2013, updated to 2026).

    F       = WL_PK**1.2 * |WL_PP - WL_KL|**0.5
    Q_in    = -15.0467 * F**2 + 859.839 * F - 782.264      (r2 = 0.95)
    Q_out   =   8.784  * F**2 + 434.465 * F + 167.151      (r2 = 0.98)

All water levels (m) must be on the same datum (the original fit used Ha Tien; this site uses MSL, see config.json). Discharge is m3/s.
Sign convention used on the site (matches the Prek Kdam validation plot):
    positive = into the lake, negative = out of the lake.
Direction: inflow when Phnom Penh stage > Kompong Luong stage, outflow when lower.
"""
import math

A_IN = (-15.0467, 859.839, -782.264)
A_OUT = (8.784, 434.465, 167.151)


def flux_index(wl_pk, wl_pp, wl_kl):
    """F in the slide-3 equation. WL_PK is floored at 0 so the 1.2 power is defined."""
    return max(wl_pk, 0.0) ** 1.2 * abs(wl_pp - wl_kl) ** 0.5


def _poly(c, f):
    return c[0] * f * f + c[1] * f + c[2]


def q_in(f):
    """Inflow discharge (m3/s). The published polynomial goes negative for small F
    (F < ~0.9), which is non-physical for an inflow, so it is floored at 0."""
    return max(_poly(A_IN, f), 0.0)


def q_out(f):
    """Outflow discharge magnitude (m3/s)."""
    return _poly(A_OUT, f)


def compute_row(wl_pp, wl_pk, wl_kl, slack_m=0.02):
    """Return dict with gradient, F, direction and signed discharge."""
    grad = wl_pp - wl_kl
    f = flux_index(wl_pk, wl_pp, wl_kl)
    if abs(grad) < slack_m:
        direction, q = "slack", 0.0
    elif grad > 0:
        direction, q = "in", q_in(f)
    else:
        direction, q = "out", -q_out(f)
    return {
        "gradient_m": round(grad, 3),
        "F": round(f, 3),
        "direction": direction,
        "q_m3s": round(q, 1),
        "pk_clipped": wl_pk <= 0,
    }
