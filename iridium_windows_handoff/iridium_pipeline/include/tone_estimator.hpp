#pragma once
// Reusable DSP: input is an IQ buffer, not a filename. No tracking or identity.
#include <fftw3.h>
#include <algorithm>
#include <cmath>
#include <complex>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

namespace precise {
using namespace std;
using Complex = complex<double>;
constexpr double PI = 3.1415926535897932384626433832795;

struct Config {
    double sample_rate = 2400000.0, center_hz = 1625800000.0;
    double rf_min_hz = 1626000000.0, rf_max_hz = 1626500000.0;
    size_t coarse_fft = 4096, coarse_hop = 1024;
    double acquisition_db = 15.0;
    double tone_seconds = .00256, tone_guard_seconds = .00025;
    double onset_search_seconds = .002, onset_power_fraction = .15;
    double onset_sustain_seconds = .00025;
    double expected_bpsk_seconds = .00048, expected_data_seconds = .01748;
    double pre_context_seconds = .004, post_context_seconds = .02652;
    double cooldown_seconds = .025, cooldown_hz = 2200.0;
    size_t max_pending = 128;
    // Symmetric Hamming FIRs. Output timestamps refer to kernel CENTERS.
    size_t narrow_taps = 769, wide_taps = 257, decimation = 24;
    double narrow_cutoff_hz = 5000.0, wide_cutoff_hz = 22000.0;
    double fft_search_hz = 8000.0;
    size_t fine_fft = 65536;
    // Channel SNR is measured against a PRE-burst baseline by the scanner.
    // It is deliberately not the tone-to-residual ratio across all 2.4 MHz.
    double min_snr_db = 6.0, max_phase_rms_rad = .20;
    double max_half_frequency_difference_hz = 50.0, max_power_cv = .55;
    double max_estimator_difference_hz = 20.0;
    double min_onset_contrast_db = 6.0, min_post_contrast_db = 6.0;
    double burst_duration_tolerance_seconds = .004;
};

// A plan and aligned arrays are reused instead of allocating FFT work per tone.
class FFT {
    fftw_complex* buffer_;
    fftw_plan plan_;
    vector<double> window_; // Reuse exact Hann coefficients for repeated counts.
public:
    const size_t size;
    explicit FFT(size_t n) : buffer_(fftw_alloc_complex(n)), plan_(nullptr), size(n) {
        if (!buffer_) throw runtime_error("FFTW allocation failed.");
        plan_ = fftw_plan_dft_1d(static_cast<int>(n), buffer_, buffer_, FFTW_FORWARD, FFTW_ESTIMATE);
        if (!plan_) { fftw_free(buffer_); throw runtime_error("FFTW plan failed."); }
    }
    FFT(const FFT&) = delete;
    FFT& operator=(const FFT&) = delete;
    ~FFT() { fftw_destroy_plan(plan_); fftw_free(buffer_); }
    void transform(const vector<Complex>& input, size_t first, size_t count) {
        if (count > size || first + count > input.size() || count < 2)
            throw runtime_error("Invalid FFT observation.");
        if (window_.size() != count) {
            window_.resize(count);
            for (size_t n = 0; n < count; ++n)
                window_[n] = .5 * (1.0 - cos(2 * PI * n / (count - 1)));
        }
        for (size_t n = 0; n < count; ++n) {
            const Complex z = input[first + n] * window_[n];
            buffer_[n][0] = z.real(); buffer_[n][1] = z.imag();
        }
        for (size_t n = count; n < size; ++n) { buffer_[n][0] = 0; buffer_[n][1] = 0; }
        fftw_execute(plan_);
    }
    double power(size_t k) const { return buffer_[k][0] * buffer_[k][0] + buffer_[k][1] * buffer_[k][1]; }
};

inline double medianInPlace(vector<double>& values) {
    if (values.empty()) throw runtime_error("Empty median.");
    const auto mid = values.begin() + values.size() / 2;
    nth_element(values.begin(), mid, values.end());
    return values.size() % 2 ? *mid : (*mid + *max_element(values.begin(), mid)) / 2;
}
inline double median(vector<double> values) { return medianInPlace(values); }

inline double decodeByte(unsigned char value, bool unsigned_iq) {
    // Explicit conversion avoids implementation-defined unsigned-to-signed casts.
    const int adc = unsigned_iq ? static_cast<int>(value) :
        (value < 128 ? static_cast<int>(value) : static_cast<int>(value) - 256);
    return unsigned_iq ? (adc - 127.5) / 128.0 : adc / 128.0;
}

struct Channel {
    vector<Complex> samples;
    vector<uint64_t> sample_indices; // Original-rate centers, including FIR delay correction.
};

struct PhaseFit {
    double frequency_offset_hz = 0, rms_rad = 0, half_difference_hz = 0;
    double power_cv = 0;
    vector<double> phase, fitted_phase;
    vector<uint64_t> indices;
};

struct ToneResult {
    // NaN means unavailable. A failed estimator must never masquerade as 0 Hz.
    double fft_offset_hz = NAN, phase_offset_hz = NAN, original_bin_offset_hz = NAN;
    double original_centroid_offset_hz = NAN;
    double difference_hz = NAN, raw_sinusoid_residual_db = NAN, phase_rms_rad = NAN;
    double half_difference_hz = NAN, power_cv = NAN;
    bool fft_valid = false, phase_valid = false, baseline_valid = false;
    bool numerically_valid = false, quality_pass = false;
    string reason, fft_reason, phase_reason;
    PhaseFit phase_fit;
};

inline vector<double> lowpass(size_t taps, double cutoff, double fs) {
    if (taps < 3 || taps % 2 == 0 || cutoff <= 0 || cutoff >= fs / 2)
        throw runtime_error("Invalid symmetric FIR configuration.");
    vector<double> h(taps);
    double sum = 0;
    for (size_t n = 0; n < taps; ++n) {
        const double x = static_cast<double>(n) - (taps - 1) / 2.0;
        const double ideal = x == 0 ? 2 * cutoff / fs : sin(2 * PI * cutoff * x / fs) / (PI * x);
        h[n] = ideal * (.54 - .46 * cos(2 * PI * n / (taps - 1)));
        sum += h[n];
    }
    for (auto& coefficient : h) coefficient /= sum;
    return h;
}

// Total two-sided equivalent noise bandwidth for complex white input noise.
inline double noiseBandwidth(const vector<double>& h, double fs) {
    double sum = 0, squared = 0;
    for (double value : h) { sum += value; squared += value * value; }
    return fs * squared / (sum * sum);
}

inline Channel channelize(const vector<Complex>& raw, uint64_t first_sample,
                          double translation_hz, const vector<double>& filter, const Config& c) {
    Channel result;
    if (raw.size() < filter.size()) return result;
    if (!c.decimation) throw runtime_error("Channel decimation must be positive.");
    const size_t output_count = (raw.size() - filter.size()) / c.decimation + 1;
    result.samples.reserve(output_count);
    result.sample_indices.reserve(output_count);
    vector<Complex> mixed(raw.size());
    Complex oscillator = 1.0;
    const Complex step = polar(1.0, -2 * PI * translation_hz / c.sample_rate);
    for (size_t n = 0; n < raw.size(); ++n) {
        mixed[n] = raw[n] * oscillator;
        oscillator *= step;
        if (n % 4096 == 4095) oscillator /= abs(oscillator);
    }
    const size_t delay = (filter.size() - 1) / 2;
    for (size_t begin = 0; begin + filter.size() <= raw.size(); begin += c.decimation) {
        Complex value{};
        for (size_t k = 0; k < filter.size(); ++k) value += filter[k] * mixed[begin + k];
        result.samples.push_back(value);
        // A causal implementation would emit at begin+taps-1. Relabeling by
        // the symmetric FIR's center subtracts its exact group delay once.
        result.sample_indices.push_back(first_sample + begin + delay);
    }
    return result;
}

inline pair<double, double> phaseLine(const vector<double>& phase, const vector<uint64_t>& indices,
                                      size_t begin, size_t end, double fs) {
    const double reference = static_cast<double>(indices[begin]);
    double mean_t = 0, mean_p = 0;
    for (size_t n = begin; n < end; ++n) { mean_t += (indices[n] - reference) / fs; mean_p += phase[n]; }
    mean_t /= end - begin; mean_p /= end - begin;
    double covariance = 0, variance = 0;
    for (size_t n = begin; n < end; ++n) {
        const double dt = (indices[n] - reference) / fs - mean_t;
        covariance += dt * (phase[n] - mean_p); variance += dt * dt;
    }
    if (!(variance > 0)) throw runtime_error("Zero phase-fit time variance.");
    const double omega = covariance / variance;
    return {omega, mean_p - omega * mean_t};
}

inline PhaseFit fitPhase(const Channel& channel, uint64_t start, uint64_t stop, const Config& c) {
    PhaseFit result;
    vector<Complex> samples;
    vector<double> powers;
    for (size_t n = 0; n < channel.samples.size(); ++n) {
        if (channel.sample_indices[n] >= start && channel.sample_indices[n] < stop) {
            samples.push_back(channel.samples[n]);
            result.indices.push_back(channel.sample_indices[n]);
            powers.push_back(norm(channel.samples[n]));
        }
    }
    if (samples.size() < 16) throw runtime_error("Too few filtered tone samples.");
    // Unwrap EACH transmission independently through principal phase increments.
    result.phase.push_back(arg(samples.front()));
    for (size_t n = 1; n < samples.size(); ++n)
        result.phase.push_back(result.phase.back() + arg(samples[n] * conj(samples[n - 1])));
    const auto fit = phaseLine(result.phase, result.indices, 0, samples.size(), c.sample_rate);
    result.frequency_offset_hz = fit.first / (2 * PI);
    double squared = 0, mean_power = 0;
    for (double power : powers) mean_power += power;
    mean_power /= powers.size();
    double power_variance = 0;
    for (size_t n = 0; n < samples.size(); ++n) {
        const double t = static_cast<double>(result.indices[n] - result.indices.front()) / c.sample_rate;
        const double fitted = fit.second + fit.first * t;
        result.fitted_phase.push_back(fitted);
        squared += pow(result.phase[n] - fitted, 2);
        power_variance += pow(powers[n] - mean_power, 2);
    }
    result.rms_rad = sqrt(squared / samples.size());
    result.power_cv = sqrt(power_variance / powers.size()) / max(mean_power, 1e-30);
    const size_t middle = samples.size() / 2;
    const auto left = phaseLine(result.phase, result.indices, 0, middle, c.sample_rate);
    const auto right = phaseLine(result.phase, result.indices, middle, samples.size(), c.sample_rate);
    result.half_difference_hz = abs(left.first - right.first) / (2 * PI);
    return result;
}

class ToneEstimator {
    Config c_;
    FFT fine_, baseline_;
public:
    const vector<double> narrow_filter, wide_filter;
    explicit ToneEstimator(const Config& c) : c_(c), fine_(c.fine_fft), baseline_(4096),
        narrow_filter(lowpass(c.narrow_taps, c.narrow_cutoff_hz, c.sample_rate)),
        wide_filter(lowpass(c.wide_taps, c.wide_cutoff_hz, c.sample_rate)) {}

