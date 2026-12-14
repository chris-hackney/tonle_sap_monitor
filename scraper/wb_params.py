"""Lake water-balance parameters and equations from Kummu et al. (2014, Hydrol. Processes 28:1722-1733)
and its online supplement, as corrected by the 2015 erratum (Eq. 2: second coefficient 137.40, not 1.374).

dV/dt = Q_TSR + Q_TRIB + Q_OVR + Q_PREC - Q_EVAP        (Eq. 1)

Q_OVR (overland Mekong exchange) is not measured; here it is the residual of the budget, which also
absorbs groundwater exchange and every error in the other terms.

Everything that was transcribed from the paper and checked against its own tables is flagged below.
"""

# ---- lake stage-area-volume (levels in m, MSL / Ha Tien at Kompong Luong) -------------------------------
def lake_area_km2(wl):
    """Eq. 2 with the erratum applied. Within ~1% of the paper's Table II above ~6 m; about 10-15% high
    near the dry-season minimum (1.2-1.4 m)."""
    return -5.5701 * wl ** 3 + 137.40 * wl ** 2 + 470.29 * wl + 1680.2


def lake_volume_km3(wl):
    """Eq. 3."""
    return 0.7307 * wl ** 2 - 0.3554 * wl + 0.9127


# ---- catchments (Table S1): total area, area observed by the original gauges, km2 -----------------------
CATCHMENTS = {
    "Chinit": (8240, 4130), "Sen": (16360, 14000), "Staung": (4360, 1900), "Chikreng": (2710, 1920),
    "Siem Reap": (3620, 670), "Sreng": (9990, 8180), "Sisophon": (4310, 4310), "Mongol Borey": (10570, 4170),
    "Sangker": (6050, 3230), "Dauntri": (3700, 835), "Pursat": (5970, 4480), "Baribor": (7150, 869),
}
# flooded area at the reference lake level of 10.34 m (Table S1), km2
FLOODED_AT_10_34 = {
    "Chinit": 1880, "Sen": 1100, "Staung": 1130, "Chikreng": 623, "Siem Reap": 934, "Sreng": 856,
    "Sisophon": 39, "Mongol Borey": 1510, "Sangker": 1960, "Dauntri": 998, "Pursat": 627, "Baribor": 493,
}

# ---- flooded area vs lake level (Table S3): coefficients highest power first, valid above `wl_min` -------
FLOOD_CURVES = {
    "Chinit": ([-2.68957, 52.77705, -84.61968, 34.37286], 1.00),
    "Sen": ([-1.65092, 32.47242, -58.31858, 31.46040], 1.00),
    "Staung": ([120.60995, -168.02199], 1.40),
    "Chikreng": ([1.01481, -24.55463, 228.52979, -259.33894], 1.00),
    "Siem Reap": ([-1.55666, 30.48309, -60.23926, 14.70818], 1.92),
    "Sreng": ([-8.06136, 308.33484, -425.55278], 1.48),
    "Sisophon": ([31.08262, -288.87220], 9.30),
    "Mongol Borey": ([21.52429, -100.37423, 96.00215], 3.32),
    "Sangker": ([5.22538, -22.22218, 17.75961], 3.20),
    "Dauntri": ([109.05573, -182.02595], 1.67),
    "Pursat": ([71.25089, -134.94141], 1.90),
    "Baribor": ([-0.30620, 4.07639, 44.52908, -51.99444], 1.00),
}
# Checked against Table S1 at 10.34 m: ten curves agree to within ~17%; Sreng is 2.2x too high and Sangker
# 0.18x (the supplement's coefficients for these two are inconsistent with its own Table S1). For these two the
# curve shape is kept and rescaled so it reproduces Table S1 at 10.34 m.
RESCALE_TO_S1 = ("Sreng", "Sangker")


def _poly(c, x):
    r = 0.0
    for k in c:
        r = r * x + k
    return r


