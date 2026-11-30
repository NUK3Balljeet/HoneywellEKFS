@echo off
setlocal
pushd "%~dp0"
set "IRIDIUM_CXX=C:\msys64\ucrt64\bin\g++.exe"
if not "%~1"=="" set "IRIDIUM_CXX=%~1"
if not exist bin mkdir bin
set "IRIDIUM_OPTIONS=-std=c++20 -O2 -Wall -Wextra -Wpedantic -Iinclude -Isrc -Ideps/fftw -ILEO_INS_EKF/satellite_orbits/include"
"%IRIDIUM_CXX%" %IRIDIUM_OPTIONS% src/pipeline.cpp LEO_INS_EKF/satellite_orbits/src/OrbitTime.cpp -o bin/iridium_pipeline.exe
if errorlevel 1 goto failed
"%IRIDIUM_CXX%" %IRIDIUM_OPTIONS% src/frequency_measurements.cpp deps/fftw/libfftw3-3.dll -o bin/frequency_measurements.exe
if errorlevel 1 goto failed
set "IRIDIUM_RADIO=src/radio/burst_downmix.cpp src/radio/qpsk_demod.cpp src/radio/fir_filter.cpp src/radio/window_func.cpp src/radio/simd_generic.cpp"
"%IRIDIUM_CXX%" %IRIDIUM_OPTIONS% src/iridium_decoder.cpp src/radio/burst_detect.cpp %IRIDIUM_RADIO% deps/fftw/libfftw3f-3.dll -o bin/iridium_decoder.exe
if errorlevel 1 goto failed
copy /y deps\fftw\libfftw3-3.dll bin\ >nul
copy /y deps\fftw\libfftw3f-3.dll bin\ >nul
for %%C in ("%IRIDIUM_CXX%") do set "IRIDIUM_COMPILER_DIR=%%~dpC"
set "PATH=%IRIDIUM_COMPILER_DIR%;%PATH%"
set "IRIDIUM_CMAKE=LEO_INS_EKF\deps\cmake-3.31.6-windows-x86_64\bin\cmake.exe"
if not exist "%IRIDIUM_CMAKE%" set "IRIDIUM_CMAKE=cmake"
"%IRIDIUM_CMAKE%" -S LEO_INS_EKF -B LEO_INS_EKF/build -G "MinGW Makefiles" "-DCMAKE_CXX_COMPILER=%IRIDIUM_CXX%" "-DCMAKE_MAKE_PROGRAM=%IRIDIUM_COMPILER_DIR%mingw32-make.exe"
if errorlevel 1 goto failed
"%IRIDIUM_CMAKE%" --build LEO_INS_EKF/build --target orbit_pipeline channel3_pipeline --parallel 2
if errorlevel 1 goto failed
copy /y LEO_INS_EKF\build\satellite_orbits\orbit_pipeline.exe bin\orbit_pipeline.exe >nul
if errorlevel 1 goto failed
copy /y LEO_INS_EKF\build\satellite_orbits\channel3_pipeline.exe bin\channel3_pipeline.exe >nul
if errorlevel 1 goto failed
for %%L in (libstdc++-6.dll libgcc_s_seh-1.dll libwinpthread-1.dll) do if exist "%IRIDIUM_COMPILER_DIR%%%L" copy /y "%IRIDIUM_COMPILER_DIR%%%L" bin\ >nul
if /i "%~2"=="tests" (
    "%IRIDIUM_CXX%" %IRIDIUM_OPTIONS% tests/test_core.cpp %IRIDIUM_RADIO% deps/fftw/libfftw3-3.dll deps/fftw/libfftw3f-3.dll -o bin/test_core.exe
    if errorlevel 1 goto failed
    "%IRIDIUM_CXX%" %IRIDIUM_OPTIONS% tests/validate_outputs.cpp -o bin/validate_outputs.exe
    if errorlevel 1 goto failed
    bin\test_core.exe tests/fixtures/ira_u8.iq
    if errorlevel 1 goto failed
)
echo Built all C++ stages successfully.
popd
exit /b 0
:failed
echo Build or tests failed.
popd
exit /b 1
