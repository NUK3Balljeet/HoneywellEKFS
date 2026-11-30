# Reproduce the two operator-specified recordings without changing SDR results.
# Nominal UTC starts are minute-resolution CDT -> UTC conversions. The fitted
# variants are exploratory position-based time alignment, not clock calibration.
param([string]$OutputRoot=(Join-Path $PSScriptRoot 'results/review_20261117'))
$ErrorActionPreference='Stop'
$project=Split-Path -Parent $PSScriptRoot
$pipeline=Split-Path -Parent $project
$exe=Join-Path $project 'build/satellite_orbits/orbit_pipeline.exe'
if (!(Test-Path -LiteralPath $exe)) {throw 'Build orbit_pipeline first; see README.md'}
if (Test-Path -LiteralPath $OutputRoot) {throw 'Choose a new OutputRoot; existing reviews are never overwritten'}
New-Item -ItemType Directory -Path $OutputRoot | Out-Null
$env:Path='C:\msys64\ucrt64\bin;'+$env:Path
$recordings=@(
    @{Name='capture_ira_5min';Utc='2026-10-30T23:59:00Z';Lat='44.987777';Lon='-93.234399';Duration='300'},
    @{Name='capture_ira_10min';Utc='2026-10-31T00:41:00Z';Lat='44.987374';Lon='-93.231784';Duration='600'}
)
foreach ($recording in $recordings) {
    foreach ($mode in @('nominal_utc','position_fitted_time')) {
        $name=$recording.Name+'_'+$mode
        $inputFolder=Join-Path $pipeline ('results/'+$recording.Name)
        $orbitArgs=@('--tle-dir',(Join-Path $PSScriptRoot 'tle_data'),
            '--decoded-csv',(Join-Path $inputFolder 'decoded_ira_review.csv'),
            '--frequency-csv',(Join-Path $inputFolder 'ira_channel7_measurements.csv'),
            '--utc-start',$recording.Utc,'--utc-uncertainty-s','60',
            '--receiver-lat-deg',$recording.Lat,'--receiver-lon-deg',$recording.Lon,'--receiver-height-m','250',
            '--duration-s',$recording.Duration,'--step-s','1','--approx-eop',
            '--output',(Join-Path $OutputRoot $name))
        if ($mode -eq 'position_fitted_time') {$orbitArgs+=@('--fit-time-offset-bound-s','60')}
        & $exe @orbitArgs | Tee-Object -FilePath (Join-Path $OutputRoot ($name+'.log'))
        if ($LASTEXITCODE -ne 0) {throw "Orbit review failed: $name"}
    }
}
Write-Output "Review outputs: $OutputRoot"
