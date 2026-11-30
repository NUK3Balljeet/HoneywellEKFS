// Reuse measured C++ frequency outputs; no reference-position information.
#include "csv.hpp"
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
int main(int argc,char** argv){
    if(argc!=2)return 2;
    const auto rows=csv::read(argv[1]);std::cout<<std::setprecision(17)
        <<"window_s,first_window_drift_s_inv,max_abs_window_drift_s_inv,max_abs_deviation_from_selected_drift_s_inv,three_sigma_drift_s_inv\n";
    for(size_t width:{10,30,60,120,300}){
        double first=0,maximum=0,delta=0;
        for(size_t begin=0;begin+width<=rows.size();begin+=width){
            long double sx=0,sy=0,sxx=0,sxy=0;
            for(size_t j=0;j<width;++j){long double x=static_cast<long double>(j)-(width-1)/2.;double y=csv::numeric(rows[begin+j],"frequency_error_hz")/5000000.;sx+=x;sy+=y;sxx+=x*x;sxy+=x*y;}
            const double slope=static_cast<double>((sxy-sx*sy/width)/(sxx-sx*sx/width));
            if(begin==0)first=slope;
            maximum=std::max(maximum,std::abs(slope));delta=std::max(delta,std::abs(slope-(-1.0044365484823976e-11)));
        }
        std::cout<<width<<','<<first<<','<<maximum<<','<<delta<<",3e-9\n";
    }
}
