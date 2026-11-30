#include "OrbitCatalog.h"
#include "OrbitTime.h"
#include "csv.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <stdexcept>
using namespace std;
namespace fs=std::filesystem;
namespace leo::orbits {
namespace {
constexpr double Pi=3.1415926535897932384626433832795;
string trim(string s){const auto first=s.find_first_not_of(" \t\r\n");return first==string::npos?"":s.substr(first,s.find_last_not_of(" \t\r\n")-first+1);}
double number(const string& text) {
    size_t used=0;const string s=trim(text);const double v=stod(s,&used);
    if(used!=s.size()||!isfinite(v))throw invalid_argument("Malformed orbital number: "+text);
    return v;
}
string norad(const string& value) {
    const double n=number(value);
    // This vendored Vallado record has a six-byte satellite identifier buffer.
    if(n<1||n>99999||floor(n)!=n)throw invalid_argument("This SGP4 build supports numeric NORAD IDs 1..99999");
    return to_string(static_cast<int>(n));
}
double impliedExponent(const string& value) {
    if(value.size()!=8)throw invalid_argument("Malformed TLE exponent field");
    if(value[0]!=' '&&value[0]!='+'&&value[0]!='-')throw invalid_argument("Malformed TLE mantissa sign");
    for(int i=1;i<=5;++i)if(value[i]<'0'||value[i]>'9')throw invalid_argument("Malformed TLE mantissa");
    if((value[6]!='+'&&value[6]!='-')||value[7]<'0'||value[7]>'9')throw invalid_argument("Malformed TLE exponent");
    return (value[0]=='-'?-1:1)*number("0."+value.substr(1,5))*pow(10.0,number(value.substr(6,2)));
}
void checksum(const string& line) {
    if(line.size()<69||line[68]<'0'||line[68]>'9')throw invalid_argument("TLE line missing checksum");
    int sum=0;for(int i=0;i<68;++i){if(line[i]>='0'&&line[i]<='9')sum+=line[i]-'0';else if(line[i]=='-')++sum;}
    if(sum%10!=line[68]-'0')throw invalid_argument("TLE checksum mismatch");
}
OrbitElement initialize(const string& id,const string& name,const string& source,double epoch,
                        double mm,double ecc,double inc,double raan,double arg,double anomaly,double bstar,double ndot,double nddot) {
    if(!(mm>0)||ecc<0||ecc>=1||inc<0||inc>180)throw invalid_argument("Invalid SGP4 mean elements");
    OrbitElement e;e.norad_id=id;e.name=name;e.source=source;e.epoch_utc_s=epoch;
    const double epoch_days=epoch/86400.0+(2440587.5-2433281.5);
    if(!SGP4Funcs::sgp4init(wgs72,'i',id.c_str(),epoch_days,bstar,ndot*Pi/1036800.0,nddot*2*Pi/2985984000.0,
            ecc,arg*Pi/180,inc*Pi/180,anomaly*Pi/180,mm*Pi/720,raan*Pi/180,e.initialized)||e.initialized.error)
        throw invalid_argument("SGP4 initialization failed for NORAD "+id+", code "+to_string(e.initialized.error));
    return e;
}
}
DatedFile newestElementFile(const fs::path& folder) {
    static const regex name(R"(^tle(\d{1,2})_(\d{1,2})_(\d{2}|\d{4})(?:\.(?:txt|csv|tle))?$)",regex::icase);
    map<int,vector<DatedFile>> dated;
    for(const auto& entry:fs::directory_iterator(folder)) {
        if(!entry.is_regular_file())continue;
        smatch m;const string base=entry.path().filename().string();
        if(!regex_match(base,m,name))continue;
        int month=stoi(m[1]),day=stoi(m[2]),year=stoi(m[3]);if(m[3].length()==2)year+=2000;
        if(!validDate(year,month,day))throw invalid_argument("Invalid date in orbital filename: "+base);
        const int key=year*10000+month*100+day;
        dated[key].push_back({fs::absolute(entry.path()),year,month,day});
    }
    if(dated.empty())throw invalid_argument("No tleMM_DD_YY[.txt/.csv/.tle] files in "+folder.string());
    const auto& newest=dated.rbegin()->second;
    if(newest.size()!=1)throw invalid_argument("Ambiguous newest-date orbital files; select --tle-file explicitly");
    return newest.front();
}
OrbitCatalog OrbitCatalog::load(const fs::path& file) {
    ifstream in(file);if(!in)throw runtime_error("Cannot open orbital file: "+file.string());return read(in,fs::absolute(file).string());
}
OrbitCatalog OrbitCatalog::read(istream& stream,const string& source,bool check) {
    vector<string> lines;string line;
    while(getline(stream,line)){if(!line.empty()&&line.back()=='\r')line.pop_back();if(!trim(line).empty())lines.push_back(line);}
    if(stream.bad()||lines.empty())throw invalid_argument("Empty/unreadable orbital file");
    if(lines[0].compare(0,3,"\xef\xbb\xbf")==0)lines[0].erase(0,3);
    OrbitCatalog result;set<string> ids;
    auto add=[&](OrbitElement e){if(!ids.insert(e.norad_id).second)throw invalid_argument("Duplicate NORAD ID in snapshot: "+e.norad_id);result.elements_.push_back(move(e));};
    if(lines[0].find("NORAD_CAT_ID")!=string::npos) {
        const auto header=csv::split(lines[0]);map<string,size_t> index;
        for(size_t i=0;i<header.size();++i)if(!index.emplace(trim(header[i]),i).second)throw invalid_argument("Duplicate GP CSV column");
        for(size_t row=1;row<lines.size();++row) {
            const auto fields=csv::split(lines[row]);if(fields.size()!=header.size())throw invalid_argument("GP CSV width mismatch");
            auto value=[&](const string& key)->string{if(!index.count(key))throw invalid_argument("Missing GP column: "+key);return trim(fields[index.at(key)]);};
            for(const auto& p:vector<pair<string,string>>{{"CENTER_NAME","EARTH"},{"REF_FRAME","TEME"},{"TIME_SYSTEM","UTC"},{"MEAN_ELEMENT_THEORY","SGP4"}})
                if(index.count(p.first)&&!value(p.first).empty()&&value(p.first)!=p.second)throw invalid_argument("Unsupported GP metadata: "+p.first);
            if(index.count("EPHEMERIS_TYPE")&&number(value("EPHEMERIS_TYPE"))!=0)throw invalid_argument("Unsupported GP ephemeris type");
            add(initialize(norad(value("NORAD_CAT_ID")),value("OBJECT_NAME"),source,parseUtc(value("EPOCH"),true),
                number(value("MEAN_MOTION")),number(value("ECCENTRICITY")),number(value("INCLINATION")),number(value("RA_OF_ASC_NODE")),
                number(value("ARG_OF_PERICENTER")),number(value("MEAN_ANOMALY")),number(value("BSTAR")),number(value("MEAN_MOTION_DOT")),number(value("MEAN_MOTION_DDOT"))));
        }
    } else {
        string name;
        for(size_t i=0;i<lines.size();++i) {
            const auto& a=lines[i];if(a[0]=='#')continue;
            if(a.rfind("1 ",0)!=0){if(a.rfind("2 ",0)==0)throw invalid_argument("Unpaired TLE line 2");name=trim(a.rfind("0 ",0)==0?a.substr(2):a);continue;}
            if(i+1>=lines.size()||lines[i+1].rfind("2 ",0)!=0)throw invalid_argument("Unpaired TLE line 1");
            const auto& b=lines[++i];if(a.size()<69||b.size()<69)throw invalid_argument("Short TLE line");
            if(check){checksum(a);checksum(b);}const auto id=norad(a.substr(2,5));
            if(id!=norad(b.substr(2,5)))throw invalid_argument("TLE satellite IDs differ");
            const int yy=static_cast<int>(number(a.substr(18,2))),year=yy<57?2000+yy:1900+yy;
            const double day=number(a.substr(20,12));if(day<1||day>=366+leapYear(year))throw invalid_argument("Invalid TLE epoch day");
            if(a[62]!='0'&&a[62]!=' ')throw invalid_argument("Unsupported TLE ephemeris type");
            add(initialize(id,name.empty()?"NORAD "+id:name,source,calendarUtc(year,1,1)+(day-1)*86400,
                number(b.substr(52,11)),number("0."+b.substr(26,7)),number(b.substr(8,8)),number(b.substr(17,8)),
                number(b.substr(34,8)),number(b.substr(43,8)),impliedExponent(a.substr(53,8)),number(a.substr(33,10)),impliedExponent(a.substr(44,8))));name.clear();
        }
    }
    if(result.elements_.empty())throw invalid_argument("Orbital snapshot contains no satellites");
    return result;
}
const OrbitElement& OrbitCatalog::find(const string& id)const {
    for(const auto& e:elements_)if(e.norad_id==id)return e;
    throw invalid_argument("NORAD ID absent from selected snapshot: "+id);
}
SatelliteState OrbitCatalog::temeMinutes(const OrbitElement& e,double minutes)const {
    if(!isfinite(minutes))throw invalid_argument("Non-finite propagation interval");
    auto record=e.initialized;double r[3],v[3];
    if(!SGP4Funcs::sgp4(record,minutes,r,v)||record.error)throw runtime_error("SGP4 propagation failed for "+e.norad_id+", code "+to_string(record.error));
    SatelliteState s;s.satellite_id=e.norad_id;s.utc_unix_s=e.epoch_utc_s+minutes*60;s.frame=CoordinateFrame::Teme;
    s.position_m=Vector3(r[0],r[1],r[2])*1000;s.velocity_m_s=Vector3(v[0],v[1],v[2])*1000;
    s.tle_epoch_utc_s=e.epoch_utc_s;s.tle_age_s=abs(minutes*60);s.valid=s.position_m.allFinite()&&s.velocity_m_s.allFinite();return s;
}
SatelliteState OrbitCatalog::teme(const string& id,double utc)const {
    const auto& e=find(id);auto s=temeMinutes(e,(utc-e.epoch_utc_s)/60);s.utc_unix_s=utc;return s;
}
}
