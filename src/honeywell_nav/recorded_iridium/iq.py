"""Bounded raw-byte diagnostics under EXPLICIT, unverified IQ hypotheses.

No datatype detection, demodulation, carrier assignment or absolute timing.
Archive reads are PREFIX ONLY: seeking deep into deflated IQ could decompress GB.
"""

from pathlib import Path
from zipfile import ZipFile
import hashlib
import math
import numpy as np

MAX_WINDOW_BYTES = 8*1024*1024


def _bounds(offset, count):
    if any(isinstance(x, bool) or not isinstance(x, int) for x in (offset, count)):
        raise ValueError("integer byte bounds required")
    if offset < 0 or count < 2 or count > MAX_WINDOW_BYTES or offset % 2 or count % 2:
        raise ValueError("even byte bounds and window of 2..8388608 bytes required")


def read_window(path, *, offset_bytes, count_bytes):
    _bounds(offset_bytes, count_bytes)
    path = Path(path)
    if offset_bytes+count_bytes > path.stat().st_size:
        raise ValueError("window exceeds file")
    with path.open("rb") as stream:
        stream.seek(offset_bytes)
        raw = stream.read(count_bytes)
    if len(raw) != count_bytes:
        raise RuntimeError("short IQ read")
    return raw


def read_zip_prefix(archive, member, *, count_bytes):
    _bounds(0, count_bytes)
    with ZipFile(archive, "r") as source:
        if source.namelist().count(member) != 1:
            raise ValueError("exactly one member required")
        if source.getinfo(member).file_size < count_bytes:
            raise ValueError("window exceeds member")
        with source.open(member, "r") as stream:
            raw = stream.read(count_bytes)
    if len(raw) != count_bytes:
        raise RuntimeError("short archived IQ read")
    return raw


def u8_hypothesis(raw, *, assumed_sample_rate_hz, offset_bytes=0):
    """Return JSON-safe diagnostics and plot arrays for (byte0-127.5)+j(byte1-127.5).

    Swapping I/Q produces j*conj(z), hence reverses frequency sign. Neither order
    is verified by a power spectrum. Frequencies/times use the supplied assumed
    rate and two-byte packing; they are conditional results, not capture metadata.
    Power is ADC-count squared, not calibrated watts or dBFS.
    """
    _bounds(offset_bytes, len(raw))
    if not math.isfinite(assumed_sample_rate_hz) or assumed_sample_rate_hz <= 0:
        raise ValueError("finite positive assumed sample rate required")
    fs = float(assumed_sample_rate_hz)
    values = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 2)
    signal = (values[:, 0].astype(np.float32)-127.5).astype(np.complex64)
    signal += 1j*(values[:, 1].astype(np.float32)-127.5)
    dc = signal.mean()
    signal -= dc
    block = max(1, round(fs*0.001))
    nblocks = len(signal)//block
    power = np.mean(np.abs(signal[:nblocks*block].reshape(nblocks, block))**2, axis=1) if nblocks else np.array([])
    times = (np.arange(nblocks)*block+block/2+offset_bytes/2)/fs
    nfft = min(4096, 2**int(math.log2(len(signal))))
    start = int(np.argmax(power))*block if nblocks else 0
    start = min(start, len(signal)-nfft)
    spectrum = np.abs(np.fft.fftshift(np.fft.fft(signal[start:start+nfft]*np.hanning(nfft))))**2
    frequency = np.fft.fftshift(np.fft.fftfreq(nfft, 1/fs))
    # Statistics compare byte hypotheses only; no assertion that one is correct.
    signed = values.view(np.int8).astype(np.float32)
    summary = {
        "status": "unverified_interleaved_uint8_hypothesis",
        "offset_bytes": offset_bytes, "count_bytes": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "assumed_sample_rate_hz": fs, "assumed_bytes_per_complex_sample": 2,
        "assumed_complex_order": "byte0 + j*byte1; DC removed",
        "conditional_time_span_s": [offset_bytes/(2*fs), (offset_bytes+len(raw))/(2*fs)],
        "byte_channel_mean": values.mean(axis=0).tolist(),
        "byte_channel_std": values.std(axis=0).tolist(),
        "byte_min": int(values.min()), "byte_max": int(values.max()),
        "fraction_at_unsigned_rails": float(np.mean((values == 0) | (values == 255))),
        "signed_int8_channel_std": signed.std(axis=0).tolist(),
        "conditional_dc_counts_real_imag": [float(dc.real), float(dc.imag)],
        "peak_1ms_bin_time_s": float(times[np.argmax(power)]) if nblocks else None,
        "peak_1ms_power_over_median": float(power.max()/np.median(power)) if nblocks and np.median(power)>0 else None,
        "peak_window_spectral_frequency_hz": float(frequency[np.argmax(spectrum)]),
        "spectral_bin_hz": fs/nfft,
        "unresolved": ["dtype", "I_Q_order", "RF_frequency_sign", "physical_channel_count",
                       "actual_sample_clock_rate", "UTC_epoch", "RF_calibration"]}
    return summary, {"conditional_time_s": times, "power_counts_squared": power,
                     "frequency_hz": frequency, "spectrum_counts_squared": spectrum}


