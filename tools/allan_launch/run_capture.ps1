# Allan capture body. Started by the "Honeywell Allan capture" scheduled task so it
# runs outside any app's process tree. Same settings as earlier runs: COM8, 24 h, 600 s warm-up, keep-awake.
$root = 'C:\Users\vardh\OneDrive\Documents\HoneywellEKFS'
Set-Location $root
$env:PYTHONPATH = 'src'
$host.UI.RawUI.WindowTitle = 'Honeywell Allan capture (run24h) - do not close'
$stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMddTHHmmssZ')
$log = Join-Path $root "allan_recordings\run24h_$stamp.log"
"START $((Get-Date).ToUniversalTime().ToString('o')) launcher_pid $PID" | Tee-Object -FilePath $log
py -u (Join-Path $root 'allan_launch\keepawake_capture.py') --port COM8 --output allan_recordings 2>&1 |
    ForEach-Object { "$_" } | Tee-Object -FilePath $log -Append
"EXIT $LASTEXITCODE at $((Get-Date).ToUniversalTime().ToString('o'))" | Tee-Object -FilePath $log -Append
