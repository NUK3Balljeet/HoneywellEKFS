#pragma once
// Header-only C++ packet parser, adapted from the supplied decoder.
// Iridium simplex decoder: IQ file -> RAW bursts -> IRA + IMS/MSG fields.
//
// This file implements IRA (ring alert) and IMS messaging decoding in C++17.
// The proven, external iridium-sniffer executable supplies RF burst detection
// and DQPSK demodulation. That is an intentional dependency, not a native
// C++ replacement for the full physical-layer receiver.
//
// Reference protocol descriptions:
//   https://github.com/muccc/iridium-toolkit (BSD-2-Clause)
//   https://github.com/alphafox02/iridium-sniffer (GPL-3.0)
// Original C++ implementation written from the public protocol descriptions.
//
// Build: g++ -std=c++17 -O2 -Wall -Wextra iridium_messages.cpp -o iridium_messages
// Use:   ./iridium_messages capture.iq 2000000 1626200000 ci8 ./iridium-sniffer
// Test:  ./iridium_messages --raw-file demodulated.bits
// Output: iridium_ira.jsonl and iridium_messages.jsonl (JSON Lines).

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

using namespace std;

// Iridium's 24-bit decoded downlink access code and 32-bit messaging header.
const string ACCESS_DOWN = "001100000011000011110011";
const string MESSAGING_HEADER = "00110011111100110011001111110011";
const unsigned MESSAGING_BCH_POLY = 1897; // Messaging BCH(31,21).
const unsigned RING_ALERT_BCH_POLY = 1207; // IRA BCH(31,21).
const string FILL_A = "10100010011100111011111101101101";
const string FILL_B = "01010100010001011100001011100110";

// Minimal JSON string escaping; output preserves decoded data exactly.
string jsonEscape(const string& value) {
    ostringstream out;
    out << '"';
    for (unsigned char c : value) {
        if (c == '"') out << "\\\"";
        else if (c == '\\') out << "\\\\";
        else if (c == '\n') out << "\\n";
        else if (c == '\r') out << "\\r";
        else if (c == '\t') out << "\\t";
        else if (c < 32) {
            out << "\\u" << hex << setw(4) << setfill('0') << unsigned(c)
                << dec << setfill(' ');
        } else out << char(c);
    }
    out << '"';
    return out.str();
}

// Extract an MSB-first binary integer, with optional LSB-first field order.
unsigned bitsToInt(const string& s, size_t start, size_t length, bool lsbFirst = false) {
    if (start > s.size() || length > s.size() - start || length > 32)
        throw runtime_error("Truncated or oversized bit field");
    unsigned value = 0;
    if (lsbFirst) {
        for (size_t i = 0; i < length; ++i)
            value |= unsigned(s[start + i] == '1') << i;
    } else {
        for (size_t i = 0; i < length; ++i)
            value = (value << 1) | unsigned(s[start + i] == '1');
    }
    return value;
}

// Count differences between two bit strings (for FILL pattern recognition).
unsigned bitDifferences(const string& a, const string& b) {
    if (a.size() != b.size()) return 9999;
    unsigned differences = 0;
    for (size_t i = 0; i < a.size(); ++i) differences += (a[i] != b[i]);
    return differences;
}

// Iridium's RAW line format stores the two bits in each QPSK symbol reversed
// compared with iridium-toolkit's internal bitstream. Undo that convention.
void reverseSymbolBits(string& bits) {
    for (size_t i = 0; i + 1 < bits.size(); i += 2)
        swap(bits[i], bits[i + 1]);
}

// Divide the received BCH polynomial by the Iridium generator over GF(2).
// Returns 0 for a codeword that satisfies the BCH parity checks.
unsigned bchRemainder(const string& bits, unsigned poly = MESSAGING_BCH_POLY) {
    string work = bits;
    const unsigned degree = 10;
    for (size_t i = 0; i + degree < work.size(); ++i) {
        if (work[i] != '1') continue;
        for (unsigned j = 0; j <= degree; ++j)
            if ((poly >> (degree - j)) & 1U)
                work[i + j] = (work[i + j] == '1') ? '0' : '1';
    }
    return bitsToInt(work, work.size() - degree, degree);
}

