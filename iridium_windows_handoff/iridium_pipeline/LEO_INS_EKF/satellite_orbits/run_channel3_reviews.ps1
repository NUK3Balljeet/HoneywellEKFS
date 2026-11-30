# Causal replay of existing CSVs; no IQ/DSP, decoder or orbital snapshot changes.
param(
    [string]$OutputRoot=(Join-Path $PSScriptRoot 'results/channel3_ira_seeded_20261118'),
    [string]$OrbitReviewRoot=(Join-Path $PSScriptRoot 'results/review_20261117'),
    [string]$Python
)
$ErrorActionPreference='Stop'
$pipeline=Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if (!$Python) {$Python=Join-Path (Split-Path -Parent $pipeline) '.venv-plot/Scripts/python.exe'}
$exe=Join-Path $pipeline 'bin/channel3_pipeline.exe'
$validator=Join-Path $PSScriptRoot '../build/satellite_orbits/validate_channel3_outputs.exe'
if (Test-Path -LiteralPath $OutputRoot) {throw 'Choose a new output root; previous reviews are retained'}
New-Item -ItemType Directory -Path $OutputRoot | Out-Null
$env:Path='C:/msys64/ucrt64/bin;'+$env:Path
$env:MPLCONFIGDIR=Join-Path $OutputRoot 'matplotlib-cache'
$env:PYTHONDONTWRITEBYTECODE='1'
$hashes=@()
foreach ($recording in @('capture_ira_5min','capture_ira_10min')) {
    foreach ($name in @('frequency_measurements.csv','decoded_ira_review.csv','frequency/candidate_segments.csv')) {
        $hashes+=Get-FileHash -LiteralPath (Join-Path $pipeline ('results/'+$recording+'/'+$name)) -Algorithm SHA256
    }
}
foreach ($recording in @('capture_ira_5min','capture_ira_10min')) {
    foreach ($mode in @('nominal_utc','position_fitted_time')) {
        $name=$recording+'_'+$mode
        $source=Join-Path $pipeline ('results/'+$recording)
        $destination=Join-Path $OutputRoot $name
        & $exe --recording-folder $source --orbit-folder (Join-Path $OrbitReviewRoot $name) `
            --sample-rate 2400000 --output $destination | Tee-Object -FilePath (Join-Path $OutputRoot ($name+'.log'))
        if ($LASTEXITCODE -ne 0) {throw ('Channel 3 replay failed: '+$name)}
        & $Python (Join-Path $PSScriptRoot 'plot_channel3.py') $destination
        if ($LASTEXITCODE -ne 0) {throw ('Channel 3 plots failed: '+$name)}
        if (Test-Path -LiteralPath $validator) {
            & $validator $source $destination | Tee-Object -FilePath (Join-Path $OutputRoot ($name+'_validation.log'))
            if ($LASTEXITCODE -ne 0) {throw ('Channel 3 output validation failed: '+$name)}
        }
    }
}
foreach ($before in $hashes) {
    $after=Get-FileHash -LiteralPath $before.Path -Algorithm SHA256
    if ($after.Hash -ne $before.Hash) {throw ('Source CSV changed: '+$before.Path)}
}
$hashes | Select-Object Path,Algorithm,Hash | Export-Csv -LiteralPath (Join-Path $OutputRoot 'unchanged_source_csv_hashes.csv') -NoTypeInformation
Write-Output ('All original source CSV hashes unchanged. Review: '+$OutputRoot)
