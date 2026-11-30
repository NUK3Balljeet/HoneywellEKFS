#include "OrbitTime.h"
#include <cmath>
#include <cstdio>
#include <iomanip>
#include <regex>
#include <sstream>
#include <stdexcept>
using namespace std;
namespace leo::orbits {
bool leapYear(int y){return y%4==0&&(y%100!=0||y%400==0);}
bool validDate(int y,int m,int d) {
    if(y<1900||y>2199||m<1||m>12)return false;
    const int days[]={31,28,31,30,31,30,31,31,30,31,30,31};
    return d>=1&&d<=days[m-1]+(m==2&&leapYear(y));
}
double calendarUtc(int y,int m,int d,int hour,int minute,double second) {
    if(!validDate(y,m,d)||hour<0||hour>23||minute<0||minute>59||!isfinite(second)||second<0||second>=60)
        throw invalid_argument("Invalid UTC date/time; leap-second labels require external handling");
    long days=0;
    for(int year=1970;year<y;++year)days+=365+leapYear(year);
    for(int year=y;year<1970;++year)days-=365+leapYear(year);
    const int lengths[]={31,28,31,30,31,30,31,31,30,31,30,31};
    for(int month=1;month<m;++month)days+=lengths[month-1]+(month==2&&leapYear(y));
    return (days+d-1)*86400.0+hour*3600.0+minute*60.0+second;
}
double parseUtc(const string& text,bool allow_implicit) {
    static const regex pattern(R"((\d{4})-(\d{2})-(\d{2})[Tt](\d{2}):(\d{2}):(\d{2}(?:\.\d{1,9})?)(Z|z|\+00:00)?)");
    smatch m;if(!regex_match(text,m,pattern)||(!allow_implicit&&m[7].str().empty()))
        throw invalid_argument("UTC must be YYYY-MM-DDTHH:MM:SS[.fraction]Z: "+text);
    return calendarUtc(stoi(m[1]),stoi(m[2]),stoi(m[3]),stoi(m[4]),stoi(m[5]),stod(m[6]));
}
string formatUtc(double utc) {
    if(!isfinite(utc))throw invalid_argument("Non-finite UTC");
    // Work in integer microseconds to carry rounding over midnight correctly.
    const auto ticks=static_cast<long long>(llround(utc*1e6));
    long long days=ticks/86400000000LL,within=ticks%86400000000LL;
    if(within<0){within+=86400000000LL;--days;}
    int year=1970;
    while(days<0){--year;days+=365+leapYear(year);}
    while(days>=365+leapYear(year)){days-=365+leapYear(year);++year;}
    int month=1;const int lengths[]={31,28,31,30,31,30,31,31,30,31,30,31};
    while(days>=lengths[month-1]+(month==2&&leapYear(year))){days-=lengths[month-1]+(month==2&&leapYear(year));++month;}
    ostringstream s;s<<setfill('0')<<setw(4)<<year<<'-'<<setw(2)<<month<<'-'<<setw(2)<<days+1<<'T'
        <<setw(2)<<within/3600000000LL<<':'<<setw(2)<<(within/60000000LL)%60<<':'<<setw(2)<<(within/1000000LL)%60
        <<'.'<<setw(6)<<within%1000000LL<<'Z';return s.str();
}
}
