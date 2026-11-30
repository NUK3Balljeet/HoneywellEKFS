"""IQ-driven simplex burst/prefix/frequency extraction, independent of figures.

Defaults refer to documented capture settings, not calibrated hardware facts.
No figure/log timestamps or orbital predictions enter detection or estimation.
Outputs are candidate observations with explicit admission blockers.
"""
from __future__ import annotations
import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import math
from pathlib import Path
import sys
from types import SimpleNamespace
from zipfile import ZipFile
import numpy as np
from scipy.signal import butter, sosfiltfilt, resample_poly, find_peaks
from scipy.optimize import minimize_scalar

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = "Honeywell 2026 Fall -20261115T004107Z-1-003.zip"
MEMBER = "Honeywell 2026 Fall /Tyson/Data/capture_ira_5min.iq"
IQ_SHA = "d83e4c53ecc22b7cf01d401c806841eb5ecbd55bc036f38d00ad462dad91add1"
TOOLKIT_SHA = "7938ae032e2a4e0da554a611ebc7f12a23101e0f"
VERSION = "honeywell.independent-iridium/1"


@dataclass(frozen=True)
class Settings:
    sample_rate_hz: float = 2_400_000
    tuner_hz: float = 1_625_800_000
    nfft: int = 2048
    hop: int = 1024
    peak_ratio: float = 50
    concentration: float = .35
    minimum_frames: int = 2
    def __post_init__(self):
        if self.sample_rate_hz <= 0 or self.hop <= 0 or self.nfft < self.hop or self.nfft % self.hop:
            raise ValueError("Invalid explicit detector settings")
        if self.sample_rate_hz/200_000 != round(self.sample_rate_hz/200_000):
            raise ValueError("This version requires an integer 200 ksample/s decimation")


def iq_bytes(raw):
    if len(raw) % 2:
        raise ValueError("Odd interleaved IQ byte count")
    v = np.frombuffer(raw, np.uint8).reshape(-1, 2).astype(np.float32)
    return (v[:, 0]-127.5) + 1j*(v[:, 1]-127.5)


def frame_peaks(x, start_sample, settings):
    """All visible simplex frequencies; frame-local noise/concentration screen."""
    s = settings
    if len(x) < s.nfft:
        return []
    windows = np.lib.stride_tricks.sliding_window_view(x, s.nfft)[::s.hop]
    power = abs(np.fft.fft(windows*np.hanning(s.nfft), axis=1))**2
    freq = np.fft.fftfreq(s.nfft, 1/s.sample_rate_hz)
    indices = np.flatnonzero((freq+s.tuner_hz >= 1_626_000_000-40_000) &
                             (freq+s.tuner_hz <= 1_626_500_000+40_000))
    noise = np.median(power, axis=1)
    output = []
    for i, row in enumerate(power):
        for k in indices[(row[indices] > row[indices-1]) & (row[indices] > row[indices+1]) &
                          (row[indices] > s.peak_ratio*noise[i])]:
            concentration = row[k-1:k+2].sum()/max(row[k-15:k+16].sum(), 1e-30)
            if concentration >= s.concentration:
                output.append(dict(sample=start_sample+i*s.hop, frequency_hz=float(freq[k]),
                    ratio=float(row[k]/max(noise[i], 1e-30)), concentration=float(concentration)))
    return output


def group_detections(peaks, settings):
    """Connect only close frequency/time prefix detections; retain source ranges."""
    active, groups = [], []
    for peak in sorted(peaks, key=lambda p: p["sample"]):
        expired = [g for g in active if peak["sample"]-g[-1]["sample"] > 2*settings.hop]
        groups.extend(expired)
        active = [g for g in active if g not in expired]
        candidates = [g for g in active if abs(g[-1]["frequency_hz"]-peak["frequency_hz"]) <= 2500
                      and peak["sample"] > g[-1]["sample"]]
        if candidates:
            min(candidates, key=lambda g: abs(g[-1]["frequency_hz"]-peak["frequency_hz"])).append(peak)
        else:
            active.append([peak])
    groups.extend(active)
    result = []
    for group in groups:
        if len(group) < settings.minimum_frames:
            continue
        best = max(group, key=lambda p: p["ratio"])
        item = dict(detection_start_sample=group[0]["sample"],
                    detection_end_sample=group[-1]["sample"]+settings.nfft,
                    coarse_baseband_hz=best["frequency_hz"], frames=len(group),
                    maximum_peak_to_noise_ratio=best["ratio"])
        # Discard overlapping side lobes in the same narrow carrier integration.
        duplicate = next((r for r in result if abs(r["coarse_baseband_hz"]-item["coarse_baseband_hz"]) < 3000
            and item["detection_start_sample"] < r["detection_end_sample"]+settings.hop
            and item["detection_end_sample"] > r["detection_start_sample"]-settings.hop), None)
        if duplicate is None:
            result.append(item)
        elif item["maximum_peak_to_noise_ratio"] > duplicate["maximum_peak_to_noise_ratio"]:
            result[result.index(duplicate)] = item
    return sorted(result, key=lambda r: r["detection_start_sample"])


