// Single entry point. DSP, decoding, association, CSVs and statistics are C++.
// Python is invoked only after the numerical outputs have been written.
#include "iq_reader.hpp"
#include "csv.hpp"
#include "OrbitTime.h"
#include "sdr_utc.hpp"
#include <chrono>
#include <array>
#include <filesystem>
#include <iostream>
#include <set>
#include <thread>
#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#else
#include <sys/wait.h>
#include <unistd.h>
#include <fcntl.h>
#endif
using namespace std;
namespace fs=std::filesystem;

string json(const string& value) {
    string result="\"";
    for(unsigned char c:value) {
        if(c=='"'||c=='\\'){result+='\\';result+=char(c);}
        else if(c=='\n')result+="\\n";
        else if(c=='\r')result+="\\r";
        else if(c=='\t')result+="\\t";
        else if(c<32)throw runtime_error("Control character in setting.");
        else result+=char(c);
    }
    return result+'"';
}
string trim(string text) {
    auto first=text.find_first_not_of(" \r\n\t");if(first==string::npos)return "";
    return text.substr(first,text.find_last_not_of(" \r\n\t")-first+1);
}
double numeric(const string& text) {
    size_t used=0;double value=stod(text,&used);
    if(used!=text.size()||!isfinite(value))throw runtime_error("Invalid numeric setting: "+text);
    return value;
}
// Ask once before processing. Supplying these settings on the command line or
// in the INI also supports unattended runs; never guess missing navigation data.
void requestSetting(map<string,string>& settings,const string& key,const string& prompt) {
    if(settings.count(key)&&!trim(settings.at(key)).empty())return;
    cout<<prompt<<flush;
    string value;
    if(!getline(cin,value)||trim(value).empty())
        throw runtime_error("Missing "+key+". Enter a value or supply --"+key+" (use --no-orbits for IQ processing only).");
    settings[key]=trim(value);
}
string windowsArgument(const string& value) {
    string out="\"";size_t slashes=0;
    for(char c:value) {
        if(c=='\\'){++slashes;continue;}
        if(c=='"')out.append(slashes*2+1,'\\');else out.append(slashes,'\\');
        slashes=0;out+=c;
    }
    out.append(slashes*2,'\\');return out+'"';
}
// No command shell: file paths/settings are passed as literal arguments.
void run(const vector<string>& args,const fs::path& log) {
    cout<<"Running "<<fs::path(args.front()).filename().string()<<" ..."<<endl;
#ifdef _WIN32
    string command;
    for(const auto& arg:args){if(!command.empty())command+=' ';command+=windowsArgument(arg);}
    int n=MultiByteToWideChar(CP_UTF8,0,command.data(),static_cast<int>(command.size()),nullptr,0);
    wstring wide(n,L'\0');MultiByteToWideChar(CP_UTF8,0,command.data(),static_cast<int>(command.size()),wide.data(),n);
    SECURITY_ATTRIBUTES sa{sizeof(sa),nullptr,TRUE};
    HANDLE file=CreateFileW(log.wstring().c_str(),GENERIC_WRITE,FILE_SHARE_READ,&sa,CREATE_ALWAYS,FILE_ATTRIBUTE_NORMAL,nullptr);
    if(file==INVALID_HANDLE_VALUE)throw runtime_error("Cannot create process log.");
    STARTUPINFOW si{};si.cb=sizeof(si);si.dwFlags=STARTF_USESTDHANDLES;
    si.hStdOutput=file;si.hStdError=file;si.hStdInput=GetStdHandle(STD_INPUT_HANDLE);
    PROCESS_INFORMATION process{};
    if(!CreateProcessW(nullptr,wide.data(),nullptr,nullptr,TRUE,CREATE_NO_WINDOW,nullptr,nullptr,&si,&process)) {
        auto error=GetLastError();CloseHandle(file);
        throw runtime_error("Cannot launch "+args.front()+" (Windows error "+to_string(error)+").");
    }
    CloseHandle(process.hThread);
    auto began=chrono::steady_clock::now();
    while(WaitForSingleObject(process.hProcess,1000)==WAIT_TIMEOUT) {
        auto elapsed=chrono::duration_cast<chrono::seconds>(chrono::steady_clock::now()-began).count();
        if(elapsed && elapsed%30==0)cout<<"  "<<elapsed<<" seconds elapsed; log: "<<log.string()<<endl;
    }
    DWORD code=0;GetExitCodeProcess(process.hProcess,&code);CloseHandle(process.hProcess);CloseHandle(file);
    if(code)throw runtime_error("Stage failed with exit "+to_string(code)+". Inspect "+log.string());
#else
    pid_t pid=fork();if(pid<0)throw runtime_error("fork failed");
    if(pid==0) {
        int file=open(log.c_str(),O_CREAT|O_TRUNC|O_WRONLY,0644);if(file<0)_exit(126);
        dup2(file,1);dup2(file,2);close(file);vector<char*> argv;
        for(const auto& arg:args)argv.push_back(const_cast<char*>(arg.c_str()));argv.push_back(nullptr);
        execvp(argv[0],argv.data());_exit(127);
    }
    int status=0;if(waitpid(pid,&status,0)<0||!WIFEXITED(status)||WEXITSTATUS(status))throw runtime_error("Stage failed; inspect "+log.string());
#endif
}

