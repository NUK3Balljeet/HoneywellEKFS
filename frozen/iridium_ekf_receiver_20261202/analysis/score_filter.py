"""Score a filter's 1 Hz output against the roof (SCORING ONLY - never feed truth into a method).

Usage:
    python analysis/score_filter.py RUN OUTPUT.csv
    python analysis/score_filter.py RUN --live      # score the live EKF's own stationary_position_estimates.csv

RUN is 1130, 1129 or 1125.

OUTPUT.csv columns (header required):
    time_s        capture seconds, same time base as the run files (live_status.csv time_s)
    lat_deg, lon_deg
    sigma_e_m, sigma_n_m      the filter's own 1-sigma horizontal uncertainty
    cov_en_m2                 optional east-north covariance (0 if missing)

One row per output. Each row may only use data with time <= time_s (causal).

Pass lines (see CHALLENGE_06, section 7):
    every output in the scoring window within 500 m   (requirement C4)
    stretch: every output in the scoring window within 200 m
    >= 95% of outputs in the window inside the filter's own 95% ellipse (honest covariance)
    output gaps <= 1.5 s inside the window (requirement C5, 1 Hz)
Scoring window = the last 600 s of the run's usable data.
"""
import csv, math, sys

ROOF = (44.971789, -93.220045)
# 11-25 site is unknown; this is the +-1.5 km estimate from site_1125/SITE_1125.md (consistency check only)
SITE_1125 = (44.999, -93.258)
RUNS = {
    "1130": ("runs/windows_live_20261130_170414_f72465", ROOF, None),
    "1129": ("runs/windows_live_20261129_212524_19f522", ROOF, 260.628),
    "1125": ("runs/windows_live_20261125_222033_2e679e", SITE_1125, None),
}
WINDOW_S = 600.0
CHI2_2D_95 = 5.991


def en(lat, lon, ref):
    dn = (lat - ref[0]) * 111132.0
    de = (lon - ref[1]) * 111320.0 * math.cos(math.radians(ref[0]))
    return de, dn


def run_end(folder):
    t = 0.0
    with open(f"{folder}/live_status.csv") as f:
        for r in csv.DictReader(f):
            try:
                t = max(t, float(r["received_time_s"]))
            except (KeyError, ValueError):
                pass
    return t


def load(path, live):
    rows = []
    with open(path) as f:
        for r in csv.DictReader(f):
            if live:
                rows.append((float(r["time_s"]), float(r["latitude_deg"]), float(r["longitude_deg"]),
                             float(r["sigma_x_m"]), float(r["sigma_y_m"]), 0.0))
            else:
                rows.append((float(r["time_s"]), float(r["lat_deg"]), float(r["lon_deg"]),
                             float(r["sigma_e_m"]), float(r["sigma_n_m"]), float(r.get("cov_en_m2") or 0.0)))
    rows.sort()
    return rows


def score(run, path=None, live=False):
    folder, ref, start = RUNS[run]
    if live:
        path = f"{folder}/stationary_position_estimates.csv"
        # live file has no E/N split: sigma_x/sigma_y are ECEF-ish; treated as a rough horizontal sigma
    rows = load(path, live)
    t_end = run_end(folder)
    t0 = t_end - WINDOW_S
    out = {"run": run, "outputs": len(rows), "run_end_s": round(t_end, 1)}
    if not rows:
        out["verdict"] = "NO OUTPUT"
        return out
    errs = []
    for t, la, lo, se, sn, c in rows:
        de, dn = en(la, lo, ref)
        h = math.hypot(de, dn)
        det = se * se * sn * sn - c * c
        m2 = (de * de * sn * sn - 2 * c * de * dn + dn * dn * se * se) / det if det > 0 else float("inf")
        errs.append((t, h, de, dn, m2))
    win = [e for e in errs if e[0] >= t0]
    out["final_error_m"] = round(errs[-1][1])
    out["final_east_north_m"] = (round(errs[-1][2]), round(errs[-1][3]))
    if not win:
        out["verdict"] = "NO OUTPUT IN SCORING WINDOW"
        return out
    times = [w[0] for w in win]
    gaps = [b - a for a, b in zip(times, times[1:])] + [t_end - times[-1]]
    out["window_max_error_m"] = round(max(w[1] for w in win))
    out["window_median_error_m"] = round(sorted(w[1] for w in win)[len(win) // 2])
    out["window_inside_95pct_ellipse"] = round(sum(w[4] <= CHI2_2D_95 for w in win) / len(win), 3)
    out["window_max_gap_s"] = round(max([times[0] - t0] + gaps), 2)
    for bar in (500, 200):
        # converged = first time after which every later output stays under the bar
        tc = None
        for i in range(len(errs)):
            if all(e[1] < bar for e in errs[i:]):
                tc = errs[i][0]
                break
        out[f"converged_under_{bar}m_at_s"] = None if tc is None else round(tc - (start or 0.0), 1)
    req = out["window_max_error_m"] < 500
    honest = out["window_inside_95pct_ellipse"] >= 0.95
    rate = out["window_max_gap_s"] <= 1.5
    out["pass_500m"] = req and honest and rate
    out["pass_200m_stretch"] = out["pass_500m"] and out["window_max_error_m"] < 200
    if run == "1125":
        out["note"] = "11-25 site is only known to +-1.5 km; report, don't pass/fail"
    return out


if __name__ == "__main__":
    run = sys.argv[1]
    if "--live" in sys.argv:
        r = score(run, live=True)
    else:
        r = score(run, sys.argv[2])
    for k, v in r.items():
        print(f"{k:32s} {v}")
