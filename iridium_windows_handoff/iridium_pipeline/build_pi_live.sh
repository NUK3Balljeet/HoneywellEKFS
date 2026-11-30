#!/usr/bin/env bash
# Build on the Pi itself. No Windows executable or mock RTL driver is deployed.
set -euo pipefail
cd -- "$(dirname -- "$0")"
cmake -S LEO_INS_EKF -B LEO_INS_EKF/build-pi-live \
  -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DHONEYWELL_BUILD_LIVE_NAV=ON
# Two compiler jobs avoid unnecessary peak RAM pressure on a Pi 4.
cmake --build LEO_INS_EKF/build-pi-live --target live_stationary_navigation --parallel 2
printf '%s\n' 'Built LEO_INS_EKF/build-pi-live/live_stationary_navigation'
