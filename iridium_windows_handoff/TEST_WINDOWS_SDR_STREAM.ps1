param(
    [ValidateRange(900001,3200000)][int]$SampleRate=2024000,
    [ValidateRange(10,1800)][double]$Seconds=60,
    [string]$OutputFolder='',
    [string]$ReplayIq='',
    [switch]$BuildOnly
)
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$compiler=Join-Path $root 'toolchains/ucrt64/bin/g++.exe'
$source=Join-Path $root 'windows_sdr/analysis_tools/rtl_stream_diagnostic.cpp'
$exe=Join-Path $root 'windows_sdr/rtlsdr/bin/rtl_stream_diagnostic.exe'
$oldPath=$env:PATH
try {
    $env:PATH=(Split-Path -Parent $compiler)+';'+$oldPath
    $live=Join-Path $root 'iridium_pipeline/LEO_INS_EKF'
    & $compiler -std=c++20 -O2 -Wall -Wextra -I "$root/windows_sdr/rtlsdr/include" `
        -I "$live/include" -I "$root/iridium_pipeline/include" -I "$root/iridium_pipeline/deps/fftw" `
        $source "$live/build-windows-live/libhoneywell_live.a" `
        "$live/build-windows-live/satellite_orbits/libhoneywell_orbits.a" "$live/build-windows-live/libleo_navigation.a" `
        "$live/build-windows-live/satellite_orbits/libvallado_sgp4.a" `
        "$root/iridium_pipeline/deps/fftw/libfftw3-3.dll" "$root/iridium_pipeline/deps/fftw/libfftw3f-3.dll" `
        "$root/windows_sdr/rtlsdr/lib/librtlsdr.dll.a" -o $exe
    if($LASTEXITCODE -ne 0){throw 'Real SDR diagnostic build failed'}
    Get-ChildItem "$root/iridium_pipeline/deps/fftw/*.dll" | Copy-Item -Destination (Split-Path -Parent $exe)
    & $exe --self-test
    if($LASTEXITCODE -ne 0){throw 'Counter algorithm self-test failed'}
    if($BuildOnly){return}
    if(!$OutputFolder){$OutputFolder=Join-Path $root ('iridium_pipeline/results/windows_counter_'+(Get-Date -Format yyyyMMdd_HHmmss)+'_'+[guid]::NewGuid().ToString('N').Substring(0,6))}
    $options=@($SampleRate.ToString([cultureinfo]::InvariantCulture),$Seconds.ToString('R',[cultureinfo]::InvariantCulture),$OutputFolder)
    if($ReplayIq){$options+=(Resolve-Path -LiteralPath $ReplayIq).Path}
    & $exe @options
    if($LASTEXITCODE -ne 0){throw ('SDR diagnostic returned '+$LASTEXITCODE+'. Review preserved counter files.')}
} finally {$env:PATH=$oldPath}
