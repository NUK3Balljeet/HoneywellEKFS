"""Full analysis of the 24 h static BNO055 Allan run 2 (22-23 Nov 2026).

Reads only C:\\AllanData\\allan_recordings\\imu_20261123T002925_625500Z.csv and the
logger's Allan CSV; writes everything into this script's folder.
"""
import json, os, sys
from datetime import datetime, timedelta, timezone
import numpy as np
from scipy import signal, stats, optimize
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates

OUT = os.path.dirname(os.path.abspath(__file__))
SRC = r"C:\AllanData\allan_recordings\imu_20261123T002925_625500Z.csv"
LOGGER_ALLAN = r"C:\AllanData\allan_recordings\allan_20261123T002925_625500Z.csv"
CACHE = os.path.join(OUT, "raw_cache.npz")

C = {"x": "#2a78d6", "y": "#eb6834", "z": "#1baf7a"}
GRAY, TEMP_C, KNOCK_C = "#52514e", "#e34948", "#6250d6"
plt.rcParams.update({
    "figure.dpi": 110, "savefig.dpi": 150, "font.size": 9.5,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": "#e4e3df", "grid.linewidth": 0.6,
    "axes.edgecolor": "#8a8984", "axes.titleweight": "bold", "lines.linewidth": 1.2,
    "legend.frameon": False,
})
CT = timezone(timedelta(hours=-6))

# ---------------------------------------------------------------- load
if os.path.exists(CACHE):
    raw = np.load(CACHE)["raw"]
else:
    raw = np.loadtxt(SRC, delimiter=",", skiprows=1, dtype=np.int64)
    np.savez_compressed(CACHE, raw=raw)
slot, t_us = raw[:, 0], raw[:, 2]
t = t_us / 1e6
N = len(t)
dt = np.median(np.diff(t))
fs = 1 / dt
acc = raw[:, 3:6] / 100.0                 # m/s^2
gyr = raw[:, 6:9] / 16.0                  # deg/s
calib = raw[:, 9]
temp = raw[:, 10].astype(float)
AX = ["x", "y", "z"]
G0 = 9.80665

# ---------------------------------------------------------------- clock mapping (Arduino -> UTC)
anchors_ard = np.array([5361.559992, 53057.319996, 86400.039992])
anchors_utc = np.array([datetime(2026, 11, 23, 2, 8, 53, 533279, tzinfo=timezone.utc).timestamp(),
                        datetime(2026, 11, 23, 15, 24, 6, 375845, tzinfo=timezone.utc).timestamp(),
                        datetime(2026, 11, 24, 0, 40, 2, 325928, tzinfo=timezone.utc).timestamp()])
clk_rate, clk_off = np.polyfit(anchors_ard, anchors_utc, 1)
clk_resid = anchors_utc - (clk_rate * anchors_ard + clk_off)
def ard2dt(sec):
    return datetime.fromtimestamp(clk_rate * sec + clk_off, tz=timezone.utc).astimezone(CT).replace(tzinfo=None)
def ct2ard(y, mo, d, h, mi, s=0):
    u = datetime(y, mo, d, h, mi, s, tzinfo=CT).timestamp()
    return (u - clk_off) / clk_rate
start_ct, end_ct = ard2dt(t[0]), ard2dt(t[-1])

summary = {"samples": int(N), "fs_hz": fs, "duration_s": float(t[-1] - t[0]),
           "slot_gaps": int(np.sum(np.diff(slot) != 1)), "max_dt_s": float(np.max(np.diff(t))),
           "start_ct": start_ct.isoformat(), "end_ct": end_ct.isoformat(),
           "arduino_clock_ppm_slow": (clk_rate - 1) * 1e6,
           "clock_fit_residuals_s": clk_resid.tolist(),
           "calib_stat_unique": np.unique(calib).tolist()}

# ---------------------------------------------------------------- Allan machinery
def oadev(y, tau0, ms):
    y = y - y.mean()
    th = np.concatenate([[0.0], np.cumsum(y)]) * tau0
    n = len(th)
    out = np.empty(len(ms))
    for i, m in enumerate(ms):
        d = th[2 * m:] - 2 * th[m:-m] + th[:-2 * m]
        out[i] = np.sqrt(np.sum(d * d) / (2 * (m * tau0) ** 2 * (n - 2 * m)))
    return out

def mlist(n, per_decade=12, min_clusters=10):
    mmax = n // min_clusters  # >=10 nonoverlapping clusters, same rule as logger
    ms = np.unique(np.round(np.logspace(0, np.log10(mmax), int(np.log10(mmax) * per_decade) + 1)).astype(int))
    return ms

def edf_ci(adev, ms, n, conf=0.683):
    """Chi-square confidence interval with Riley/Howe edf chosen by local slope."""
    lt, la = np.log(ms), np.log(adev)
    slope = np.gradient(la, lt)
    slope = np.convolve(np.pad(slope, 2, mode="edge"), np.ones(5) / 5, "valid")
    N = n + 1
    lo, hi, edf = np.empty_like(adev), np.empty_like(adev), np.empty_like(adev)
    for i, (m, s) in enumerate(zip(ms, slope)):
        if s < -0.75:      # white PM / quantization
            e = (N + 1) * (N - 2 * m) / (2 * (N - m))
        elif s < -0.25:    # white FM
            e = (3 * (N - 1) / (2 * m) - 2 * (N - 2) / N) * 4 * m * m / (4 * m * m + 5)
        elif s < 0.25:     # flicker FM
            e = 2 * (N - 2) ** 2 / (2.3 * N - 4.9) if m == 1 else 5 * N * N / (4 * m * (N + 3 * m))
        else:              # random walk FM
            e = (N - 2) / m * ((N - 1) ** 2 - 3 * m * (N - 1) + 4 * m * m) / (N - 3) ** 2
        e = max(e, 1.0)
        a = (1 - conf) / 2
        lo[i] = adev[i] * np.sqrt(e / stats.chi2.ppf(1 - a, e))
        hi[i] = adev[i] * np.sqrt(e / stats.chi2.ppf(a, e))
        edf[i] = e
    return lo, hi, edf, slope

