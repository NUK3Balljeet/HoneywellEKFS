param([string]$OutputFolder='')
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
if(!$OutputFolder){$OutputFolder=Join-Path $root ('iridium_pipeline/results/windows_smoke_'+[guid]::NewGuid().ToString('N').Substring(0,10))}
if(Test-Path -LiteralPath $OutputFolder){throw 'Use a new smoke-test output folder'}
[IO.Directory]::CreateDirectory($OutputFolder)|Out-Null
$bin=Join-Path $root 'iridium_pipeline/bin'
$oldPath=$env:PATH
try {
    $env:PATH=$bin+';'+(Join-Path $root 'toolchains/ucrt64/bin')+';'+$oldPath
    & (Join-Path $bin 'iridium_pipeline.exe') --help
    if($LASTEXITCODE -ne 0){throw 'Offline pipeline executable failed'}
    & (Join-Path $bin 'test_core.exe') (Join-Path $root 'iridium_pipeline/tests/fixtures/ira_u8.iq')
    if($LASTEXITCODE -ne 0){throw 'Known RF fixture checks failed'}
    $inputFile=Join-Path $root 'iridium_pipeline/results/stationary_test_162_review/analysis_final/recorded_doppler_observations.csv'
    $config=Join-Path $root 'iridium_pipeline/LEO_INS_EKF/config/stationary_windows_test.ini'
    $out=Join-Path $OutputFolder 'run162_fixed_height'
    & (Join-Path $bin 'stationary_doppler_ekf.exe') --input $inputFile --config $config --output $out
    if($LASTEXITCODE -ne 0){throw 'Real Doppler replay failed'}
    $rows=@(Import-Csv -LiteralPath (Join-Path $out 'stationary_position_estimates.csv'))
    if($rows.Count -ne 35 -or [int]$rows[-1].accepted_doppler -ne 35){throw 'Expected the original 35 accepted Doppler measurements'}
    foreach($row in $rows){if([Math]::Abs([double]$row.ellipsoidal_height_m-279)>1e-6){throw 'Height constraint failed'}}
    Write-Output 'PASS native Windows executables, real RF fixture and real run-162 Doppler replay; all 35 accepted; height fixed at 279 m.'
    Write-Output 'This is OFFLINE validation, not a real USB SDR test or a successful horizontal position recovery.'
    Write-Output ('Output: '+$OutputFolder)
}finally{$env:PATH=$oldPath}
