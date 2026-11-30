param(
    [ValidateRange(0.1,86400)][double]$Seconds=600,
    [string]$OutputFolder='',
    [ValidateRange(0,100)][int]$DeviceIndex=0
)
$ErrorActionPreference='Stop'
$root=$PSScriptRoot
$exe=Join-Path $root 'windows_sdr/rtlsdr/bin/record_hf_reference.exe'
if(!(Test-Path -LiteralPath $exe)){throw 'Build with BUILD_WINDOWS_HF_RECORDER.ps1 first'}
if(!$OutputFolder){$OutputFolder=Join-Path $root ('iridium_pipeline/results/function_generator_5MHz_'+(Get-Date -Format yyyyMMdd_HHmmss)+'_'+[guid]::NewGuid().ToString('N').Substring(0,6))}
if(Test-Path -LiteralPath $OutputFolder){throw 'Use a new output folder'}
Write-Output 'V3 HF direct Q: center 4.5 MHz; sample rate 2.4 MS/s; continuous 5 MHz sine reference.'
Write-Output 'Bias tee OFF, AGC OFF, PPM correction 0. Requested 40 dB tuner gain is bypassed in HF direct sampling.'
$options=@('--output',$OutputFolder,'--seconds',$Seconds.ToString('R',[cultureinfo]::InvariantCulture),'--device-index',$DeviceIndex.ToString([cultureinfo]::InvariantCulture))
& $exe @options
if($LASTEXITCODE -eq 130){Write-Output 'Recording stopped with Ctrl+C. Raw IQ and metadata were preserved.';return}
if($LASTEXITCODE -ne 0){throw ('HF reference recording returned '+$LASTEXITCODE+'. Review capture.log and reference_health.csv in '+$OutputFolder)}