def noise_fit(taus, adev, lo, hi, tmin=None):
    """Weighted NNLS fit of AVAR = 3Q^2/t^2 + N^2/t + (2ln2/pi)B^2 + K^2 t/3 + R^2 t^2/2."""
    sel = np.ones_like(taus, bool) if tmin is None else taus >= tmin
    tt, av = taus[sel], adev[sel] ** 2
    A = np.vstack([3 / tt ** 2, 1 / tt, np.full_like(tt, 2 * np.log(2) / np.pi), tt / 3, tt ** 2 / 2]).T
    sig = ((hi[sel] ** 2 - lo[sel] ** 2) / 2)  # 1-sigma on avar
    w = 1 / sig
    coef, _ = optimize.nnls(A * w[:, None], av * w)
    Q, Nn, B, K, R = np.sqrt(coef)
    return dict(Q=Q, N=Nn, B=B, K=K, R=R), A, coef

def slope_line_fit(taus, adev, slope, tlo, thi, ref_tau):
    sel = (taus >= tlo) & (taus <= thi)
    if sel.sum() < 2:
        return np.nan
    c = np.mean(np.log(adev[sel]) - slope * np.log(taus[sel]))
    return float(np.exp(c + slope * np.log(ref_tau)))

ms = mlist(N)
taus = ms * dt

def characterize(y, kind, ms=ms, n=N):
    """y in deg/s (gyro) or m/s^2 (accel). Returns dict of IEEE-style parameters."""
    ad = oadev(y, dt, ms)
    tt = ms * dt
    lo, hi, edf, sl = edf_ci(ad, ms, n)
    imin = int(np.argmin(ad))
    # ARW / VRW: -1/2 line through the region 1-10 s (also report tau=1 s reading)
    n_line = slope_line_fit(tt, ad, -0.5, 1.0, 10.0, 1.0)
    ad1 = float(np.interp(0.0, np.log(tt), ad))
    # RRW: +1/2 line from 3x tau_min to the end where local slope > 0.25
    sel = (tt > 2 * tt[imin]) & (sl > 0.25)
    k_line = slope_line_fit(tt[sel], ad[sel], 0.5, 0, 1e9, 3.0) if sel.sum() >= 3 else np.nan
    fit, _, _ = noise_fit(tt, ad, lo, hi)
    r = dict(taus=tt, adev=ad, lo=lo, hi=hi, edf=edf, slope=sl,
             adev_1s=ad1, N_line=n_line, tau_min=float(tt[imin]), adev_min=float(ad[imin]),
             adev_min_lo=float(lo[imin]), adev_min_hi=float(hi[imin]),
             B=float(ad[imin] / 0.664), K_line=k_line, fit=fit)
    return r

def fmt_g(r):
    """Gyro (deg/s input) -> conventional units."""
    return {"ARW_deg_rt_h": r["N_line"] * 60, "ARW_tau1s_deg_rt_h": r["adev_1s"] * 60,
            "adev_min_deg_h": r["adev_min"] * 3600, "adev_min_ci68_deg_h": [r["adev_min_lo"] * 3600, r["adev_min_hi"] * 3600],
            "BI_deg_h(min/0.664)": r["B"] * 3600, "tau_min_s": r["tau_min"],
            "RRW_deg_h_rt_h(line)": r["K_line"] * 3600 * 60 if np.isfinite(r["K_line"]) else None,
            "fit_Q_deg": r["fit"]["Q"], "fit_ARW_deg_rt_h": r["fit"]["N"] * 60,
            "fit_BI_deg_h": r["fit"]["B"] * 3600, "fit_RRW_deg_h_rt_h": r["fit"]["K"] * 3600 * 60,
            "fit_ramp_deg_h2": r["fit"]["R"] * 3600 * 3600}

def fmt_a(r):
    return {"VRW_m_s_rt_h": r["N_line"] * 60, "VRW_tau1s_m_s_rt_h": r["adev_1s"] * 60,
            "adev_min_ug": r["adev_min"] / G0 * 1e6, "adev_min_ci68_ug": [r["adev_min_lo"] / G0 * 1e6, r["adev_min_hi"] / G0 * 1e6],
            "BI_ug(min/0.664)": r["B"] / G0 * 1e6, "tau_min_s": r["tau_min"],
            "AccRW_m_s2_rt_h(line)": r["K_line"] * 60 if np.isfinite(r["K_line"]) else None,
            "fit_Q_m_s": r["fit"]["Q"], "fit_VRW_m_s_rt_h": r["fit"]["N"] * 60,
            "fit_BI_ug": r["fit"]["B"] / G0 * 1e6, "fit_AccRW_m_s2_rt_h": r["fit"]["K"] * 60,
            "fit_ramp_m_s2_per_h": r["fit"]["R"] * 3600}

print("computing Allan deviations ...", flush=True)
G = {a: characterize(gyr[:, i], "g") for i, a in enumerate(AX)}
A = {a: characterize(acc[:, i], "a") for i, a in enumerate(AX)}
summary["gyro"] = {a: fmt_g(G[a]) for a in AX}
summary["accel"] = {a: fmt_a(A[a]) for a in AX}

# check against the logger's own Allan file
lg = np.genfromtxt(LOGGER_ALLAN, delimiter=",", names=True)
chk = {}
for i, a in enumerate(AX):
    mine = np.interp(np.log(lg["tau_s"]), np.log(taus), np.log(G[a]["adev"]))
    chk["g" + a] = float(np.max(np.abs(np.exp(mine) / (lg[f"g{a}_adev_rad_s"] * 180 / np.pi) - 1)))
    mine = np.interp(np.log(lg["tau_s"]), np.log(taus), np.log(A[a]["adev"]))
    chk["a" + a] = float(np.max(np.abs(np.exp(mine) / lg[f"a{a}_adev_m_s2"] - 1)))