double nominal(int channel) { return 1626000000.0+(2*channel-1)*(500000.0/24.0); }
string category(const csv::Row& row) {return csv::get(row,"quality_flag").find("REVIEW")!=string::npos?"REVIEW":"PASS";}

// Copy selected fields as original text: no filtering or numeric recalculation.
void writeCleanerReview(const fs::path& output,const vector<csv::Row>& packets) {
    const vector<string> columns={"kind","time_ms","frequency_hz","snr_db","satellite_id","spot_beam_id","position_type",
        "x_units_4km","y_units_4km","z_units_4km","ecef_x_km","ecef_y_km","ecef_z_km","geocentric_latitude_deg",
        "geodetic_latitude_deg","longitude_deg","wgs84_model_altitude_km","toolkit_approx_altitude_km","radius_km",
        "nominal_channel7_offset_hz","header_id_usable","review_status"};
    ofstream cleaner(output);if(!cleaner)throw runtime_error("Cannot create cleaned IRA CSV.");
    csv::write(cleaner,columns);
    for(const auto& packet:packets) {
        vector<string> fields;for(const auto& column:columns)fields.push_back(packet.at(column));
        csv::write(cleaner,fields);
    }
    cleaner.close();if(!cleaner)throw runtime_error("Cleaned IRA CSV write failed.");
}

