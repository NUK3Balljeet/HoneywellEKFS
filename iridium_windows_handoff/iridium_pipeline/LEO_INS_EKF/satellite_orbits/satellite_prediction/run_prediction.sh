#!/usr/bin/env bash
# Linux/Raspberry Pi entry point. Python only renders the C++ CSV results.
set -euo pipefail
here=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
settings=${1:-"$here/settings.ini"}
python_bin=${PYTHON:-python3}
source_root=$(cd "$here/../.." && pwd)
build=${VISIBILITY_BUILD_DIR:-"$source_root/build-visibility"}
run_utc=$(date -u +%Y-%m-%dT%H:%M:%SZ)
read_setting(){ sed -n "s/^[[:space:]]*$1[[:space:]]*=[[:space:]]*//p" "$settings" | tr -d '\r'; }
timezone=$(read_setting display_timezone); timezone=${timezone:-America/Chicago}
output=$(read_setting output_directory)
if [[ -z "$output" ]]; then echo 'Missing output_directory' >&2; exit 1; fi
settings=$(realpath "$settings")
if [[ "$output" != /* ]]; then output="$(dirname "$settings")/$output"; fi
"$python_bin" -B "$here/render_prediction.py" --check --timezone "$timezone"
stamp=$("$python_bin" -B "$here/render_prediction.py" --folder-stamp "$run_utc" --timezone "$timezone")
cmake -S "$source_root" -B "$build" -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF
cmake --build "$build" --target satellite_visibility --parallel 2
mkdir -p "$output"
result="$output/$stamp"; suffix=2
while [[ -e "$result" ]]; do printf -v result '%s/%s_%02d' "$output" "$stamp" "$suffix"; suffix=$((suffix+1)); done
temporary_log="$output/.prediction_$$.log"
trap 'if [[ -d "$result" && ! -e "$result/RUN_COMPLETE.txt" ]]; then printf "%s\n" "Run failed. Inspect prediction.log and terminal output." > "$result/RUN_FAILED.txt"; fi' EXIT
if ! "$build/satellite_orbits/satellite_visibility" --config "$settings" --output "$result" --run-utc "$run_utc" 2>&1 | tee "$temporary_log"; then
    mkdir -p "$result"; mv "$temporary_log" "$result/prediction.log"; exit 1
fi
mv "$temporary_log" "$result/prediction.log"
"$python_bin" -B "$here/render_prediction.py" "$result"
sha256sum "$settings" "$build/satellite_orbits/satellite_visibility" "$here/render_prediction.py" "$here/globe_animation.py" "$here/run_prediction.sh" "$here/../visualization/globe_template.html" "$here/../visualization/ne_110m_coastline.geojson" "$result"/inputs/* > "$result/provenance_sha256.txt"
printf '%s\n' 'Forecast and presentation completed successfully.' > "$result/RUN_COMPLETE.txt"
echo "Complete. Open $result/index.html"
