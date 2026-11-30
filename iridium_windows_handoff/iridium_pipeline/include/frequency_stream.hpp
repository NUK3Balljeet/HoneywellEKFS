#pragma once
// Existing bounded-memory scanner, shared by file and indexed live input.
#include "tone_estimator.hpp"
#include <deque>
#include <functional>
#include <iomanip>
#include <sstream>
namespace precise_stream {
using namespace std;
using namespace precise;
struct Candidate { uint64_t id, trigger, first, stop; double coarse_hz; };
struct Analysis {
    bool onset_found = false, accepted = false;
    uint64_t onset = 0, end = 0, tone_start = 0, tone_stop = 0;
    double onset_contrast_db = 0, post_contrast_db = 0, tone_ratio = 0, post_ratio = 0;
    double channel_snr_db = NAN, baseline_power = NAN, tone_power = NAN;
    bool duration_matches_expected = false;
    ToneResult tone;
    string reason;
};

inline double channelPower(const Channel& channel, uint64_t first, uint64_t stop) {
    double sum = 0; size_t count = 0;
    for (size_t n = 0; n < channel.samples.size(); ++n)
        if (channel.sample_indices[n] >= first && channel.sample_indices[n] < stop) {
            sum += norm(channel.samples[n]); ++count;
        }
    return count ? sum / count : 0.0;
}

inline Analysis analyze(const vector<Complex>& raw, const Candidate& candidate, ToneEstimator& estimator, const Config& c) {
    Analysis a;
    const auto wide = channelize(raw, candidate.first, candidate.coarse_hz, estimator.wide_filter, c);
    const auto samples = [&](double seconds) { return static_cast<uint64_t>(llround(seconds * c.sample_rate)); };
    vector<double> power(wide.samples.size()), sample_power(wide.samples.size()), baseline, search;
    for (size_t i = 0; i < sample_power.size(); ++i) sample_power[i] = norm(wide.samples[i]);
    // A centered 100-us envelope smoother; all timestamps retain original sample coordinates.
    for (size_t i = 0; i < power.size(); ++i) {
        double sum = 0; size_t count = 0;
        for (size_t j = i > 5 ? i - 5 : 0; j < min(power.size(), i + 6); ++j) { sum += sample_power[j]; ++count; }
        power[i] = sum / count;
        if (wide.sample_indices[i] < candidate.first + samples(.001)) baseline.push_back(power[i]);
        const double delta = (static_cast<double>(wide.sample_indices[i]) - candidate.trigger) / c.sample_rate;
        if (abs(delta) <= c.onset_search_seconds) search.push_back(power[i]);
    }
    if (baseline.empty() || search.empty()) { a.reason = "insufficient_onset_context"; return a; }
    const double floor = max(median(baseline), 1e-30);
    sort(search.begin(), search.end());
    const double on_level = search[static_cast<size_t>(.9 * (search.size() - 1))];
    a.onset_contrast_db = 10 * log10(max(on_level, 1e-30) / floor);
    if (a.onset_contrast_db < c.min_onset_contrast_db) { a.reason = "no_distinct_power_onset"; return a; }
    const double threshold = floor + c.onset_power_fraction * max(0.0, on_level - floor);
    const size_t sustain = max<size_t>(3, static_cast<size_t>(ceil(c.onset_sustain_seconds * c.sample_rate / c.decimation)));
    for (size_t i = 0; i + sustain <= power.size(); ++i) {
        const double delta = (static_cast<double>(wide.sample_indices[i]) - candidate.trigger) / c.sample_rate;
        if (abs(delta) > c.onset_search_seconds || power[i] <= threshold) continue;
        size_t above = 0;
        for (size_t j = i; j < i + sustain; ++j) if (power[j] > threshold) ++above;
        // A 30-us noise excursion is not a burst onset. Require at least 90%
        // of the following 250 us to stay above the envelope threshold.
        if (above >= static_cast<size_t>(ceil(.9 * sustain))) {
            a.onset = wide.sample_indices[i]; a.onset_found = true; break;
        }
    }
    if (!a.onset_found) { a.reason = "onset_search_failed"; return a; }
    const auto expected_tone_stop = a.onset + samples(c.tone_seconds);
    a.tone_start = a.onset + samples(c.tone_guard_seconds);
    a.tone_stop = expected_tone_stop - samples(c.tone_guard_seconds);
    if (a.tone_stop > candidate.stop || a.tone_start <= candidate.first + c.narrow_taps / 2) {
        a.reason = "tone_or_filter_support_outside_context"; return a;
    }
    // Most acquisition candidates fail the wide-envelope checks above. Compute
    // the longer narrow FIR only when its output is actually needed. Its IQ,
    // oscillator, FIR coefficients and sample-index mapping remain identical.
    const auto narrow = channelize(raw, candidate.first, candidate.coarse_hz, estimator.narrow_filter, c);
    a.tone = estimator.estimate(raw, candidate.first, a.tone_start, a.tone_stop, candidate.coarse_hz, &narrow);
    if (!a.tone.quality_pass) { a.reason = a.tone.reason; return a; }

    // Compare narrow-channel power with the SAME filter before onset. The
    // baseline includes noise and any persistent interferer already present.
    // Its kernels end at least 0.44 ms before the estimated onset, avoiding
    // the tone's filter transient. This also rejects a persistent carrier that
    // happens to sit underneath a separate wideband burst.
    const uint64_t baseline_stop = a.onset > samples(.0006) ? a.onset - samples(.0006) : 0;
    const uint64_t baseline_first = a.onset > samples(.0025) ? a.onset - samples(.0025) : 0;
    size_t baseline_count = 0;
    for (auto index : narrow.sample_indices) if (index >= baseline_first && index < baseline_stop) ++baseline_count;
    if (baseline_count < 30) { a.reason = "insufficient_preburst_noise_samples"; return a; }
    a.baseline_power = channelPower(narrow, baseline_first, baseline_stop);
    a.tone_power = channelPower(narrow, a.tone_start + c.narrow_taps / 2, a.tone_stop - c.narrow_taps / 2);
    if (!(a.baseline_power > 0 && a.tone_power > a.baseline_power)) {
        a.reason = "no_narrowband_power_increase"; return a;
    }
    a.channel_snr_db = 10 * log10((a.tone_power - a.baseline_power) / a.baseline_power);
    if (a.channel_snr_db < c.min_snr_db) { a.reason = "low_preburst_referenced_channel_snr"; return a; }

    // End needs 200 us continuously below threshold, after the expected tone.
    size_t off_count = 0, off_begin = 0;
    const size_t required_off = max<size_t>(1, samples(.0002) / c.decimation);
    for (size_t i = 0; i < power.size(); ++i) {
        if (wide.sample_indices[i] < expected_tone_stop) continue;
        if (power[i] < threshold) {
            if (!off_count) off_begin = i;
            if (++off_count >= required_off) { a.end = wide.sample_indices[off_begin]; break; }
        } else off_count = 0;
    }
    if (!a.end) { a.reason = "no_burst_end_in_context"; return a; }
    if (a.end - a.onset < samples(.005)) { a.reason = "too_short_for_expected_tone_plus_data"; return a; }
    const uint64_t post_first = expected_tone_stop + samples(c.expected_bpsk_seconds);
    const uint64_t post_stop = a.end > samples(c.tone_guard_seconds) ? a.end - samples(c.tone_guard_seconds) : 0;
    if (post_stop <= post_first + samples(.0005)) { a.reason = "insufficient_post_tone_data"; return a; }
    const double tone_wide = channelPower(wide, a.tone_start, a.tone_stop);
    const double post_wide = channelPower(wide, post_first, post_stop);
    a.post_contrast_db = 10 * log10(max(post_wide, 1e-30) / floor);
    a.tone_ratio = channelPower(narrow, a.tone_start, a.tone_stop) / max(tone_wide, 1e-30);
    a.post_ratio = channelPower(narrow, post_first, post_stop) / max(post_wide, 1e-30);
    if (a.post_contrast_db < c.min_post_contrast_db) { a.reason = "no_post_tone_energy"; return a; }
    double post_phase_rms = 0;
    try { post_phase_rms = fitPhase(narrow, post_first, min(post_stop, post_first + samples(.002)), c).rms_rad; }
    catch (const exception&) { /* Bandwidth evidence below can still establish modulation-like change. */ }
    if (!(a.post_ratio < .75 * a.tone_ratio || post_phase_rms > .30)) {
        a.reason = "no_tone_to_modulation_change"; return a;
    }
    a.accepted = true;
    const double expected_duration = c.tone_seconds + c.expected_bpsk_seconds + c.expected_data_seconds;
    a.duration_matches_expected = abs((a.end - a.onset) / c.sample_rate - expected_duration)
                                  <= c.burst_duration_tolerance_seconds;
    if (a.tone.difference_hz > c.max_estimator_difference_hz) a.reason = "REVIEW_ESTIMATOR_DISAGREEMENT";
    if (!a.duration_matches_expected) {
        if (!a.reason.empty()) a.reason += "|";
        a.reason += "REVIEW_BURST_DURATION";
    }
    if (a.reason.empty()) a.reason = "PASS_TONE_COHERENCE";
    return a;
}

// Blank CSV numeric fields mean unavailable; avoid fabricated zeros on failure.
inline void numberOrBlank(ostream& output, double number) { if (isfinite(number)) output << number; }
inline string jsonString(const string& value) {
    ostringstream out; out << '"';
    for (unsigned char ch : value) {
        if (ch == '"' || ch == '\\') out << '\\' << ch;
        else if (ch < 32) out << "\\u" << hex << setw(4) << setfill('0') << static_cast<int>(ch) << dec;
        else out << ch;
    }
    out << '"'; return out.str();
}

// Push accepts any consecutive live/recorded buffer size. Memory is fixed by
// context duration and a configurable pending-candidate cap, not file duration.
class Scanner {
    const Config& c_;
    FFT fft_;
    vector<Complex> ring_;
    // Scanner configuration is fixed for its lifetime, as required by the FFT
    // plan and retained-IQ buffer. These caches preserve the original bin order.
    vector<Complex> fft_block_;
    vector<double> powers_, base_hz_, region_, local_;
    vector<size_t> region_bins_, peak_bins_;
    double prefilter_factor_ = 0;
    uint64_t count_ = 0, next_id_ = 1;
    deque<Candidate> pending_;
    vector<pair<uint64_t, double>> cooldown_;
    function<void(const Candidate&, const vector<Complex>&, const string&)> callback_;
    uint64_t sampleCount(double seconds) const { return static_cast<uint64_t>(llround(seconds * c_.sample_rate)); }
    void extractInto(uint64_t first, uint64_t stop, vector<Complex>& result) const {
        if (stop > count_ || first + ring_.size() < count_) throw runtime_error("Ring extraction outside retained IQ.");
        result.resize(static_cast<size_t>(stop - first));
        const size_t offset = static_cast<size_t>(first % ring_.size());
        const size_t head = min(result.size(), ring_.size() - offset);
        copy_n(ring_.data() + offset, head, result.data());
        copy_n(ring_.data(), result.size() - head, result.data() + head);
    }
    vector<Complex> extract(uint64_t first, uint64_t stop) const {
        vector<Complex> result;
        extractInto(first, stop, result);
        return result;
    }
    void acquire() {
        extractInto(count_ - c_.coarse_fft, count_, fft_block_);
        fft_.transform(fft_block_, 0, fft_block_.size());
        for (size_t k = 0; k < powers_.size(); ++k) powers_[k] = fft_.power(k);
        const uint64_t trigger = count_ - c_.coarse_fft / 2;
        cooldown_.erase(remove_if(cooldown_.begin(), cooldown_.end(), [&](const auto& item) {
            return trigger - item.first > sampleCount(c_.cooldown_seconds);
        }), cooldown_.end());
        region_.clear();
        for (const auto k : region_bins_) region_.push_back(powers_[k]);
        const double region_floor = medianInPlace(region_) / log(2.0);
        for (const auto k : peak_bins_) {
            const double base = base_hz_[k];
            const double power = powers_[k];
            if (power <= powers_[k - 1] || power < powers_[k + 1]) continue;
            // A broad-band prefilter reduces local median work; local verification
            // then excludes 7 guard bins on either side of the spectral peak.
            if (power < region_floor * prefilter_factor_) continue;
            bool suppressed = false;
            for (const auto& recent : cooldown_) if (abs(recent.second - base) <= c_.cooldown_hz) { suppressed = true; break; }
            if (suppressed) continue;
            local_.clear();
            for (size_t d = 8; d <= 40; ++d) { local_.push_back(powers_[k - d]); local_.push_back(powers_[k + d]); }
            const double noise = max(medianInPlace(local_) / log(2.0), 1e-30);
            if (10 * log10(max(power, 1e-30) / noise) < c_.acquisition_db) continue;
            cooldown_.push_back({trigger, base});
            const uint64_t pre = sampleCount(c_.pre_context_seconds);
            const Candidate candidate{next_id_++, trigger, trigger > pre ? trigger - pre : 0,
                                      trigger + sampleCount(c_.post_context_seconds), base};
            if (pending_.size() >= c_.max_pending) callback_(candidate, {}, "pending_capacity_limit");
            else pending_.push_back(candidate);
        }
    }
    void ready() {
        while (!pending_.empty() && pending_.front().stop <= count_) {
            const auto candidate = pending_.front(); pending_.pop_front();
            callback_(candidate, extract(candidate.first, candidate.stop), "");
        }
    }
public:
    Scanner(const Config& c, function<void(const Candidate&, const vector<Complex>&, const string&)> callback)
        : c_(c), fft_(c.coarse_fft), ring_(static_cast<size_t>(ceil((c.pre_context_seconds + c.post_context_seconds + .010) * c.sample_rate))), callback_(move(callback)) {
        if (!c.coarse_hop || ring_.size() < c.coarse_fft)
            throw runtime_error("FFT hop and retained IQ must support a full FFT window");
        fft_block_.resize(c.coarse_fft);
        powers_.resize(c.coarse_fft);
        base_hz_.resize(c.coarse_fft);
        for (size_t k = 0; k < c.coarse_fft; ++k) {
            // Keep exactly the original arithmetic, including the Nyquist-bin
            // convention. Do not change bin spacing or the frequency search.
            const double base = (k <= c.coarse_fft / 2 ? static_cast<double>(k) : static_cast<double>(k) - c.coarse_fft) * c.sample_rate / c.coarse_fft;
            base_hz_[k] = base;
            const double rf = c.center_hz + base;
            if (rf >= c.rf_min_hz && rf <= c.rf_max_hz) {
                if (k >= 1 && k + 1 < c.coarse_fft) region_bins_.push_back(k);
                if (k >= 41 && k + 41 < c.coarse_fft) peak_bins_.push_back(k);
            }
        }
        region_.reserve(region_bins_.size());
        local_.reserve(66);
        prefilter_factor_ = pow(10.0, (c.acquisition_db - 6) / 10);
    }
    void push(const Complex* samples, size_t count) {
        if(count>numeric_limits<uint64_t>::max()-count_)throw runtime_error("Sample counter overflow");
        size_t done = 0;
        while (done < count) {
            // Copy only up to the next ORIGINAL FFT boundary. Acquisition and
            // candidate callbacks therefore occur at exactly the same samples.
            const uint64_t until_fft = count_ < c_.coarse_fft ? c_.coarse_fft - count_ :
                c_.coarse_hop - (count_ - c_.coarse_fft) % c_.coarse_hop;
            const size_t take = static_cast<size_t>(min<uint64_t>({count - done, until_fft, ring_.size()}));
            const size_t offset = static_cast<size_t>(count_ % ring_.size());
            const size_t head = min(take, ring_.size() - offset);
            copy_n(samples + done, head, ring_.data() + offset);
            copy_n(samples + done + head, take - head, ring_.data());
            count_ += take;
            done += take;
            if (take == until_fft) { acquire(); ready(); }
        }
        ready();
    }
    void finish() {
        for (const auto& candidate : pending_) callback_(candidate, {}, "recording_ends_before_context");
        pending_.clear();
    }
    uint64_t samplesProcessed() const { return count_; }
    void pushIndexed(uint64_t acquisition_first_sample,const Complex* samples,size_t count) {
        // The acquisition counter owns the stream. Never invent a second SDR
        // counter or silently close a gap/reset at a burst boundary.
        if(acquisition_first_sample!=count_)throw runtime_error("SDR sample discontinuity: start a new timing segment");
        push(samples,count);
    }
};


} // namespace precise_stream