def compare_logged_burst(raw, *, relative_time_s, estimated_burst_frequency_hz,
                         assumed_tuner_center_hz, assumed_sample_rate_hz,
                         offset_bytes=0):
    """Conditional spectral check near a log time, NOT a carrier estimator.

    Search +/-20 ms with 4096-point FFTs and compare +/-20 kHz bands about
    +(logged_RF - assumed_center) and its mirror. Peak/median spectral ratios
    are descriptive only: no calibrated detection threshold or likelihood.
    Modulated burst spectral maxima are not refined carrier estimates.
    """
    _bounds(offset_bytes, len(raw))
    parameters=(relative_time_s,estimated_burst_frequency_hz,assumed_tuner_center_hz,assumed_sample_rate_hz)
    if not all(math.isfinite(x) for x in parameters) or relative_time_s < 0 or assumed_sample_rate_hz <= 0:
        raise ValueError("finite nonnegative relative time and positive sample rate required")
    fs=assumed_sample_rate_hz
    index=round(relative_time_s*fs-offset_bytes/2)
    if not 0 <= index < len(raw)//2:
        raise ValueError("logged time outside conditional IQ window")
    radius=round(.020*fs)
    left=max(0,index-radius);right=min(len(raw)//2,index+radius)
    values=np.frombuffer(raw,dtype=np.uint8).reshape(-1,2)[left:right].astype(np.float32)
    signal=values[:,0]+1j*values[:,1];signal-=signal.mean()
    nfft=4096
    if len(signal)<nfft:raise ValueError("at least 4096 paired samples near log time required")
    freqs=np.fft.fftshift(np.fft.fftfreq(nfft,1/fs))
    expected=estimated_burst_frequency_hz-assumed_tuner_center_hz
    results={}
    for sign,name in [(1,'positive_RF_mapping'),(-1,'mirrored_RF_mapping')]:
        mask=np.abs(freqs-sign*expected)<=20000
        if not np.any(mask):raise ValueError("expected frequency band outside assumed Nyquist band")
        best=None
        for start in range(0,len(signal)-nfft+1,nfft//2):
            power=np.abs(np.fft.fftshift(np.fft.fft(signal[start:start+nfft]*np.hanning(nfft))))**2
            selected=np.flatnonzero(mask)[np.argmax(power[mask])]
            score=float(power[selected]/max(float(np.median(power)),1e-30))
            if best is None or score>best['peak_over_spectral_median']:
                best={'peak_over_spectral_median':score,'spectral_peak_hz':float(freqs[selected]),
                      'conditional_frame_center_s':float((offset_bytes/2+left+start+nfft/2)/fs)}
        results[name]=best
    return {'status':'conditional_spectral_agreement_NOT_format_verification',
            'logged_relative_time_s':relative_time_s,
            'logged_estimated_burst_frequency_hz':estimated_burst_frequency_hz,
            'assumed_tuner_center_hz':assumed_tuner_center_hz,
            'expected_baseband_offset_hz':expected,'search_halfwidth_time_s':.020,
            'search_halfwidth_frequency_hz':20000,'branches':results}
