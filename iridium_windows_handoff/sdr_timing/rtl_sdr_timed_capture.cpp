// Raspberry Pi RTL-SDR V3 timed capture.
// IMPORTANT: Host timestamps are NOT ADC acquisition timestamps.

#include <rtl-sdr.h>
#include "frequency_timing.hpp"
#include <filesystem>
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <ctime>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <sstream>
#include <stdexcept>
#include <string>

using namespace std;

// Read the Linux clock in integer nanoseconds.
uint64_t clock_ns(clockid_t clock_id) {
    timespec ts{};

    if (clock_gettime(clock_id, &ts) != 0)
        throw runtime_error("clock_gettime failed");

    return uint64_t(ts.tv_sec) * 1000000000ULL
         + uint64_t(ts.tv_nsec);
}

// Format a UTC timestamp with six decimal places.
string utc_text(uint64_t ns) {
    time_t sec = time_t(ns / 1000000000ULL);
    tm utc{};
    gmtime_r(&sec, &utc);

    ostringstream out;

    out << put_time(&utc, "%Y-%m-%dT%H:%M:%S")
        << '.'
        << setfill('0') << setw(6)
        << (ns % 1000000000ULL) / 1000
        << 'Z';

    return out.str();
}

// Request Chrony's current synchronization report.
string chrony_tracking() {
    FILE* pipe = popen("chronyc tracking 2>&1", "r");

    if (!pipe)
        throw runtime_error("Could not run chronyc");

    string output;
    char line[256];

    while (fgets(line, sizeof(line), pipe))
        output += line;

    int status = pclose(pipe);

    // Reject an unsynchronized Raspberry Pi clock.
    if (status != 0 ||
        output.find("Leap status") == string::npos ||
        output.find("Normal") == string::npos) {
        throw runtime_error(
            "Chrony not synchronized. Run chronyc tracking."
        );
    }

    return output;
}

// Escape text so it can be stored inside JSON.
string json_escape(const string& input) {
    string output;

    for (char ch : input) {
        if (ch == '\\')
            output += "\\\\";
        else if (ch == '"')
            output += "\\\"";
        else if (ch == '\n')
            output += "\\n";
        else if (ch == '\r')
            output += "\\r";
        else if (ch == '\t')
            output += "\\t";
        else
            output += ch;
    }

    return output;
}

// Default SDR acquisition settings.
struct Settings {
    uint32_t frequency = 1626250000;
    uint32_t sample_rate = 2048000;
    int seconds = 10;
    double gain_db = 40.2;
    string prefix = "timed_10s";
    bool process_frequency = false; // Optional live DSP, same scanner as offline.
};

// Store information shared with the USB callback.
struct Capture {
    rtlsdr_dev_t* device = nullptr;

    ofstream iq;
    ofstream csv;
    ofstream log;

    uint64_t target_samples = 0;
    uint64_t written_samples = 0;
    uint64_t block_number = 0;

    bool failed = false;
    string prefix,chrony_before;
    uint32_t sample_rate=0;
    int64_t utc_before_async=0;
    optional<sdrutc::Model> timing;
    ofstream frequency_csv;
    unique_ptr<frequency_timing::Live> processor;
};