// Correct 0, 1, or 2 flipped bits in a BCH(31,21) codeword.
// This is small enough to brute-force without a BCH library.
int repairBch(string& codeword, unsigned poly = MESSAGING_BCH_POLY) {
    if (codeword.size() != 31) return -1;
    if (bchRemainder(codeword, poly) == 0) return 0;
    for (size_t i = 0; i < 31; ++i) {
        codeword[i] = (codeword[i] == '1') ? '0' : '1';
        if (bchRemainder(codeword, poly) == 0) return 1;
        codeword[i] = (codeword[i] == '1') ? '0' : '1';
    }
    for (size_t i = 0; i < 31; ++i) {
        codeword[i] = (codeword[i] == '1') ? '0' : '1';
        for (size_t j = i + 1; j < 31; ++j) {
            codeword[j] = (codeword[j] == '1') ? '0' : '1';
            if (bchRemainder(codeword, poly) == 0) return 2;
            codeword[j] = (codeword[j] == '1') ? '0' : '1';
        }
        codeword[i] = (codeword[i] == '1') ? '0' : '1';
    }
    return -1;
}

// Decode one 64-bit two-way interleaved pair into two 32-bit BCH blocks.
// Directly follows the symbol-pair ordering documented by iridium-toolkit.
pair<string, string> deinterleave64(const string& input) {
    if (input.size() != 64) throw runtime_error("Interleave chunk is not 64 bits");
    array<string, 32> symbols;
    for (size_t i = 0; i < 32; ++i)
        symbols[i] = string{input[2*i+1], input[2*i]};
    string odd, even;
    for (int i = 31; i >= 0; i -= 2) odd += symbols[size_t(i)];
    for (int i = 30; i >= 0; i -= 2) even += symbols[size_t(i)];
    return {odd, even};
}

// Decode Iridium IRA's first three BCH blocks, transmitted as 96 interleaved bits.
// The interleaving is over QPSK symbol pairs, NOT consecutive bytes.
array<string, 3> deinterleave96(const string& input) {
    if (input.size() != 96) throw runtime_error("IRA header is not 96 bits");
    array<string, 48> symbols;
    for (size_t i = 0; i < 48; ++i)
        symbols[i] = string{input[2*i+1], input[2*i]};
    array<string, 3> result;
    for (int group = 0; group < 3; ++group)
        for (int i = 47-group; i >= 0; i -= 3)
            result[size_t(group)] += symbols[size_t(i)];
    return result;
}

// Convert arbitrary bit strings to hex without discarding trailing bits.
string hexBits(const string& bits) {
    static const char digits[] = "0123456789abcdef";
    string hex;
    for (size_t i = 0; i < bits.size(); i += 4) {
        if (bits.size() - i < 4) {
            hex += "." + bits.substr(i); // Keep partial nibble explicitly.
            break;
        }
        hex += digits[bitsToInt(bits, i, 4)];
    }
    return hex;
}

// RF metadata supplied by the burst demodulator.
struct Burst {
    double timeMs = 0;
    long long frequencyHz = 0;
    double snrDb = 0;
    int confidence = 0;
    double amplitude = 0;
    string id, bits;
};