    double peak(FFT& fft, double coarse, bool interpolate) const {
        size_t best = 0;
        double largest = -1;
        for (size_t k = 1; k + 1 < fft.size; ++k) {
            const double frequency = (k <= fft.size / 2 ? static_cast<double>(k) :
                static_cast<double>(k) - fft.size) * c_.sample_rate / fft.size;
            if (abs(frequency - coarse) <= c_.fft_search_hz && fft.power(k) > largest) {
                best = k; largest = fft.power(k);
            }
        }
        if (!(largest > 0)) throw runtime_error("No plausible FFT peak.");
        double fractional_bin = 0;
        if (interpolate) {
            const double a = log(max(fft.power(best - 1), 1e-300));
            const double b = log(max(fft.power(best), 1e-300));
            const double d = log(max(fft.power(best + 1), 1e-300));
            const double curvature = a - 2 * b + d;
            if (!(curvature < 0)) throw runtime_error("FFT peak has invalid curvature.");
            fractional_bin = .5 * (a - d) / curvature;
            if (abs(fractional_bin) > .5) throw runtime_error("FFT peak interpolation outside its bin.");
        }
        const double signed_bin = best <= fft.size / 2 ? static_cast<double>(best) : static_cast<double>(best) - fft.size;
        return (signed_bin + fractional_bin) * c_.sample_rate / fft.size;
    }