void analyze(const fs::path& out,const map<string,string>& settings,uint64_t sample_count) {
    auto measurements=csv::read((out/"frequency/precise_frequency_estimates.csv").string());
    vector<csv::Row> utc_rows;map<string,csv::Row> phase_timing;map<string,string> decoded_ids;
    if(fs::exists(out/"frequency/frequency_measurements_utc.csv")){
        utc_rows=csv::read((out/"frequency/frequency_measurements_utc.csv").string());
        for(const auto& row:utc_rows)if(csv::get(row,"estimator_kind")=="phase_regression")
            if(!phase_timing.emplace(row.at("candidate_id"),row).second)throw runtime_error("Duplicate phase timing row");
    }
    const auto segments=csv::read((out/"frequency/candidate_segments.csv").string());
    const auto rejected=csv::read((out/"frequency/rejected_candidates.csv").string());
    auto packets=csv::read((out/"decoder/decoded_ira_review.csv").string());
    const double rate=numeric(settings.at("sample-rate"));
    const double gate=numeric(settings.at("channel-gate-hz"));
    const double match_time=numeric(settings.at("match-time-ms"))/1000;
    const double match_hz=numeric(settings.at("match-frequency-hz"));
    map<string,csv::Row> segment_by_id;
    for(const auto& row:segments)segment_by_id[csv::get(row,"candidate_id")]=row;
    vector<vector<size_t>> packet_choices(packets.size()), measurement_choices(measurements.size());
    for(size_t p=0;p<packets.size();++p)for(size_t m=0;m<measurements.size();++m) {
        if(abs(csv::numeric(packets[p],"time_s")-csv::numeric(measurements[m],"time_s"))<=match_time &&
           abs(csv::numeric(packets[p],"frequency_hz")-csv::numeric(measurements[m],"phase_frequency_hz"))<=match_hz) {
            packet_choices[p].push_back(m);measurement_choices[m].push_back(p);
        }
    }
    // Each accepted identification is a unique same-burst time/frequency match.
    // No identity propagation along a curve or across nominal carriers occurs.
    ofstream matches(out/"packet_frequency_matches.csv");
    csv::write(matches,{"demod_id","decoder_time_s","satellite_id","spot_beam_id","header_id_usable","candidate_id","match_status","decoder_minus_phase_hz"});
    for(size_t p=0;p<packets.size();++p) {
        const auto& packet=packets[p];string id,status="NO_PRECISE_MEASUREMENT",difference;
        if(packet_choices[p].size()>1)status="AMBIGUOUS_MULTIPLE_MEASUREMENTS";
        else if(packet_choices[p].size()==1) {
            size_t m=packet_choices[p][0];id=csv::get(measurements[m],"candidate_id");
            status=measurement_choices[m].size()==1?"UNIQUE_TIME_FREQUENCY_MATCH":"AMBIGUOUS_MULTIPLE_PACKETS";
            difference=csv::number(csv::numeric(packet,"frequency_hz")-csv::numeric(measurements[m],"phase_frequency_hz"));
            if(csv::get(packet,"header_id_usable")!="1")status+="|HEADER_REVIEW";
        }
        csv::write(matches,{csv::get(packet,"demod_id"),csv::get(packet,"time_s"),csv::get(packet,"satellite_id"),
            csv::get(packet,"spot_beam_id"),csv::get(packet,"header_id_usable"),id,status,difference});
    }
    vector<string> columns={"candidate_id","time_s","tone_first_sample","tone_stop_sample","quality_category","quality_flag",
        "fft_frequency_hz","phase_frequency_hz","fft_minus_phase_hz","estimator_difference_hz","snr_db","phase_rms_rad","observed_burst_duration_s",
        "candidate_channels","channel_assignment_status","channel_number","nominal_frequency_hz","frequency_offset_hz",
        "decoded_satellite_id","decoded_spot_beam_id","decode_match_status","decode_demod_id","decode_review_status","decoder_time_s","decoder_minus_phase_hz"};
    const auto timing_columns=sdrutc::auditColumns();columns.insert(columns.end(),timing_columns.begin(),timing_columns.end());
    vector<string> hypothesis_columns={"candidate_id","time_s","quality_category","quality_flag","channel_number","nominal_frequency_hz",
        "phase_frequency_hz","fft_frequency_hz","frequency_offset_hz","channel_assignment_status","decoded_satellite_id","decoded_spot_beam_id","decode_review_status"};
    ofstream frequencies(out/"frequency_measurements.csv"),hypotheses(out/"channel_offset_hypotheses.csv"),ira(out/"ira_channel7_measurements.csv");
    csv::write(frequencies,columns);csv::write(ira,columns);csv::write(hypotheses,hypothesis_columns);
    size_t passed=0,review=0,identified=0,ira_count=0;
    vector<double> ira_times;
    for(size_t m=0;m<measurements.size();++m) {
        auto& row=measurements[m];row["quality_category"]=category(row);
        if(phase_timing.count(row.at("candidate_id")))for(const auto& key:timing_columns)row[key]=csv::get(phase_timing.at(row.at("candidate_id")),key);
        row["fft_minus_phase_hz"]=csv::number(csv::numeric(row,"fft_frequency_hz")-csv::numeric(row,"phase_frequency_hz"));
        row["quality_category"]=="PASS"?++passed:++review;
        const auto& segment=segment_by_id.at(row.at("candidate_id"));
        row["tone_first_sample"]=csv::get(segment,"tone_first_sample");row["tone_stop_sample"]=csv::get(segment,"tone_stop_sample");
        row["observed_burst_duration_s"]=csv::number((csv::numeric(segment,"burst_stop_sample")-csv::numeric(segment,"burst_start_sample"))/rate);
        row["decode_match_status"]="NO_PACKET_MATCH";
        if(measurement_choices[m].size()>1)row["decode_match_status"]="AMBIGUOUS_MULTIPLE_PACKETS";
        else if(measurement_choices[m].size()==1) {
            size_t p=measurement_choices[m][0];const auto& packet=packets[p];
            if(packet_choices[p].size()==1) {
                row["decode_demod_id"]=csv::get(packet,"demod_id");row["decode_review_status"]=csv::get(packet,"review_status");
                row["decoder_time_s"]=csv::get(packet,"time_s");
                row["decoder_minus_phase_hz"]=csv::number(csv::numeric(packet,"frequency_hz")-csv::numeric(row,"phase_frequency_hz"));
                row["decode_match_status"]="UNIQUE_TIME_FREQUENCY_MATCH";
                if(csv::get(packet,"header_id_usable")=="1") {
                    row["decoded_satellite_id"]=csv::get(packet,"satellite_id");row["decoded_spot_beam_id"]=csv::get(packet,"spot_beam_id");++identified;
                } else row["decode_match_status"]+="|HEADER_REVIEW_NOT_ATTACHED";
            } else row["decode_match_status"]="AMBIGUOUS_MULTIPLE_MEASUREMENTS";
        }
        vector<int> choices;
        for(int channel:{3,4,7,10,11})if(abs(csv::numeric(row,"phase_frequency_hz")-nominal(channel))<=gate)choices.push_back(channel);
        row["candidate_channels"].clear();
        for(int channel:choices){if(!row["candidate_channels"].empty())row["candidate_channels"]+='|';row["candidate_channels"]+=to_string(channel);}
        row["channel_assignment_status"]=choices.empty()?"UNASSIGNED":choices.size()==1?"UNIQUE_WITHIN_EXPLORATORY_GATE":"AMBIGUOUS";
        if(choices.size()==1) {
            row["channel_number"]=to_string(choices[0]);row["nominal_frequency_hz"]=csv::number(nominal(choices[0]));
            row["frequency_offset_hz"]=csv::number(csv::numeric(row,"phase_frequency_hz")-nominal(choices[0]));
        }
        decoded_ids[row.at("candidate_id")]=csv::get(row,"decoded_satellite_id");
        csv::write(frequencies,columns,row);
        if(choices.size()==1&&choices[0]==7) {
            csv::write(ira,columns,row);
            if(row["quality_category"]=="PASS"){++ira_count;ira_times.push_back(csv::numeric(row,"time_s"));}
        }
        for(int channel:choices) {
            auto hypothesis=row;hypothesis["channel_number"]=to_string(channel);hypothesis["nominal_frequency_hz"]=csv::number(nominal(channel));
            hypothesis["frequency_offset_hz"]=csv::number(csv::numeric(row,"phase_frequency_hz")-nominal(channel));
            csv::write(hypotheses,hypothesis_columns,hypothesis);
        }
    }
    ofstream utc_output(out/"frequency_measurements_utc.csv");csv::write(utc_output,sdrutc::columns());
    for(auto row:utc_rows){row["satellite_id"]=decoded_ids[csv::get(row,"candidate_id")];csv::write(utc_output,sdrutc::columns(),row);}
    const double duration=sample_count/rate;
    vector<array<uint64_t,3>> activity(static_cast<size_t>(ceil(duration/10.0)));
    for(const auto& row:measurements) {
        size_t bin=min(activity.size()-1,static_cast<size_t>(csv::numeric(row,"time_s")/10));
        ++activity[bin][category(row)=="PASS"?0:1];
    }
    for(const auto& row:rejected) {
        size_t bin=min(activity.size()-1,static_cast<size_t>(csv::numeric(row,"trigger_time_s")/10));++activity[bin][2];
    }
    ofstream active(out/"detection_activity.csv");csv::write(active,{"time_s","pass_count","review_count","rejected_count"});
    for(size_t i=0;i<activity.size();++i)csv::write(active,{csv::number(i*10.0),to_string(activity[i][0]),to_string(activity[i][1]),to_string(activity[i][2])});
    sort(ira_times.begin(),ira_times.end());ofstream gaps(out/"ira_observation_gaps.csv");
    csv::write(gaps,{"previous_time_s","time_s","gap_s"});
    for(size_t i=1;i<ira_times.size();++i)csv::write(gaps,{csv::number(ira_times[i-1]),csv::number(ira_times[i]),csv::number(ira_times[i]-ira_times[i-1])});
    ofstream summary(out/"summary.txt");
    summary<<setprecision(17)<<"Complex IQ samples processed per stage: "<<sample_count<<"\nRecording duration at configured clock: "<<duration
        <<" s\nCoarse candidates: "<<segments.size()<<"\nPASS frequency measurements: "<<passed<<"\nReview frequency measurements: "<<review
        <<"\nRejected frequency candidates: "<<rejected.size()<<"\nPASS Channel 7 frequency hypotheses: "<<ira_count
        <<"\nDecoded IRA header candidates: "<<packets.size()<<"\nPrecise measurements with uniquely matched usable packet ID: "<<identified
        <<"\nRF values are uncalibrated received frequencies. No satellite identity is propagated along curves.\n"
        <<"Position labels use WGS-84 height: ground |height| <= 50 km; spacecraft 100..2000 km; otherwise undetermined.\n"
        <<"Output ID usability is a BCH/parity policy, not independently proven satellite identification.\n";
    for(const auto& name:{"decoded_ira_review.csv","decoded_ims_review.csv"})fs::copy_file(out/"decoder"/name,out/name);
    writeCleanerReview(out/"decoded_ira_cleaner_review.csv",packets);
    for(auto* stream:{&matches,&frequencies,&hypotheses,&ira,&active,&gaps,&summary}) {
        stream->flush();if(!*stream)throw runtime_error("Postprocessing output failed.");
    }
    cout<<"PASS: "<<passed<<"; review: "<<review<<"; decoded IRA: "<<packets.size()<<"; identified frequency points: "<<identified<<endl;
}

