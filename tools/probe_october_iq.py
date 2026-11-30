"""Bounded October IQ tone diagnostics; never constructs Doppler observations.

Uses explicit unverified u8 I+jQ/Fs/tuner hypotheses. Reads four windows from
the deflated five-minute member in one sequential pass and verifies full CRC/hash.
Selection times come from the historical figure; this is not held-out validation.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys
from zipfile import ZipFile
import numpy as np
from scipy.signal import butter, sosfiltfilt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from honeywell_nav.recorded_iridium.iq import MAX_WINDOW_BYTES


def window_bounds(time_s, fs, duration_s=.024, lead_s=.004):
    if not np.isfinite([time_s, fs, duration_s, lead_s]).all() or time_s < lead_s or fs <= 0 or duration_s <= 0:
        raise ValueError("Invalid sample-time hypothesis")
    start = 2 * int(round((time_s-lead_s)*fs))
    count = 2 * int(round(duration_s*fs))
    if count < 4096 or count > MAX_WINDOW_BYTES:
        raise ValueError("Probe must be bounded and contain enough samples")
    return start, count


def stream_windows(stream, requests):
    """Requests are sorted nonoverlapping (byte offset,count); no deep ZIP seeks."""
    position = 0
    digest = hashlib.sha256()
    prefix = hashlib.sha256()
    prefix_size = 144_000_000
    windows = []
    def read(count):
        nonlocal position
        data = stream.read(count)
        if not data:
            raise ValueError("Unexpected EOF in IQ member")
        digest.update(data)
        if position < prefix_size:
            prefix.update(data[:prefix_size-position])
        position += len(data)
        return data
    for offset, count in requests:
        if offset < position or offset % 2 or count % 2 or not 4096 <= count <= MAX_WINDOW_BYTES:
            raise ValueError("Sorted, nonoverlapping, even bounded windows required")
        while position < offset:
            read(min(8*1024*1024, offset-position))
        parts, remaining = [], count
        while remaining:
            data = read(remaining)
            parts.append(data)
            remaining -= len(data)
        windows.append(b"".join(parts))
    while data := stream.read(8*1024*1024):
        digest.update(data)
        if position < prefix_size:
            prefix.update(data[:prefix_size-position])
        position += len(data)
    return windows, dict(size=position, sha256=digest.hexdigest(), first_144MB_sha256=prefix.hexdigest())


def tone_probe(raw, *, fs, tuner_hz, nominal_hypothesis_hz, start_sample, reference_time_s=None):
    if len(raw) % 2 or len(raw) > MAX_WINDOW_BYTES or not np.isfinite([fs, tuner_hz, nominal_hypothesis_hz]).all() or fs <= 0:
        raise ValueError("Invalid explicit IQ hypothesis")
    data = np.frombuffer(raw, np.uint8).reshape(-1, 2).astype(float)
    x = data[:, 0] + 1j*data[:, 1]
    x -= x.mean()
    nfft, hop = 2048, 512
    if len(x) < nfft:
        raise ValueError("Too few samples")
    frequency = np.fft.fftshift(np.fft.fftfreq(nfft, 1/fs))
    band = abs(frequency-(nominal_hypothesis_hz-tuner_hz)) < 45_000
    if not band.any():
        raise ValueError("Carrier hypothesis outside IQ bandwidth")
    starts = np.arange(0, len(x)-nfft+1, hop)
    powers = np.array([abs(np.fft.fftshift(np.fft.fft(x[s:s+nfft]*np.hanning(nfft))))**2 for s in starts])
    k, j = np.unravel_index(np.argmax(powers[:, band]), powers[:, band].shape)
    peak_hz = frequency[np.flatnonzero(band)[j]]
    # Narrowband phase-slope is only a candidate tone estimator. A modulated
    # waveform's spectral line can be a sideband; coherent tone != carrier ID.
    mixed = x * np.exp(-2j*np.pi*peak_hz*np.arange(len(x))/fs)
    filtered = sosfiltfilt(butter(6, 8000, fs=fs, output="sos"), mixed)
    # Center a short fit on the data-selected maximum-energy spectral frame.
    center = int(starts[k] + nfft//2)
    left, right = max(0, center-512), min(len(x), center+512)
    times = np.arange(left, right)/fs
    phase = np.unwrap(np.angle(filtered[left:right]))
    slope, intercept = np.polyfit(times-times.mean(), phase, 1)
    rms_phase = np.sqrt(np.mean((phase-(intercept+slope*(times-times.mean())))**2))
    rf = tuner_hz + peak_hz + slope/(2*np.pi)
    result = dict(status="unassociated_tone_hypothesis_NOT_verified_carrier_or_Doppler",
        sample_rate_hypothesis_hz=fs, tuner_hypothesis_hz=tuner_hz, nominal_hypothesis_hz=nominal_hypothesis_hz,
        start_complex_sample=start_sample, fft_peak_baseband_hz=float(peak_hz),
        tone_rf_hypothesis_hz=float(rf), signed_carrier_relative_hypothesis_hz=float(rf-nominal_hypothesis_hz),
        fit_center_file_time_hypothesis_s=float((start_sample+center)/fs),
        phase_linearity_rms_rad=float(rms_phase), window_sha256=hashlib.sha256(raw).hexdigest(),
        navigation_admissible=False, norad_id=None, utc=None, covariance_hz2=None)
    if reference_time_s is not None:
        # Fixed interior prefix hypotheses, selected from the observed burst
        # structure, not optimized against the PDF frequencies. Times still
        # come from the figure, so this is not an independent burst detector.
        result["prefix_phase_hypotheses"] = []
        for lo, hi in [(.00025, .00175), (.00025, .002)]:
            a = round((reference_time_s+lo)*fs-start_sample)
            b = round((reference_time_s+hi)*fs-start_sample)
            if not 0 <= a < b <= len(filtered):
                raise ValueError("Prefix hypothesis outside bounded IQ window")
            times = np.arange(a, b)/fs
            phase = np.unwrap(np.angle(filtered[a:b]))
            slope, intercept = np.polyfit(times-times.mean(), phase, 1)
            estimated = tuner_hz+peak_hz+slope/(2*np.pi)
            result["prefix_phase_hypotheses"].append(dict(interval_from_figure_time_s=[lo, hi],
                tone_rf_hypothesis_hz=float(estimated), signed_carrier_relative_hypothesis_hz=float(estimated-nominal_hypothesis_hz),
                phase_linearity_rms_rad=float(np.sqrt(np.mean((phase-(intercept+slope*(times-times.mean())))**2)))))
    return result, (frequency[band], (start_sample+starts+nfft/2)/fs, powers[:, band])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/october_doppler_recovery/iq_probe_v2")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    from recover_october_vectors import extract, ARCHIVE, MEMBER
    with ZipFile(ROOT / ARCHIVE) as archive:
        rows, _, _ = extract(archive.read(MEMBER))
        selected = rows
        requests = [window_bounds(row["figure_time_s"], 2_400_000) for row in selected]
        iq_member = "Honeywell 2026 Fall /Tyson/Data/capture_ira_5min.iq"
        with archive.open(iq_member) as stream:
            windows, fingerprint = stream_windows(stream, requests)
    results, plots = [], []
    for row, raw, (offset, count) in zip(selected, windows, requests):
        result, plot = tone_probe(raw, fs=2_400_000, tuner_hz=1_625_800_000,
                                 nominal_hypothesis_hz=1_626_270_833.3333333, start_sample=offset//2,
                                 reference_time_s=row["figure_time_s"])
        result.update(figure_index=row["index"], figure_time_s=row["figure_time_s"],
                      figure_frequency_relative_hz=row["figure_measured_relative_ringalert_hz"],
                      tone_minus_figure_hypothesis_hz=result["signed_carrier_relative_hypothesis_hz"]-row["figure_measured_relative_ringalert_hz"])
        results.append(result)
        if row["index"] in [0, 3, 27, 47]:
            plots.append((result, plot))
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(2, 2, figsize=(12, 7), constrained_layout=True)
    for ax, (result, (frequency, times, power)) in zip(axes.flat, plots):
        ax.pcolormesh((times-result["figure_time_s"])*1000, frequency/1000,
                      10*np.log10(np.maximum(power.T, 1e-20)), shading="auto", cmap="magma")
        ax.set(xlabel="Time from selected figure point [ms]", ylabel="Hypothesized baseband frequency [kHz]",
               title=f"Figure point {result['figure_index']}; t={result['figure_time_s']:.6f} s")
    fig.suptitle("Original five-minute IQ: conditional u8 / 2.4 Msps / I+jQ probes; no satellite association")
    fig.savefig(args.output / "selected_iq_spectrograms.png", dpi=150)
    plt.close(fig)
    result = dict(schema="honeywell.october-iq-probe/1", source_archive=ARCHIVE, member=iq_member,
        full_iq_fingerprint=fingerprint, analyzed_complex_samples=sum(len(w)//2 for w in windows),
        probes=results, ekf_admitted_observations=0,
        warning="Figure-selected windows and unverified RF settings; not an independent validation of the historical Doppler fit")
    differences = np.array([p["prefix_phase_hypotheses"][0]["signed_carrier_relative_hypothesis_hz"]-p["figure_frequency_relative_hz"] for p in results])
    sensitivity = np.array([p["prefix_phase_hypotheses"][1]["tone_rf_hypothesis_hz"]-p["prefix_phase_hypotheses"][0]["tone_rf_hypothesis_hz"] for p in results])
    result["prefix_comparison"] = dict(count=len(results), rms_difference_to_figure_hz=float(np.sqrt(np.mean(differences**2))),
        maximum_absolute_difference_hz=float(max(abs(differences))),
        interval_change_rms_hz=float(np.sqrt(np.mean(sensitivity**2))),
        meaning="RF estimator sensitivity/correspondence only; not residual against satellite prediction or calibrated measurement sigma")
    import csv
    with (args.output / "iq_frequency_candidates.csv").open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["figure_index", "figure_time_hypothesis_s", "received_rf_hypothesis_hz", "signed_carrier_relative_hypothesis_hz", "minus_figure_hz", "prefix_interval_change_hz", "navigation_admissible"])
        for p, delta, change in zip(results, differences, sensitivity):
            candidate = p["prefix_phase_hypotheses"][0]
            writer.writerow([p["figure_index"], p["figure_time_s"], candidate["tone_rf_hypothesis_hz"], candidate["signed_carrier_relative_hypothesis_hz"], delta, change, False])
    fig, axes = plt.subplots(2, 1, figsize=(10, 7), constrained_layout=True)
    times = np.array([p["figure_time_s"] for p in results])
    axes[0].scatter(times, [p["figure_frequency_relative_hz"]/1000 for p in results], label="PDF plotted coordinates", s=25)
    axes[0].scatter(times, [p["prefix_phase_hypotheses"][0]["signed_carrier_relative_hypothesis_hz"]/1000 for p in results], label="IQ prefix-tone hypotheses", s=15, marker="x")
    axes[0].set(ylabel="Carrier-relative frequency hypothesis [kHz]", title="Figure versus original IQ candidates; no independent satellite prediction")
    axes[1].plot(times, differences, ".", label="IQ candidate minus PDF coordinate")
    axes[1].plot(times, sensitivity, "x", label="Change when extending prefix fit by 0.25 ms")
    axes[1].set(xlabel="Figure-relative time [s]", ylabel="Difference [Hz]")
    for ax in axes:
        ax.grid(alpha=.2)
        ax.legend(fontsize=8)
    fig.savefig(args.output / "iq_vs_figure_candidates.png", dpi=150)
    plt.close(fig)
    (args.output / "result.json").write_text(json.dumps(result, indent=2))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
