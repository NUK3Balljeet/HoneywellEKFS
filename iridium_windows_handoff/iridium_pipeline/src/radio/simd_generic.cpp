/*
 * SIMD kernel dispatch + scalar (generic) implementations
 *
 * The scalar versions are the exact same algorithms as the original code,
 * just refactored into standalone functions matching the simd_* API.
 *

 */

#include <math.h>
#include <stdio.h>
#include <string.h>

#include "simd_kernels.h"

/* ---- Global function pointers ---- */

simd_fir_ccf_fn        simd_fir_ccf        = NULL;
simd_fir_ccf_dec_fn    simd_fir_ccf_dec    = NULL;
simd_fir_fff_fn        simd_fir_fff        = NULL;
simd_window_cf_fn      simd_window_cf      = NULL;
simd_fftshift_mag_fn   simd_fftshift_mag   = NULL;
simd_baseline_update_fn simd_baseline_update = NULL;
simd_relative_mag_fn   simd_relative_mag   = NULL;
simd_convert_i8_cf_fn  simd_convert_i8_cf  = NULL;
simd_mag_squared_fn    simd_mag_squared    = NULL;
simd_max_float_fn      simd_max_float      = NULL;
simd_csquare_window_fn simd_csquare_window = NULL;

/* ---- Runtime dispatch ---- */

static void set_scalar(void) {
    simd_fir_ccf        = generic_fir_ccf;
    simd_fir_ccf_dec    = generic_fir_ccf_dec;
    simd_fir_fff        = generic_fir_fff;
    simd_window_cf      = generic_window_cf;
    simd_fftshift_mag   = generic_fftshift_mag;
    simd_baseline_update = generic_baseline_update;
    simd_relative_mag   = generic_relative_mag;
    simd_convert_i8_cf  = generic_convert_i8_cf;
    simd_mag_squared    = generic_mag_squared;
    simd_max_float      = generic_max_float;
    simd_csquare_window = generic_csquare_window;
    fprintf(stderr, "iridium-sniffer: using scalar kernels\n");
}

void simd_init(int) { set_scalar(); }

/* ---- Generic implementations ---- */

void generic_fir_ccf(const float *taps, int ntaps,
                     const Complex *in, Complex *out, int n) {
    for (int i = 0; i < n; i++) {
        Complex acc = Complex{};
        for (int k = 0; k < ntaps; k++)
            acc += taps[k] * in[i + k];
        out[i] = acc;
    }
}

void generic_fir_ccf_dec(const float *taps, int ntaps,
                         const Complex *in, Complex *out,
                         int n_out, int decimation) {
    for (int i = 0; i < n_out; i++) {
        Complex acc = Complex{};
        const Complex *p = &in[i * decimation];
        for (int k = 0; k < ntaps; k++)
            acc += taps[k] * p[k];
        out[i] = acc;
    }
}

void generic_fir_fff(const float *taps, int ntaps,
                     const float *in, float *out, int n) {
    for (int i = 0; i < n; i++) {
        float acc = 0;
        for (int k = 0; k < ntaps; k++)
            acc += taps[k] * in[i + k];
        out[i] = acc;
    }
}

void generic_window_cf(const Complex *samples, const float *window,
                       Complex *out, int n) {
    for (int i = 0; i < n; i++)
        out[i] = samples[i] * window[i];
}

void generic_fftshift_mag(const Complex *fft_out,
                          float *mag_shifted, int fft_size) {
    int half = fft_size / 2;
    for (int i = 0; i < half; i++) {
        float re, im;
        re = crealf(fft_out[half + i]);
        im = cimagf(fft_out[half + i]);
        mag_shifted[i] = re * re + im * im;

        re = crealf(fft_out[i]);
        im = cimagf(fft_out[i]);
        mag_shifted[half + i] = re * re + im * im;
    }
}

void generic_baseline_update(float *sum, const float *old_hist,
                             const float *new_mag, int n) {
    for (int i = 0; i < n; i++) {
        sum[i] -= old_hist[i];
        sum[i] += new_mag[i];
    }
}

void generic_relative_mag(const float *mag, const float *baseline,
                          float *out, int n) {
    for (int i = 0; i < n; i++) {
        if (baseline[i] > 0)
            out[i] = mag[i] / baseline[i];
        else
            out[i] = 0;
    }
}

void generic_convert_i8_cf(const int8_t *iq, Complex *out, size_t n) {
    for (size_t i = 0; i < n; i++) {
        float re = iq[2 * i] / 128.0f;
        float im = iq[2 * i + 1] / 128.0f;
        out[i] = re + im * I;
    }
}

void generic_mag_squared(const Complex *in, float *out, int n) {
    for (int i = 0; i < n; i++) {
        float re = crealf(in[i]);
        float im = cimagf(in[i]);
        out[i] = re * re + im * im;
    }
}

float generic_max_float(const float *in, int n) {
    float max_val = -1e30f;
    for (int i = 0; i < n; i++) {
        if (in[i] > max_val)
            max_val = in[i];
    }
    return max_val;
}

void generic_csquare_window(const Complex *in, const float *window,
                            Complex *out, int n) {
    for (int i = 0; i < n; i++) {
        Complex s = in[i];
        out[i] = s * s * window[i];
    }
}