int main(int argc,char** argv) {
    try {
        map<string,string> settings={{"rf-min","1626000000"},{"rf-max","1626500000"},{"max-difference-hz","30"},
            {"channel-gate-hz","50000"},{"match-time-ms","10"},{"match-frequency-hz","2000"},
            {"acquisition-db","15"},{"decoder-threshold-db","16"},{"window-seconds","60"},{"python","python"}};
        bool no_plots=false,show4=false,no_orbits=false;
        for(int i=1;i<argc;++i) {
            string key=argv[i];
            if(key=="--help") {
                cout<<"Iridium C++ pipeline\n  --input FILE --format u8|s8|s16le|f32le --sample-rate HZ --center HZ --output FRESH_FOLDER\n"
                    <<"  [--settings FILE.ini] [--python PATH_TO_PYTHON] [--no-plots] [--show-channel4]\n"
                    <<"  [--rf-min HZ --rf-max HZ] [--max-seconds SECONDS] [--max-difference-hz 30]\n"
                    <<"  [--channel-gate-hz 50000 --match-time-ms 10 --match-frequency-hz 2000]\n"
                    <<"  [--acquisition-db 15 --decoder-threshold-db 16 --window-seconds 60]\n"
                    <<"  [--gain-db DB --start-utc YYYY-MM-DDTHH:MM:SSZ]\n"
                    <<"  [--utc-model CAPTURE.utc_model.json] (auto-detected beside IQ when present; provisional sample-based UTC)\n"
                    <<"  [--receiver-lat-deg LAT --receiver-lon-deg LON --receiver-height-m ELLIPSOIDAL_METERS]\n"
                    <<"Missing UTC/receiver settings are prompted before processing. Orbit prediction, IRA-seeded Channel 3 association and all plots run by default.\n"
                    <<"  [--no-orbits] skips orbit prediction and its prompts; --no-plots skips all graphs/animation.\n";return 0;
            }
            if(key=="--no-plots"){no_plots=true;continue;}if(key=="--show-channel4"){show4=true;continue;}
            if(key=="--no-orbits"){no_orbits=true;continue;}
            if(key.rfind("--",0)!=0||i+1>=argc)throw runtime_error("Invalid/missing command-line option.");
            string value=argv[++i];key=key.substr(2);
            if(key=="settings") {
                fs::path file=fs::absolute(value);ifstream in(file);if(!in)throw runtime_error("Cannot read settings file.");
                string line;
                while(getline(in,line)) {
                    line=trim(line);if(line.empty()||line[0]=='#')continue;
                    size_t equal=line.find('=');if(equal==string::npos)throw runtime_error("Settings line needs key=value.");
                    string name=trim(line.substr(0,equal)),entry=trim(line.substr(equal+1));
                    if((name=="input"||name=="output"||name=="utc-model")&&fs::path(entry).is_relative())entry=(file.parent_path()/entry).lexically_normal().string();
                    settings[name]=entry;
                }
            } else settings[key]=value;
        }
        const set<string> allowed={"input","format","sample-rate","center","output","rf-min","rf-max","max-difference-hz","channel-gate-hz",
            "match-time-ms","match-frequency-hz","acquisition-db","decoder-threshold-db","window-seconds","python","max-seconds","gain-db","start-utc",
            "receiver-lat-deg","receiver-lon-deg","receiver-height-m","utc-model"};
        for(const auto& pair:settings)if(!allowed.count(pair.first))throw runtime_error("Unknown setting: "+pair.first);
        for(const string key:{"input","format","sample-rate","center","output"})if(!settings.count(key)||settings[key].empty())throw runtime_error("Required setting: "+key);
        const double rate=numeric(settings.at("sample-rate")),center=numeric(settings.at("center"));
        if(rate<100000||rate>50000000||center<=0)throw runtime_error("Sample rate must be 100 kS/s..50 MS/s and center positive.");
        double low=numeric(settings.at("rf-min")),high=numeric(settings.at("rf-max"));
        if(low>=high)throw runtime_error("rf-min must be less than rf-max.");
        for(const string key:{"max-difference-hz","channel-gate-hz","match-time-ms","match-frequency-hz","window-seconds"})
            if(numeric(settings.at(key))<=0)throw runtime_error(key+" must be positive.");
        if(settings.count("max-seconds")&&numeric(settings.at("max-seconds"))<=0)throw runtime_error("max-seconds must be positive.");
        fs::path input=fs::absolute(settings.at("input")),out=fs::absolute(settings.at("output"));
        optional<sdrutc::Model> capture_timing;
        const auto automatic_model=input.parent_path()/(input.stem().string()+".utc_model.json");
        if(!settings.count("utc-model")&&fs::exists(automatic_model))settings["utc-model"]=automatic_model.string();
        if(settings.count("utc-model")){
            capture_timing=sdrutc::load(settings.at("utc-model"),rate,input.stem().string());
            const auto start_view=sdrutc::orbitSeconds(capture_timing->anchor_ns);
            if(settings.count("start-utc")&&abs(leo::orbits::parseUtc(settings.at("start-utc"))-start_view)>1e-6)
                throw runtime_error("User start-utc conflicts with capture UTC model");
            settings["start-utc"]=sdrutc::iso(capture_timing->anchor_ns);
        }
        iq::Reader reader(input,settings.at("format"));uint64_t count=reader.samples;
        if(settings.count("max-seconds"))count=min(count,static_cast<uint64_t>(numeric(settings.at("max-seconds"))*rate));
        if(count==0)throw runtime_error("Recording selection contains zero complete samples.");
        const double actual_low=max(low,center-rate/2+rate/4096),actual_high=min(high,center+rate/2-rate/4096);
        if(actual_low>=actual_high)throw runtime_error("Recording does not overlap requested RF band; check center and sample rate.");
        if(actual_low!=low||actual_high!=high)cout<<"Requested band extends outside the recording; processing the captured overlap only.\n";
        if(fs::exists(out))throw runtime_error("Output folder already exists. Choose a fresh folder.");
        fs::path bin=fs::absolute(argv[0]).parent_path();
        fs::path package=bin.parent_path();
#ifdef _WIN32
        const string extension=".exe";
#else
        const string extension="";
#endif
        for(const string executable:{"frequency_measurements","iridium_decoder"})
            if(!fs::exists(bin/(executable+extension)))throw runtime_error("Missing executable; run build.ps1 first.");
        const fs::path orbit_home=package/"LEO_INS_EKF/satellite_orbits";
        if(!no_orbits) {
            if(!fs::exists(bin/("orbit_pipeline"+extension)))throw runtime_error("Missing orbit_pipeline executable; run build.ps1 first.");
            if(!fs::exists(bin/("channel3_pipeline"+extension)))throw runtime_error("Missing channel3_pipeline executable; run build.ps1 first.");
            if(!fs::is_directory(orbit_home/"tle_data"))throw runtime_error("Missing orbital reference folder: "+(orbit_home/"tle_data").string());
            if(count/rate>86400)throw runtime_error("Orbit stage supports recordings up to 86400 seconds; use --no-orbits for a longer IQ-only run.");
            cout<<"Orbit prediction needs recording-start UTC (first IQ sample) and the receiver's WGS-84 location.\n";
            requestSetting(settings,"start-utc","Recording start UTC (YYYY-MM-DDTHH:MM:SS[.fraction]Z): ");
            (void)leo::orbits::parseUtc(settings.at("start-utc")); // Reuse the orbit stage's strict UTC validation.
            requestSetting(settings,"receiver-lat-deg","Receiver latitude (degrees, north positive): ");
            requestSetting(settings,"receiver-lon-deg","Receiver longitude (degrees, east positive): ");
            requestSetting(settings,"receiver-height-m","Receiver ellipsoidal height (meters, not mean sea level): ");
            if(abs(numeric(settings.at("receiver-lat-deg")))>90||abs(numeric(settings.at("receiver-lon-deg")))>180)
                throw runtime_error("Receiver latitude must be -90..90 and longitude -180..180 degrees.");
            (void)numeric(settings.at("receiver-height-m"));
            cout<<"Using newest dated file in "<<(orbit_home/"tle_data").string()
                <<". UTC is user supplied; Earth orientation is approximate; no automatic time fitting.\n";
        }
        if(!no_plots) {
            vector<fs::path> scripts={package/"plots/plot_results.py"};
            if(!no_orbits) {
                scripts.insert(scripts.end(),{orbit_home/"plot_orbits.py",orbit_home/"animate_orbits.py",orbit_home/"plot_channel3.py",
                    orbit_home/"visualization/globe_template.html",orbit_home/"visualization/ne_110m_coastline.geojson"});
            }
            for(const auto& file:scripts)if(!fs::is_regular_file(file))throw runtime_error("Missing plotting resource: "+file.string());
        }
        fs::create_directories(out);fs::create_directories(out/"logs");
        settings["input"]=input.string();settings["output"]=out.string();
        ofstream manifest(out/"run_settings.json");manifest<<"{\n";
        for(const auto& [key,value]:settings)manifest<<"  "<<json(key)<<": "<<json(value)<<",\n";
        manifest<<"  \"samples_processed\": "<<count<<",\n  \"duration_s\": "<<csv::number(count/rate)
            <<",\n  \"captured_rf_min_hz\": "<<csv::number(center-rate/2)<<",\n  \"captured_rf_max_hz\": "<<csv::number(center+rate/2)
            <<",\n  \"processed_rf_min_hz\": "<<csv::number(actual_low)<<",\n  \"processed_rf_max_hz\": "<<csv::number(actual_high)
            <<",\n  \"show_channel4\": "<<(show4?"true":"false")<<",\n  \"orbits_requested\": "<<(no_orbits?"false":"true")
            <<",\n  \"utc_status\": "<<json(capture_timing?"capture_software_anchor_provisional":"user_supplied_unverified_or_absent")<<",\n  \"complete\": false\n}\n";
        manifest.close();if(!manifest)throw runtime_error("Cannot save settings.");
        vector<string> common={"--input",input.string(),"--format",settings.at("format"),"--sample-rate",settings.at("sample-rate"),"--center",settings.at("center")};
        if(settings.count("max-seconds")){common.push_back("--max-seconds");common.push_back(settings.at("max-seconds"));}
        vector<string> frequency={(bin/("frequency_measurements"+extension)).string()};frequency.insert(frequency.end(),common.begin(),common.end());
        if(settings.count("utc-model"))frequency.insert(frequency.end(),{"--utc-model",settings.at("utc-model")});
        frequency.insert(frequency.end(),{"--out",(out/"frequency").string(),"--rf-min",csv::number(actual_low),"--rf-max",csv::number(actual_high),
            "--max-difference-hz",settings.at("max-difference-hz"),"--acquisition-db",settings.at("acquisition-db")});
        run(frequency,out/"logs/frequency.log");
        vector<string> decoder={(bin/("iridium_decoder"+extension)).string()};decoder.insert(decoder.end(),common.begin(),common.end());
        decoder.insert(decoder.end(),{"--out",(out/"decoder").string(),"--threshold-db",settings.at("decoder-threshold-db")});
        run(decoder,out/"logs/decoder.log");
        analyze(out,settings,count);
        if(!no_plots)run({settings.at("python"),(package/"plots/plot_results.py").string(),"--directory",out.string()},out/"logs/plots.log");
        // Connect the existing stages unchanged. The orbit CLI owns dated-file
        // selection, SGP4, ECEF conversion, ID association and Doppler prediction.
        if(!no_orbits) {
            run({(bin/("orbit_pipeline"+extension)).string(),"--tle-dir",(orbit_home/"tle_data").string(),
                "--decoded-csv",(out/"decoded_ira_review.csv").string(),
                "--frequency-csv",(out/"ira_channel7_measurements.csv").string(),
                "--utc-start",settings.at("start-utc"),"--receiver-lat-deg",settings.at("receiver-lat-deg"),
                "--receiver-lon-deg",settings.at("receiver-lon-deg"),"--receiver-height-m",settings.at("receiver-height-m"),
                "--duration-s",csv::number(count/rate),"--step-s","1","--approx-eop","--output",(out/"orbits").string()},out/"logs/orbits.log");
            run({(bin/("channel3_pipeline"+extension)).string(),"--recording-folder",out.string(),
                "--orbit-folder",(out/"orbits").string(),"--sample-rate",settings.at("sample-rate"),"--output",(out/"channel3").string()},out/"logs/channel3.log");
            if(!no_plots) {
                run({settings.at("python"),(orbit_home/"plot_orbits.py").string(),(out/"orbits").string()},out/"logs/orbit_plots.log");
                run({settings.at("python"),(orbit_home/"animate_orbits.py").string(),(out/"orbits").string()},out/"logs/orbit_animation.log");
                run({settings.at("python"),(orbit_home/"plot_channel3.py").string(),(out/"channel3").string()},out/"logs/channel3_plots.log");
            }
            cout<<"Orbit results: "<<(out/"orbits").string()<<endl;
            cout<<"IRA-seeded Channel 3 Doppler candidates: "<<(out/"channel3/channel3_doppler_observations.csv").string()<<endl;
            if(!no_plots)cout<<"3D animation: "<<(out/"orbits/plots/globe_animation.html").string()<<endl;
        }
        ifstream saved(out/"run_settings.json");string content((istreambuf_iterator<char>(saved)),istreambuf_iterator<char>());saved.close();
        auto complete_position=content.find("\"complete\": false");
        if(complete_position==string::npos)throw runtime_error("Missing completion field in settings.");
        content.replace(complete_position,string("\"complete\": false").size(),"\"complete\": true");
        ofstream finished(out/"run_settings.json");finished<<content;finished.close();
        if(!finished)throw runtime_error("Cannot finalize run settings.");
        // An explicit completion marker prevents partial output being mistaken for success.
        ofstream complete(out/"COMPLETE.txt");complete<<"All requested C++ stages completed successfully. Graphs "<<(no_plots?"were not requested.":"generated successfully.")<<"\n";
        complete.close();if(!complete)throw runtime_error("Completion marker write failed.");
        cout<<"Results: "<<out.string()<<endl;return 0;
    } catch(const exception& error) {cerr<<"Pipeline error: "<<error.what()<<'\n';return 1;}
}