def detect_stream(stream, settings, maximum_samples=None):
    block_samples = 2**20
    carry = np.empty(0, np.complex64)
    position, peaks = 0, []
    digest = hashlib.sha256()
    while True:
        remaining = block_samples if maximum_samples is None else min(block_samples, maximum_samples-position)
        if remaining <= 0:
            break
        raw = stream.read(2*remaining)
        if not raw:
            break
        digest.update(raw)
        data = iq_bytes(raw)
        x = np.concatenate([carry, data])
        start = position-len(carry)
        peaks.extend(frame_peaks(x, start, settings))
        position += len(data)
        carry = x[-(settings.nfft-settings.hop):]
    return group_detections(peaks, settings), dict(complex_samples=position, sha256=digest.hexdigest(),
        hash_scope="full_member" if maximum_samples is None else "analyzed_prefix", spectral_peak_frames=len(peaks))


def requested_windows(stream, requests):
    """Sorted possibly overlapping byte ranges; one forward pass, bounded buffer."""
    position, base, buffer = 0, 0, b""
    for offset, count in requests:
        if offset < base or offset % 2 or count % 2 or not 4096 <= count <= 500_000:
            raise ValueError("Invalid sorted bounded IQ request")
        while position < offset+count:
            data = stream.read(min(1024*1024, offset+count-position))
            if not data:
                raise ValueError("IQ window outside recording")
            buffer += data
            position += len(data)
            if len(buffer) > 2*1024*1024 and offset > base:
                drop = min(offset-base, len(buffer)-1024*1024)
                buffer, base = buffer[drop:], base+drop
        yield buffer[offset-base:offset-base+count]
        drop = offset-base
        buffer, base = buffer[drop:], offset


