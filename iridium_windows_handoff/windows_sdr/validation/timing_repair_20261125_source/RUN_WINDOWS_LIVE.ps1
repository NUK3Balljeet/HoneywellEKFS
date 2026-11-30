param(
    [Parameter(Mandatory=$true)][string]$Config,
    [string]$OutputFolder='',
    [ValidateRange(0.01,86400)][double]$Seconds=600,
    [ValidateRange(100000,3200000)][int]$SampleRate=2024000,
    [ValidateRange(0.001,2)][double]$MaxSampleClockDisagreementSeconds=0.1,
    [switch]$AllowUnverifiedHostUtc
)
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$exe=Join-Path $root 'iridium_pipeline/LEO_INS_EKF/build-windows-live/live_stationary_navigation.exe'
if(!(Test-Path -LiteralPath $exe)){throw 'Build the real launcher with BUILD_WINDOWS_SDR.ps1 first'}
if(!(Test-Path -LiteralPath $Config)){throw ('Missing configuration: '+$Config)}
if(!$OutputFolder){$OutputFolder=Join-Path $root ('iridium_pipeline/results/windows_live_'+(Get-Date -Format yyyyMMdd_HHmmss)+'_'+[guid]::NewGuid().ToString('N').Substring(0,6))}
if(Test-Path -LiteralPath $OutputFolder){throw 'Use a new output folder'}
$options=@('--config',(Resolve-Path -LiteralPath $Config).Path,'--tle-dir',
    (Join-Path $root 'iridium_pipeline/LEO_INS_EKF/satellite_orbits/tle_data'),
    '--output',$OutputFolder,'--seconds',$Seconds.ToString('R',[cultureinfo]::InvariantCulture),
    '--sample-rate',$SampleRate.ToString([cultureinfo]::InvariantCulture),
    '--frequency','1626250000','--gain','40','--queue-blocks','32',
    '--max-lag-seconds','2','--max-difference-hz','20','--save-iq','1')
$options+=@('--max-sample-clock-disagreement-seconds',$MaxSampleClockDisagreementSeconds.ToString('R',[cultureinfo]::InvariantCulture))
if($AllowUnverifiedHostUtc){$options+=@('--allow-unverified-host-utc','1')}
& $exe @options
if($LASTEXITCODE -ne 0){throw ('Live run returned '+$LASTEXITCODE+'. Inspect capture.log and recording files. A complete capture with no accepted Doppler also returns 1.')}