    ToneResult estimate(const vector<Complex>& raw, uint64_t context_first,
                        uint64_t tone_start, uint64_t tone_stop, double coarse,
                        const Channel* prepared_narrow = nullptr) {
        ToneResult result;
        if (tone_start < context_first || tone_stop > context_first + raw.size() || tone_stop <= tone_start) {
            result.reason = "tone_bounds_outside_buffer"; return result;
        }
        const size_t first = static_cast<size_t>(tone_start - context_first);
        const size_t count = static_cast<size_t>(tone_stop - tone_start);
        // These are separate algorithms on the same observation. They are not
        // statistically independent, and either one can fail without hiding the other.
        try {
            fine_.transform(raw, first, count);
            result.fft_offset_hz = peak(fine_, coarse, true);
            result.fft_valid = isfinite(result.fft_offset_hz);
        } catch (const exception& error) { result.fft_reason = error.what(); }
        try {
            baseline_.transform(raw, first, min<size_t>(4096, count));
            result.original_bin_offset_hz = peak(baseline_, coarse, false);
            result.baseline_valid = isfinite(result.original_bin_offset_hz);
            // Also benchmark the actual older detector's power centroid. Its
            // FFT grid spacing did not impose a nearest-bin accuracy limit.
            vector<double> baseline_db(baseline_.size);
            for (size_t k = 0; k < baseline_.size; ++k) baseline_db[k] = 10 * log10(baseline_.power(k) + 1e-30);
            const double threshold = median(baseline_db) + 8.0;
            const int shifted_peak = static_cast<int>(llround(result.original_bin_offset_hz * baseline_.size / c_.sample_rate)) + static_cast<int>(baseline_.size / 2);
            int left = shifted_peak, right = shifted_peak;
            auto source = [&](int shifted) { return (static_cast<size_t>(shifted) + baseline_.size / 2) % baseline_.size; };
            // The old detector would not report a cluster below its threshold.
            if (baseline_db[source(shifted_peak)] <= threshold)
                throw runtime_error("baseline_peak_below_threshold");
            while (left > 0 && baseline_db[source(left - 1)] > threshold) --left;
            while (right + 1 < static_cast<int>(baseline_.size) && baseline_db[source(right + 1)] > threshold) ++right;
            double weighted = 0, weight_sum = 0;
            for (int k = left; k <= right; ++k) {
                const double weight = baseline_.power(source(k));
                weighted += weight * (k - static_cast<int>(baseline_.size / 2)) * c_.sample_rate / baseline_.size;
                weight_sum += weight;
            }
            result.original_centroid_offset_hz = weighted / max(weight_sum, 1e-30);
        } catch (const exception&) { /* Individual baseline fields retain NaN on failure. */ }
        try {
            Channel narrow;
            if (!prepared_narrow) narrow = channelize(raw, context_first, coarse, narrow_filter, c_);
            // Every filter kernel must stay inside the declared observation.
            // This avoids borrowing extra samples and admitting modulation from
            // outside the segment used by the FFT estimator.
            const uint64_t delay = (narrow_filter.size() - 1) / 2;
            if (count <= 2 * delay) throw runtime_error("Tone shorter than FIR support.");
            result.phase_fit = fitPhase(prepared_narrow ? *prepared_narrow : narrow,
                                       tone_start + delay, tone_stop - delay, c_);
            result.phase_offset_hz = coarse + result.phase_fit.frequency_offset_hz;
            result.phase_rms_rad = result.phase_fit.rms_rad;
            result.half_difference_hz = result.phase_fit.half_difference_hz;
            result.power_cv = result.phase_fit.power_cv;
            result.phase_valid = isfinite(result.phase_offset_hz);
        } catch (const exception& error) { result.phase_reason = error.what(); }
        if (result.fft_valid) {
            // This wideband model-residual ratio is diagnostic only. Other RF
            // channels contribute residual power; it is not the channel SNR.
            Complex amplitude{};
            double total_power = 0;
            Complex oscillator = 1.0;
            const Complex step = polar(1.0, -2 * PI * result.fft_offset_hz / c_.sample_rate);
            for (size_t n = 0; n < count; ++n) {
                amplitude += raw[first + n] * oscillator;
                total_power += norm(raw[first + n]); oscillator *= step;
            }
            amplitude /= static_cast<double>(count); total_power /= count;
            result.raw_sinusoid_residual_db = 10 * log10(max(norm(amplitude), 1e-30) /
                                      max(total_power - norm(amplitude), 1e-30));
        }
        result.numerically_valid = result.fft_valid && result.phase_valid;
        if (result.numerically_valid) result.difference_hz = abs(result.fft_offset_hz - result.phase_offset_hz);
        if (!result.fft_valid) result.reason = "fft_failed";
        else if (!result.phase_valid) result.reason = "phase_failed";
        else if (result.phase_rms_rad > c_.max_phase_rms_rad) result.reason = "poor_phase_linearity";
        else if (result.half_difference_hz > c_.max_half_frequency_difference_hz) result.reason = "unstable_phase_slope";
        else if (result.power_cv > c_.max_power_cv) result.reason = "amplitude_or_modulation_contamination";
        else { result.quality_pass = true; result.reason = "PASS_TONE_COHERENCE"; }
        return result;
    }
};
} // namespace precise
