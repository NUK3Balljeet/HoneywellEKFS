param([switch]$RfInput,[ValidateRange(10,900)][int]$Seconds=90)
$ErrorActionPreference='Stop'
$root=Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$exe=Join-Path $root 'windows_sdr/rtlsdr/bin/rtl_stream_diagnostic.exe'
$replay=Join-Path $root 'iridium_pipeline/results/windows_live_20261124_204659_c99af5/capture.cu8'
$stamp=Get-Date -Format yyyyMMdd_HHmmss
$entries=@()
$mode=if($RfInput){'rf'}else{'counter'}
try {
    $env:IRIDIUM_DIAGNOSTIC_CALLBACK_DELAY_US='4000'
    if($RfInput){$env:IRIDIUM_DIAGNOSTIC_RF_INPUT='1'}
    foreach($variant in @('serial','parallel')) {
        if($variant -eq 'serial'){$env:IRIDIUM_DIAGNOSTIC_DISABLE_WINUSB_RAW_IO='1'}else{Remove-Item Env:IRIDIUM_DIAGNOSTIC_DISABLE_WINUSB_RAW_IO -ErrorAction SilentlyContinue}
        $folder=Join-Path $root ('iridium_pipeline/results/timing_'+$mode+'_'+$variant+'_replay_load_'+$stamp)
        $stdout=Join-Path $PSScriptRoot ('timing_'+$mode+'_'+$variant+'_'+$stamp+'_stdout.txt')
        $stderr=Join-Path $PSScriptRoot ('timing_'+$mode+'_'+$variant+'_'+$stamp+'_stderr.txt')
        $process=Start-Process -FilePath $exe -ArgumentList @('2024000',$Seconds.ToString(),$folder,$replay) -NoNewWindow -PassThru -Wait -RedirectStandardOutput $stdout -RedirectStandardError $stderr
        $entries+= [pscustomobject]@{variant=$variant;path=$folder;exit_code=$process.ExitCode;stdout=$stdout;stderr=$stderr;host_seconds=$Seconds;artificial_callback_delay_us=4000;input_mode=$mode}
        $entries | ConvertTo-Json -Depth 4 | Set-Content (Join-Path $PSScriptRoot ('timing_'+$mode+'_transport_ab_paths.json'))
    }
} finally {
    Remove-Item Env:IRIDIUM_DIAGNOSTIC_DISABLE_WINUSB_RAW_IO -ErrorAction SilentlyContinue
    Remove-Item Env:IRIDIUM_DIAGNOSTIC_CALLBACK_DELAY_US -ErrorAction SilentlyContinue
    Remove-Item Env:IRIDIUM_DIAGNOSTIC_RF_INPUT -ErrorAction SilentlyContinue
}
