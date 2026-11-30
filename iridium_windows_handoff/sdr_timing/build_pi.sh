#!/usr/bin/env bash
# Compile on the real Pi against the REAL driver, never tests/mock/rtl-sdr.h.
set -euo pipefail
cd -- "$(dirname -- "$0")"
pipeline="${1:-../iridium_pipeline}"
g++ -std=c++17 -O2 -Wall -Wextra -Wpedantic \
  -I"$pipeline/include" -I"$pipeline/deps/fftw" \
  rtl_sdr_timed_capture.cpp -lrtlsdr -lfftw3 -o rtl_sdr_timed_capture
