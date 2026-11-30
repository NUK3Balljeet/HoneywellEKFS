// Read-only analysis of frozen live CSV snapshots, never the growing originals.
#include "csv.hpp"
#include "small_json.hpp"
#include <algorithm>
#include <array>
#include <ctime>
#include <filesystem>
#include <iostream>
#include <set>
using namespace std;
struct Event {double available,time;bool ira;string decoded,norad,status,match;};
struct Edge {double t;string id;int delta;};
int main(int argc,char** argv){try{
    if(argc!=2)throw runtime_error("audit_live_reception_snapshot SNAPSHOT_FOLDER");
    filesystem::path root=argv[1];
    if(filesystem::exists(root/"recent_intervals.csv"))throw runtime_error("Use a new snapshot folder");
    const auto live=csv::read((root/"live_status.csv").string());
    const double cutoff=csv::numeric(live.back(),"received_time_s");
    const auto model=smalljson::read((root/"capture.utc_model.json").string());
    const long double epoch=stold(model.find("sample_zero_utc_estimate_ns")->text)/1e9L;
    auto clock=[&](double t){time_t seconds=static_cast<time_t>(epoch+t-21600);char s[40];strftime(s,sizeof(s),"%Y-%m-%d %H:%M:%S CST",gmtime(&seconds));return string(s);};
    const auto packets=csv::read((root/"decoded_ira_review.csv").string());
    map<string,bool> usable;for(const auto& r:packets)usable[csv::get(r,"demod_id")]=csv::get(r,"header_id_usable")=="1";
    vector<Event> events;
    for(const auto& r:csv::read((root/"ira_seed_events.csv").string())){
        if(!usable[csv::get(r,"demod_id")])continue;
        double a=csv::numeric(r,"available_s");if(a>cutoff)continue;
        events.push_back({a,csv::numeric(r,"time_s"),true,csv::get(r,"decoded_satellite_id"),csv::get(r,"nearest_norad_id"),csv::get(r,"norad_status"),csv::get(r,"position_match_status")});
    }
    const auto decisions=csv::read((root/"channel3_measurements.csv").string());map<string,csv::Row> by_candidate;
    for(const auto& r:decisions)by_candidate[csv::get(r,"candidate_id")]=r;
    for(const auto& r:csv::read((root/"channel3_doppler_observations.csv").string())){
        auto f=by_candidate.find(csv::get(r,"candidate_id"));if(f==by_candidate.end())continue;
        const auto& d=f->second;double a=csv::numeric(d,"available_s");if(a>cutoff)continue;
        events.push_back({a,csv::numeric(r,"time_s"),false,csv::get(d,"decoded_satellite_id"),csv::get(r,"norad_id"),"confirmed",""});
    }
    stable_sort(events.begin(),events.end(),[](const auto& a,const auto& b){if(a.available!=b.available)return a.available<b.available;return a.ira&&!b.ira;});
    array<vector<Edge>,3> edges;map<string,string> mapping;map<string,double> confirmed;
    struct Stats {double first=0,last=0;size_t ira=0,c3=0;};map<string,Stats> stats;
    for(auto e:events){
        if(e.ira){bool self=e.status=="confirmed"&&e.match=="eligible_position_match";
            if(self){mapping[e.decoded]=e.norad;if(!confirmed.count(e.norad))confirmed[e.norad]=e.available;}
            if(e.status=="conflict")mapping.erase(e.decoded);
            e.norad=(mapping.count(e.decoded)&&(self||e.time>=confirmed.at(mapping.at(e.decoded))))?mapping.at(e.decoded):"";
        }else if(!mapping.count(e.decoded)||mapping.at(e.decoded)!=e.norad)throw runtime_error("Causal C3 identity mismatch");
        if(!e.norad.empty()){auto& s=stats[e.norad];if(s.ira+s.c3==0)s.first=e.time;else s.first=min(s.first,e.time);s.last=max(s.last,e.time);if(e.ira)++s.ira;else ++s.c3;}
        double expiry=min(cutoff,e.time+30);if(expiry<=e.available)continue;
        for(size_t k=0;k<3;++k){if(k>0&&e.norad.empty())continue;if(k==2&&e.ira)continue;
            const string id=k==0?e.decoded:e.norad;edges[k].push_back({e.available,id,1});edges[k].push_back({expiry,id,-1});}
    }
    ofstream out(root/"recent_intervals.csv"),summary(root/"summary.txt"),sat(root/"received_satellites.csv");
    csv::write(out,{"source","start_s","end_s_exclusive","start_CST","end_CST_exclusive","count","identities"});
    const array<string,3> names={"usable_decoded_ID_IRA_or_C3","confirmed_NORAD_IRA_or_C3","confirmed_NORAD_C3"};
    summary<<"Snapshot cutoff "<<clock(cutoff)<<" relative_s="<<csv::number(cutoff)<<"\n30-second recent-reception convention; not continuous RF. Original UTC model unverified.\n";
    for(size_t k=0;k<3;++k){auto& v=edges[k];sort(v.begin(),v.end(),[](auto a,auto b){return a.t<b.t;});map<string,int> active;size_t maximum=0,triples=0;
        for(size_t i=0;i<v.size();){double t=v[i].t;while(i<v.size()&&v[i].t==t){active[v[i].id]+=v[i].delta;if(active[v[i].id]==0)active.erase(v[i].id);++i;}
            if(i==v.size())break;
            maximum=max(maximum,active.size());if(active.size()<2)continue;
            string ids;for(const auto& p:active){if(!ids.empty())ids+=';';ids+=p.first;}
            csv::write(out,{names[k],csv::number(t),csv::number(v[i].t),clock(t),clock(v[i].t),to_string(active.size()),ids});if(active.size()>=3)++triples;
        }
        summary<<names[k]<<" maximum="<<maximum<<" three_plus_intervals="<<triples<<'\n';
    }
    csv::write(sat,{"norad","first_confirmed_reception_CST","last_confirmed_reception_CST","usable_IRA","usable_C3"});
    for(auto [id,s]:stats)csv::write(sat,{id,clock(s.first),clock(s.last),to_string(s.ira),to_string(s.c3)});
    summary.close();ifstream report(root/"summary.txt");cout<<report.rdbuf();return 0;
}catch(const exception& e){cerr<<e.what()<<'\n';return 1;}}
