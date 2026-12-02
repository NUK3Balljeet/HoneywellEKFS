#pragma once
// Host time transfer only. This is neither the SDR sample clock nor an EKF state.
// Initialize from externally checked system UTC, then advance using monotonic
// elapsed time. No network, time-service, or wall-clock reads are made by at().
#include <cmath>
#include <cstdint>
#include <limits>
#include <optional>
#include <stdexcept>
namespace leo::liveplatform {
struct OfflineHostUtc {
    int64_t utc_ns=0,monotonic_ns=0,read_bracket_ns=0;
    std::optional<long double> initial_error_bound_ns,rate_error_bound_ppm;
    static OfflineHostUtc bracketed(int64_t utc,int64_t before,int64_t after){
        if(before<0||after<before)throw std::runtime_error("Invalid host UTC/monotonic read bracket");
        OfflineHostUtc a;a.utc_ns=utc;a.monotonic_ns=before+(after-before)/2;a.read_bracket_ns=after-before;return a;
    }
    int64_t at(int64_t mono)const{
        if(mono<monotonic_ns)throw std::runtime_error("Monotonic clock predates offline UTC anchor; new initialization required");
        const auto elapsed=mono-monotonic_ns;
        if(utc_ns>std::numeric_limits<int64_t>::max()-elapsed)throw std::overflow_error("Offline host UTC overflow");
        return utc_ns+elapsed;
    }
    std::optional<long double> errorBoundAt(int64_t mono)const{
        (void)at(mono);
        if(!initial_error_bound_ns||!rate_error_bound_ppm)return std::nullopt;
        for(auto x:{*initial_error_bound_ns,*rate_error_bound_ppm})
            if(!std::isfinite(x)||x<0)throw std::runtime_error("Invalid independently supplied host holdover bound");
        // A conservative bounded-error sum, not a Gaussian standard deviation.
        return *initial_error_bound_ns+read_bracket_ns/2.0L+
            (mono-monotonic_ns)*(*rate_error_bound_ppm)/1e6L;
    }
};
}
