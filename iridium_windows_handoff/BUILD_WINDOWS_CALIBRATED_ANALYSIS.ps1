param()
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$compiler=Join-Path $root 'toolchains/ucrt64/bin/g++.exe'
$build=Join-Path $root 'iridium_pipeline/LEO_INS_EKF/build-windows-live'
$exe=Join-Path $root 'windows_sdr/rtlsdr/bin/analyze_calibrated_recording.exe'
$oldPath=$env:PATH
try {
    $env:PATH=(Split-Path -Parent $compiler)+';'+$oldPath
    & $compiler -std=c++20 -O2 -Wall -Wextra -I "$root/iridium_pipeline/LEO_INS_EKF/include" `
        -I "$root/iridium_pipeline/LEO_INS_EKF/config" -I "$root/iridium_pipeline/include" `
        -I "$root/iridium_pipeline/LEO_INS_EKF/satellite_orbits/include" `
        -I "$root/iridium_pipeline/LEO_INS_EKF/deps/eigen-3.4.0" `
        "$root/windows_sdr/analysis_tools/analyze_calibrated_recording.cpp" `
        "$build/satellite_orbits/libhoneywell_orbits.a" "$build/libleo_navigation.a" `
        "$build/satellite_orbits/libvallado_sgp4.a" -o $exe
    if($LASTEXITCODE -ne 0){throw 'Calibrated recording analyzer build failed'}
    Write-Output "Built separate C++ analyzer: $exe"
} finally {$env:PATH=$oldPath}
