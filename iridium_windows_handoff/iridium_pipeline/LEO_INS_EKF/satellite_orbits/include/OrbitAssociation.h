#pragma once
#include "OrbitFrames.h"
#include <map>
namespace leo::orbits {
struct MatchOptions {
    double maximum_distance_m=50000;       // Provisional engineering gate, not covariance.
    double minimum_runner_up_margin_m=20000;
    double maximum_element_age_days=30;    // Allows reviewing the supplied older capture.
    unsigned confirmations_required=2;
    double minimum_evidence_spacing_s=1;
};
struct DecodedPosition {
    std::string decoded_id,position_type,review_status;
    double utc_s=Unset;
    Vector3 ecef_m=Vector3::Constant(Unset);
    bool header_usable=false;
};
struct PositionMatch {
    std::string decoded_id,nearest_norad,nearest_name,runner_up_norad,status;
    double utc_s=Unset,distance_m=Unset,runner_up_distance_m=Unset,element_age_days=Unset;
    unsigned eligible_candidates=0,propagation_failures=0;
    bool eligible=false;
};
PositionMatch matchPosition(const DecodedPosition& observation,const OrbitCatalog& catalog,const FrameOptions& frames,const MatchOptions& options);
struct TimeAlignment {double offset_s=0,score_m=Unset;bool at_boundary=false;};
TimeAlignment fitTimeAlignment(const std::vector<DecodedPosition>& observations,const OrbitCatalog& catalog,const FrameOptions& frames,
                              const MatchOptions& gates,double bound_s,double step_s,std::ostream& scan);
struct IdAssociation {
    std::string decoded_id,norad_id,status="tentative";
    unsigned evidence=0;
    double first_utc_s=Unset,last_utc_s=Unset;
};
class AssociationTable {
public:
    explicit AssociationTable(MatchOptions options={});
    void observe(const PositionMatch& match);
    std::string confirmedNorad(const std::string& decoded_id)const;
    const std::map<std::string,IdAssociation>& entries()const{return entries_;}
    void save(const std::filesystem::path& file,const std::string& session)const;
    static AssociationTable load(const std::filesystem::path& file,const std::string& session,MatchOptions options={});
private:
    MatchOptions options_;
    std::map<std::string,IdAssociation> entries_;
};
}
