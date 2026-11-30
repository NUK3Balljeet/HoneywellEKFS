// External per-satellite frequency offsets. Never fit from an EKF innovation.
// This is application wiring into the existing DopplerObservation TX fields.
#pragma once
#include "NavigationTypes.h"
#include "csv.hpp"
#include <cmath>
#include <algorithm>
#include <filesystem>
#include <map>
#include <ostream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
namespace leo {
struct TransmitterCalibrationEntry {
    std::string norad_id,calibration_id;
    double nominal_hz=0,offset_hz=0,independent_residual_std_hz=0,from_utc_s=0,until_utc_s=0;
};
class TransmitterCalibration {
    std::vector<TransmitterCalibrationEntry> entries_;
    static void writeEntry(std::ostream& out,const TransmitterCalibrationEntry& e){
        csv::write(out,{e.norad_id,csv::number(e.nominal_hz),csv::number(e.offset_hz),csv::number(e.independent_residual_std_hz),csv::number(e.from_utc_s),csv::number(e.until_utc_s),e.calibration_id,"FIXED_EXTERNAL_OFFSET_EXACT_FOR_TEST"});
    }
public:
    std::size_t size()const{return entries_.size();}
    bool contains(const std::string& id,double carrier)const{
        return std::any_of(entries_.begin(),entries_.end(),[&](const auto& e){return e.norad_id==id&&std::abs(e.nominal_hz-carrier)<.001;});
    }
    static TransmitterCalibration fixedForTest(const std::vector<TransmitterCalibrationEntry>& entries){
        if(entries.empty())throw std::invalid_argument("Cannot freeze empty transmitter calibration");
        TransmitterCalibration result;result.entries_=entries;return result;
    }
    void save(const std::filesystem::path& path)const{
        if(std::filesystem::exists(path))throw std::invalid_argument("Refusing to overwrite transmitter calibration");
        std::ofstream out(path);if(!out)throw std::runtime_error("Cannot save transmitter calibration");
        csv::write(out,{"norad_id","nominal_frequency_hz","offset_hz","independent_residual_std_hz","valid_from_utc_unix_s","valid_until_utc_unix_s","calibration_id","offset_parameter_policy"});
        for(const auto& e:entries_)writeEntry(out,e);
        if(!out)throw std::runtime_error("Transmitter calibration write failed");
    }
    static TransmitterCalibration load(const std::filesystem::path& path,std::ostream& log){
        const auto rows=csv::read(path.string());if(rows.empty())throw std::invalid_argument("Empty transmitter calibration table");
        TransmitterCalibration table;
        for(const auto& row:rows){
            if(csv::get(row,"offset_parameter_policy")!="FIXED_EXTERNAL_OFFSET_EXACT_FOR_TEST")
                throw std::invalid_argument("TX offsets require explicit external/fixed-parameter test policy; diagnostic residuals cannot be loaded");
            auto number=[&](const char* name){size_t used=0;auto text=csv::get(row,name);double value=std::stod(text,&used);
                if(used!=text.size()||!std::isfinite(value))throw std::invalid_argument(std::string("Invalid TX ")+name);
                return value;};
            TransmitterCalibrationEntry e;e.norad_id=csv::get(row,"norad_id");e.calibration_id=csv::get(row,"calibration_id");
            e.nominal_hz=number("nominal_frequency_hz");e.offset_hz=number("offset_hz");
            e.independent_residual_std_hz=number("independent_residual_std_hz");
            e.from_utc_s=number("valid_from_utc_unix_s");e.until_utc_s=number("valid_until_utc_unix_s");
            if(e.norad_id.empty()||e.calibration_id.empty()||e.nominal_hz<=0||e.independent_residual_std_hz<0||e.from_utc_s<0||e.until_utc_s<=e.from_utc_s)
                throw std::invalid_argument("Invalid TX calibration identity/range/uncertainty");
            for(const auto& old:table.entries_)if(old.norad_id==e.norad_id&&std::abs(old.nominal_hz-e.nominal_hz)<.001)
                throw std::invalid_argument("Duplicate satellite/carrier in TX calibration table");
            table.entries_.push_back(e);
            log<<"tx_calibration "<<e.norad_id<<" carrier_hz="<<csv::number(e.nominal_hz)<<" offset_hz="<<csv::number(e.offset_hz)
                <<" independent_residual_std_hz="<<csv::number(e.independent_residual_std_hz)
                <<" valid_from="<<csv::number(e.from_utc_s)<<" valid_until="<<csv::number(e.until_utc_s)<<" id="<<e.calibration_id<<'\n';
        }
        log<<"tx_calibration_source="<<std::filesystem::absolute(path).string()<<'\n'
           <<"TX offsets are EXTERNALLY supplied and treated as exact fixed parameters FOR TEST.\n"
           <<"Independent residual variance is NOT uncertainty in a persistent fitted offset.\n"
           <<"No online fitting/subtraction of the current EKF residual; unknown/expired carriers are excluded.\n";
        return table;
    }
    // Append a NEW qualified satellite. Existing coefficients/validities never
    // change; the final table replays both earlier and later navigation exactly.
    void addFixedForTest(const TransmitterCalibrationEntry& e,const std::filesystem::path& path){
        if(entries_.size()>=128||contains(e.norad_id,e.nominal_hz))throw std::invalid_argument("Cannot replace an existing TX correction or exceed capacity");
        for(double v:{e.nominal_hz,e.offset_hz,e.independent_residual_std_hz,e.from_utc_s,e.until_utc_s})
            if(!std::isfinite(v))throw std::invalid_argument("Non-finite added TX correction");
        if(e.norad_id.empty()||e.calibration_id.empty()||e.nominal_hz<=0||e.independent_residual_std_hz<0||e.from_utc_s<0||e.until_utc_s<=e.from_utc_s)
            throw std::invalid_argument("Invalid added TX correction");
        std::ostringstream ignored;const auto disk=load(path,ignored);
        if(disk.entries_.size()!=entries_.size())throw std::runtime_error("TX table changed outside capture");
        for(std::size_t i=0;i<entries_.size();++i){const auto& a=entries_[i];const auto& b=disk.entries_[i];
            if(a.norad_id!=b.norad_id||a.calibration_id!=b.calibration_id||a.nominal_hz!=b.nominal_hz||a.offset_hz!=b.offset_hz||
               a.independent_residual_std_hz!=b.independent_residual_std_hz||a.from_utc_s!=b.from_utc_s||a.until_utc_s!=b.until_utc_s)
                throw std::runtime_error("TX table changed outside capture");}
        auto updated=entries_;updated.push_back(e); // Allocate before touching the evidence file.
        std::ofstream out(path,std::ios::app);if(!out)throw std::runtime_error("Cannot append TX correction");
        writeEntry(out,e);out.close();if(!out)throw std::runtime_error("TX correction append failed; navigation stopped");
        entries_=std::move(updated);
    }
    bool apply(DopplerObservation& o,std::string& status,std::string& source)const{
        if(o.transmitter_already_corrected)throw std::invalid_argument("Cannot apply TX table to an already-corrected observation");
        for(const auto& e:entries_)if(e.norad_id==o.satellite_id&&std::abs(e.nominal_hz-o.nominal_frequency_hz)<.001){
            if(!std::isfinite(o.utc_unix_s)||o.utc_unix_s<e.from_utc_s||o.utc_unix_s>e.until_utc_s){status="TX_CALIBRATION_EXPIRED_OR_NOT_YET_VALID";return false;}
            o.transmitter_offset_hz=e.offset_hz;o.transmitter_variance_hz2=e.independent_residual_std_hz*e.independent_residual_std_hz;
            status="EXTERNAL_FIXED_TX_OFFSET_FOR_TEST";source=e.calibration_id;return true;
        }
        status="NO_TX_CALIBRATION_FOR_SATELLITE_AND_CARRIER";return false;
    }
};
}