summary["max_rel_diff_vs_logger_allan"] = chk
lg_min = {a: float(np.min(lg[f"g{a}_adev_rad_s"]) * 180 / np.pi * 3600) for a in AX}
summary["logger_min_gyro_adev_deg_h"] = lg_min

# ---------------------------------------------------------------- run 1 reference numbers
RUN1 = {"ARW": [0.436, 0.631, 0.520], "BI_g": [4.24, 5.08, 4.22], "BI_g_upper": [False, True, True],
        "VRW": [0.069, 0.072, 0.101], "BI_a": [31.5, 49.0, 63.2]}
RUN2_COORD = {"ARW": [0.424, 0.613, 0.512], "BI_g": [3.35, 5.90, 2.54],
              "VRW": [0.077, 0.065, 0.102], "BI_a": [44.9, 32.3, 54.6]}

# ---------------------------------------------------------------- block means (1 s, 60 s, 600 s)
def block(x, n):
    k = len(x) // n
    return x[:k * n].reshape(k, n, *x.shape[1:]).mean(axis=1)
n1s, n1m, n10m = int(round(fs)), int(round(60 * fs)), int(round(600 * fs))
tm = block(t, n1m); gm = block(gyr, n1m); am = block(acc, n1m); Tm = block(temp, n1m)
t10 = block(t, n10m); g10 = block(gyr, n10m); a10 = block(acc, n10m); T10 = block(temp, n10m)
tm_dt = np.array([ard2dt(s) for s in tm]); t10_dt = np.array([ard2dt(s) for s in t10])

KNOWN = [("Knock 1", ct2ard(2026, 11, 22, 20, 19), ct2ard(2026, 11, 22, 20, 20)),
         ("Knock 2", ct2ard(2026, 11, 23, 15, 27), ct2ard(2026, 11, 23, 15, 28)),
         ("Handling 6:11-6:28 PM", ct2ard(2026, 11, 23, 18, 11), ct2ard(2026, 11, 23, 18, 28))]

def shade_known(ax, use_dt=True):
    for name, a0, a1 in KNOWN:
        x0, x1 = (ard2dt(a0), ard2dt(a1)) if use_dt else (a0 / 3600, a1 / 3600)
        ax.axvspan(x0, x1, color=KNOCK_C, alpha=0.15, lw=0)

def timeaxis(ax):
    ax.xaxis.set_major_locator(mdates.HourLocator(byhour=range(0, 24, 3)))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%-I %p" if os.name != "nt" else "%#I %p"))

# ---------------------------------------------------------------- figure 1: overview time series
fig, axs = plt.subplots(4, 1, figsize=(11, 10), sharex=True)
for i, a in enumerate(AX):
    axs[0].plot(tm_dt, (gm[:, i] - gm[:, i].mean()) * 3600, color=C[a], lw=0.9, label=f"g{a}")
axs[0].set_ylabel("gyro 1-min mean\nminus run mean (°/h)")
axs[0].set_title("24 h static run 2: 1-minute means (shaded = known knocks / handling)")
axs[0].legend(ncol=3, loc="upper left")
for i, a in enumerate(AX):
    axs[1].plot(tm_dt, (am[:, i] - am[:, i].mean()) / G0 * 1e6, color=C[a], lw=0.9, label=f"a{a}")
axs[1].set_ylabel("accel 1-min mean\nminus run mean (µg)"); axs[1].legend(ncol=3, loc="upper left")
gnorm = np.linalg.norm(am, axis=1)
axs[2].plot(tm_dt, (gnorm - gnorm.mean()) / G0 * 1e6, color=GRAY, lw=0.9)
axs[2].set_ylabel("|a| minus mean (µg)")
axs[3].plot(tm_dt, Tm, color=TEMP_C, lw=0.9, label="1-min mean of integer reading")
axs[3].set_ylabel("BNO055 temp (°C)")
for ax in axs: shade_known(ax)
timeaxis(axs[3]); axs[3].set_xlabel("Central time, 22-23 Nov 2026")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "01_timeseries_overview.png")); plt.close(fig)

# ---------------------------------------------------------------- figure 2/3: Allan deviation plots
def allan_plot(R, kind, fname):
    fig, axs = plt.subplots(1, 3, figsize=(15, 4.8), sharey=True)
    for ax, a in zip(axs, AX):
        r = R[a]
        sc = 3600 if kind == "g" else 1 / G0 * 1e6
        tt = r["taus"]
        ax.fill_between(tt, r["lo"] * sc, r["hi"] * sc, color=C[a], alpha=0.2, lw=0, label="68% CI (edf)")
        ax.loglog(tt, r["adev"] * sc, color=C[a], lw=2, label="overlapping ADEV")
        f = r["fit"]
        terms = {"quantization": 3 * f["Q"] ** 2 / tt ** 2, "white (ARW/VRW)": f["N"] ** 2 / tt,
                 "bias instability": np.full_like(tt, 2 * np.log(2) / np.pi * f["B"] ** 2),
                 "rate random walk": f["K"] ** 2 * tt / 3, "rate ramp": f["R"] ** 2 * tt ** 2 / 2}
        for (nm, v), ls in zip(terms.items(), [":", "--", "-.", (0, (5, 1, 1, 1)), (0, (1, 2))]):
            if np.max(v) > 0:
                ax.loglog(tt, np.sqrt(v) * sc, color=GRAY, ls=ls, lw=1, label=nm)
        ax.loglog(tt, np.sqrt(sum(terms.values())) * sc, color="black", lw=0.8, alpha=0.6, label="model sum")
        ax.plot(r["tau_min"], r["adev_min"] * sc, "o", ms=8, mfc="white", mec=C[a], mew=2)
        if kind == "g":
            txt = (f"ARW {r['N_line']*60:.3f} °/√h\nBI {r['B']*3600:.2f} °/h (min {r['adev_min']*3600:.2f} @ {r['tau_min']:.0f} s)"
                   + (f"\nRRW {r['K_line']*3600*60:.1f} °/h/√h" if np.isfinite(r['K_line']) else ""))
            ax.set_title(f"Gyro {a}")
        else:
            txt = (f"VRW {r['N_line']*60:.4f} m/s/√h\nBI {r['B']/G0*1e6:.1f} µg (min {r['adev_min']/G0*1e6:.1f} @ {r['tau_min']:.0f} s)"
                   + (f"\nAcc RW {r['K_line']*60*1e3:.2f} mm/s²/√h" if np.isfinite(r['K_line']) else ""))
            ax.set_title(f"Accel {a}")
        ax.text(0.03, 0.04, txt, transform=ax.transAxes, fontsize=8.5, va="bottom",
                bbox=dict(fc="white", ec="#cccccc", lw=0.5))
        ax.set_xlabel("averaging time τ (s)")
        ax.grid(True, which="minor", color="#f0efec", lw=0.4)
    axs[0].set_ylabel("Allan deviation (°/h)" if kind == "g" else "Allan deviation (µg)")
    h, l = axs[2].get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", ncol=len(l), fontsize=8)
    fig.tight_layout(rect=(0, 0.06, 1, 1)); fig.savefig(os.path.join(OUT, fname)); plt.close(fig)
