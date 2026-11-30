param(
    [string]$Config=(Join-Path $PSScriptRoot 'settings.ini'),
    [string]$Python='',
    [switch]$SkipBuild,
    [switch]$Open
)
$ErrorActionPreference='Stop'
$runUtc=[DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ss.ffffffZ",[cultureinfo]::InvariantCulture)
$oldPath=$env:PATH
$result=''
$temporaryLog=''
try {
    $settingsFile=(Resolve-Path -LiteralPath $Config).Path
    $settings=@{}
    foreach($line in Get-Content -LiteralPath $settingsFile){
        if($line -match '^\s*([^#=]+?)\s*=\s*(.*?)\s*$'){
            $key=$matches[1].Trim();if($settings.ContainsKey($key)){throw "Duplicate setting: $key"};$settings[$key]=$matches[2]
        }
    }
    $timezone=if($settings.ContainsKey('display_timezone')){$settings['display_timezone']}else{'America/Chicago'}
    if(!$settings.ContainsKey('output_directory')){throw 'Missing output_directory in settings'}
    if(!$Python){
        $localPython=Join-Path $env:LOCALAPPDATA 'Python/pythoncore-3.14-64/python.exe'
        if(Test-Path -LiteralPath $localPython){$Python=$localPython}
        else {
            $candidate=Get-Command python3,python -ErrorAction SilentlyContinue | Where-Object { $_.Source -notlike '*WindowsApps*' } | Select-Object -First 1
            if(!$candidate){throw 'Python3 not found; pass -Python with its full path. See README.md.'};$Python=$candidate.Source
        }
    }
    $renderer=Join-Path $PSScriptRoot 'render_prediction.py'
    & $Python -B $renderer --check --timezone $timezone
    if($LASTEXITCODE -ne 0){throw 'Plot dependencies/timezone unavailable. See requirements.txt and README.md.'}
    $stamp=(& $Python -B $renderer --folder-stamp $runUtc --timezone $timezone).Trim()
    if($LASTEXITCODE -ne 0 -or $stamp -notmatch '^\d{2}_\d{2}_\d{2}_\d{2}_\d{2}_(am|pm)$'){throw 'Could not format run folder timestamp'}
    $sourceRoot=(Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
    $handoffRoot=(Resolve-Path (Join-Path $PSScriptRoot '../../../..')).Path
    $cmake=Join-Path $sourceRoot 'deps/cmake-3.31.6-windows-x86_64/bin/cmake.exe'
    if(!(Test-Path -LiteralPath $cmake)){$cmake=(Get-Command cmake -ErrorAction Stop).Source}
    $toolBin=Join-Path $handoffRoot 'toolchains/ucrt64/bin'
    $env:PATH=$toolBin+';'+(Join-Path $sourceRoot 'build-windows-live')+';'+$env:PATH
    $build=Join-Path $sourceRoot 'build-windows-live'
    if(!(Test-Path -LiteralPath (Join-Path $build 'CMakeCache.txt'))){$build=Join-Path $sourceRoot 'build-visibility'}
    $exe=Join-Path $build 'satellite_orbits/satellite_visibility.exe'
    if(!$SkipBuild){
        if(Test-Path -LiteralPath (Join-Path $build 'CMakeCache.txt')){& $cmake -S $sourceRoot -B $build}
        else {
            & $cmake -S $sourceRoot -B $build -G 'MinGW Makefiles' '-DCMAKE_BUILD_TYPE=Release' '-DBUILD_TESTING=OFF' `
                ("-DCMAKE_CXX_COMPILER="+(Join-Path $toolBin 'g++.exe')) ("-DCMAKE_MAKE_PROGRAM="+(Join-Path $toolBin 'mingw32-make.exe'))
        }
        if($LASTEXITCODE -ne 0){throw 'Prediction build configuration failed'}
        & $cmake --build $build --target satellite_visibility --parallel 2
        if($LASTEXITCODE -ne 0){throw 'Prediction build failed'}
    }
    if(!(Test-Path -LiteralPath $exe)){throw 'Prediction executable missing; run without -SkipBuild'}
    $outputRoot=$settings['output_directory']
    if(![IO.Path]::IsPathRooted($outputRoot)){$outputRoot=Join-Path (Split-Path -Parent $settingsFile) $outputRoot}
    [IO.Directory]::CreateDirectory($outputRoot) | Out-Null
    $result=Join-Path $outputRoot $stamp
    $suffix=2
    while(Test-Path -LiteralPath $result){$result=Join-Path $outputRoot ($stamp+'_'+$suffix.ToString('00'));$suffix++}
    Write-Host ('Forecast output: '+$result)
    $temporaryLog=Join-Path $outputRoot ('.prediction_'+[guid]::NewGuid().ToString('N')+'.log')
    & $exe --config $settingsFile --output $result --run-utc $runUtc 2>&1 | Tee-Object -FilePath $temporaryLog
    $scienceExit=$LASTEXITCODE
    if(!(Test-Path -LiteralPath $result)){[IO.Directory]::CreateDirectory($result) | Out-Null}
    Move-Item -LiteralPath $temporaryLog -Destination (Join-Path $result 'prediction.log')
    if($scienceExit -ne 0){throw 'C++ prediction failed; inspect prediction.log'}
    & $Python -B $renderer $result
    if($LASTEXITCODE -ne 0){throw 'Rendering failed; C++ data remains in this run folder'}
    $metadata=Get-Content -LiteralPath (Join-Path $result 'metadata.json') -Raw | ConvertFrom-Json
    $hashInputs=@($settingsFile,$exe,$renderer,$PSCommandPath,(Join-Path $PSScriptRoot 'globe_animation.py'),(Join-Path $PSScriptRoot '../visualization/globe_template.html'),(Join-Path $PSScriptRoot '../visualization/ne_110m_coastline.geojson'),(Join-Path $sourceRoot 'satellite_orbits/src/VisibilityPrediction.cpp'),(Join-Path $sourceRoot 'satellite_orbits/include/VisibilityPrediction.h'),(Join-Path $result $metadata.tle_snapshot),(Join-Path $result 'inputs/settings_used.ini'))
    $hashInputs | ForEach-Object { Get-FileHash -LiteralPath $_ -Algorithm SHA256 } | Select-Object Path,Hash | Export-Csv -LiteralPath (Join-Path $result 'provenance_sha256.csv') -NoTypeInformation
    'Forecast and presentation completed successfully.' | Set-Content -LiteralPath (Join-Path $result 'RUN_COMPLETE.txt')
    Write-Host ('Complete. Open '+(Join-Path $result 'index.html'))
    if($Open){Start-Process -FilePath (Join-Path $result 'index.html')}
} catch {
    if($result){
        if(!(Test-Path -LiteralPath $result)){[IO.Directory]::CreateDirectory($result) | Out-Null}
        if($temporaryLog -and (Test-Path -LiteralPath $temporaryLog)){
            Move-Item -LiteralPath $temporaryLog -Destination (Join-Path $result 'prediction.log')
        }
        if(!(Test-Path -LiteralPath (Join-Path $result 'prediction.log'))){
            $_.Exception.Message | Set-Content -LiteralPath (Join-Path $result 'prediction.log')
        }
        $_.Exception.Message | Set-Content -LiteralPath (Join-Path $result 'RUN_FAILED.txt')
    }
    throw
} finally {$env:PATH=$oldPath}
