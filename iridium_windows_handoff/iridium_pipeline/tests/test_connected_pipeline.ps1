# End-to-end connection checks using the existing 32-ms real IRA fixture.
# No DSP/orbit algorithms are replaced or mocked, and old results are untouched.
param([string]$Python = (Join-Path $PSScriptRoot '../../.venv-plot/Scripts/python.exe'))
$ErrorActionPreference = 'Stop'
$pipeline = Split-Path -Parent $PSScriptRoot
$exe = Join-Path $pipeline 'bin/iridium_pipeline.exe'
$fixture = Join-Path $PSScriptRoot 'fixtures/ira_u8.iq'
$testRoot = Join-Path $PSScriptRoot ('results/connected pipeline ' + [guid]::NewGuid().ToString('N').Substring(0,8))
New-Item -ItemType Directory -Path $testRoot | Out-Null
$env:MPLCONFIGDIR = Join-Path $testRoot 'matplotlib-cache'
$env:PYTHONDONTWRITEBYTECODE = '1'
$results = @()
function Check([bool]$Condition, [string]$Message) {
    if (!$Condition) { throw $Message }
}
function Invoke-Case([string]$Name,[string[]]$Extra,[string[]]$InputLines=@('')) {
    $out = Join-Path $testRoot $Name
    $arguments = @('--input',$fixture,'--format','u8','--sample-rate','2400000',
        '--center','1625800000','--output',$out,'--python',$Python) + $Extra
    # Expected native failures must be inspectable rather than terminating PS.
    $ErrorActionPreference = 'Continue'
    $InputLines | & $exe @arguments 2>&1 | Out-File -LiteralPath ($out+'.log') -Encoding utf8
    return @{Folder=$out;Code=$LASTEXITCODE}
}

# The fixture starts 4.148 s into the original recording. The short clip need
# not be reacquired by the streaming detector; no satellite ID is forced.
$metadata = @('--start-utc','2026-10-31T00:41:04.148Z',
    '--receiver-lat-deg','44.987374','--receiver-lon-deg','-93.231784','--receiver-height-m','250')
$run = Invoke-Case 'full CLI' $metadata
Check ($run.Code -eq 0) ('Full pipeline failed; inspect '+$run.Folder+'.log')
foreach ($file in @('COMPLETE.txt','decoded_ira_cleaner_review.csv','orbits/run_manifest.csv',
    'orbits/satellite_trajectories.csv','orbits/plots/predicted_and_measured_doppler.png',
    'orbits/plots/globe_animation.html','logs/orbits.log','logs/orbit_plots.log','logs/orbit_animation.log',
    'channel3/channel3_measurements.csv','channel3/channel3_doppler_observations.csv','channel3/navigation_readiness.txt',
    'channel3/plots/channel3_offsets_by_satellite.png','logs/channel3.log','logs/channel3_plots.log')) {
    Check (Test-Path -LiteralPath (Join-Path $run.Folder $file)) ('Missing connected-stage output: '+$file)
}
$settings = Get-Content -LiteralPath (Join-Path $run.Folder 'run_settings.json') -Raw | ConvertFrom-Json
Check ($settings.complete -and $settings.orbits_requested) 'Incorrect completion/orbit settings'
$manifest = @{}
Import-Csv -LiteralPath (Join-Path $run.Folder 'orbits/run_manifest.csv') | ForEach-Object { $manifest[$_.key]=$_.value }
Check ($manifest['utc-start'] -eq '2026-10-31T00:41:04.148Z') 'UTC changed between stages'
Check ($manifest['receiver-lat-deg'] -eq '44.987374' -and $manifest['receiver-height-m'] -eq '250') 'Receiver metadata not forwarded'
Check ([math]::Abs([double]$manifest['duration-s'] - 0.032) -lt 1e-12) 'Orbit duration does not follow IQ sample count'
Check ($manifest['fitted_time_offset_s'] -eq '0') 'Unexpected automatic UTC fitting'
$packets = @(Import-Csv -LiteralPath (Join-Path $run.Folder 'decoded_ira_review.csv'))
$states = @(Import-Csv -LiteralPath (Join-Path $run.Folder 'orbits/satellite_trajectories.csv'))
if ($packets.Count -eq 0) { Check ($states.Count -eq 0) 'Empty decoded CSV incorrectly fell back to whole-catalog prediction' }
$results += 'PASS full real-IQ -> decoder/frequency -> orbit -> PNG/HTML, with space-containing output paths'