allan_plot(G, "g", "02_allan_gyro.png")
allan_plot(A, "a", "03_allan_accel.png")

# ---------------------------------------------------------------- figure 4: comparison bar chart vs run 1
fig, axs = plt.subplots(1, 4, figsize=(14, 3.8))
mets = [("Gyro ARW (°/√h)", RUN1["ARW"], [G[a]["adev_1s"] * 60 for a in AX]),
        ("Gyro BI (°/h)", RUN1["BI_g"], [G[a]["B"] * 3600 for a in AX]),
        ("Accel VRW (m/s/√h)", RUN1["VRW"], [A[a]["adev_1s"] * 60 for a in AX]),
        ("Accel BI (µg)", RUN1["BI_a"], [A[a]["B"] / G0 * 1e6 for a in AX])]
for ax, (nm, r1, r2) in zip(axs, mets):
    x = np.arange(3)
    ax.bar(x - 0.2, r1, 0.38, color="#b9b8b3", label="Run 1 (21 Nov)")
    ax.bar(x + 0.2, r2, 0.38, color=C["x"], label="Run 2 (22-23 Nov)")
    for xi, v1, v2 in zip(x, r1, r2):
        ax.text(xi - 0.2, v1, f"{v1:.3g}", ha="center", va="bottom", fontsize=7.5)
        ax.text(xi + 0.2, v2, f"{v2:.3g}", ha="center", va="bottom", fontsize=7.5)
    ax.set_xticks(x, ["X", "Y", "Z"]); ax.set_title(nm, fontsize=9.5); ax.grid(axis="x", visible=False)
axs[0].legend(fontsize=8, loc="lower left")
fig.suptitle("Run 1 vs run 2 (ARW/VRW read at τ = 1 s, BI = min ADEV / 0.664; run 1 from reported numbers, its ≤ bounds shown at the bound)", fontsize=10)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "04_run1_vs_run2.png")); plt.close(fig)

# ---------------------------------------------------------------- PSDs
fig, axs = plt.subplots(1, 2, figsize=(14, 4.6))
nper = 2 ** 16
for i, a in enumerate(AX):
    f, p = signal.welch(gyr[:, i] - gyr[:, i].mean(), fs=fs, nperseg=nper, detrend="constant")
    axs[0].loglog(f[1:], np.sqrt(p[1:]) * 60, color=C[a], lw=0.9, label=f"g{a}  (ARW {G[a]['N_line']*60:.3f} °/√h)")
    axs[0].axhline(G[a]["N_line"] * 60 * np.sqrt(2), color=C[a], lw=0.8, ls="--")
    f, p = signal.welch(acc[:, i] - acc[:, i].mean(), fs=fs, nperseg=nper, detrend="constant")
    axs[1].loglog(f[1:], np.sqrt(p[1:]) / G0 * 1e6, color=C[a], lw=0.9, label=f"a{a}")
axs[0].set_ylabel("one-sided ASD (°/h/√Hz)"); axs[0].set_title("Gyro amplitude spectral density (Welch, 44 min segments)")
axs[1].set_ylabel("one-sided ASD (µg/√Hz)"); axs[1].set_title("Accel amplitude spectral density")
for ax in axs:
    ax.set_xlabel("frequency (Hz)"); ax.legend(fontsize=8); ax.axvline(12, color=GRAY, ls=":", lw=0.8)
axs[0].text(0.02, 0.03, "dashed: √2·ARW level implied by Allan fit\ndotted: 12 Hz gyro bandwidth / Nyquist 12.5 Hz",
            transform=axs[0].transAxes, fontsize=7.5)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "05_psd.png")); plt.close(fig)

# low-frequency PSD of 1-min means (looks for HVAC periods)
fig, ax = plt.subplots(figsize=(9, 4))
for i, a in enumerate(AX):
    f, p = signal.welch(gm[:, i] - gm[:, i].mean(), fs=1 / 60, nperseg=512, detrend="linear")
    ax.loglog(f[1:] * 3600, np.sqrt(p[1:]) * 3600, color=C[a], label=f"g{a}")
f, p = signal.welch(Tm - Tm.mean(), fs=1 / 60, nperseg=512, detrend="linear")
ax2 = ax.twinx(); ax2.set_visible(False)
ax.set_xlabel("frequency (cycles per hour)"); ax.set_ylabel("ASD of 1-min means (°/h/√Hz)")
ax.set_title("Low-frequency gyro spectrum (1-min means)"); ax.legend()
fig.tight_layout(); fig.savefig(os.path.join(OUT, "06_psd_lowfreq_gyro.png")); plt.close(fig)

