param()
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$compiler=Join-Path $root 'toolchains/ucrt64/bin/g++.exe'
$source=Join-Path $root 'windows_sdr/analysis_tools/record_hf_reference.cpp'
$exe=Join-Path $root 'windows_sdr/rtlsdr/bin/record_hf_reference.exe'
$oldPath=$env:PATH
try {
    $env:PATH=(Split-Path -Parent $compiler)+';'+$oldPath
    & $compiler -std=c++20 -O2 -Wall -Wextra -I "$root/windows_sdr/rtlsdr/include" `
        -I "$root/iridium_pipeline/LEO_INS_EKF/include" -I "$root/iridium_pipeline/include" `
        -I "$root/iridium_pipeline/deps/fftw" $source `
        "$root/windows_sdr/rtlsdr/lib/librtlsdr.dll.a" "$root/iridium_pipeline/deps/fftw/libfftw3-3.dll" -o $exe
    if($LASTEXITCODE -ne 0){throw 'HF recorder build failed'}
    Copy-Item -LiteralPath "$root/iridium_pipeline/deps/fftw/libfftw3-3.dll" -Destination (Split-Path -Parent $exe)
    & $exe --self-test
    if($LASTEXITCODE -ne 0){throw 'HF recorder self-test failed'}
    Write-Output "Built separate HF raw recorder: $exe"
} finally {$env:PATH=$oldPath}