def phase_fit(x, fs):
    """Frequency and conditional HAC phase-slope standard error (not total R)."""
    t = (np.arange(len(x))-(len(x)-1)/2)/fs
    phase = np.unwrap(np.angle(x))
    design = np.column_stack([np.ones(len(x)), t])
    fit = np.linalg.lstsq(design, phase, rcond=None)[0]
    residual = phase-design@fit
    scores = design*residual[:, None]
    meat = scores.T@scores
    for lag in range(1, min(20, len(x)//4)):
        weight = 1-lag/20
        block = scores[lag:].T@scores[:-lag]
        meat += weight*(block+block.T)
    inverse = np.linalg.inv(design.T@design)
    cov = inverse@meat@inverse
    return dict(frequency_hz=float(fit[1]/(2*np.pi)), phase_rms_rad=float(np.sqrt(np.mean(residual**2))),
                conditional_sigma_hz=float(np.sqrt(max(cov[1, 1], 0))/(2*np.pi)))


def automatic_prefix(y, fs):
    """Earliest contiguous high-amplitude, locally phase-linear interval."""
    length, hop = round(.0004*fs), round(.0001*fs)
    noise = max(float(np.median(abs(y[:round(.001*fs)])**2)), 1e-12)
    peak = float(np.max(abs(y)**2))
    flags = []
    for start in range(0, min(len(y), round(.010*fs))-length, hop):
        segment = y[start:start+length]
        good = np.mean(abs(segment)**2) > max(5*noise, .08*peak) and phase_fit(segment, fs)["phase_rms_rad"] < .18
        flags.append(good)
    runs, begin = [], None
    for i, good in enumerate(flags+[False]):
        if good and begin is None:
            begin = i
        if not good and begin is not None:
            left, right = begin*hop, (i-1)*hop+length
            if right-left >= round(.0009*fs):
                runs.append((left, right))
            begin = None
    if not runs:
        return None
    left, right = runs[0]
    # Trim local filter/edge influence and cap long coincidental coherent runs.
    left += round(.00015*fs)
    right = min(right-round(.00015*fs), left+round(.0020*fs))
    return left, right


def rrc(fs=200_000, symbol_rate=25_000, beta=.4, span=10):
    sps = fs/symbol_rate
    t = np.arange(-span*sps/2, span*sps/2+1)/sps
    values = []
    for a in t:
        if abs(a) < 1e-9:
            v = 1-beta+4*beta/np.pi
        elif abs(abs(a)-1/(4*beta)) < 1e-9:
            v = beta/np.sqrt(2)*((1+2/np.pi)*np.sin(np.pi/(4*beta))+(1-2/np.pi)*np.cos(np.pi/(4*beta)))
        else:
            v = (np.sin(np.pi*a*(1-beta))+4*beta*a*np.cos(np.pi*a*(1+beta)))/(np.pi*a*(1-(4*beta*a)**2))
        values.append(v)
    h = np.array(values)
    return h/np.sqrt(np.sum(h*h))


def demodulate(y, fs, carrier_hz, prefix_end):
    """UW correlation, matched-filter symbols and decision-directed phase loop."""
    from scipy.signal import correlate
    corrected = y*np.exp(-2j*np.pi*carrier_hz*np.arange(len(y))/fs)
    matched = np.convolve(corrected, rrc(fs), mode="same")
    sps = round(fs/25_000)
    uw = np.array([1, -1, -1, -1, -1, 1, 1, 1, -1, 1, 1, -1])
    template = np.r_[np.ones(16), uw]
    best = None
    for phase in range(sps):
        symbols = matched[phase::sps]
        correlation = correlate(symbols, template, mode="valid")
        energy = np.convolve(abs(symbols)**2, np.ones(len(template)), mode="valid")
        score = abs(correlation)/np.sqrt(np.maximum(energy*len(template), 1e-30))
        # A prefix search provides a time region, never a historical timestamp.
        positions = (np.arange(len(score))+16)*sps+phase
        allowed = abs(positions-prefix_end) <= round(.0012*fs)
        if not allowed.any():
            continue
        index = np.flatnonzero(allowed)[np.argmax(score[allowed])]
        candidate = (float(score[index]), phase, index, np.angle(correlation[index]))
        if best is None or candidate[0] > best[0]:
            best = candidate
    if best is None:
        return dict(status="no_sync_search_region")
    score, phase, index, rotation = best
    start = int(phase+(index+16)*sps)
    symbols = matched[start::sps][:444]*np.exp(-1j*rotation+1j*np.pi/4)
    old, loop_phase, bits, hard, phase_errors = 0, 0., [], [], []
    mapping = [0, 2, 3, 1]
    for symbol in symbols:
        value = symbol*np.exp(-1j*loop_phase)
        quadrant = int(np.rint((np.angle(value)-np.pi/4)/(np.pi/2))) % 4
        error = np.angle(value*np.exp(-1j*(np.pi/4+quadrant*np.pi/2)))
        phase_errors.append(float(error))
        loop_phase += .2*error
        hard.append(quadrant)
        pair = mapping[(quadrant-old) % 4]
        bits.extend([pair//2, pair % 2])
        old = quadrant
    expected = "001100000011000011110011"
    text = "".join(map(str, bits))
    return dict(status="demodulated", uw_correlation=score, uw_start_decimated_sample=start,
        access_bit_errors=sum(a != b for a, b in zip(text[:24], expected)), bitstream=text,
        phase_loop_total_rad=float(loop_phase),
        decision_phase_confidence_percent=int(100*np.mean(abs(np.array(phase_errors)) <= np.deg2rad(22))),
        symbol_mean_amplitude_counts=float(np.mean(abs(symbols))))


def decode_toolkit(demod, rf_hz, time_s):
    if demod.get("status") != "demodulated" or demod["access_bit_errors"] != 0 or demod["uw_correlation"] < .7:
        return dict(status="sync_not_validated", internal_satellite_id=None)
    vendor = ROOT/"tools/vendor"/("iridium_toolkit_"+TOOLKIT_SHA[:12])
    sys.path.insert(0, str(vendor))
    import bitsparser
    bitsparser.set_opts(SimpleNamespace(errorfile=None, channelize=False, uwec=False, harder=False,
        perfect=False, freqclass=True, forcetype=None, linefilter={"type":"All"}, ofmt=[], verbose=False))
    bits = demod["bitstream"]
    # gr-iridium differential symbol pairs use RAW ordering; upstream swaps
    # each pair before deinterleaving BCH words (UW BPSK pairs are symmetric).
    confidence = demod["decision_phase_confidence_percent"]
    level = max(demod["symbol_mean_amplitude_counts"], 1e-10)
    line = f"RAW: u-independent {time_s*1000:.6f} {round(rf_hz)} A:OK I:000000001 {confidence}% {level:.8f} {len(bits)} {bits}"
    try:
        from unittest.mock import patch
        # Upstream expects fileinput context for source line numbering. We pass
        # exactly one in-memory frame without changing upstream packet logic.
        with patch("fileinput.lineno", return_value=1):
            packet = bitsparser.Message(line).upgrade()
        words = bitsparser.de_interleave3(bitsparser.symbol_reverse(bits)[24:120]) if len(bits) >= 120 else []
        header_checks = [dict(bch_syndrome_zero=bitsparser.ndivide(1207, word[:31]) == 0,
                              even_parity=word.count("1") % 2 == 0) for word in words]
        header_valid = len(header_checks) == 3 and all(w["bch_syndrome_zero"] and w["even_parity"] for w in header_checks)
        ra_valid = type(packet).__name__ == "IridiumRAMessage" and not packet.error and header_valid
        return dict(status="parsed", packet_class=type(packet).__name__, error=bool(packet.error),
            errors=list(packet.error_msg), internal_satellite_id=getattr(packet, "ra_sat", getattr(packet, "sv_id", None)),
            bch_corrected_blocks=getattr(packet, "fixederrs", None), ec_uw=getattr(packet, "ec_uw", 0),
            ra_header_checks=header_checks, protocol_identity_validated=bool(ra_valid),
            packet_payload_text=packet.pretty().partition(" DL ")[2],
            ra_position_units4km=[getattr(packet, "ra_pos_"+a, None) for a in "xyz"],
            absolute_time_from_packet=None)
    except (ValueError, IndexError, AttributeError) as error:
        return dict(status="decoder_exception", exception=str(error), internal_satellite_id=None)


def carrier_candidates(rf_hz, decoded, maximum_total_offset_hz=40_000):
    channels = [3, 4, 7, 10, 11]
    if decoded.get("protocol_identity_validated"):
        channels = [7]
    return [dict(simplex_channel=c, nominal_hz=1_626_000_000+(c-.5)*1_000_000/24,
                 received_minus_nominal_hz=rf_hz-(1_626_000_000+(c-.5)*1_000_000/24))
            for c in channels if abs(rf_hz-(1_626_000_000+(c-.5)*1_000_000/24)) <= maximum_total_offset_hz]


def analyze(raw, offset_sample, detection, settings):
    fs = 200_000
    x = iq_bytes(raw)
    coarse = detection["coarse_baseband_hz"]
    mixed = x*np.exp(-2j*np.pi*coarse*np.arange(len(x))/settings.sample_rate_hz)
    y = resample_poly(mixed, 1, round(settings.sample_rate_hz/fs))
    narrow = sosfiltfilt(butter(5, 6000, fs=fs, output="sos"), y)
    bounds = automatic_prefix(narrow, fs)
    result = dict(**detection, window_start_complex_sample=offset_sample,
        window_sha256=hashlib.sha256(raw).hexdigest(), valid_carrier_estimate=False,
        navigation_admissible=False, norad_id=None, utc=None, frequency_sigma_hz=None,
        blockers=["unverified_capture_UTC", "unverified_sample_clock_and_RF_calibration", "unverified_NORAD_identity",
                  "missing_historical_orbit", "uncalibrated_total_frequency_covariance", "missing_shared_clock_transmitter_priors"])
    if bounds is None:
        result["rejection_reason"] = "no_automatic_coherent_prefix"
        return result
    a, b = bounds
    segment = narrow[a:b]
    fit = phase_fit(segment, fs)
    length = len(segment)
    variants = [phase_fit(segment[round(length*q):length-round(length*q)], fs)["frequency_hz"] for q in [.1, .2]]
    time = (np.arange(length)-(length-1)/2)/fs
    opt = minimize_scalar(lambda f: -abs(np.sum(segment*np.exp(-2j*np.pi*f*time)))**2,
        bounds=(fit["frequency_hz"]-500, fit["frequency_hz"]+500), method="bounded", options={"xatol":1e-5})
    ml = float(opt.x)
    lag = 8
    autocorrelation = float(np.angle(np.vdot(segment[:-lag], segment[lag:]))*fs/(2*np.pi*lag))
    frequency = settings.tuner_hz+coarse+fit["frequency_hz"]
    prefix_start = offset_sample+round(a*settings.sample_rate_hz/fs)
    prefix_end = offset_sample+round(b*settings.sample_rate_hz/fs)
    epoch_sample = (prefix_start+prefix_end)/2
    demod = demodulate(y, fs, fit["frequency_hz"], b)
    decoded = decode_toolkit(demod, frequency, epoch_sample/settings.sample_rate_hz)
    uncertainty_diagnostic = max(fit["conditional_sigma_hz"], abs(ml-fit["frequency_hz"]),
                                 max(abs(v-fit["frequency_hz"]) for v in variants))
    valid = fit["phase_rms_rad"] < .25 and abs(ml-fit["frequency_hz"]) < 50 and max(abs(v-fit["frequency_hz"]) for v in variants) < 50
    result.update(valid_carrier_estimate=bool(valid), prefix_start_complex_sample=prefix_start,
        prefix_end_complex_sample=prefix_end, integration_epoch_complex_sample=epoch_sample,
        relative_time_hypothesis_s=epoch_sample/settings.sample_rate_hz, received_rf_hypothesis_hz=frequency,
        prefix_duration_hypothesis_s=(b-a)/fs, phase_fit=fit,
        alternative_trimmed_estimates_hz=variants, maximum_likelihood_tone_hz=ml,
        autocorrelation_tone_hz=autocorrelation, uncertainty_diagnostic_hz=float(uncertainty_diagnostic),
        uncertainty_status="conditional statistical error and estimator spread; total physical Hz covariance unknown",
        demodulation=demod, decoded=decoded, channel_candidates=carrier_candidates(frequency, decoded))
    result["frame_uw_start_complex_sample"] = (offset_sample+round(demod["uw_start_decimated_sample"]*settings.sample_rate_hz/fs)
        if demod.get("status") == "demodulated" else None)
    result["sample_timing_resolution_s"] = 1/settings.sample_rate_hz
    result["prefix_selection_grid_s"] = .0001
    result["sample_clock_fractional_uncertainty"] = None
    result["shared_receiver_clock_group"] = "capture:"+IQ_SHA
    result["transmitter_frequency_prior"] = None
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT/"docs/independent_iridium/run_v1")
    parser.add_argument("--seconds", type=float, help="Optional prefix-only diagnostic; default is full recording")
    parser.add_argument("--peak-ratio", type=float, default=50)
    args = parser.parse_args()
    settings = Settings(peak_ratio=args.peak_ratio)
    script_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    args.output.mkdir(parents=True, exist_ok=False)
    limit = None if args.seconds is None else round(args.seconds*settings.sample_rate_hz)
    with ZipFile(ROOT/ARCHIVE) as source:
        size = source.getinfo(MEMBER).file_size
        with source.open(MEMBER) as stream:
            detections, fingerprint = detect_stream(stream, settings, limit)
        if limit is None and fingerprint["sha256"] != IQ_SHA:
            raise ValueError("Original IQ digest mismatch")
        print(f"Detected {len(detections)} prefix candidates from {fingerprint['complex_samples']} IQ samples", flush=True)
        (args.output/"detections.json").write_text(json.dumps(detections, indent=2))
        requests = []
        for d in detections:
            offset = max(0, d["detection_start_sample"]-round(.003*settings.sample_rate_hz))
            count = min(round(.030*settings.sample_rate_hz), size//2-offset)
            requests.append((2*offset, 2*count))
        rows = []
        with source.open(MEMBER) as stream:
            for i, (raw, detection, request) in enumerate(zip(requested_windows(stream, requests), detections, requests)):
                row = analyze(raw, request[0]//2, detection, settings)
                row["observation_id"] = f"sha256:{IQ_SHA}:samples:{row.get('prefix_start_complex_sample',detection['detection_start_sample'])}-{row.get('prefix_end_complex_sample',detection['detection_end_sample'])}"
                rows.append(row)
    with (args.output/"observations.jsonl").open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, allow_nan=False)+"\n")
    from collections import Counter
    summary = dict(schema=VERSION, source_archive=ARCHIVE, member=MEMBER, settings=asdict(settings),
        input=fingerprint, detector_uses_figures_or_logs=False, detected=len(detections),
        valid_frequency_estimates=sum(r["valid_carrier_estimate"] for r in rows),
        decoded_packet_classes=dict(Counter(r.get("decoded",{}).get("packet_class","none") for r in rows)),
        internal_id_counts=dict(Counter(str(r.get("decoded",{}).get("internal_satellite_id")) for r in rows)),
        validated_protocol_id_counts=dict(Counter(str(r["decoded"]["internal_satellite_id"]) for r in rows
             if r.get("decoded",{}).get("protocol_identity_validated"))),
        ekf_admitted=0, toolkit_commit=TOOLKIT_SHA,
        extraction_script_sha256=script_hash)
    (args.output/"summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
