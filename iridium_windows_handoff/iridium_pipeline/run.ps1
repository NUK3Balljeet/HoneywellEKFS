param(
    [Parameter(Mandatory=$true)][string]$InputFile,
    [Parameter(Mandatory=$true)][double]$SampleRate,
    [Parameter(Mandatory=$true)][double]$CenterFrequency,
    [Parameter(Mandatory=$true)][ValidateSet('u8','s8','s16le','f32le')][string]$Format,
    [Parameter(Mandatory=$true)][string]$OutputFolder,
    [string]$Python = 'python',
    [string]$StartUtc,
    [double]$ReceiverLatitude,
    [double]$ReceiverLongitude,
    [double]$ReceiverHeight,
    [switch]$NoPlots,
    [switch]$NoOrbits,
    [switch]$ShowChannel4
)
# Convenience launcher only. Processing and orchestration are in C++.
$arguments = @('--input',$InputFile,'--sample-rate',$SampleRate.ToString('R',[cultureinfo]::InvariantCulture),
    '--center',$CenterFrequency.ToString('R',[cultureinfo]::InvariantCulture),'--format',$Format,
    '--output',$OutputFolder,'--python',$Python)
if ($NoPlots) { $arguments += '--no-plots' }
if ($NoOrbits) { $arguments += '--no-orbits' }
if ($StartUtc) { $arguments += @('--start-utc',$StartUtc) }
foreach ($entry in @(@('ReceiverLatitude','receiver-lat-deg'),@('ReceiverLongitude','receiver-lon-deg'),@('ReceiverHeight','receiver-height-m'))) {
    if ($PSBoundParameters.ContainsKey($entry[0])) {
        $arguments += ('--'+$entry[1])
        $arguments += (Get-Variable -Name $entry[0] -ValueOnly).ToString('R',[cultureinfo]::InvariantCulture)
    }
}
if ($ShowChannel4) { $arguments += '--show-channel4' }
& (Join-Path $PSScriptRoot 'bin/iridium_pipeline.exe') @arguments
exit $LASTEXITCODE
