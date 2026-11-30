#include "HoneywellV5CsvInput.h"
#include "EarthModel.h"
#include "csv.hpp"
#include <charconv>
#include <cmath>
#include <stdexcept>
using namespace std;
namespace leo {
namespace {
uint64_t unsignedInteger(const string& text,uint64_t maximum) {
    uint64_t value=0;const auto parsed=from_chars(text.data(),text.data()+text.size(),value);
    if(parsed.ec!=errc{}||parsed.ptr!=text.data()+text.size()||value>maximum)
        throw invalid_argument("Invalid V5 integer timestamp/sequence/flag");
    return value;
}
}
HoneywellV5CsvInput::HoneywellV5CsvInput(istream& input,HoneywellV5CsvOptions options)
    :input_(input),options_(options) {
    string line;if(!getline(input_,line))throw invalid_argument("Missing V5 CSV header");
    const auto names=csv::split(line);width_=names.size();
    for(size_t i=0;i<names.size();++i)if(!columns_.emplace(names[i],i).second)
        throw invalid_argument("Duplicate V5 CSV column");
    for(const string name:{"seq","t_us","ax","ay","az","gx","gy","gz","baro_new","relative_alt_m"})
        if(!columns_.count(name))throw invalid_argument("Missing V5 column: "+name);
    if(options_.relative_altitude_zero_ellipsoidal_m&&!isfinite(*options_.relative_altitude_zero_ellipsoidal_m))
        throw invalid_argument("Invalid explicit relative-altitude datum");
}
bool HoneywellV5CsvInput::getNextInputFrame(NavigationInputFrame& frame) {
    string line;
    while(getline(input_,line)) {
        if(line.empty())continue;
        const auto values=csv::split(line);if(values.size()!=width_)throw invalid_argument("V5 CSV row width mismatch");
        auto field=[&](const string& name)->const string& {return values.at(columns_.at(name));};
        auto number=[&](const string& name){size_t end=0;double v=stod(field(name),&end);
            if(end!=field(name).size()||!isfinite(v))throw invalid_argument("Invalid V5 number: "+name);
            return v;};
        const auto seq=unsignedInteger(field("seq"),UINT64_MAX);
        const auto ticks=static_cast<uint32_t>(unsignedInteger(field("t_us"),UINT32_MAX));
        const bool fresh=unsignedInteger(field("baro_new"),1)==1;
        NavigationInputFrame next;
        ImuMeasurement imu;imu.valid=true;
        imu.specific_force_body_m_s2={number("ax"),number("ay"),number("az")};
        // This is the ONLY degrees/s -> radians/s conversion. Bias subtraction
        // happens later using the evolving nominal state inside NavigationEKF.
        imu.angular_velocity_body_rad_s=Vector3(number("gx"),number("gy"),number("gz"))*(earth::Pi/180);
        const double relative_altitude=fresh?number("relative_alt_m"):0;
        const double time=clock_.push(seq,ticks);
        next.time.monotonic_s=time;next.time.monotonic_valid=true;imu.time_s=time;next.imu=imu;
        // Do not reinterpret PC receipt times as synchronized radio UTC.
        if(fresh) {
            if(options_.relative_altitude_zero_ellipsoidal_m) {
                BarometerMeasurement baro;baro.time_s=time;baro.valid=true;
                baro.altitude_m=relative_altitude+*options_.relative_altitude_zero_ellipsoidal_m;
                if(!isfinite(baro.altitude_m))throw invalid_argument("V5 altitude conversion overflow");
                baro.datum=AltitudeDatum::Wgs84Ellipsoidal;next.barometer=baro;++barometer_updates_;
            } else ++missing_datum_;
        }
        ++rows_;frame=move(next);return true;
    }
    if(input_.bad())throw runtime_error("V5 CSV read failed");
    return false;
}
}