// Parse iridium-sniffer / gr-iridium RAW ASCII lines. Ignore diagnostics.
bool parseRawLine(const string& line, Burst& b) {
    istringstream in(line);
    string kind, source, snrSpec, phase, conf, symbols;
    size_t nsymbols = 0;
    if (!(in >> kind) || (kind != "RAW:" && kind != "RWA:")) return false;
    if (!(in >> source >> b.timeMs >> b.frequencyHz >> snrSpec
             >> phase >> conf >> b.amplitude >> nsymbols)) return false;
    if (conf.empty() || conf.back() != '%') return false;
    try { b.confidence = stoi(conf.substr(0, conf.size() - 1)); }
    catch (...) { return false; }
    if (snrSpec.size() > 2 && snrSpec.substr(0, 2) == "N:") {
        // N:<SNR><signed_noise>: the last +/- begins the noise estimate.
        string pair = snrSpec.substr(2);
        size_t split = pair.find_last_of("+-");
        try { b.snrDb = stod(pair.substr(0, split)); }
        catch (...) { b.snrDb = 0; }
    }
    b.id = phase;
    string remaining, token;
    getline(in, remaining);
    b.bits.clear();
    for (char c : remaining) if (c == '0' || c == '1') b.bits += c;
    if (b.bits.size() < 24 + 96) return false;
    // Toolkit reverses the QPSK symbol bit-pairs only for RAW, not RWA.
    if (kind == "RAW:") reverseSymbolBits(b.bits);
    return b.bits.substr(0, 24) == ACCESS_DOWN;
}


// An IRA page advertises a temporary mobile identifier, not the subscriber's
// name, precise position, or the spacecraft ID. Preserve the reserved bits.
struct IraPage {
    unsigned tmsi = 0, zero1 = 0, mscId = 0, zero2 = 0;
    string rawBits;
};

// One IRA frame. Coordinates are QUANTIZED location indicators, not ephemeris.
struct IraFrame {
    Burst burst;
    unsigned sat = 0, beam = 0, interval = 0, broadcastTimeSlot = 0;
    unsigned epi = 0, broadcastSubband = 0;
    int x = 0, y = 0, z = 0; // Encoded signed 4-km units.
    double ecefXKm = 0, ecefYKm = 0, ecefZKm = 0;
    double latitudeGeocentricDeg = 0, latitudeGeodeticDeg = 0;
    double longitudeDeg = 0, altitudeGeodeticKm = 0, radiusKm = 0;
    double toolkitAltitudeKm = 0; // Legacy decoder radius approximation.
    string positionType = "undetermined";
    vector<IraPage> pages;
    unsigned correctedBlocks = 0, correctedBits = 0, fillPairs = 0;
    unsigned parityFailures = 0, headerParityFailures = 0, headerCorrectedBits = 0;
    bool bchComplete = true, pageListComplete = false, pageTerminated = false;
    unsigned trailingBits = 0;
    string decodedBits; // All successfully error-corrected data bits.
};

// Iridium fields are 12-bit two's-complement signed integers.
int signedCoordinate(const string& bits, size_t start) {
    int value = int(bitsToInt(bits, start, 12));
    return value >= 2048 ? value - 4096 : value;
}

// Convert quantized Earth-centered Cartesian coordinates into WGS-84 latitude,
// longitude and height. This is a geometric interpretation, NOT a more accurate
// position measurement than the received 4-km-grid source values.
void derivePosition(IraFrame& ra) {
    ra.ecefXKm = 4.0 * double(ra.x);
    ra.ecefYKm = 4.0 * double(ra.y);
    ra.ecefZKm = 4.0 * double(ra.z);
    const double x = ra.ecefXKm, y = ra.ecefYKm, z = ra.ecefZKm;
    const double p = hypot(x, y);
    ra.radiusKm = hypot(p, z);
    // Keep the original toolkit convention alongside the WGS-84 model value.
    // It is not a precision altitude estimate: raw coordinates are quantized.
    ra.toolkitAltitudeKm = ra.radiusKm - 6378.0 + 23.0;
    const double radToDeg = 180.0 / acos(-1.0);
    ra.latitudeGeocentricDeg = atan2(z, p) * radToDeg;
    ra.longitudeDeg = atan2(y, x) * radToDeg;

    // WGS-84 ellipsoid semi-major axis and flattening.
    const double a = 6378.137;
    const double f = 1.0 / 298.257223563;
    const double semiMinor = a * (1.0 - f);
    const double e2 = f * (2.0 - f);
    const double ep2 = (a*a - semiMinor*semiMinor) / (semiMinor*semiMinor);
    if (p == 0.0) {
        ra.latitudeGeodeticDeg = (z >= 0 ? 90.0 : -90.0);
        ra.altitudeGeodeticKm = abs(z) - semiMinor;
    } else {
        const double theta = atan2(z*a, p*semiMinor);
        const double st = sin(theta), ct = cos(theta);
        const double phi = atan2(z + ep2*semiMinor*st*st*st,
                                 p - e2*a*ct*ct*ct);
        const double N = a / sqrt(1.0 - e2 * pow(sin(phi), 2));
        ra.latitudeGeodeticDeg = phi * radToDeg;
        ra.altitudeGeodeticKm = p / cos(phi) - N;
    }

    // The same packet field can encode satellite location or ground-beam
    // location; classify only when the computed height is physically plausible.
    if (ra.altitudeGeodeticKm >= 100.0 && ra.altitudeGeodeticKm <= 2000.0)
        ra.positionType = "spacecraft_position";
    else if (abs(ra.altitudeGeodeticKm) <= 50.0)
        ra.positionType = "spot_beam_ground_position";
}