# ---------------------------------------------------------------- histograms of raw counts
fig, axs = plt.subplots(2, 3, figsize=(14, 6.5))
hist_stats = {}
for i, a in enumerate(AX):
    for row, (data, nm, unit, scale) in enumerate([(raw[:, 6 + i], f"g{a}", "LSB (1/16 °/s)", 1), (raw[:, 3 + i], f"a{a}", "LSB (0.01 m/s²)", 1)]):
        ax = axs[row, i]
        v, cnt = np.unique(data, return_counts=True)
        ax.bar(v, cnt / N, width=0.8, color=C[a])
        mu, sd = data.mean(), data.std()
        xx = np.linspace(v.min() - 0.5, v.max() + 0.5, 300)
        ax.plot(xx, stats.norm.pdf(xx, mu, sd), color="black", lw=1, label="Gaussian, same mean/std")
        ax.set_yscale("log"); ax.set_ylim(0.5 / N, 1)
        sk, ku = stats.skew(data), stats.kurtosis(data)
        ax.set_title(f"{nm}: mean {mu:.3f}, std {sd:.3f} LSB\nskew {sk:.2f}, excess kurtosis {ku:.2f}", fontsize=9)
        ax.set_xlabel(unit); hist_stats[nm] = dict(mean_lsb=float(mu), std_lsb=float(sd), skew=float(sk), kurt=float(ku),
                                                  min=int(v.min()), max=int(v.max()), n_levels=int(len(v)))
axs[0, 0].set_ylabel("fraction of samples (log)"); axs[1, 0].set_ylabel("fraction of samples (log)")
axs[0, 2].legend(fontsize=7.5)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "07_histograms.png")); plt.close(fig)
summary["histograms"] = hist_stats
summary["static_bias"] = {"gyro_deg_s": gyr.mean(0).tolist(), "gyro_deg_h": (gyr.mean(0) * 3600).tolist(),
                          "accel_m_s2": acc.mean(0).tolist(), "accel_norm_m_s2": float(np.linalg.norm(acc.mean(0))),
                          "tilt_from_z_deg": float(np.degrees(np.arccos(acc.mean(0)[2] / np.linalg.norm(acc.mean(0)))))}

# ---------------------------------------------------------------- temperature analysis
# Temperature register is integer; a 10-min mean of a dithering integer is a usable fractional estimate.
Tk = np.unique(temp)
temp_stats = {"levels": Tk.tolist(), "fraction_at_level": [float(np.mean(temp == k)) for k in Tk],
              "first_change_h": None, "transitions": int(np.sum(np.diff(temp) != 0))}
ch = np.nonzero(np.diff(temp) != 0)[0]
if len(ch): temp_stats["first_change_h"] = float(t[ch[0]] / 3600)
corr = {}
fig, axs = plt.subplots(2, 3, figsize=(14, 7.5), layout="constrained")
# exclude 10-min blocks overlapping knocks
def clean_mask(tb, half):
    m = np.ones(len(tb), bool)
    for _, a0, a1 in KNOWN:
        m &= ~((tb + half > a0 - 120) & (tb - half < a1 + 120))
    return m
cm10 = clean_mask(t10, 300)
for i, a in enumerate(AX):
    for row, (Y, nm, sc, unit) in enumerate([(g10, f"g{a}", 3600, "°/h"), (a10, f"a{a}", 1 / G0 * 1e6, "µg")]):
        ax = axs[row, i]
        y = (Y[:, i] - Y[cm10, i].mean()) * sc
        sca = ax.scatter(T10[cm10], y[cm10], c=(t10[cm10]) / 3600, cmap="viridis", s=10)
        ax.scatter(T10[~cm10], y[~cm10], marker="x", color=KNOCK_C, s=18, label="blocks touching knocks")
        if np.ptp(T10[cm10]) > 0:
            res = stats.linregress(T10[cm10], y[cm10])
            xx = np.linspace(T10.min(), T10.max(), 10)
            ax.plot(xx, res.intercept + res.slope * xx, color="black", lw=1)
            corr[nm] = dict(slope_per_C=float(res.slope), unit=unit, r=float(res.rvalue), p=float(res.pvalue),
                            slope_stderr=float(res.stderr))
            ax.set_title(f"{nm}: {res.slope:+.2f} {unit}/°C, r = {res.rvalue:+.2f}", fontsize=9.5)
        ax.set_xlabel("10-min mean BNO055 temp (°C)"); ax.set_ylabel(f"10-min mean {nm} ({unit})")
axs[0, 0].legend(fontsize=7.5)
cb = fig.colorbar(sca, ax=axs, shrink=0.6, pad=0.01); cb.set_label("hours into run")
fig.suptitle("Bias vs temperature, 10-minute blocks (knock-affected blocks excluded from fit)", fontsize=10.5)
fig.savefig(os.path.join(OUT, "08_bias_vs_temperature.png"), bbox_inches="tight"); plt.close(fig)
temp_stats["linear_fits_10min"] = corr

# temperature-compensated Allan: subtract linear temp model using 10-min smoothed temperature
Tsmooth = np.convolve(temp, np.ones(n10m) / n10m, mode="same")
comp = {}
fig, axs = plt.subplots(1, 3, figsize=(15, 4.4), sharey=True)
for i, a in enumerate(AX):
    k = corr.get(f"g{a}", {}).get("slope_per_C", 0) / 3600
    yc = gyr[:, i] - k * (Tsmooth - Tsmooth.mean())
    rc = characterize(yc, "g")
    comp[f"g{a}"] = {"BI_deg_h_raw": G[a]["B"] * 3600, "BI_deg_h_tempcomp": rc["B"] * 3600,
                     "tau_min_raw": G[a]["tau_min"], "tau_min_comp": rc["tau_min"],
                     "adev_at_longest_tau_raw": float(G[a]["adev"][-1] * 3600), "adev_at_longest_tau_comp": float(rc["adev"][-1] * 3600)}
    axs[i].loglog(taus, G[a]["adev"] * 3600, color=C[a], lw=2, label="raw")
    axs[i].loglog(rc["taus"], rc["adev"] * 3600, color="black", lw=1.2, ls="--", label="linear temp model removed")
    axs[i].set_title(f"Gyro {a}: BI {G[a]['B']*3600:.2f} → {rc['B']*3600:.2f} °/h"); axs[i].set_xlabel("τ (s)")
