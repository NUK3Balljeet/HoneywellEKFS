# Launcher for the 24 h HoneywellAllan capture (run by scheduled task "Honeywell Allan capture").
$ErrorActionPreference = 'Stop'
Set-Location C:\AllanData
$out = 'C:\AllanData\allan_recordings'
New-Item -ItemType Directory -Force $out | Out-Null
$stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
$log = Join-Path $out "run24h_$stamp.log"
$err = Join-Path $out "run24h_$stamp.err.log"

Add-Type -Namespace Win32 -Name Power -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("kernel32.dll")]
public static extern uint SetThreadExecutionState(uint esFlags);
'@
# ES_CONTINUOUS | ES_SYSTEM_REQUIRED: keep the system awake while this launcher runs.
[void][Win32.Power]::SetThreadExecutionState([uint32]'0x80000001')
try {
    "launcher start $stamp (UTC), launcher PID $PID" | Out-File -Encoding utf8 (Join-Path $out "launcher_$stamp.txt")
    $p = Start-Process -FilePath 'C:\AllanData\.venv\Scripts\python.exe' `
        -ArgumentList '-u', 'tools\capture_allan.py', '--port', 'COM6', '--seconds', '86400', '--warmup-seconds', '600', '--output', $out `
        -WorkingDirectory 'C:\AllanData' -RedirectStandardOutput $log -RedirectStandardError $err `
        -NoNewWindow -PassThru -Wait
    "python exit code $($p.ExitCode) at $((Get-Date).ToUniversalTime().ToString('o'))" | Out-File -Append -Encoding utf8 (Join-Path $out "launcher_$stamp.txt")
}
finally {
    [void][Win32.Power]::SetThreadExecutionState([uint32]'0x80000000')  # ES_CONTINUOUS: release
}