// Recover IRA BCH codewords. The first 96 bits are 3-way interleaved;
// remaining 64-bit groups are 2-way interleaved, as specified by toolkit.
// Only a sufficiently validated 63-bit IRA header is emitted as an IRA frame.
bool decodeIra(const Burst& b, IraFrame& ra) {
    if (b.bits.size() < 24 + 96) return false;
    const string payload = b.bits.substr(24);
    vector<string> words;
    auto header = deinterleave96(payload.substr(0, 96));
    for (const string& w : header) words.push_back(w);
    for (size_t i = 96; i + 64 <= payload.size(); i += 64) {
        auto pair = deinterleave64(payload.substr(i, 64));
        words.push_back(pair.first);
        words.push_back(pair.second);
    }

    unsigned fillPairs = 0;
    while (words.size() >= 5 &&
           bitDifferences(words[words.size()-2], FILL_A) <= 2 &&
           bitDifferences(words.back(), FILL_B) <= 2) {
        words.pop_back(); words.pop_back(); ++fillPairs;
    }

    string correctedData;
    unsigned correctedBlocks = 0, correctedBits = 0;
    unsigned cleanHeaderWords = 0, headerErrors = 0;
    unsigned parityFailures = 0, headerParityFailures = 0;
    bool full = true;
    for (size_t k = 0; k < words.size(); ++k) {
        string cw = words[k].substr(0, 31);
        int corrections = repairBch(cw, RING_ALERT_BCH_POLY);
        if (corrections < 0) { full = false; break; }
        unsigned parity = unsigned(words[k][31] == '1');
        for (char bit : cw) parity += unsigned(bit == '1');
        if (parity % 2) { ++parityFailures; if (k < 3) ++headerParityFailures; }
        if (parity % 2 == 1 && corrections >= 2) { full = false; break; }
        if (k < 3) {
            if (corrections == 0) ++cleanHeaderWords;
            headerErrors += unsigned(corrections);
        }
        if (corrections > 0) ++correctedBlocks;
        correctedBits += unsigned(corrections);
        correctedData += cw.substr(0, 21);
    }
    // Require 3 repaired words and conservative protection against false IRA
    // classification from an unrelated Iridium frame or random demodulation.
    if (correctedData.size() < 63 || cleanHeaderWords == 0 ||
        headerErrors > 3) return false;

    IraFrame parsed;
    parsed.burst = b;
    parsed.fillPairs = fillPairs;
    parsed.parityFailures = parityFailures; parsed.headerParityFailures = headerParityFailures;
    parsed.headerCorrectedBits = headerErrors;
    parsed.bchComplete = full;
    parsed.correctedBlocks = correctedBlocks;
    parsed.correctedBits = correctedBits;
    parsed.decodedBits = correctedData;
    parsed.sat = bitsToInt(correctedData, 0, 7);
    parsed.beam = bitsToInt(correctedData, 7, 6);
    parsed.x = signedCoordinate(correctedData, 13);
    parsed.y = signedCoordinate(correctedData, 25);
    parsed.z = signedCoordinate(correctedData, 37);
    // Reject the all-zero phantom that can occur after noise/idle correction.
    if (parsed.sat == 0 && parsed.x == 0 && parsed.y == 0 && parsed.z == 0)
        return false;
    parsed.interval = bitsToInt(correctedData, 49, 7);
    parsed.broadcastTimeSlot = bitsToInt(correctedData, 56, 1);
    parsed.epi = bitsToInt(correctedData, 57, 1);
    parsed.broadcastSubband = bitsToInt(correctedData, 58, 5);
    derivePosition(parsed);

    // A nonphysical coordinate is a false-positive IRA until proven otherwise.
    if (parsed.radiusKm < 6200.0 || parsed.radiusKm > 9000.0) return false;

    // 42-bit pages: TMSI 32, reserved 2, MSC ID 5, reserved 3.
    const string pageData = correctedData.substr(63);
    for (size_t i = 0; i + 42 <= pageData.size() && parsed.pages.size() < 12; i += 42) {
        const string bits = pageData.substr(i, 42);
        if (bits == string(42, '1')) {
            parsed.pageTerminated = true;
            parsed.pageListComplete = true;
            break;
        }
        IraPage page;
        page.tmsi = bitsToInt(bits, 0, 32);
        page.zero1 = bitsToInt(bits, 32, 2);
        page.mscId = bitsToInt(bits, 34, 5);
        page.zero2 = bitsToInt(bits, 39, 3);
        page.rawBits = bits;
        parsed.pages.push_back(page);
    }
    if (parsed.pages.size() == 12 && full) parsed.pageListComplete = true;
    parsed.trailingBits = unsigned(pageData.size() % 42);
    ra = move(parsed);
    return true;
}

