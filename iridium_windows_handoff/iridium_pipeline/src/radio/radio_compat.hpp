#pragma once
// C++20 port of the scalar Iridium RF core. No C complex or C atomic runtime.
#include <algorithm>
#include <complex>
#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <cstdio>
#include <cstdarg>
#include <new>
#include <numbers>
#include <stdexcept>
#include <vector>
using Complex = std::complex<float>;
#ifndef M_PI
#define M_PI std::numbers::pi_v<double>
#endif
inline const Complex I{0.0f,1.0f};
inline float crealf(Complex value) { return value.real(); }
inline float cimagf(Complex value) { return value.imag(); }
inline float cabsf(Complex value) { return std::abs(value); }
inline float cargf(Complex value) { return std::arg(value); }
inline Complex conjf(Complex value) { return std::conj(value); }
inline Complex cexpf(Complex value) { return std::exp(value); }
// FFTW explicitly supports the interleaved representation of std::complex.
#include <fftw3.h>
inline void* checked_malloc(size_t bytes) {
    void* p = std::malloc(bytes ? bytes : 1); if (!p) throw std::bad_alloc(); return p;
}
inline void* checked_calloc(size_t count,size_t bytes) {
    void* p = std::calloc(count ? count : 1,bytes ? bytes : 1); if (!p) throw std::bad_alloc(); return p;
}
inline Complex* radio_alloc_complex(size_t n) {
    auto* p = static_cast<Complex*>(fftwf_malloc(n*sizeof(Complex)));
    if (!p) throw std::bad_alloc();
    return p;
}
inline fftwf_plan radio_plan_dft_1d(int n, Complex* input, Complex* output, int sign, unsigned flags) {
    static_assert(sizeof(Complex) == sizeof(fftwf_complex));
    return fftwf_plan_dft_1d(n, reinterpret_cast<fftwf_complex*>(input),
                           reinterpret_cast<fftwf_complex*>(output), sign, flags);
}
inline void fftw_lock() {} // this package's RF core is strictly synchronous
inline void fftw_unlock() {}
inline void errx(int, const char* fmt, ...) {
    char message[1024]; va_list args; va_start(args,fmt);
    vsnprintf(message,sizeof(message),fmt,args); va_end(args);
    throw std::runtime_error(message);
}
