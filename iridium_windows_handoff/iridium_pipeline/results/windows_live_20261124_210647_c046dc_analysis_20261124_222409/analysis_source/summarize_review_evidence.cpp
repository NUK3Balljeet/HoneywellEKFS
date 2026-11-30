// Cross-check already-generated C++ review outputs. No production/config edits.
#include "csv.hpp"
#include <algorithm>
#include <cmath>
#include <filesystem>
#include <iostream>
#include <numeric>
using namespace std;
double median(vector<double> v){if(v.empty())return NAN;sort(v.begin(),v.end());return v.size()%2?v[v.size()/2]:(v[v.size()/2-1]+v[v.size()/2])/2;}
int main(int argc,char** argv){try{
    if(argc!=4)throw runtime_error("summarize_review_evidence ANALYSIS RECORDING NEW_CSV");
    const filesystem::path analysis=argv[1],recording=argv[2],output=argv[3];
    if(filesystem::exists(output))throw runtime_error("Refusing to overwrite summary");
    ofstream out(output);csv::write(out,{"metric","value","units"});
    auto metric=[&](const string& k,double v,const string& u){csv::write(out,{k,csv::number(v),u});cout<<k<<'='<<v<<' '<<u<<'\n';};
    const auto consistency=csv::read((analysis/"ira_channel3_frequency_consistency.csv").string());
    vector<double> signed_diff,absolute;
    for(const auto& r:consistency)if(!csv::get(r,"channel3_minus_scaled_ira_hz").empty()){
        const double d=stod(r.at("channel3_minus_scaled_ira_hz"));signed_diff.push_back(d);absolute.push_back(abs(d));
    }
    metric("IRA_C3_nearby_pairs",absolute.size(),"pairs with reception separation <=2 seconds");
    if(!absolute.empty()){
        metric("IRA_C3_median_absolute_offset_difference_hz",median(absolute),"Hz; decoder frequency not independent calibration");
        metric("IRA_C3_maximum_absolute_offset_difference_hz",*max_element(absolute.begin(),absolute.end()),"Hz");
    }
    const auto cadence=csv::read((analysis/"ira_repeat_interval_diagnostics.csv").string());
    vector<double> sample_errors,host_errors;double nominal=0,sample_error=0,host_error=0;
    for(const auto& r:cadence)if(csv::get(r,"diagnostic_interval_match")=="consistent_cycle_hypothesis"){
        const double a=stod(r.at("sample_minus_nominal_s")),b=stod(r.at("host_minus_nominal_s"));
        sample_errors.push_back(a);host_errors.push_back(b);sample_error+=a;host_error+=b;nominal+=stod(r.at("nominal_cycles_s"));
    }
    metric("cadence_usable_repeat_pairs",sample_errors.size(),"pairs under nearest-cycle hypothesis");
    if(!sample_errors.empty()){
        metric("cadence_sample_minus_nominal_median_ms",median(sample_errors)*1000,"ms");
        metric("cadence_host_minus_nominal_median_ms",median(host_errors)*1000,"ms");
        metric("cadence_sample_interval_fractional_discrepancy_ppm",sample_error/nominal*1e6,"ppm; diagnostic, not calibrated physical rate");
        metric("cadence_host_interval_fractional_discrepancy_ppm",host_error/nominal*1e6,"ppm; callback jitter and propagation are included");
    }
    const auto profile=csv::read((recording/"processing_profile.csv").string());
    double worker=0,maximum_lag=0;size_t normal=0;
    for(const auto& r:profile)if(csv::get(r,"outcome")=="OK"){
        worker+=stod(r.at("worker_elapsed_s"));maximum_lag=max(maximum_lag,stod(r.at("completion_lag_s")));++normal;
    }
    metric("successful_processing_blocks",normal,"blocks");
    metric("successful_blocks_worker_mean_ms",worker/normal*1000,"elapsed ms; no failing block");
    metric("successful_blocks_maximum_completion_lag_s",maximum_lag,"s; excludes terminal failing block");
    const auto d=csv::read((analysis/"measurement_diagnostics.csv").string());
    map<string,pair<double,double>> spans;
    for(const auto& r:d)if(csv::get(r,"recorded_accepted")=="1"){
        const double t=stod(r.at("time_s"));auto [it,inserted]=spans.emplace(r.at("norad_id"),pair<double,double>{t,t});
        if(!inserted){it->second.first=min(it->second.first,t);it->second.second=max(it->second.second,t);}
    }
    if(spans.size()==2){auto it=spans.begin();const auto a=it++->second,b=it->second;
        metric("accepted_satellite_arc_overlap_s",max(0.0,min(a.second,b.second)-max(a.first,b.first)),"s; arc ranges, not simultaneous packets");
    }
    return 0;
}catch(const exception& e){cerr<<e.what()<<'\n';return 1;}}