axs[0].set_ylabel("Allan deviation (°/h)"); axs[0].legend()
fig.tight_layout(); fig.savefig(os.path.join(OUT, "09_allan_temp_compensated.png")); plt.close(fig)
temp_stats["temp_compensation"] = comp
summary["temperature"] = temp_stats

# ---------------------------------------------------------------- disturbance detection
# 1-s blocks: peak deviation of accel norm and gyro norm from a 5-min running median
n_s = len(t) // n1s
g1 = gyr[:n_s * n1s].reshape(n_s, n1s, 3); a1 = acc[:n_s * n1s].reshape(n_s, n1s, 3)
t1 = t[:n_s * n1s].reshape(n_s, n1s)[:, 0]
from scipy.ndimage import median_filter
gmed = median_filter(g1.mean(1), size=(301, 1), mode="nearest")
amed = median_filter(a1.mean(1), size=(301, 1), mode="nearest")
gpk = np.max(np.linalg.norm(g1 - gmed[:, None, :], axis=2), axis=1)      # deg/s
apk = np.max(np.linalg.norm(a1 - amed[:, None, :], axis=2), axis=1)      # m/s^2
def robust_thr(x, k):
    med = np.median(x); mad = np.median(np.abs(x - med)) * 1.4826
    return med + k * mad
thr_g, thr_a = robust_thr(gpk, 10), robust_thr(apk, 10)
# also require exceeding the most extreme value expected for quantized noise
flag = (gpk > max(thr_g, 0.35)) | (apk > max(thr_a, 0.06))
# merge flagged seconds into events (gap <= 30 s)
events = []
idx = np.nonzero(flag)[0]
if len(idx):
    s0 = p = idx[0]
    for j in idx[1:]:
        if j - p > 600:   # merge flagged seconds into activity periods (gap <= 10 min)
            events.append((s0, p)); s0 = j
        p = j
    events.append((s0, p))
ev_out = []
for s0, s1 in events:
    w0, w1 = max(0, s0 - 120), min(n_s - 1, s1 + 120)
    pre = slice(max(0, s0 - 900), max(1, s0 - 60)); post = slice(min(n_s - 1, s1 + 60), min(n_s, s1 + 900))
    g_step = (g1[post].mean((0, 1)) - g1[pre].mean((0, 1))) * 3600 if post.stop > post.start and pre.stop > pre.start else [np.nan] * 3
    a_step = (a1[post].mean((0, 1)) - a1[pre].mean((0, 1))) / G0 * 1e6 if post.stop > post.start and pre.stop > pre.start else [np.nan] * 3
    ev_out.append(dict(start_ct=ard2dt(t1[s0]).strftime("%m-%d %H:%M:%S"), end_ct=ard2dt(t1[s1] + 1).strftime("%m-%d %H:%M:%S"),
                       t_h=float(t1[s0] / 3600), dur_s=int(s1 - s0 + 1), flagged_s=int(flag[s0:s1 + 1].sum()),
                       peak_gyro_deg_s=float(gpk[s0:s1 + 1].max()), peak_accel_m_s2=float(apk[s0:s1 + 1].max()),
                       peak_accel_g=float(apk[s0:s1 + 1].max() / G0),
                       severity=("strong" if (gpk[s0:s1 + 1].max() > 1.0 or apk[s0:s1 + 1].max() > 0.5) else
                                 "moderate" if (gpk[s0:s1 + 1].max() > 0.5 or apk[s0:s1 + 1].max() > 0.2) else "minor"),
                       strongest_ct=ard2dt(t1[s0 + int(np.argmax(apk[s0:s1 + 1] / 0.06 + gpk[s0:s1 + 1] / 0.35))]).strftime("%m-%d %H:%M:%S"),
                       gyro_bias_step_deg_h=[float(v) for v in g_step], accel_step_ug=[float(v) for v in a_step]))
summary["disturbance_thresholds"] = {"gyro_deg_s": float(max(thr_g, 0.35)), "accel_m_s2": float(max(thr_a, 0.06))}
summary["events"] = ev_out
summary["flagged_seconds_total"] = int(flag.sum())
summary["flagged_fraction"] = float(flag.mean())

fig, axs = plt.subplots(2, 1, figsize=(11, 5.5), sharex=True)
t1_dt = np.array([ard2dt(s) for s in t1[::10]])
axs[0].semilogy(t1_dt, np.maximum.reduceat(gpk, np.arange(0, n_s, 10)), color=GRAY, lw=0.6)
axs[0].axhline(max(thr_g, 0.35), color="black", ls="--", lw=0.8); axs[0].set_ylabel("peak |Δω| per s (°/s)")
axs[1].semilogy(t1_dt, np.maximum.reduceat(apk, np.arange(0, n_s, 10)), color=GRAY, lw=0.6)
axs[1].axhline(max(thr_a, 0.06), color="black", ls="--", lw=0.8); axs[1].set_ylabel("peak |Δa| per s (m/s²)")
for ax in axs:
    shade_known(ax)
    for e in ev_out:
        ax.axvline(ard2dt(e["t_h"] * 3600), color=TEMP_C, lw=0.8, alpha=0.7)
axs[0].set_title("Disturbance screen: peak deviation from 5-min running median (red = detected event, purple = known)")
timeaxis(axs[1]); fig.tight_layout(); fig.savefig(os.path.join(OUT, "10_disturbance_screen.png")); plt.close(fig)

# zoom plots around known events
ZOOMS = [KNOWN[0], ("Unlogged event 9:46 PM", ct2ard(2026, 11, 22, 21, 46), ct2ard(2026, 11, 22, 21, 47)), KNOWN[1], KNOWN[2]]
fig, axs = plt.subplots(3, 4, figsize=(18, 9))
for c, (name, a0, a1_) in enumerate(ZOOMS):
    pad = 300 if c < 3 else 600
    sel = (t > a0 - pad) & (t < a1_ + pad)
    tt = np.array([ard2dt(s) for s in t[sel]])
    for i, a in enumerate(AX):
        axs[0, c].plot(tt, gyr[sel, i], color=C[a], lw=0.6, label=f"g{a}")
        axs[1, c].plot(tt, acc[sel, i] - acc[sel, i].mean(), color=C[a], lw=0.6, label=f"a{a}")
    axs[2, c].plot(tt, temp[sel], color=TEMP_C, lw=0.8)
    axs[0, c].set_title(name); axs[0, c].set_ylabel("°/s"); axs[1, c].set_ylabel("m/s² (minus window mean)")
    axs[2, c].set_ylabel("°C")
    for r in range(3):
        axs[r, c].xaxis.set_major_formatter(mdates.DateFormatter("%H:%M")); axs[r, c].tick_params(axis="x", labelsize=8)