// JSON output keeps both raw quantized coordinates and the derived estimates.
void writeIra(ostream& out, const IraFrame& ra) {
    out << setprecision(numeric_limits<double>::max_digits10)
        << "{\"kind\":\"IRA\""
        << ",\"time_ms\":" << ra.burst.timeMs
        << ",\"frequency_hz\":" << ra.burst.frequencyHz
        << ",\"snr_db\":" << ra.burst.snrDb
        << ",\"confidence_percent\":" << ra.burst.confidence
        << ",\"amplitude\":" << ra.burst.amplitude
        << ",\"demod_id\":" << jsonEscape(ra.burst.id)
        << ",\"satellite_id\":" << ra.sat
        << ",\"spot_beam_id\":" << ra.beam
        << ",\"position_type\":" << jsonEscape(ra.positionType)
        << ",\"x_units_4km\":" << ra.x
        << ",\"y_units_4km\":" << ra.y
        << ",\"z_units_4km\":" << ra.z
        << ",\"ecef_x_km\":" << ra.ecefXKm
        << ",\"ecef_y_km\":" << ra.ecefYKm
        << ",\"ecef_z_km\":" << ra.ecefZKm
        << ",\"geocentric_latitude_deg\":" << ra.latitudeGeocentricDeg
        << ",\"geodetic_latitude_deg\":" << ra.latitudeGeodeticDeg
        << ",\"longitude_deg\":" << ra.longitudeDeg
        << ",\"wgs84_model_altitude_km\":" << ra.altitudeGeodeticKm
        << ",\"toolkit_approx_altitude_km\":" << ra.toolkitAltitudeKm
        << ",\"radius_km\":" << ra.radiusKm
        << ",\"ring_alert_interval_units_90ms\":" << ra.interval
        << ",\"ring_alert_interval_ms\":" << (90U * ra.interval)
        << ",\"broadcast_time_slot_bit\":" << ra.broadcastTimeSlot
        << ",\"epi_bit\":" << ra.epi
        << ",\"broadcast_subband\":" << ra.broadcastSubband
        << ",\"bch_corrected_blocks\":" << ra.correctedBlocks
        << ",\"bch_corrected_bits\":" << ra.correctedBits
        << ",\"bch_complete\":" << (ra.bchComplete ? "true" : "false")
        << ",\"fill_pairs\":" << ra.fillPairs
        << ",\"pages_complete\":" << (ra.pageListComplete ? "true" : "false")
        << ",\"pages_terminated\":" << (ra.pageTerminated ? "true" : "false")
        << ",\"pages\":[";
    for (size_t i = 0; i < ra.pages.size(); ++i) {
        const auto& p = ra.pages[i];
        if (i) out << ',';
        ostringstream tmsi;
        tmsi << hex << setw(8) << setfill('0') << p.tmsi;
        out << "{\"tmsi_hex\":" << jsonEscape(tmsi.str())
            << ",\"msc_id\":" << p.mscId
            << ",\"reserved1\":" << p.zero1
            << ",\"reserved2\":" << p.zero2
            << ",\"raw_bits\":" << jsonEscape(p.rawBits) << '}';
    }
    out << "]"
        << ",\"trailing_bits\":" << ra.trailingBits
        << ",\"decoded_data_bits\":" << jsonEscape(ra.decodedBits)
        << ",\"demod_bits\":" << jsonEscape(ra.burst.bits)
        << "}\n";
}

