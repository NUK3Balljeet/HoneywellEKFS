#include "OrbitAssociation.h"
#include "csv.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <stdexcept>
using namespace std;
namespace leo::orbits {
TimeAlignment fitTimeAlignment(const vector<DecodedPosition>& observations,const OrbitCatalog& catalog,const FrameOptions& frames,
                              const MatchOptions& gates,double bound,double step,ostream& scan) {
    if(!isfinite(bound)||!isfinite(step)||bound<=0||bound>3600||step<=0||2*bound/step>4000)throw invalid_argument("Invalid/excessive time-alignment search");
    auto median=[](vector<double> v){sort(v.begin(),v.end());const size_t count=v.size();return count%2?v[count/2]:.5*(v[count/2-1]+v[count/2]);};
    csv::write(scan,{"candidate_offset_s","mean_of_per_ID_median_distance_m","overall_median_distance_m","spacecraft_points","points_within_position_gate","interpretation"});
    TimeAlignment best;best.score_m=numeric_limits<double>::infinity();
    auto score=[&](double offset) {
        map<string,vector<double>> by_id;vector<double> all;size_t within=0;
        for(auto o:observations) {
            if(!o.header_usable||o.position_type!="spacecraft_position")continue;
            o.utc_s+=offset;const auto match=matchPosition(o,catalog,frames,gates);
            if(!isfinite(match.distance_m))continue;
            by_id[o.decoded_id].push_back(match.distance_m);all.push_back(match.distance_m);within+=match.eligible;
        }
        if(all.empty())throw invalid_argument("No usable spacecraft positions for time-offset fit");
        double mean=0;for(const auto& [id,values]:by_id)mean+=median(values);mean/=by_id.size();
        csv::write(scan,{csv::number(offset),csv::number(mean),csv::number(median(all)),to_string(all.size()),to_string(within),"POSITION_FITTED_TIME_NOT_INDEPENDENT_UTC_OR_ORBIT_CALIBRATION"});
        if(mean<best.score_m){best.score_m=mean;best.offset_s=offset;}
    };
    for(double offset=-bound;offset<=bound+step*1e-6;offset+=step)score(clamp(offset,-bound,bound));
    const double center=best.offset_s;
    for(int i=-20;i<=20;++i)score(clamp(center+i*step/20,-bound,bound));
    best.at_boundary=abs(best.offset_s)>=bound-step/20;return best;
}
PositionMatch matchPosition(const DecodedPosition& o,const OrbitCatalog& catalog,const FrameOptions& frames,const MatchOptions& options) {
    PositionMatch result;result.decoded_id=o.decoded_id;result.utc_s=o.utc_s;
    if(!isfinite(o.utc_s)||o.decoded_id.empty()){result.status="invalid_time_or_decoded_id";return result;}
    if(!o.header_usable){result.status="header_not_usable";return result;}
    if(o.position_type!="spacecraft_position"){result.status="not_spacecraft_position";return result;}
    // Position type in the current decoder is a height heuristic, not a decoded
    // type bit. Independently reject surface/implausible magnitudes here.
    if(!o.ecef_m.allFinite()||o.ecef_m.norm()<6500000||o.ecef_m.norm()>10000000){result.status="invalid_spacecraft_radius";return result;}
    struct Candidate {double distance,age;string id,name;};vector<Candidate> candidates;
    for(const auto& element:catalog.elements()) {
        try {
            const auto state=temeToEcef(catalog.teme(element.norad_id,o.utc_s),frames);
            candidates.push_back({(state.position_m-o.ecef_m).norm(),abs(o.utc_s-element.epoch_utc_s)/86400,element.norad_id,element.name});
        }catch(const exception&){++result.propagation_failures;}
    }
    sort(candidates.begin(),candidates.end(),[](const auto& a,const auto& b){return a.distance==b.distance?a.id<b.id:a.distance<b.distance;});
    if(candidates.empty()){result.status="no_propagatable_candidates";return result;}
    const auto& best=candidates.front();result.nearest_norad=best.id;result.nearest_name=best.name;result.distance_m=best.distance;result.element_age_days=best.age;
    if(candidates.size()>1){result.runner_up_norad=candidates[1].id;result.runner_up_distance_m=candidates[1].distance;}
    result.eligible_candidates=static_cast<unsigned>(candidates.size());
    if(best.age>options.maximum_element_age_days){result.status="element_age_exceeds_limit";return result;}
    if(best.distance>options.maximum_distance_m){result.status="nearest_outside_distance_gate";return result;}
    if(candidates.size()>1&&candidates[1].distance-best.distance<options.minimum_runner_up_margin_m){result.status="ambiguous_nearest_candidates";return result;}
    // Header parity covers the position-containing header in this decoder.
    // Non-header partial/page errors are retained for review, not silently lost.
    result.eligible=true;result.status="eligible_position_match";return result;
}
AssociationTable::AssociationTable(MatchOptions options):options_(options) {
    if(!isfinite(options.maximum_distance_m)||options.maximum_distance_m<=0||!isfinite(options.minimum_runner_up_margin_m)||options.minimum_runner_up_margin_m<0||
       !isfinite(options.maximum_element_age_days)||options.maximum_element_age_days<=0||options.confirmations_required<1||
       !isfinite(options.minimum_evidence_spacing_s)||options.minimum_evidence_spacing_s<=0)throw invalid_argument("Invalid association gates");
}
void AssociationTable::observe(const PositionMatch& m) {
    if(!m.eligible)return;
    auto [iterator,inserted]=entries_.try_emplace(m.decoded_id);auto& e=iterator->second;
    if(inserted){e.decoded_id=m.decoded_id;e.norad_id=m.nearest_norad;e.evidence=1;e.first_utc_s=e.last_utc_s=m.utc_s;}
    else {
        if(e.status=="conflict")return;
        if(e.norad_id!=m.nearest_norad){e.status="conflict";return;} // Never silently reassign an ID.
        // A saved session may be replayed: old/same-time evidence is not counted
        // again, while contradictory geometric evidence still flags a conflict.
        if(m.utc_s<e.last_utc_s)return;
        if(m.utc_s-e.last_utc_s>=options_.minimum_evidence_spacing_s){++e.evidence;e.last_utc_s=m.utc_s;}
    }
    if(e.evidence>=options_.confirmations_required)e.status="confirmed";
}
string AssociationTable::confirmedNorad(const string& id)const {
    const auto it=entries_.find(id);return it!=entries_.end()&&it->second.status=="confirmed"?it->second.norad_id:"";
}
void AssociationTable::save(const filesystem::path& file,const string& session)const {
    ofstream out(file);if(!out)throw runtime_error("Cannot write ID association table");
    csv::write(out,{"session","decoded_satellite_id","norad_id","association_status","evidence_count","first_utc_unix_s","last_utc_unix_s"});
    for(const auto& [id,e]:entries_)csv::write(out,{session,id,e.norad_id,e.status,to_string(e.evidence),csv::number(e.first_utc_s),csv::number(e.last_utc_s)});
}
AssociationTable AssociationTable::load(const filesystem::path& file,const string& session,MatchOptions options) {
    AssociationTable table(options);
    for(const auto& row:csv::read(file.string())) {
        if(csv::get(row,"session")!=session)throw invalid_argument("ID association belongs to a different recording/session");
        IdAssociation e;e.decoded_id=csv::get(row,"decoded_satellite_id");e.norad_id=csv::get(row,"norad_id");e.status=csv::get(row,"association_status");
        const double count=csv::numeric(row,"evidence_count");e.first_utc_s=csv::numeric(row,"first_utc_unix_s");e.last_utc_s=csv::numeric(row,"last_utc_unix_s");
        if(e.decoded_id.empty()||e.norad_id.empty()||!isfinite(count)||count<1||count>100000000||floor(count)!=count||
           !isfinite(e.first_utc_s)||!isfinite(e.last_utc_s)||e.last_utc_s<e.first_utc_s||
           (e.status!="tentative"&&e.status!="confirmed"&&e.status!="conflict"))throw invalid_argument("Invalid saved association");
        e.evidence=static_cast<unsigned>(count);
        if(e.status=="confirmed"&&e.evidence<options.confirmations_required)throw invalid_argument("Insufficient saved association evidence");
        if(!table.entries_.emplace(e.decoded_id,e).second)throw invalid_argument("Duplicate saved decoded ID");
    }
    return table;
}
}
