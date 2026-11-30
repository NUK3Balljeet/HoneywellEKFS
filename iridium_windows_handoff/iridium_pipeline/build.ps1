param([string]$Compiler = "C:\msys64\ucrt64\bin\g++.exe", [switch]$Tests)
$ErrorActionPreference = 'Stop'
$previousPath = $env:Path
Push-Location $PSScriptRoot
try {
    $compilerDirectory = Split-Path -Parent (Get-Command $Compiler).Source
    $env:Path = $compilerDirectory + ';' + $env:Path
    New-Item -ItemType Directory -Force bin | Out-Null
    $options = @('-std=c++20','-O2','-Wall','-Wextra','-Wpedantic','-Iinclude','-Isrc','-Ideps/fftw','-ILEO_INS_EKF/satellite_orbits/include')
    & $Compiler @options src/pipeline.cpp LEO_INS_EKF/satellite_orbits/src/OrbitTime.cpp -o bin/iridium_pipeline.exe
    if ($LASTEXITCODE -ne 0) { throw 'Pipeline build failed.' }
    & $Compiler @options src/frequency_measurements.cpp deps/fftw/libfftw3-3.dll -o bin/frequency_measurements.exe
    if ($LASTEXITCODE -ne 0) { throw 'Frequency stage build failed.' }
    $radio = @('src/radio/burst_detect.cpp','src/radio/burst_downmix.cpp','src/radio/qpsk_demod.cpp',
               'src/radio/fir_filter.cpp','src/radio/window_func.cpp','src/radio/simd_generic.cpp')
    & $Compiler @options src/iridium_decoder.cpp @radio deps/fftw/libfftw3f-3.dll -o bin/iridium_decoder.exe
    if ($LASTEXITCODE -ne 0) { throw 'Decoder build failed.' }
    Copy-Item deps/fftw/libfftw3-3.dll,deps/fftw/libfftw3f-3.dll bin/
    # Build the existing orbit target and place its launcher alongside the other
    # stages. Its sources, data folders and algorithms stay where they are.
    $cmake = Join-Path $PSScriptRoot 'LEO_INS_EKF/deps/cmake-3.31.6-windows-x86_64/bin/cmake.exe'
    if (!(Test-Path -LiteralPath $cmake)) { $cmake = (Get-Command cmake -ErrorAction Stop).Source }
    $make = Join-Path $compilerDirectory 'mingw32-make.exe'
    & $cmake -S LEO_INS_EKF -B LEO_INS_EKF/build -G 'MinGW Makefiles' "-DCMAKE_CXX_COMPILER=$((Get-Command $Compiler).Source)" "-DCMAKE_MAKE_PROGRAM=$make"
    if ($LASTEXITCODE -ne 0) { throw 'Orbit configuration failed.' }
    & $cmake --build LEO_INS_EKF/build --target orbit_pipeline channel3_pipeline stationary_doppler_ekf sdr_timestamp_audit --parallel 2
    if ($LASTEXITCODE -ne 0) { throw 'Orbit stage build failed.' }
    Copy-Item -LiteralPath 'LEO_INS_EKF/build/satellite_orbits/orbit_pipeline.exe' -Destination 'bin/orbit_pipeline.exe'
    Copy-Item -LiteralPath 'LEO_INS_EKF/build/satellite_orbits/channel3_pipeline.exe' -Destination 'bin/channel3_pipeline.exe'
    Copy-Item -LiteralPath 'LEO_INS_EKF/build/stationary_doppler_ekf.exe' -Destination 'bin/stationary_doppler_ekf.exe'
    Copy-Item -LiteralPath 'LEO_INS_EKF/build/sdr_timestamp_audit.exe' -Destination 'bin/sdr_timestamp_audit.exe'
    foreach ($runtime in @('libstdc++-6.dll','libgcc_s_seh-1.dll','libwinpthread-1.dll')) {
        $runtimePath = Join-Path $compilerDirectory $runtime
        if (Test-Path -LiteralPath $runtimePath) { Copy-Item -LiteralPath $runtimePath -Destination bin/ }
    }
    if ($Tests) {
        $testRadio = $radio | Where-Object { $_ -ne 'src/radio/burst_detect.cpp' }
        & $Compiler @options tests/test_core.cpp @testRadio deps/fftw/libfftw3-3.dll deps/fftw/libfftw3f-3.dll -o bin/test_core.exe
        if ($LASTEXITCODE -ne 0) { throw 'Test build failed.' }
        & bin/test_core.exe tests/fixtures/ira_u8.iq
        if ($LASTEXITCODE -ne 0) { throw 'Core tests failed.' }
    }
    Write-Output 'Built all C++ stages. The bin folder includes their runtime DLLs.'
} finally { $env:Path = $previousPath; Pop-Location }