// Information parsed from one validated messaging frame.
struct Message {
    Burst burst;
    string kind = "IMS", group, text, bcd, payloadHex, assembledText;
    unsigned block = 0, frame = 0, declaredPairs = 0, fillPairs = 0;
    unsigned trailers = 0, ric = 0, format = 0, sequence = 0;
    unsigned part = 0, lastPart = 0, unknown1 = 0, secondary = 0, acquisitionCounter = 0;
    unsigned checksum10 = 0, checksum7 = 0, correctedBlocks = 0;
    bool checksumValid = false, completeBch = true, bodyValid = false;
    bool messageComplete = false;
};

// The pager checksum covers 21-bit body BCH words beyond the RIC word.
// It sums three slices from each block, excluding the checksum's own bits.
pair<bool, unsigned> pagerChecksum(const vector<string>& blocks) {
    if (blocks.size() < 3) return {false, 0};
    vector<string> check(blocks.begin() + 1, blocks.end());
    const string checksumBits = check[0].substr(18, 3) + check[1].substr(1, 7);
    unsigned stored = bitsToInt(checksumBits, 0, 10, true);
    unsigned sum = 0;
    for (size_t i = 0; i < check.size(); ++i) {
        if (i != 1) sum += bitsToInt(check[i], 0, 8);
        sum += bitsToInt(check[i], 8, 8);
        if (i != 0) sum += bitsToInt(check[i], 16, 5);
    }
    return {((stored + sum) % 1024 == 1023), stored};
}

