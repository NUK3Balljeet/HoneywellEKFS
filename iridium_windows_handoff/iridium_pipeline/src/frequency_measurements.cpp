// Streaming acquisition and tone-boundary validation around the reusable estimator.
#include "tone_estimator.hpp"
#include "iq_reader.hpp"
#include <deque>
#include <filesystem>
#include <fstream>
#include <functional>
#include <iomanip>
#include <iostream>
#include <sstream>

using namespace std;
using namespace precise;

#include "frequency_stream.hpp"
#include "frequency_timing.hpp"
using namespace precise_stream;

int main(int argc, char* argv[]) {
    try {
        Config c;
        string input_path, format,utc_model_path; filesystem::path output_dir;
        double max_seconds = numeric_limits<double>::infinity();
        for (int i = 1; i < argc; ++i) {
            const string option = argv[i];
            if (option == "--help") {
                cout << "Usage: precise_frequency.exe --input capture_ira.iq --format u8|s8 --out NEW_DIRECTORY\n"
                     << "Options: --sample-rate HZ --center HZ --rf-min HZ --rf-max HZ --tone-ms MS\n"
                     << " --guard-ms MS --onset-search-ms MS --acquisition-db DB --phase-rms RAD\n"
                     << " --max-difference-hz HZ --min-snr-db DB --max-seconds SECONDS --utc-model CAPTURE.utc_model.json\n";
                return 0;
            }
            if (i + 1 >= argc) throw runtime_error("Missing option value.");
            const string value = argv[++i];
            if (option == "--input") input_path = value;
            else if (option == "--format") format = value;
            else if (option == "--out") output_dir = value;
            else if (option == "--utc-model") utc_model_path = value;
            else {
                size_t used = 0;
                const double number = stod(value, &used);
                if (!isfinite(number) || used != value.size()) throw runtime_error("Invalid numeric option.");
                if (option == "--sample-rate") c.sample_rate = number;
                else if (option == "--center") c.center_hz = number;
                else if (option == "--rf-min") c.rf_min_hz = number;
                else if (option == "--rf-max") c.rf_max_hz = number;
                else if (option == "--tone-ms") c.tone_seconds = number / 1000;
                else if (option == "--guard-ms") c.tone_guard_seconds = number / 1000;
                else if (option == "--onset-search-ms") c.onset_search_seconds = number / 1000;
                else if (option == "--acquisition-db") c.acquisition_db = number;
                else if (option == "--phase-rms") c.max_phase_rms_rad = number;
                else if (option == "--max-difference-hz") c.max_estimator_difference_hz = number;
                else if (option == "--min-snr-db") c.min_snr_db = number;
                else if (option == "--max-seconds") max_seconds = number;
                else throw runtime_error("Unknown option: " + option);
            }
        }
        if (input_path.empty() || output_dir.empty() || format.empty())
            throw runtime_error("--input, --out and explicit --format are required.");
        iq::bytesPerSample(format);
        if(c.sample_rate<100000||c.sample_rate>50000000)throw runtime_error("Sample rate must be 100 kS/s..50 MS/s");
        // Keep FIR durations and decimated bandwidth comparable at other rates.
        c.decimation = max<size_t>(1, static_cast<size_t>(llround(c.sample_rate / 100000.0)));
        auto oddTaps = [&](double reference) { return max<size_t>(3, static_cast<size_t>(llround(reference * c.sample_rate / 2400000.0)) | size_t(1)); };
        c.narrow_taps = oddTaps(769); c.wide_taps = oddTaps(257);
        while (c.fine_fft < c.tone_seconds * c.sample_rate * 2) c.fine_fft *= 2;
        if (!(c.sample_rate > 0 && c.tone_seconds > 2 * c.tone_guard_seconds && c.tone_guard_seconds * c.sample_rate > c.narrow_taps / 2 &&
              (c.tone_seconds - 2 * c.tone_guard_seconds) * c.sample_rate <= c.fine_fft &&
              c.rf_min_hz < c.rf_max_hz && c.rf_min_hz > c.center_hz - c.sample_rate / 2 && c.rf_max_hz < c.center_hz + c.sample_rate / 2 &&
              c.onset_search_seconds > 0 && c.onset_search_seconds <= c.pre_context_seconds - .001 &&
              c.sample_rate / (2 * c.decimation) > c.wide_cutoff_hz &&
              c.max_phase_rms_rad > 0 && c.max_estimator_difference_hz >= 0 &&
              max_seconds > 0)) throw runtime_error("Invalid configuration or insufficient tone guard/filter support.");
        c.post_context_seconds = c.onset_search_seconds + c.tone_seconds + c.expected_bpsk_seconds + c.expected_data_seconds + .004;
        const filesystem::path input_name=input_path;
        const auto automatic_model=input_name.parent_path()/(input_name.stem().string()+".utc_model.json");
        if(utc_model_path.empty()&&filesystem::exists(automatic_model))utc_model_path=automatic_model.string();
        optional<sdrutc::Model> timing;
        if(!utc_model_path.empty()){
            const auto metadata=input_name.parent_path()/(input_name.stem().string()+".metadata.json");
            timing=sdrutc::load(utc_model_path,c.sample_rate,input_name.stem().string(),filesystem::exists(metadata)?metadata.string():"");
            if(filesystem::exists(metadata)){
                const auto meta=smalljson::read(metadata.string());const auto* center=meta.find("center_frequency_hz");
                if(center&&sdrutc::real(center->text)!=c.center_hz)throw runtime_error("Capture center-frequency metadata mismatch");
            }
        }else cerr<<"No capture UTC model: frequency sample intervals retained; UTC fields explicitly invalid/blank.\n";
        if (filesystem::exists(output_dir)) throw runtime_error("Output directory exists; choose a fresh directory.");
        iq::Reader input(input_path, format);
        filesystem::create_directories(output_dir);
        if(timing)filesystem::copy_file(utc_model_path,output_dir/filesystem::path(utc_model_path).filename());
        ofstream timed(output_dir/"frequency_measurements_utc.csv");csv::write(timed,sdrutc::columns());
        ofstream accepted(output_dir / "precise_frequency_estimates.csv"), rejected(output_dir / "rejected_candidates.csv"), segments(output_dir / "candidate_segments.csv");
        for (auto* stream : {&accepted, &rejected, &segments}) { stream->imbue(locale::classic()); *stream << setprecision(17); }
        accepted << "candidate_id,time_s,center_frequency_hz,fft_frequency_hz,phase_frequency_hz,estimator_difference_hz,snr_db,tone_duration_s,phase_rms_rad,quality_flag\n";
        rejected << "candidate_id,trigger_time_s,coarse_rf_hz,fft_frequency_hz,phase_frequency_hz,estimator_difference_hz,snr_db,phase_rms_rad,rejection_reason\n";
        segments << "candidate_id,accepted,trigger_sample,context_first_sample,context_stop_sample,burst_start_sample,burst_stop_sample,tone_first_sample,tone_stop_sample,raw_tone_samples,filtered_tone_samples,wide_fir_delay_samples,narrow_fir_delay_samples,translation_hz,original_bin_rf_hz,onset_contrast_db,post_contrast_db,tone_narrow_wide_ratio,post_narrow_wide_ratio,half_frequency_difference_hz,power_cv,channel_snr_db,raw_sinusoid_residual_db,narrow_baseline_power,narrow_tone_power,expected_burst_duration_match,fft_valid,phase_valid,quality_flag\n";
        ToneEstimator estimator(c);
        uint64_t candidates = 0, accepted_count = 0, review_count = 0;
        struct Key { uint64_t onset, id; double frequency; };
        vector<Key> recent;
        Candidate best{}; Analysis best_analysis;
        double best_snr = -numeric_limits<double>::infinity();
        Scanner scanner(c, [&](const Candidate& candidate, const vector<Complex>& raw, const string& early_reason) {
            ++candidates;
            Analysis a;
            if (early_reason.empty()) a = analyze(raw, candidate, estimator, c);
            else a.reason = early_reason;
            recent.erase(remove_if(recent.begin(), recent.end(), [&](const Key& key) {
                return candidate.trigger > key.onset && candidate.trigger - key.onset > c.sample_rate * .04;
            }), recent.end());
            if (a.accepted) for (const auto& key : recent) {
                if (abs(static_cast<double>(a.onset) - key.onset) < c.sample_rate * .001 &&
                    abs(a.tone.fft_offset_hz - key.frequency) < 100) {
                    a.accepted = false; a.reason = "duplicate_of_candidate_" + to_string(key.id); break;
                }
            }
            if (a.accepted) {
                ++accepted_count;
                if (a.reason.find("REVIEW") != string::npos) ++review_count;
                recent.push_back({a.onset, candidate.id, a.tone.fft_offset_hz});
                const auto interval=frequency_timing::primaryInterval(a,c);
                accepted << candidate.id << ',' << sdrutc::elapsed(interval.effective_sample,c.sample_rate,timing?timing->oscillator:sdrutc::Oscillator{}) << ',' << c.center_hz << ','
                         << c.center_hz + a.tone.fft_offset_hz << ',' << c.center_hz + a.tone.phase_offset_hz << ','
                         << a.tone.difference_hz << ',' << a.channel_snr_db << ',' << (a.tone_stop - a.tone_start) / c.sample_rate << ','
                         << a.tone.phase_rms_rad << ',' << a.reason << '\n';
                if (a.reason == "PASS_TONE_COHERENCE" && a.channel_snr_db > best_snr) { best_snr = a.channel_snr_db; best = candidate; best_analysis = a; }
            } else {
                rejected << candidate.id << ',' << candidate.trigger / c.sample_rate << ',' << c.center_hz + candidate.coarse_hz << ',';
                numberOrBlank(rejected, c.center_hz + a.tone.fft_offset_hz); rejected << ',';
                numberOrBlank(rejected, c.center_hz + a.tone.phase_offset_hz); rejected << ',';
                numberOrBlank(rejected, a.tone.difference_hz); rejected << ',';
                numberOrBlank(rejected, a.channel_snr_db); rejected << ',';
                numberOrBlank(rejected, a.tone.phase_rms_rad);
                rejected << ',' << a.reason << '\n';
            }
            frequency_timing::write(timed,timing,candidate,a,c);
            segments << candidate.id << ',' << a.accepted << ',' << candidate.trigger << ',' << candidate.first << ',' << candidate.stop << ',';
            if (a.onset_found) segments << a.onset << ',' << a.end << ',' << a.tone_start << ',' << a.tone_stop << ','
                << a.tone_stop - a.tone_start << ',' << a.tone.phase_fit.indices.size();
            else segments << ",,,,,";
            segments << ',' << (c.wide_taps - 1) / 2 << ',' << (c.narrow_taps - 1) / 2 << ',' << candidate.coarse_hz << ',';
            numberOrBlank(segments, c.center_hz + a.tone.original_bin_offset_hz);
            segments << ',' << a.onset_contrast_db << ',' << a.post_contrast_db << ',' << a.tone_ratio << ',' << a.post_ratio << ',';
            numberOrBlank(segments, a.tone.half_difference_hz); segments << ',';
            numberOrBlank(segments, a.tone.power_cv); segments << ',';
            numberOrBlank(segments, a.channel_snr_db); segments << ',';
            numberOrBlank(segments, a.tone.raw_sinusoid_residual_db); segments << ',';
            numberOrBlank(segments, a.baseline_power); segments << ',';
            numberOrBlank(segments, a.tone_power);
            segments << ',' << a.duration_matches_expected << ',' << a.tone.fft_valid << ',' << a.tone.phase_valid << ',' << a.reason << '\n';
        });
        vector<Complex> decoded(4096);
        uint64_t limit = input.samples;
        if (isfinite(max_seconds)) limit = static_cast<uint64_t>(min<long double>(limit, static_cast<long double>(max_seconds) * c.sample_rate));
        while (scanner.samplesProcessed() < limit) {
            const size_t count = static_cast<size_t>(min<uint64_t>(4096, limit - scanner.samplesProcessed()));
            if (input.read(decoded.data(), count) != count) throw runtime_error("Unexpected IQ read failure.");
            scanner.push(decoded.data(), count);
        }
        scanner.finish();
        accepted.close(); rejected.close(); segments.close();
        if (!accepted || !rejected || !segments) throw runtime_error("CSV write failed.");
        ofstream phase(output_dir / "tone_phase_fit.csv"), diagnostic(output_dir / "diagnostic_candidate.csv");
        phase << setprecision(17) << "sample_index,time_s,unwrapped_phase_rad,fitted_phase_rad,residual_rad\n";
        diagnostic << setprecision(17) << "candidate_id,context_first_sample,context_stop_sample,burst_start_sample,burst_stop_sample,tone_first_sample,tone_stop_sample,translation_hz,fft_frequency_hz,phase_frequency_hz\n";
        if (best_snr > -numeric_limits<double>::infinity()) {
            const auto& fit = best_analysis.tone.phase_fit;
            for (size_t n = 0; n < fit.indices.size(); ++n) phase << fit.indices[n] << ',' << fit.indices[n] / c.sample_rate << ','
                << fit.phase[n] << ',' << fit.fitted_phase[n] << ',' << fit.phase[n] - fit.fitted_phase[n] << '\n';
            diagnostic << best.id << ',' << best.first << ',' << best.stop << ',' << best_analysis.onset << ',' << best_analysis.end << ','
                << best_analysis.tone_start << ',' << best_analysis.tone_stop << ',' << best.coarse_hz << ','
                << c.center_hz + best_analysis.tone.fft_offset_hz << ',' << c.center_hz + best_analysis.tone.phase_offset_hz << '\n';
        }
        ofstream metadata(output_dir / "run_metadata.json");
        metadata << setprecision(17) << "{\n  \"input_path\": " << jsonString(filesystem::absolute(input_path).string())
            << ",\n  \"format\": " << jsonString(format) << ",\n  \"sample_rate_hz\": " << c.sample_rate
            << ",\n  \"center_frequency_hz\": " << c.center_hz << ",\n  \"samples_processed\": " << scanner.samplesProcessed()
            << ",\n  \"candidate_count\": " << candidates << ",\n  \"accepted_count\": " << accepted_count
            << ",\n  \"review_count\": " << review_count << ",\n  \"expected_tone_seconds\": " << c.tone_seconds
            << ",\n  \"guard_seconds\": " << c.tone_guard_seconds << ",\n  \"decimation\": " << c.decimation
            << ",\n  \"format_selection\": \"explicit_command_line\""
            << ",\n  \"coarse_fft_size\": " << c.coarse_fft
            << ",\n  \"coarse_hop_samples\": " << c.coarse_hop
            << ",\n  \"fine_fft_size\": " << c.fine_fft
            << ",\n  \"phase_filter_support_inside_tone_interval\": true"
            << ",\n  \"rf_min_hz\": " << c.rf_min_hz << ",\n  \"rf_max_hz\": " << c.rf_max_hz
            << ",\n  \"acquisition_db\": " << c.acquisition_db << ",\n  \"onset_search_seconds\": " << c.onset_search_seconds
            << ",\n  \"onset_power_fraction\": " << c.onset_power_fraction
            << ",\n  \"onset_sustain_seconds\": " << c.onset_sustain_seconds
            << ",\n  \"expected_bpsk_seconds\": " << c.expected_bpsk_seconds
            << ",\n  \"expected_data_seconds\": " << c.expected_data_seconds
            << ",\n  \"min_channel_snr_db\": " << c.min_snr_db
            << ",\n  \"snr_definition\": \"10log10((narrow_tone_power-preburst_power)/preburst_power); preburst includes interference\""
            << ",\n  \"narrow_noise_bandwidth_hz\": " << noiseBandwidth(estimator.narrow_filter, c.sample_rate)
            << ",\n  \"burst_duration_tolerance_seconds\": " << c.burst_duration_tolerance_seconds
            << ",\n  \"post_context_seconds\": " << c.post_context_seconds
            << ",\n  \"pre_context_seconds\": " << c.pre_context_seconds
            << ",\n  \"pending_candidate_cap\": " << c.max_pending
            << ",\n  \"max_half_frequency_difference_hz\": " << c.max_half_frequency_difference_hz
            << ",\n  \"max_power_cv\": " << c.max_power_cv
            << ",\n  \"narrow_cutoff_hz\": " << c.narrow_cutoff_hz
            << ",\n  \"wide_cutoff_hz\": " << c.wide_cutoff_hz
            << ",\n  \"narrow_fir_taps\": " << c.narrow_taps << ",\n  \"wide_fir_taps\": " << c.wide_taps
            << ",\n  \"phase_rms_limit_rad\": " << c.max_phase_rms_rad
            << ",\n  \"estimator_difference_limit_hz\": " << c.max_estimator_difference_hz
            << ",\n  \"frequency_kind\": \"received_RF_not_calibrated_Doppler\"\n}\n";
        phase.close(); diagnostic.close(); metadata.close();timed.close();
        if (!phase || !diagnostic || !metadata||!timed) throw runtime_error("Diagnostic/timestamp write failed.");
        cout << "IQ format explicitly selected: " << format << "\nSamples processed: " << scanner.samplesProcessed()
             << "\nCandidates: " << candidates << "\nCoherent waveform candidates: " << accepted_count
             << "\nPass-tone-coherence rows: " << accepted_count - review_count
             << "\nReview rows (disagreement or duration): " << review_count << "\nRejected candidates: " << candidates - accepted_count
             << "\nFrequencies are received RF estimates; no carrier or oscillator calibration is inferred.\n";
        return 0;
    } catch (const exception& error) { cerr << "Error: " << error.what() << '\n'; return 1; }
}
