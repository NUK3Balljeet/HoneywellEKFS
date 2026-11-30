param()
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$compiler=Join-Path $root 'toolchains/ucrt64/bin/g++.exe'
$exe=Join-Path $root 'windows_sdr/rtlsdr/bin/analyze_hf_reference.exe'
$oldPath=$env:PATH
try {
    $env:PATH=(Split-Path -Parent $compiler)+';'+$oldPath
    & $compiler -std=c++20 -O2 -Wall -Wextra -I "$root/iridium_pipeline/include" `
        -I "$root/iridium_pipeline/LEO_INS_EKF/include" -I "$root/iridium_pipeline/LEO_INS_EKF/config" `
        -I "$root/iridium_pipeline/LEO_INS_EKF/deps/eigen-3.4.0" `
        "$root/windows_sdr/analysis_tools/analyze_hf_reference.cpp" -o $exe
    if($LASTEXITCODE -ne 0){throw 'HF analysis build failed'}
    & $exe --self-test
    if($LASTEXITCODE -ne 0){throw 'HF analysis synthetic checks failed'}
    Write-Output "Built streaming C++ HF analysis: $exe"
} finally {$env:PATH=$oldPath}
