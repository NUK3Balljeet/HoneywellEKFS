#pragma once
// Streaming, explicitly selected IQ formats. No whole-recording allocation.
#include <algorithm>
#include <cmath>
#include <complex>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace iq {
using namespace std;
inline size_t bytesPerSample(const string& format) {
    if (format == "u8" || format == "s8") return 2;
    if (format == "s16le") return 4;
    if (format == "f32le") return 8;
    throw runtime_error("Format must be u8, s8, s16le or f32le (interleaved I,Q).");
}
class Reader {
    ifstream stream;
    string format;
    vector<unsigned char> bytes;
public:
    uint64_t samples;
    Reader(const filesystem::path& path, const string& selected)
        : stream(path, ios::binary), format(selected) {
        const size_t stride = bytesPerSample(format);
        const auto size = filesystem::file_size(path);
        if (!stream || !size || size % stride) throw runtime_error("Empty/unreadable IQ file or incomplete complex sample.");
        samples = size / stride;
    }
    size_t read(complex<double>* output, size_t count) {
        const size_t stride = bytesPerSample(format);
        bytes.resize(count * stride);
        stream.read(reinterpret_cast<char*>(bytes.data()), static_cast<streamsize>(bytes.size()));
        const auto got = static_cast<size_t>(stream.gcount());
        if (stream.bad() || got % stride) throw runtime_error("IQ read failure or incomplete sample.");
        auto scalar = [&](size_t offset) {
            if (format == "u8") return (static_cast<int>(bytes[offset]) - 127.5) / 128.0;
            if (format == "s8") return (bytes[offset] < 128 ? int(bytes[offset]) : int(bytes[offset])-256) / 128.0;
            if (format == "s16le") {
                int value = int(bytes[offset]) | (int(bytes[offset+1]) << 8);
                if (value >= 32768) value -= 65536;
                return value / 32768.0;
            }
            uint32_t bits = uint32_t(bytes[offset]) | (uint32_t(bytes[offset+1]) << 8)
                          | (uint32_t(bytes[offset+2]) << 16) | (uint32_t(bytes[offset+3]) << 24);
            float value;
            memcpy(&value, &bits, sizeof(value));
            if (!isfinite(value)) throw runtime_error("Non-finite f32 IQ sample; verify format.");
            return double(value);
        };
        const size_t component = stride / 2;
        for (size_t n = 0; n < got / stride; ++n)
            output[n] = {scalar(n*stride), scalar(n*stride+component)};
        return got / stride;
    }
};
}
