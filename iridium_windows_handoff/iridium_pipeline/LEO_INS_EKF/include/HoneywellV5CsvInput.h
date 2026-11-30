// Streaming V5 CSV adapter. Recorded axes are navigation body axes for the
// selected first-draft profile. Supplies raw specific force (NOT linx/y/z).
#pragma once
#include "NavigationTypes.h"
#include "ArduinoClock.h"
#include <istream>
#include <map>
namespace leo {
struct HoneywellV5CsvOptions {
    std::optional<double> relative_altitude_zero_ellipsoidal_m;
};
class HoneywellV5CsvInput {
public:
    HoneywellV5CsvInput(std::istream& input,HoneywellV5CsvOptions options={});
    bool getNextInputFrame(NavigationInputFrame& frame);
    const ArduinoMicrosecondClock& clock() const {return clock_;}
    std::size_t rows() const {return rows_;}
    std::size_t barometerUpdates() const {return barometer_updates_;}
    std::size_t freshBarometerRowsWithoutDatum() const {return missing_datum_;}
private:
    std::istream& input_;
    HoneywellV5CsvOptions options_;
    std::map<std::string,std::size_t> columns_;
    std::size_t width_=0,rows_=0,barometer_updates_=0,missing_datum_=0;
    ArduinoMicrosecondClock clock_;
};
}
