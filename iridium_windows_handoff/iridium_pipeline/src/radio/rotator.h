/*
 * Complex frequency rotator
 *

 */

/*
 * Complex frequency rotator
 */

#ifndef __ROTATOR_H__
#define __ROTATOR_H__

#include "radio_compat.hpp"

typedef struct {
    Complex phase;
    Complex phase_incr;
} rotator_t;

static inline void rotator_init(rotator_t *r) {
    r->phase = 1.0f;
    r->phase_incr = 1.0f;
}

static inline void rotator_set_phase(rotator_t *r, Complex phase) {
    r->phase = phase;
}

static inline void rotator_set_phase_incr(rotator_t *r, Complex incr) {
    r->phase_incr = incr;
}

/* Rotate n samples: out[i] = in[i] * phase; phase *= phase_incr */
static inline void rotator_rotate_n(rotator_t *r, Complex *out,
                                     const Complex *in, int n) {
    for (int i = 0; i < n; i++) {
        out[i] = in[i] * r->phase;
        r->phase *= r->phase_incr;
    }
    /* Re-normalize phase to prevent drift */
    float mag = cabsf(r->phase);
    if (mag > 0)
        r->phase /= mag;
}

#endif
