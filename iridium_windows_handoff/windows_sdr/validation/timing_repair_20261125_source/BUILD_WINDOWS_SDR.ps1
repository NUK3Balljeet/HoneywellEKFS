param([switch]$SkipTests)
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$compiler=Join-Path $root 'toolchains/ucrt64/bin/g++.exe'
$cc=Join-Path $root 'toolchains/ucrt64/bin/gcc.exe'
$make=Join-Path $root 'toolchains/ucrt64/bin/mingw32-make.exe'
$cmake=Join-Path $root 'iridium_pipeline/LEO_INS_EKF/deps/cmake-3.31.6-windows-x86_64/bin/cmake.exe'
$ctest=Join-Path (Split-Path -Parent $cmake) 'ctest.exe'
$sdr=(Join-Path $root 'windows_sdr').Replace('\','/')
$upstream=Join-Path $sdr 'src/rtl-sdr-797f8143266d983c56d8f35d2d442527529dd8a5'
$source=Join-Path $sdr 'src/rtl-sdr-winusb-stream'
$usb=Join-Path $sdr 'libusb-1.0.30'
$build=Join-Path $root 'iridium_pipeline/LEO_INS_EKF/build-windows-live'
$oldPath=$env:PATH
try {
    $env:PATH=(Split-Path -Parent $compiler)+';'+$oldPath
    if(!(Test-Path -LiteralPath "$usb/MinGW64/dll/libusb-1.0.dll")){throw 'Missing official libusb 1.0.30 Windows package; see windows_sdr/PROVENANCE.md'}
    # Preserve pristine vendor source. Generate one auditable Windows transport
    # insertion; shared DSP, orbit and EKF algorithms are not patched.
    if(!(Test-Path -LiteralPath $source)){Copy-Item -LiteralPath $upstream -Destination $source -Recurse}
    $rtl=Get-Content -LiteralPath "$upstream/src/librtlsdr.c" -Raw
    $needle="`t_rtlsdr_alloc_async_buffers(dev);"
    if(([regex]::Matches($rtl,[regex]::Escape($needle))).Count -ne 1){throw 'Unexpected upstream asynchronous buffer initialization'}
    # Apply RAW_IO and allocate transfers BEFORE the final FIFO reset. Otherwise
    # control requests/allocation can let the device overflow before transfer 0.
    $resetAfterPreparation=@'
#ifdef _WIN32
    r = rtlsdr_reset_buffer(dev);
    if (r) {
        _rtlsdr_free_async_buffers(dev);
        dev->async_status = RTLSDR_INACTIVE;
        return r;
    }
#endif
'@
    $rtl=$rtl.Replace($needle,"#include `"iridium_winusb_stream.h`"`n"+$needle+"`n"+$resetAfterPreparation)
    [IO.File]::WriteAllText("$source/src/librtlsdr.c",$rtl,(New-Object Text.UTF8Encoding($false)))
    Copy-Item -LiteralPath "$sdr/patches/iridium_winusb_stream.h" -Destination "$source/src/iridium_winusb_stream.h"
    # Generate an import library with the distributed native DLL filename.
    & (Join-Path $root 'toolchains/ucrt64/bin/dlltool.exe') -m i386:x86-64 `
        --input-def "$usb/libusb-1.0.def" --dllname libusb-1.0.dll --output-lib "$sdr/libusb-native-1.0.30.dll.a"
    if($LASTEXITCODE -ne 0){throw 'libusb import library generation failed'}
    & $cmake -S $source -B "$sdr/build-rtlsdr-winusb-stream" -G 'MinGW Makefiles' `
        '-DCMAKE_BUILD_TYPE=Release' "-DCMAKE_C_COMPILER=$cc" "-DCMAKE_MAKE_PROGRAM=$make" `
        '-DCMAKE_DISABLE_FIND_PACKAGE_PkgConfig=TRUE' "-DLIBUSB_INCLUDE_DIRS=$usb/include" `
        "-DLIBUSB_LIBRARIES=$sdr/libusb-native-1.0.30.dll.a" "-DCMAKE_INSTALL_PREFIX=$sdr/rtlsdr"
    if($LASTEXITCODE -ne 0){throw 'RTL-SDR configuration failed'}
    & $cmake --build "$sdr/build-rtlsdr-winusb-stream" --parallel 2
    if($LASTEXITCODE -ne 0){throw 'RTL-SDR build failed'}
    & $cmake --install "$sdr/build-rtlsdr-winusb-stream"
    if($LASTEXITCODE -ne 0){throw 'RTL-SDR local install failed'}
    Copy-Item -LiteralPath "$usb/MinGW64/dll/libusb-1.0.dll" -Destination "$sdr/rtlsdr/bin"
    foreach($dll in @('libgcc_s_seh-1.dll','libstdc++-6.dll','libwinpthread-1.dll')) {
        Copy-Item -LiteralPath (Join-Path (Split-Path -Parent $compiler) $dll) -Destination "$sdr/rtlsdr/bin"
    }
    $testing=if($SkipTests){'OFF'}else{'ON'}
    & $cmake -S "$root/iridium_pipeline/LEO_INS_EKF" -B $build -G 'MinGW Makefiles' `
        '-DCMAKE_BUILD_TYPE=Release' "-DCMAKE_CXX_COMPILER=$compiler" "-DCMAKE_MAKE_PROGRAM=$make" `
        '-DHONEYWELL_BUILD_LIVE_NAV=ON' "-DBUILD_TESTING=$testing" `
        "-DRTLSDR_INCLUDE_DIR=$sdr/rtlsdr/include" "-DRTLSDR_LIBRARY=$sdr/rtlsdr/lib/librtlsdr.dll.a"
    if($LASTEXITCODE -ne 0){throw 'Windows live configuration failed'}
    & $cmake --build $build --parallel 2
    if($LASTEXITCODE -ne 0){throw 'Windows live build failed'}
    Get-ChildItem "$sdr/rtlsdr/bin/*.dll" | Copy-Item -Destination $build
    Get-ChildItem "$root/iridium_pipeline/deps/fftw/*.dll" | Copy-Item -Destination $build
    if(!$SkipTests){
        & $ctest --test-dir $build --output-on-failure
        if($LASTEXITCODE -ne 0){throw 'Windows live CTest failed'}
    }
    Write-Output "Real Windows RTL-SDR launcher: $build/live_stationary_navigation.exe"
    Write-Output 'A successful build/test does not establish USB access, sustained acquisition, or position convergence.'
} finally {$env:PATH=$oldPath}