// Called when the RTL-SDR delivers a USB data buffer.
void receive_callback(
    unsigned char* data,
    uint32_t length,
    void* context
) {
    Capture& cap = *static_cast<Capture*>(context);
    try {

    // Each complex sample contains two bytes: I and Q.
    if (length % 2 != 0) {
        cap.log << "Error: odd I/Q byte count\n";
        cap.failed = true;
        rtlsdr_cancel_async(cap.device);
        return;
    }

    // Timestamp callback entry using both Pi clocks.
    uint64_t utc_in = clock_ns(CLOCK_REALTIME);
    uint64_t mono_in = clock_ns(CLOCK_MONOTONIC_RAW);

    // Determine how many samples remain to be recorded.
    uint64_t remaining =
        cap.target_samples - cap.written_samples;

    uint64_t accepted =
        min(uint64_t(length / 2), remaining);

    uint64_t first_sample = cap.written_samples;
    if(first_sample==0) {
        try {
            // Use the full RECEIVED callback duration even when the final target
            // truncates the first block. UTC entry time is evidence, not ADC time.
            cap.timing=sdrutc::startupModel(filesystem::path(cap.prefix).filename().string(),cap.utc_before_async,
                static_cast<int64_t>(utc_in),length/2,cap.sample_rate,cap.chrony_before);
            cap.timing->source=cap.prefix+".utc_model.json";
            ofstream model(cap.prefix+".utc_model.json");sdrutc::writeModel(model,*cap.timing);
            if(cap.processor)cap.processor->setModel(*cap.timing);
        }catch(const exception& e){cap.timing.reset();cap.log<<"UTC ANCHOR INVALID: "<<e.what()<<"; UTC measurements remain invalid/blank\n";}
    }

    // Save the raw unsigned 8-bit I/Q data.
    cap.iq.write(
        reinterpret_cast<const char*>(data),
        streamsize(accepted * 2)
    );
    // Pass the ORIGINAL acquisition index to downstream DSP. written_samples
    // below remains the single acquisition counter, continuous across bursts.
    try {if(cap.processor)cap.processor->push(first_sample,data,static_cast<size_t>(accepted));}
    catch(const exception& e){cap.log<<"Live DSP failure: "<<e.what()<<'\n';cap.failed=true;}

    // Timestamp after writing the I/Q block.
    uint64_t mono_out = clock_ns(CLOCK_MONOTONIC_RAW);
    uint64_t utc_out = clock_ns(CLOCK_REALTIME);

    // Save the block index and host timing information.
    cap.csv
        << cap.block_number++ << ','
        << first_sample << ','
        << accepted << ','
        << utc_in << ','
        << utc_out << ','
        << mono_in << ','
        << mono_out << '\n';

    cap.written_samples += accepted;

    // Check for file-writing errors.
    if (!cap.iq || !cap.csv) {
        cap.log << "Error writing I/Q or CSV\n";
        cap.failed = true;
    }

    // Stop after the requested number of samples.
    if (cap.failed ||
        cap.written_samples >= cap.target_samples) {
        rtlsdr_cancel_async(cap.device);
    }
    }catch(const exception& e){cap.log<<"Callback failed/discontinuity: "<<e.what()<<'\n';cap.failed=true;
        if(cap.timing)cap.timing->discontinuities.push_back({cap.written_samples,cap.written_samples});
        rtlsdr_cancel_async(cap.device);}
}

// Automatically close the SDR when finished.
struct DeviceCloser {
    void operator()(rtlsdr_dev_t* dev) const {
        if (dev)
            rtlsdr_close(dev);
    }
};

