# Operator-authorized, narrowly scoped Zadig automation. Run elevated via UAC.
# This script refuses any selected device other than USB 0BDA:2838 Interface 00.
$ErrorActionPreference='Stop'
$report=Join-Path $PSScriptRoot 'validation/driver_install.txt'
Start-Transcript -Path $report -Append | Out-Null
try {
    $devices=@(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'USB\VID_0BDA&PID_2838&MI_00\*' })
    if($devices.Count -ne 1){throw 'Expected exactly one connected RTL2838 Interface 0'}
    $devices | Format-List Status,FriendlyName,InstanceId
    $binding=Get-PnpDeviceProperty -InstanceId $devices[0].InstanceId -KeyName DEVPKEY_Device_Service -ErrorAction SilentlyContinue
    if($binding.Data -eq 'WinUSB'){Write-Output 'Interface 0 already uses WinUSB; no change needed';return}
    $exe=Join-Path $PSScriptRoot 'downloads/zadig-2.9.exe'
    $signature=Get-AuthenticodeSignature -LiteralPath $exe
    if($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'CN=Akeo Consulting,'){throw 'Zadig signature validation failed'}
    Add-Type @'
using System;
using System.Text;
using System.Collections.Generic;
using System.Runtime.InteropServices;
public static class ZadigUi {
    public delegate bool EnumProc(IntPtr h,IntPtr l);
    [DllImport("user32.dll")] static extern bool EnumWindows(EnumProc proc,IntPtr l);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr h,out uint p);
    [DllImport("user32.dll")] public static extern IntPtr GetDlgItem(IntPtr h,int id);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h,StringBuilder b,int n);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern IntPtr SendMessageTimeout(IntPtr h,uint m,IntPtr w,IntPtr l,uint flags,uint timeout,out IntPtr result);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern IntPtr SendMessageTimeout(IntPtr h,uint m,IntPtr w,StringBuilder l,uint flags,uint timeout,out IntPtr result);
    public static IntPtr[] Windows(int pid) {
        var list=new List<IntPtr>();EnumWindows((h,l)=>{uint p;GetWindowThreadProcessId(h,out p);if(p==pid)list.Add(h);return true;},IntPtr.Zero);return list.ToArray();
    }
    public static string Text(IntPtr h){if(h==IntPtr.Zero)return "";var b=new StringBuilder(65536);IntPtr r;if(SendMessageTimeout(h,0xD,new IntPtr(b.Capacity),b,2,3000,out r)==IntPtr.Zero)throw new Exception("Zadig text query timed out");return b.ToString();}
    public static long Send(IntPtr h,uint m,long w,long l){IntPtr r;if(SendMessageTimeout(h,m,new IntPtr(w),new IntPtr(l),2,3000,out r)==IntPtr.Zero)throw new Exception("Zadig UI command timed out");return r.ToInt64();}
    public static string Item(IntPtr h,int i){var b=new StringBuilder(1024);IntPtr r;if(SendMessageTimeout(h,0x148,new IntPtr(i),b,2,3000,out r)==IntPtr.Zero)throw new Exception("Zadig combo query timed out");return b.ToString();}
}
'@
    $process=Get-Process zadig-2.9 -ErrorAction SilentlyContinue | Select-Object -First 1
    if(!$process){$process=Start-Process -FilePath $exe -WorkingDirectory (Split-Path -Parent $exe) -WindowStyle Normal -PassThru}
    $deadline=(Get-Date).AddSeconds(60)
    $window=[IntPtr]::Zero
    while((Get-Date) -lt $deadline) {
        foreach($h in [ZadigUi]::Windows($process.Id)) {
            if([ZadigUi]::GetDlgItem($h,1001) -ne [IntPtr]::Zero){$window=$h}
            $text=[ZadigUi]::Text([ZadigUi]::GetDlgItem($h,1057))
            if($text -match 'check.*update|update.*check'){
                $no=[ZadigUi]::GetDlgItem($h,7)
                if($no -ne [IntPtr]::Zero){[ZadigUi]::Send($no,0xF5,0,0) | Out-Null}
            }
        }
        if($window -ne [IntPtr]::Zero -and [ZadigUi]::Send([ZadigUi]::GetDlgItem($window,1001),0x146,0,0) -gt 0){break}
        Start-Sleep -Milliseconds 200
    }
    if($window -eq [IntPtr]::Zero){throw 'Zadig main window unavailable; inspect visible dialog'}
    $combo=[ZadigUi]::GetDlgItem($window,1001)
    $count=[ZadigUi]::Send($combo,0x146,0,0)
    $found=$false
    for($i=0;$i -lt $count;$i++) {
        Write-Output ('Listed: '+[ZadigUi]::Item($combo,$i))
        [ZadigUi]::Send($combo,0x14E,$i,0) | Out-Null
        [ZadigUi]::Send($window,0x111,66537,$combo.ToInt64()) | Out-Null
        $vid=[ZadigUi]::Text([ZadigUi]::GetDlgItem($window,1002))
        $product=[ZadigUi]::Text([ZadigUi]::GetDlgItem($window,1003))
        $mi=[ZadigUi]::Text([ZadigUi]::GetDlgItem($window,1005))
        if($vid -eq '0BDA' -and $product -eq '2838' -and $mi -eq '00'){$found=$true;break}
    }
    if(!$found){throw 'Exact SDR Interface 00 not found; no installation attempted'}
    $target=[ZadigUi]::Text([ZadigUi]::GetDlgItem($window,1011))
    if($target -notmatch '^WinUSB'){throw ('Unexpected target driver: '+$target)}
    Write-Output "Installing $target ONLY on VID=$vid PID=$product MI=$mi"
    [ZadigUi]::Send([ZadigUi]::GetDlgItem($window,1009),0xF5,0,0) | Out-Null
    $deadline=(Get-Date).AddSeconds(180)
    do {
        Start-Sleep -Seconds 1
        $service=Get-PnpDeviceProperty -InstanceId $devices[0].InstanceId -KeyName DEVPKEY_Device_Service -ErrorAction SilentlyContinue
        if($service.Data -eq 'WinUSB') {Write-Output 'Verified Interface 0 service=WinUSB';break}
    }while((Get-Date) -lt $deadline)
    [ZadigUi]::Text([ZadigUi]::GetDlgItem($window,1004)) | Write-Output
    if($service.Data -ne 'WinUSB'){throw 'WinUSB binding not confirmed; inspect Zadig dialog/log'}
} catch {Write-Output $_;exit 1} finally {Stop-Transcript | Out-Null}
