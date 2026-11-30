#pragma once
#include <math.h>
#include <stdint.h>

// Version 0.1, PROPOSED software screening policy, not sensor calibration.
// No EEPROM, automatic reset, new conversion ID, or claimed uncertainty of mean.
class PressureReference {
 public:
  static const uint8_t N = 32;
  float reference = NAN, windowVariance = NAN;
  uint32_t rejected = 0;
  uint8_t count = 0;
  bool ready() const { return isfinite(reference); }
  static bool plausible(float p, float t) {
    return isfinite(p) && isfinite(t) && p >= 300 && p <= 1100 && t >= -40 && t <= 85;
  }
  // observedUpdate is the legacy availability/read result, NOT verified freshness.
  void observe(float p, float temp, uint32_t ms, bool observedUpdate) {
    if (!observedUpdate) return;
    if (!plausible(p, temp)) {
      ++rejected;
      if (!ready()) { warming = false; count = 0; }
      return;
    }
    if (ready()) return; // Immutable within this boot, never silently re-zero.
    if (!warming) { warming = true; warmStart = ms; count = 0; }
    if ((uint32_t)(ms - warmStart) < 5000UL) return;
    samples[count++] = p;
    if (count < N) return;
    float mean = 0, lo = samples[0], hi = samples[0];
    for (uint8_t i = 0; i < N; ++i) {
      mean += samples[i]; if (samples[i] < lo) lo = samples[i]; if (samples[i] > hi) hi = samples[i];
    }
    mean /= N;
    float variance = 0;
    for (uint8_t i = 0; i < N; ++i) { float d = samples[i] - mean; variance += d*d; }
    variance /= (N-1);
    if (hi-lo <= 0.05f && variance <= 0.0004f) { reference = mean; windowVariance = variance; }
    count = 0; // If unsettled, require another complete window. No forced timeout admission.
  }
  float altitude(float p, float temp) const {
    if (!ready() || !plausible(p, temp)) return NAN;
    return 44330.0f * (1.0f - powf(p / reference, 0.1903f));
  }
 private:
  float samples[N];
  uint32_t warmStart = 0;
  bool warming = false;
};