def flooded_area_km2(name, wl):
    c, wl_min = FLOOD_CURVES[name]
    if wl <= wl_min:
        return 0.0
    a = _poly(c, wl)
    if name in RESCALE_TO_S1:
        a *= FLOODED_AT_10_34[name] / _poly(c, 10.34)
    return min(max(a, 0.0), CATCHMENTS[name][0])


# ---- tributary rating curves (Table S2). h = stage at the gauge, wl_kl = lake level at Kompong Luong ----
def _pos_pow(x, p):
    return x ** p if x > 0 else 0.0


def q_chinit(h, wl_kl=None):                      # Kompong Thmar
    return max(15.49 - 36.8088 * h + 36.3032 * h ** 2 - 8.5957 * h ** 3 + 0.7869 * h ** 4, 0.0)


def q_sen(h, wl_kl):                              # Kompong Thom; F = H_KgThom - H_KgLuong
    return 0.000013 * _pos_pow(h - 1.21, 6.8178) * _pos_pow(h - wl_kl, 0.72)


def q_staung(h, wl_kl):                           # Kompong Chen; F = H - H_KgLuong + 7.0
    return 0.8554 * _pos_pow(h, 2.7794) * _pos_pow(h - wl_kl + 7.0, 0.5)


def q_chikreng(h, wl_kl):                         # Kompong Kdei; F = H - H_KgLuong + 7.0
    return 0.1017 * _pos_pow(h, 3.3034) * _pos_pow(h - wl_kl + 7.0, 0.5)


def q_sisophon(h, wl_kl=None):
    """Three segments in Table S2. The upper (h >= 5.41 m) segment is garbled in the supplement ('1.47.03')
    and returns negative discharge as printed, so the middle power law is extended above 5.4 m instead."""
    if h <= 2.2:
        return max(0.3029 + 0.2626 * h, 0.0)
    return 0.0686 * _pos_pow(h, 3.5191)


def q_baribor(h, wl_kl=None):                     # Boribo
    return 37.1593 * _pos_pow(h, 1.6195)


# Catchments with a usable rating curve, the config key of the stage series that feeds each, and a note.
# Sangker (Battambang station) and Mongol Borey ratings as printed give negative discharge for almost all
# stages, so those catchments are treated as ungauged.
RATINGS = {
    "Chinit": ("TRIB_KTHMAR", q_chinit),
    "Sen": ("TRIB_KTHOM", q_sen),
    "Staung": ("TRIB_KCHEN", q_staung),
    "Chikreng": ("TRIB_KKDEI", q_chikreng),
    "Sisophon": ("TRIB_SISOPHON", q_sisophon),
    "Baribor": ("TRIB_BORIBO", q_baribor),
}

# ---- evaporation: monthly pan-evaporation climatology, mm/month, Jan..Dec -----------------------------------
# Kummu et al. give only the extremes (3.5 mm/day in October, 5.8 in March) and the annual total (~1627 mm).
# The monthly shape below was read off their Fig. 3C and scaled to the stated total, so it is approximate.
# Replace with station or reanalysis evaporation when available.
EVAP_MM_MONTH = [135, 135, 180, 165, 155, 135, 135, 130, 115, 108, 120, 122]
_scale = 1627.0 / sum(EVAP_MM_MONTH)
EVAP_MM_MONTH = [round(v * _scale, 1) for v in EVAP_MM_MONTH]

# ---- the paper's own 1997-2004 mean annual budget (Table III), km3/yr, for reference -------------------------
KUMMU_REFERENCE = {
    "label": "Kummu et al. 1997-2004 mean (Table III)",
    "tsr_in": 41.8, "trib": 29.1, "ovr_in": 2.5, "prec": 10.4, "total_in": 83.1,
    "tsr_out": 68.8, "ovr_out": 2.5, "evap": 10.6, "total_out": 81.9, "balance": 5.5,
}
