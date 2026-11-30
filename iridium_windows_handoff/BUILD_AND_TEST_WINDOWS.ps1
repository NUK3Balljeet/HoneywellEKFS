param([switch]$SkipTests)
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$compiler=Join-Path $root 'toolchains/ucrt64/bin/g++.exe'
$make=Join-Path $root 'toolchains/ucrt64/bin/mingw32-make.exe'
$cmake=Join-Path $root 'iridium_pipeline/LEO_INS_EKF/deps/cmake-3.31.6-windows-x86_64/bin/cmake.exe'
$ctest=Join-Path (Split-Path -Parent $cmake) 'ctest.exe'
$oldPath=$env:PATH
Push-Location $root
try {
    foreach($file in @($compiler,$make,$cmake)){if(!(Test-Path -LiteralPath $file)){throw ('Missing bundled tool: '+$file)}}
    $env:PATH=(Split-Path -Parent $compiler)+';'+(Join-Path $root 'iridium_pipeline/bin')+';'+$oldPath
    & $compiler --version
    if($LASTEXITCODE -ne 0){throw 'Bundled compiler failed'}
    $testing=if($SkipTests){'OFF'}else{'ON'}
    & $cmake -S iridium_pipeline/LEO_INS_EKF -B iridium_pipeline/LEO_INS_EKF/build -G 'MinGW Makefiles' `
        '-DCMAKE_BUILD_TYPE=Release' "-DCMAKE_CXX_COMPILER=$compiler" "-DCMAKE_MAKE_PROGRAM=$make" "-DBUILD_TESTING=$testing"
    if($LASTEXITCODE -ne 0){throw 'CMake configuration failed'}
    if($SkipTests){& ./iridium_pipeline/build.ps1 -Compiler $compiler}
    else{& ./iridium_pipeline/build.ps1 -Compiler $compiler -Tests}
    & $cmake --build iridium_pipeline/LEO_INS_EKF/build --parallel 2
    if($LASTEXITCODE -ne 0){throw 'CMake build failed'}
    if(!$SkipTests){
        & $ctest --test-dir iridium_pipeline/LEO_INS_EKF/build --output-on-failure
        if($LASTEXITCODE -ne 0){throw 'CTest failed'}
    }
    Write-Output 'Built Windows OFFLINE tools and shared processing/navigation library. Use BUILD_WINDOWS_SDR.ps1 for the real native USB launcher; these tests alone do not verify hardware.'
} finally {$env:PATH=$oldPath;Pop-Location}