axs[0, 0].legend(fontsize=7, ncol=3); axs[1, 0].legend(fontsize=7, ncol=3)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "11_known_event_zooms.png")); plt.close(fig)

# ---------------------------------------------------------------- Allan sensitivity to the disturbances
pre_end = ct2ard(2026, 11, 23, 18, 10)
sel_pre = t < pre_end
sens = {}
ms_pre = mlist(int(sel_pre.sum()))
q0, q1 = ct2ard(2026, 11, 23, 0, 50), ct2ard(2026, 11, 23, 13, 50)   # quiet overnight window, no flagged activity
sel_q = (t >= q0) & (t < q1); nq = int(sel_q.sum()); ms_q = mlist(nq)
quiet = {}
for i, a in enumerate(AX):
    rq = characterize(gyr[sel_q, i], "g", ms_q, nq); aq = characterize(acc[sel_q, i], "a", ms_q, nq)
    quiet["g" + a] = fmt_g(rq); quiet["a" + a] = fmt_a(aq)
    quiet["g" + a]["_adev"] = rq; quiet["a" + a]["_adev"] = aq
fig, axs = plt.subplots(1, 2, figsize=(13, 4.6))
for i, a in enumerate(AX):
    axs[0].loglog(taus, G[a]["adev"] * 3600, color=C[a], lw=2, label=f"g{a} full 24 h")
    rq = quiet["g" + a].pop("_adev"); axs[0].loglog(rq["taus"], rq["adev"] * 3600, color=C[a], lw=1, ls="--", label=f"g{a} quiet 12:50 AM-1:50 PM")
    axs[1].loglog(taus, A[a]["adev"] / G0 * 1e6, color=C[a], lw=2, label=f"a{a} full 24 h")
    aq = quiet["a" + a].pop("_adev"); axs[1].loglog(aq["taus"], aq["adev"] / G0 * 1e6, color=C[a], lw=1, ls="--", label=f"a{a} quiet 12:50 AM-1:50 PM")
axs[0].set_ylabel("ADEV (°/h)"); axs[1].set_ylabel("ADEV (µg)")
for ax in axs: ax.set_xlabel("τ (s)"); ax.legend(fontsize=7, ncol=2)
axs[0].set_title("Full run vs 13 h quiet overnight window (no detected activity)")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "16_allan_quiet_window.png")); plt.close(fig)
summary["quiet_window_0050_1350"] = quiet

# spectral lines in the gyro and accel (peaks > 8x the local median of the Welch PSD)
tones = {}
for nm, data in [("gx", gyr[:, 0]), ("gy", gyr[:, 1]), ("gz", gyr[:, 2]), ("ax", acc[:, 0]), ("ay", acc[:, 1]), ("az", acc[:, 2])]:
    f, p = signal.welch(data - data.mean(), fs=fs, nperseg=2 ** 16)
    base = median_filter(p, size=201, mode="nearest")
    pk, _ = signal.find_peaks(p / base, height=8, distance=20)
    pk = pk[f[pk] > 0.02]
    order = pk[np.argsort(p[pk] / base[pk])[::-1]][:10]
    tones[nm] = [[round(float(f[k]), 4), round(float(p[k] / base[k]), 1)] for k in sorted(order)]
summary["spectral_lines_hz_and_ratio"] = tones

fig, axs = plt.subplots(1, 2, figsize=(13, 4.4))
for i, a in enumerate(AX):
    rp = characterize(gyr[sel_pre, i], "g", ms_pre, int(sel_pre.sum()))
    ra = characterize(acc[sel_pre, i], "a", ms_pre, int(sel_pre.sum()))
    sens[a] = {"gyro_BI_full": G[a]["B"] * 3600, "gyro_BI_pre_handling": rp["B"] * 3600,
               "gyro_ARW_full": G[a]["N_line"] * 60, "gyro_ARW_pre": rp["N_line"] * 60,
               "accel_BI_full_ug": A[a]["B"] / G0 * 1e6, "accel_BI_pre_ug": ra["B"] / G0 * 1e6,
               "accel_VRW_full": A[a]["N_line"] * 60, "accel_VRW_pre": ra["N_line"] * 60}
    axs[0].loglog(taus, G[a]["adev"] * 3600, color=C[a], lw=2, label=f"g{a} full 24 h")
    axs[0].loglog(rp["taus"], rp["adev"] * 3600, color=C[a], lw=1, ls="--", label=f"g{a} ends 6:10 PM")
    axs[1].loglog(taus, A[a]["adev"] / G0 * 1e6, color=C[a], lw=2, label=f"a{a} full 24 h")
    axs[1].loglog(ra["taus"], ra["adev"] / G0 * 1e6, color=C[a], lw=1, ls="--", label=f"a{a} ends 6:10 PM")
axs[0].set_ylabel("ADEV (°/h)"); axs[1].set_ylabel("ADEV (µg)")
for ax in axs: ax.set_xlabel("τ (s)"); ax.legend(fontsize=7, ncol=2)
axs[0].set_title("Effect of dropping the final 6:10-6:40 PM handling period")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "12_allan_disturbance_sensitivity.png")); plt.close(fig)
summary["sensitivity_drop_final_handling"] = sens