int main(int argc, char** argv) {
    try {
        Settings s;

        // Optional command-line configuration.
        for (int i = 1; i < argc; i += 2) {
            if (i + 1 >= argc)
                throw runtime_error("Option needs a value");

            string option = argv[i];
            string value = argv[i + 1];

            if (option == "--seconds")
                s.seconds = stoi(value);
            else if (option == "--frequency")
                s.frequency = stoul(value);
            else if (option == "--sample-rate")
                s.sample_rate = stoul(value);
            else if (option == "--gain")
                s.gain_db = stod(value);
            else if (option == "--prefix")
                s.prefix = value;
            else if(option=="--process-frequency") {
                if(value!="0"&&value!="1")throw runtime_error("--process-frequency expects 0 or 1");
                s.process_frequency=value=="1";
            }
            else
                throw runtime_error(
                    "Unknown option: " + option
                );
        }

        // Reject invalid acquisition settings.
        if (s.seconds <= 0 ||
            s.sample_rate == 0 ||
            s.frequency == 0 ||
            s.gain_db < 0 ||
            s.gain_db > 50) {
            throw runtime_error("Invalid capture settings");
        }

        uint64_t target =
            uint64_t(s.seconds) * s.sample_rate;
        for(const string suffix:{".cu8",".blocks.csv",".metadata.json",".rtl_sdr.log",".utc_model.json",".frequency_measurements_utc.csv"})
            if(filesystem::exists(s.prefix+suffix))throw runtime_error("Refusing to overwrite existing capture file: "+s.prefix+suffix);

        // Check UTC synchronization before acquisition.
        string chrony_before = chrony_tracking();

        Capture cap;
        cap.target_samples = target;
        cap.prefix=s.prefix;cap.sample_rate=s.sample_rate;cap.chrony_before=chrony_before;
        if(s.process_frequency){
            cap.frequency_csv.open(s.prefix+".frequency_measurements_utc.csv");
            if(!cap.frequency_csv)throw runtime_error("Cannot create live frequency CSV");
            // Allocate FFT plans before the startup timing window, not inside it.
            cap.processor=make_unique<frequency_timing::Live>(frequency_timing::liveConfig(s.sample_rate,s.frequency),cap.frequency_csv);
        }

        // Create raw data, timing, and diagnostic files.
        cap.iq.open(s.prefix + ".cu8", ios::binary);
        cap.csv.open(s.prefix + ".blocks.csv");
        cap.log.open(s.prefix + ".rtl_sdr.log");

        if (!cap.iq || !cap.csv || !cap.log)
            throw runtime_error("Could not create files");

        // Write CSV column names.
        cap.csv
            << "block,first_sample_index,num_samples,"
            << "callback_enter_utc_ns,"
            << "callback_exit_utc_ns,"
            << "callback_enter_monotonic_raw_ns,"
            << "callback_exit_monotonic_raw_ns\n";

        // Check that the RTL-SDR is connected.
        if (rtlsdr_get_device_count() < 1)
            throw runtime_error("No RTL-SDR detected");

        cap.log << "Device: "
                << rtlsdr_get_device_name(0) << '\n';

        // Open device zero.
        rtlsdr_dev_t* raw = nullptr;

        if (rtlsdr_open(&raw, 0) != 0)
            throw runtime_error("Could not open RTL-SDR");

        unique_ptr<rtlsdr_dev_t, DeviceCloser> device(raw);
        cap.device = device.get();

        // Configure the sample rate and tuner.
        if (rtlsdr_set_sample_rate(
                cap.device, s.sample_rate) != 0 ||
            rtlsdr_set_center_freq(
                cap.device, s.frequency) != 0 ||
            rtlsdr_set_tuner_gain_mode(
                cap.device, 1) != 0 ||
            rtlsdr_set_tuner_gain(
                cap.device,
                int(s.gain_db * 10 + 0.5)) != 0 ||
            rtlsdr_reset_buffer(cap.device) != 0) {
            throw runtime_error("SDR configuration failed");
        }

        cap.log << "Frequency Hz: " << s.frequency << '\n';
        cap.log << "Reported sample rate: "
                << rtlsdr_get_sample_rate(cap.device) << '\n';
        cap.log << "Requested gain dB: "
                << s.gain_db << '\n';
        cap.log << "Driver warnings may appear in terminal.\n";
        cap.log << "Sample continuity is not independently proven.\n";

        cout << "Starting SDR capture...\n";

        // Record host clock readings before USB acquisition.
        uint64_t utc_before = clock_ns(CLOCK_REALTIME);
        uint64_t mono_before =
            clock_ns(CLOCK_MONOTONIC_RAW);
        cap.utc_before_async=static_cast<int64_t>(utc_before);

        // Start continuous asynchronous USB acquisition.
        // 15 USB buffers, each containing 262144 bytes.
        int result = rtlsdr_read_async(
            cap.device,
            receive_callback,
            &cap,
            15,
            262144
        );

        // Record host clock readings after acquisition.
        uint64_t mono_after =
            clock_ns(CLOCK_MONOTONIC_RAW);
        uint64_t utc_after = clock_ns(CLOCK_REALTIME);
        if(cap.processor){cap.processor->finish();cap.frequency_csv.flush();if(!cap.frequency_csv)cap.failed=true;}
        if(cap.timing){
            cap.timing->recorded_samples=cap.written_samples;
            if(cap.failed||result!=0)cap.timing->quality+=";CAPTURE_FAILURE_OR_DISCONTINUITY";
            const long double clock_delta=static_cast<long double>(utc_after-utc_before)-static_cast<long double>(mono_after-mono_before);
            if(abs(clock_delta)>1000000)cap.timing->quality+=";HOST_CLOCK_STEP_OR_SLEW_SUSPECT";
            // This is the new segment's own model, never an older recording's.
        }

        cap.iq.flush();
        cap.csv.flush();

        cap.log << "Async return code: "
                << result << '\n';
        cap.log.flush();

        // Capture the final UTC synchronization report.
        string chrony_after = chrony_tracking();
        if(cap.timing){
            cap.timing->chrony_bound_ns=max(*cap.timing->chrony_bound_ns,sdrutc::chronyBound(chrony_after));
            cap.timing->anchor_heuristic_plusminus_ns=*cap.timing->startup_width_ns/2+*cap.timing->chrony_bound_ns;
            ofstream model(s.prefix+".utc_model.json");sdrutc::writeModel(model,*cap.timing);
        }

        // Write machine-readable recording metadata.
        ofstream meta(s.prefix + ".metadata.json");

        if (!meta)
            throw runtime_error("Cannot write metadata JSON");

        meta << "{\n"
             << "  \"note\": \"Host callback time, not ADC time\",\n"
             << "  \"center_frequency_hz\": "
             << s.frequency << ",\n"
             << "  \"nominal_sample_rate_sps\": "
             << s.sample_rate << ",\n"
             << "  \"sample_rate_measured_hz\": null,\n"
             << "  \"gain_db\": "
             << s.gain_db << ",\n"
             << "  \"requested_samples\": "
             << target << ",\n"
             << "  \"recorded_samples\": "
             << cap.written_samples << ",\n"
             << "  \"recorded_bytes\": "
             << cap.written_samples * 2 << ",\n"
             << "  \"host_block_count\": "
             << cap.block_number << ",\n"
             << "  \"host_utc_before_async_ns\": "
             << utc_before << ",\n"
             << "  \"host_utc_after_async_ns\": "
             << utc_after << ",\n"
             << "  \"host_monotonic_raw_before_async_ns\": "
             << mono_before << ",\n"
             << "  \"host_monotonic_raw_after_async_ns\": "
             << mono_after << ",\n"
             << "  \"chrony_before\": \""
             << json_escape(chrony_before) << "\",\n"
             << "  \"chrony_after\": \""
             << json_escape(chrony_after) << "\",\n"
             << "  \"async_return_code\": "
             << result << ",\n"
             << "  \"utc_anchor_sample_index\": "<<(cap.timing?"0":"null")<<",\n"
             << "  \"utc_anchor_ns\": "<<(cap.timing?to_string(cap.timing->anchor_ns):"null")<<",\n"
             << "  \"utc_anchor_uncertainty_ns\": "<<(cap.timing?sdrutc::optionalText(cap.timing->anchor_heuristic_plusminus_ns):"null")<<",\n"
             << "  \"utc_anchor_uncertainty_kind\": \"heuristic_plusminus_not_gaussian_sigma\",\n"
             << "  \"sample_continuity_proven\": false\n"
             << "}\n";

        meta.close();

        // Display the recording summary.
        cout << "Host UTC before: "
             << utc_text(utc_before) << '\n';

        cout << "Host UTC after:  "
             << utc_text(utc_after) << '\n';

        cout << "Samples: "
             << cap.written_samples << " / "
             << target << '\n';

        cout << "Bytes: "
             << cap.written_samples * 2 << '\n';

        cout << "Files: " << s.prefix
             << ".{cu8,blocks.csv,metadata.json,rtl_sdr.log}\n";

        if(cap.timing)cout<<"Provisional software sample-zero UTC: "<<sdrutc::iso(cap.timing->anchor_ns)
            <<" (NOT hardware calibrated; continuity unproven)\n";
        else cout << "ADC sample-zero UTC: UNKNOWN; no valid software anchor\n";

        if (cap.failed || cap.written_samples != target)
            throw runtime_error("Capture incomplete");

        return 0;

    } catch (const exception& error) {
        cerr << "ERROR: " << error.what() << '\n';
        return 1;
    }
}