// Recover message BCH blocks, decode the IMS header, then the pager payload.
bool decodeMessaging(const Burst& b, Message& msg) {
    if (b.bits.size() < 24 + 32 + 64 ||
        b.bits.substr(24, 32) != MESSAGING_HEADER) return false;
    const string payload = b.bits.substr(24 + 32);
    vector<string> words;
    for (size_t i = 0; i + 64 <= payload.size(); i += 64) {
        auto blocks = deinterleave64(payload.substr(i, 64));
        words.push_back(blocks.first);
        words.push_back(blocks.second);
    }
    // Remove Iridium's trailing FILL pair(s) before error correction.
    unsigned fillCount = 0;
    while (words.size() >= 2 &&
           bitDifferences(words[words.size() - 2], FILL_A) <= 2 &&
           bitDifferences(words.back(), FILL_B) <= 2) {
        words.pop_back(); words.pop_back(); ++fillCount;
    }
    vector<string> data21;
    unsigned corrected = 0;
    bool full = true;
    size_t neededWords = 0; // Read this from the first decoded header.
    for (const string& word : words) {
        string cw = word.substr(0, 31);
        int changed = repairBch(cw);
        if (changed < 0) { full = false; break; }
        unsigned parity = unsigned(word[31] == '1');
        for (char bit : cw) parity += unsigned(bit == '1');
        // A failed parity after a 2-bit BCH correction is ambiguous.
        if ((parity % 2) != 0 && changed >= 2) { full = false; break; }
        if (changed > 0) ++corrected;
        data21.push_back(cw.substr(0, 21));
        if (data21.size() == 1) {
            const unsigned announced = bitsToInt(data21.front(), 15, 4);
            if (announced < 2) return false;
            neededWords = size_t(announced) * 2;
        }
        if (data21.size() == neededWords) break; // Ignore RF tail after frame.
    }
    if (data21.empty()) return false;
    string h = data21.front();
    if (bitsToInt(h, 1, 4) != 0) return false;
    unsigned declared = bitsToInt(h, 15, 4);
    if (declared < 2) return false;
    if (data21.size() < size_t(declared) * 2) full = false;
    // Do not silently claim the full message was decoded if BCH truncated it.
    msg = Message{};
    msg.burst = b;
    msg.declaredPairs = declared;
    msg.fillPairs = fillCount;
    msg.correctedBlocks = corrected;
    msg.completeBch = full;
    msg.block = bitsToInt(h, 5, 4);
    msg.frame = bitsToInt(h, 9, 6);
    const bool acquisition = h[0] == '1';
    msg.group = acquisition ? "A" : to_string(bitsToInt(h, 19, 2));
    if (acquisition) {
        msg.unknown1 = bitsToInt(h, 19, 1);
        msg.secondary = bitsToInt(h, 20, 1);
    }
    if (!full) return true; // Metadata is valid; content is incomplete.
    data21.resize(size_t(declared) * 2);
    data21.erase(data21.begin()); // Remove the first 21-bit IMS header.
    if (acquisition) {
        if (data21.size() < 2) return true;
        msg.acquisitionCounter = bitsToInt(data21[0], 0, 12);
        size_t n = min<size_t>(4, data21.size());
        data21.erase(data21.begin(), data21.begin() + n);
    }
    // Up to two all-one trailer blocks.
    for (int n = 0; n < 2 && !data21.empty(); ++n) {
        if (data21.back() != string(21, '1')) break;
        data21.pop_back(); ++msg.trailers;
    }
    if (data21.empty()) return true; // Valid IMS with no pager body.
    string rest;
    for (const auto& blk : data21) rest += blk.substr(1); // Remove each odd bit.
    if (rest.size() <= 43) return true;
    msg.ric = bitsToInt(rest, 0, 22, true);
    msg.format = bitsToInt(rest, 22, 5);
    msg.sequence = bitsToInt(rest, 27, 6);
    if (bitsToInt(rest, 33, 4) != 0) return true;
    const string data = rest.substr(43);
    msg.payloadHex = hexBits(data);
    msg.bodyValid = true;
    if (msg.format == 5 && data.size() >= 5) {
        const auto check = pagerChecksum(data21);
        msg.checksumValid = check.first;
        msg.checksum10 = check.second;
        string content = data.substr(5);
        if (data[4] == '1') {
            if (content.size() < 4) return true;
            unsigned fieldBits = bitsToInt(content, 0, 4);
            if (fieldBits == 0 || content.size() < 4 + 2 * fieldBits) return true;
            msg.part = bitsToInt(content, 4, fieldBits);
            msg.lastPart = bitsToInt(content, 4 + fieldBits, fieldBits);
            content.erase(0, 4 + 2 * fieldBits);
        }
        if (content.size() < 8 || content[0] != '0') return true;
        msg.checksum7 = bitsToInt(content, 1, 7);
        content.erase(0, 8);
        for (size_t i = 0; i + 7 <= content.size(); i += 7) {
            unsigned ch = bitsToInt(content, i, 7);
            if (ch == 3) break; // ETX terminator.
            if (ch < 32 || ch == 127) msg.text += "[" + to_string(ch) + "]";
            else msg.text += char(ch);
        }
        msg.kind = "MSG";
    } else if (msg.format == 3 && data.size() >= 5) {
        for (size_t i = 1; i + 4 <= data.size(); i += 4) {
            static const char hex[] = "0123456789abcdef";
            msg.bcd += hex[bitsToInt(data, i, 4)];
        }
        msg.kind = "MS3";
    }
    return true;
}