$run = Invoke-Case 'interactive' @('--no-plots') @('2026-10-31T00:41:04.148Z','44.987374','-93.231784','250')
Check ($run.Code -eq 0) 'Interactive metadata run failed'
Check (Test-Path -LiteralPath (Join-Path $run.Folder 'orbits/run_manifest.csv')) 'Interactive run did not launch orbit stage'
Check (Test-Path -LiteralPath (Join-Path $run.Folder 'channel3/COMPLETE.txt')) 'Interactive run did not launch Channel 3 stage'
Check (!(Test-Path -LiteralPath (Join-Path $run.Folder 'orbits/plots'))) '--no-plots did not skip orbit graphs'
Check (!(Test-Path -LiteralPath (Join-Path $run.Folder 'channel3/plots'))) '--no-plots did not skip Channel 3 graphs'
$results += 'PASS all four metadata prompts and --no-plots retaining C++ orbit stage'

$run = Invoke-Case 'IQ only' @('--no-orbits','--no-plots')
Check ($run.Code -eq 0) 'IQ-only opt-out failed'
Check (!(Test-Path -LiteralPath (Join-Path $run.Folder 'orbits'))) '--no-orbits still launched orbit stage'
$results += 'PASS explicit IQ-only opt-out without metadata prompts'

foreach ($case in @(
    @{Name='invalid UTC';Args=@('--start-utc','2026-10-31T00:41:04.148','--no-plots')},
    @{Name='invalid latitude';Args=@('--start-utc','2026-10-31T00:41:04Z','--receiver-lat-deg','91','--receiver-lon-deg','0','--receiver-height-m','250','--no-plots')},
    @{Name='missing UTC';Args=@('--no-plots')}
)) {
    $run = Invoke-Case $case.Name $case.Args
    Check ($run.Code -ne 0) ('Invalid metadata accepted: '+$case.Name)
    Check (!(Test-Path -LiteralPath $run.Folder)) ('Output created before metadata validation: '+$case.Name)
    $results += ('PASS pre-processing rejection: '+$case.Name)
}

# Check the PowerShell convenience wrapper forwards valid numeric zeros, rather
# than treating zero latitude/longitude/height as an omitted argument.
$wrapperOut = Join-Path $testRoot 'wrapper zero coordinates'
$ErrorActionPreference = 'Continue'
& (Join-Path $pipeline 'run.ps1') -InputFile $fixture -SampleRate 2400000 -CenterFrequency 1625800000 `
    -Format u8 -OutputFolder $wrapperOut -Python $Python -NoPlots -StartUtc '2026-10-31T00:41:04.148Z' `
    -ReceiverLatitude 0 -ReceiverLongitude 0 -ReceiverHeight 0 2>&1 |
    Out-File -LiteralPath (Join-Path $testRoot 'wrapper.log') -Encoding utf8
$wrapperCode = $LASTEXITCODE
$ErrorActionPreference = 'Stop'
Check ($wrapperCode -eq 0) 'PowerShell wrapper did not forward zero-valued receiver metadata'
$results += 'PASS run.ps1 forwards UTC and zero-valued receiver coordinates/height'

# A failed requested plotting stage must leave the run explicitly incomplete.
$run = Invoke-Case 'failed plot' ($metadata + @('--python',(Join-Path $testRoot 'nonexistent-python.exe')))
Check ($run.Code -ne 0) 'Missing plotting executable was accepted'
Check (!(Test-Path -LiteralPath (Join-Path $run.Folder 'COMPLETE.txt'))) 'Failed stage produced completion marker'
$failedSettings = Get-Content -LiteralPath (Join-Path $run.Folder 'run_settings.json') -Raw | ConvertFrom-Json
Check (!$failedSettings.complete) 'Failed stage marked run complete'
$results += 'PASS failed child stage cannot mark the full run complete'

$results | Set-Content -LiteralPath (Join-Path $testRoot 'checks.txt') -Encoding utf8
$results
Write-Output ('Validation outputs: '+$testRoot)
