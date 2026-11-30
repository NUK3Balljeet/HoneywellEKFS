#!/usr/bin/env bash
# Enable the operator's known WGS-84 height in an existing stationary INI.
# Preserve all coordinates, oscillator settings and other entries; keep a backup.
set -euo pipefail
cd -- "$(dirname -- "$0")"
height="${1:-279}"
config="${2:-LEO_INS_EKF/config/stationary_no_imu.ini}"
if [[ $# -gt 2 || ! -f "$config" ]]; then
    printf '%s\n' 'Usage: bash enable_fixed_height.sh HEIGHT_METRES [EXISTING_CONFIG.ini]' >&2
    exit 1
fi
if ! awk -v h="$height" 'BEGIN { exit !(h ~ /^[+-]?([0-9]+([.][0-9]*)?|[.][0-9]+)([eE][+-]?[0-9]+)?$/) }'; then
    printf '%s\n' 'Height must be a number in WGS-84 ellipsoidal metres.' >&2
    exit 1
fi
backup="$(mktemp "${config}.before_fixed_height.XXXXXX")"
cp -- "$config" "$backup"
temporary="$(mktemp "${config}.height.XXXXXX")"
trap 'rm -f -- "$temporary"' EXIT
awk -v height="$height" '
    /^[[:space:]]*fixed_ellipsoidal_height_m[[:space:]]*=/ {
        if (++found > 1) exit 2
        print "fixed_ellipsoidal_height_m=" height
        next
    }
    { print }
    END { if (found == 0) print "\nfixed_ellipsoidal_height_m=" height }
' "$config" > "$temporary"
mv -- "$temporary" "$config"
trap - EXIT
printf 'Fixed stationary WGS-84 ellipsoidal height: %s m\nConfig: %s\nBackup: %s\n' "$height" "$config" "$backup"
printf '%s\n' 'This is an exact-height experimental assumption. No sensor measurements are fabricated.'
printf '%s\n' 'Now rebuild: bash build_pi_live.sh'