// Reassemble multipart pager text when valid parts share the same RIC and seq.
// The 60-second timeout prevents unrelated broadcasts from being joined.
struct PagerAssembly {
    vector<string> parts;
    vector<bool> present;
    double lastTimeMs = 0;
};
map<pair<unsigned, unsigned>, PagerAssembly> pendingPages;

void reassemblePager(Message& m) {
    if (m.kind != "MSG" || !m.completeBch || !m.bodyValid ||
        !m.checksumValid || m.lastPart > 2 || m.part > m.lastPart) return;
    if (m.lastPart == 0) {
        m.messageComplete = true;
        m.assembledText = m.text;
        return;
    }
    for (auto it = pendingPages.begin(); it != pendingPages.end();) {
        if (m.burst.timeMs - it->second.lastTimeMs > 60000)
            it = pendingPages.erase(it);
        else ++it;
    }
    auto& assembly = pendingPages[{m.ric, m.sequence}];
    const size_t count = size_t(m.lastPart) + 1;
    if (assembly.parts.size() != count) {
        assembly.parts.assign(count, "");
        assembly.present.assign(count, false);
    }
    assembly.parts[m.part] = m.text;
    assembly.present[m.part] = true;
    assembly.lastTimeMs = m.burst.timeMs;
    if (all_of(assembly.present.begin(), assembly.present.end(),
               [](bool value) { return value; })) {
        m.messageComplete = true;
        for (const string& part : assembly.parts) m.assembledText += part;
        pendingPages.erase({m.ric, m.sequence});
    }
}

// Write every recovered field as JSON Lines for easy ingestion into C++/MATLAB.
void writeMessage(ostream& out, const Message& m) {
    out << setprecision(numeric_limits<double>::max_digits10)
        << "{\"kind\":" << jsonEscape(m.kind)
        << ",\"time_ms\":" << m.burst.timeMs
        << ",\"frequency_hz\":" << m.burst.frequencyHz
        << ",\"snr_db\":" << m.burst.snrDb
        << ",\"confidence_percent\":" << m.burst.confidence
        << ",\"amplitude\":" << m.burst.amplitude
        << ",\"demod_id\":" << jsonEscape(m.burst.id)
        << ",\"superframe_block\":" << m.block
        << ",\"frame\":" << m.frame
        << ",\"group\":" << jsonEscape(m.group)
        << ",\"declared_bch_pairs\":" << m.declaredPairs
        << ",\"corrected_bch_blocks\":" << m.correctedBlocks
        << ",\"bch_complete\":" << (m.completeBch ? "true" : "false")
        << ",\"fill_pairs\":" << m.fillPairs
        << ",\"trailer_blocks\":" << m.trailers
        << ",\"body_valid\":" << (m.bodyValid ? "true" : "false")
        << ",\"ric\":" << m.ric
        << ",\"format\":" << m.format
        << ",\"sequence\":" << m.sequence
        << ",\"part\":" << m.part
        << ",\"last_part\":" << m.lastPart
        << ",\"checksum_ok\":" << (m.checksumValid ? "true" : "false")
        << ",\"checksum10\":" << m.checksum10
        << ",\"checksum7\":" << m.checksum7
        << ",\"acq_unknown1\":" << m.unknown1
        << ",\"acq_secondary\":" << m.secondary
        << ",\"acq_counter\":" << m.acquisitionCounter
        << ",\"text\":" << jsonEscape(m.text)
        << ",\"message_complete\":" << (m.messageComplete ? "true" : "false")
        << ",\"assembled_text\":" << jsonEscape(m.assembledText)
        << ",\"bcd\":" << jsonEscape(m.bcd)
        << ",\"payload_hex\":" << jsonEscape(m.payloadHex)
        << ",\"demod_bits\":" << jsonEscape(m.burst.bits)
        << "}\n";
}