# ---------------------------------------------------------------- noise stationarity: hourly ARW / VRW
nh = int(round(3600 * fs)); H = len(t) // nh
ms_h = mlist(nh)
hourly = {"hour_start_ct": [], "ARW": {a: [] for a in AX}, "VRW": {a: [] for a in AX}, "gyro_mean_deg_h": {a: [] for a in AX}, "temp": []}
for h in range(H):
    s = slice(h * nh, (h + 1) * nh)
    hourly["hour_start_ct"].append(ard2dt(t[h * nh]).strftime("%m-%d %H:%M"))
    hourly["temp"].append(float(temp[s].mean()))
    m_short = np.array([25, 50, 100, 250])  # 1-10 s
    for i, a in enumerate(AX):
        ad = oadev(gyr[s, i], dt, m_short); hourly["ARW"][a].append(float(np.exp(np.mean(np.log(ad) + 0.5 * np.log(m_short * dt))) * 60))
        ad = oadev(acc[s, i], dt, m_short); hourly["VRW"][a].append(float(np.exp(np.mean(np.log(ad) + 0.5 * np.log(m_short * dt))) * 60))
        hourly["gyro_mean_deg_h"][a].append(float(gyr[s, i].mean() * 3600))
fig, axs = plt.subplots(3, 1, figsize=(11, 7.5), sharex=True)
hx = [ard2dt(h * 3600 + 1800) for h in range(H)]
for a in AX:
    axs[0].plot(hx, hourly["ARW"][a], "o-", color=C[a], ms=4, label=f"g{a}")
    axs[1].plot(hx, hourly["VRW"][a], "o-", color=C[a], ms=4, label=f"a{a}")
axs[2].plot(hx, hourly["temp"], "o-", color=TEMP_C, ms=4)
axs[0].set_ylabel("ARW (°/√h)"); axs[1].set_ylabel("VRW (m/s/√h)"); axs[2].set_ylabel("mean temp (°C)")
axs[0].set_title("Noise stationarity: white-noise level fitted per 1-hour block (τ = 1-10 s)")
axs[0].legend(ncol=3, fontsize=8); axs[1].legend(ncol=3, fontsize=8)
for ax in axs: shade_known(ax)
timeaxis(axs[2]); fig.tight_layout(); fig.savefig(os.path.join(OUT, "13_hourly_noise_stationarity.png")); plt.close(fig)
summary["hourly"] = hourly

# ---------------------------------------------------------------- integrated attitude and velocity drift
fig, axs = plt.subplots(1, 2, figsize=(13, 4.4))
th_h = np.arange(1, 24 * 3600, 60) / 3600
for i, a in enumerate(AX):
    ang = np.cumsum(gyr[:, i] - gyr[:, i].mean()) * dt   # deg, run-mean bias removed
    axs[0].plot(t[::1500] / 3600, ang[::1500], color=C[a], label=f"∫g{a} (mean bias removed)")
    axs[0].plot(th_h, G[a]["N_line"] * np.sqrt(th_h * 3600) * 60 / 60 * np.sqrt(1) , color=C[a], ls=":", lw=0.8)
    vel = np.cumsum(acc[:, i] - acc[:, i].mean()) * dt
    axs[1].plot(t[::1500] / 3600, vel[::1500], color=C[a], label=f"∫a{a} (mean removed)")
axs[0].set_xlabel("hours into run"); axs[0].set_ylabel("integrated angle (°)")
axs[0].set_title("Heading/attitude drift with a perfect constant-bias calibration\n(dotted: 1σ ARW envelope N·√t)")
axs[1].set_xlabel("hours into run"); axs[1].set_ylabel("integrated velocity (m/s)")
axs[1].set_title("Velocity drift with a perfect constant-bias calibration")
for ax in axs: ax.legend(fontsize=7.5)
fig.tight_layout(); fig.savefig(os.path.join(OUT, "14_integrated_drift.png")); plt.close(fig)

# ---------------------------------------------------------------- tilt / gravity
tilt_x = np.degrees(np.arctan2(am[:, 1], am[:, 2])); tilt_y = np.degrees(np.arctan2(-am[:, 0], np.hypot(am[:, 1], am[:, 2])))
fig, ax = plt.subplots(figsize=(11, 3.6))
ax.plot(tm_dt, (tilt_x - tilt_x.mean()) * 3600, color=C["x"], lw=0.8, label="roll (from ay/az)")
ax.plot(tm_dt, (tilt_y - tilt_y.mean()) * 3600, color=C["y"], lw=0.8, label="pitch (from ax)")
ax.set_ylabel("tilt minus mean (arcsec)"); ax.legend(); shade_known(ax); timeaxis(ax)
ax.set_title(f"Accelerometer-derived tilt, 1-min means (mean tilt from vertical {summary['static_bias']['tilt_from_z_deg']:.2f}°)")
fig.tight_layout(); fig.savefig(os.path.join(OUT, "15_tilt.png")); plt.close(fig)

# ---------------------------------------------------------------- export tables
hdr = "tau_s," + ",".join([f"g{a}_adev_deg_h,g{a}_lo68,g{a}_hi68" for a in AX] + [f"a{a}_adev_ug,a{a}_lo68,a{a}_hi68" for a in AX])
cols = [taus]
for a in AX: cols += [G[a]["adev"] * 3600, G[a]["lo"] * 3600, G[a]["hi"] * 3600]
for a in AX: cols += [A[a]["adev"] / G0 * 1e6, A[a]["lo"] / G0 * 1e6, A[a]["hi"] / G0 * 1e6]
np.savetxt(os.path.join(OUT, "allan_with_ci.csv"), np.column_stack(cols), delimiter=",", header=hdr, comments="", fmt="%.6g")
with open(os.path.join(OUT, "summary.json"), "w", encoding="utf-8") as fh:
    json.dump(summary, fh, indent=2, default=float)
print(json.dumps({k: summary[k] for k in ["start_ct", "end_ct", "arduino_clock_ppm_slow", "clock_fit_residuals_s", "gyro", "accel",
                                         "max_rel_diff_vs_logger_allan", "logger_min_gyro_adev_deg_h", "static_bias", "temperature",
                                         "events", "sensitivity_drop_final_handling", "calib_stat_unique", "histograms"]},
                 indent=1, default=float))
