// Planning calculation only; does not alter shared navigation algorithms.
#include <cmath>
#include <iomanip>
#include <iostream>
constexpr double pi=3.14159265358979323846,a=6378137.0,f=1.0/298.257223563,e2=f*(2-f);
double meridianRadius(double p){return a*(1-e2)/std::pow(1-e2*std::pow(std::sin(p),2),1.5);}
double arc(double lower,double upper,int n){double step=(upper-lower)/n,sum=meridianRadius(lower)+meridianRadius(upper);
    for(int i=1;i<n;++i)sum+=(i%2?4:2)*meridianRadius(lower+i*step);
    return sum*step/3;
}
int main(){double truth=44.9046103*pi/180,lo=truth-0.1,hi=truth;
    for(int i=0;i<80;++i){double mid=(lo+hi)/2;if(arc(mid,truth,256)>5000)lo=mid;else hi=mid;}
    double guess=(lo+hi)/2,distance=arc(guess,truth,2048);
    if(std::abs(distance-5000)>0.001)return 1;
    std::cout<<std::setprecision(15)<<"initial_latitude_deg="<<guess*180/pi<<"\ninitial_longitude_deg=-94.2744846\nWGS84_surface_distance_m="<<distance<<"\nbearing_deg=180\nheight_m=382\n";
}
