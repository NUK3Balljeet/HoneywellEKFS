param(
    [string]$Config = (Join-Path $PSScriptRoot 'pass_planner.ini'),
    [string]$Python = '',
    [string]$TleFile = '',
    [string]$ExcludeAz = '',
    [string]$CompareAzMask = '',
    [double]$MinEl = -999,
    [double]$SpanHours = -1,
    [double]$ColocatedKm = -1,
    [string[]]$ExcludeNorad = @(),
    [switch]$Validate20261129,
    [switch]$SkipBuild
)
$ErrorActionPreference = 'Stop'

if (!$Python) {
    $localPython = Join-Path $env:LOCALAPPDATA 'Python/pythoncore-3.14-64/python.exe'
    if (Test-Path -LiteralPath $localPython) { $Python = $localPython }
    else {
        $candidate = Get-Command python3, python -ErrorAction SilentlyContinue | Where-Object { $_.Source -notlike '*WindowsApps*' } | Select-Object -First 1
        if (!$candidate) { throw 'Python 3 not found; pass -Python with its full path.' }
        $Python = $candidate.Source
    }
}

$script = Join-Path $PSScriptRoot 'iridium_pass_planner.py'
$argsList = @('-B', $script, '--config', $Config)
if ($TleFile) { $argsList += @('--tle-file', $TleFile) }
if ($ExcludeAz) { $argsList += @('--exclude-az', $ExcludeAz) }
if ($CompareAzMask) { $argsList += @('--compare-az-mask', $CompareAzMask) }
if ($MinEl -gt -900) { $argsList += @('--min-el', $MinEl.ToString('R', [cultureinfo]::InvariantCulture)) }
if ($SpanHours -gt 0) { $argsList += @('--span-hours', $SpanHours.ToString('R', [cultureinfo]::InvariantCulture)) }
if ($ColocatedKm -ge 0) { $argsList += @('--colocated-km', $ColocatedKm.ToString('R', [cultureinfo]::InvariantCulture)) }
foreach ($nid in $ExcludeNorad) { if ($nid) { $argsList += @('--exclude-norad', $nid) } }
if ($Validate20261129) { $argsList += '--validate-20261129' }
if ($SkipBuild) { $argsList += '--no-auto-build' }

& $Python @argsList
if ($LASTEXITCODE -ne 0) { throw "Pass planner exited with code $LASTEXITCODE" }
