// GP elements -> SGP4 TEME state; no receiver position or decoded ID assumption.
#pragma once
#include "NavigationTypes.h"
#include "SGP4.h"
#include <filesystem>
#include <istream>
#include <vector>
namespace leo::orbits {
struct DatedFile {std::filesystem::path path;int year=0,month=0,day=0;};
DatedFile newestElementFile(const std::filesystem::path& folder);
struct OrbitElement {
    std::string norad_id,name,source;
    double epoch_utc_s=Unset;
    elsetrec initialized{};
};
class OrbitCatalog {
public:
    static OrbitCatalog load(const std::filesystem::path& file);
    static OrbitCatalog read(std::istream& stream,const std::string& source,bool validate_checksums=true);
    const std::vector<OrbitElement>& elements()const{return elements_;}
    const OrbitElement& find(const std::string& norad_id)const;
    SatelliteState teme(const std::string& norad_id,double utc_unix_s)const;
    SatelliteState temeMinutes(const OrbitElement& element,double minutes_since_epoch)const;
private:
    std::vector<OrbitElement> elements_;
};
}
