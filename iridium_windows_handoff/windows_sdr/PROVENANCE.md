# Native Windows USB dependencies

## Windows streaming update, 2026-11-25

The current Windows build uses official libusb **1.0.30**, from
https://github.com/libusb/libusb/releases/tag/v1.0.30:

- Archive: `downloads/libusb-1.0.30.7z`, SHA256
  `7FB1DFEC805B97983763D7D0AE244320DA12ADD1003D4249C96CC4D586398C79`.
- Official x64 MinGW DLL: `libusb-1.0.30/MinGW64/dll/libusb-1.0.dll`, SHA256
  `5BD409849825009B6FE25861A6147F76D256AAB248F07049D78387E3BFF12D94`.
- The DLL imports native KERNEL32, msvcrt and USER32. As before, its internal
  export filename is `msys-usb-1.0.dll`; the build creates an import library
  explicitly targeting the distributed `libusb-1.0.dll`. No MSYS runtime.
- The 1.0.29 package and pristine RTL-SDR commit below remain preserved.
  Previous launcher/DLLs are in `validation/pre_raw_io_20261125/`.
- `BUILD_WINDOWS_SDR.ps1` generates `src/rtl-sdr-winusb-stream/` from the pristine
  RTL source and inserts `patches/iridium_winusb_stream.h` before asynchronous
  buffer allocation. It then performs a final FIFO reset after configuration
  and allocation, immediately before submitting transfers. Original vendor
  source is not edited. The insertion and final reset are Windows-only.
- The patch requires WinUSB RAW_IO, checks endpoint support and maximum transfer
  size, and refuses a silent serial fallback. Actual hardware reports endpoint
  0x81, fifteen 262144-byte transfers and maximum size 2097152 bytes.
- `IRIDIUM_DIAGNOSTIC_DISABLE_WINUSB_RAW_IO=1` permits a controlled transport A/B
  test only. The production navigation launcher rejects this override.

No USB driver, EEPROM, gain policy, host time service or system power plan was
changed. See `TIMING_REPAIR_20261125.md` in the handoff root for validation and
the unresolved distinction between hardening transport and proving that the
earlier field timing fault has been eliminated.

References: [libusb RAW_IO API](https://libusb.sourceforge.io/api-1.0/group__libusb__dev.html),
[Microsoft WinUSB pipe policies](https://learn.microsoft.com/en-us/windows-hardware/drivers/usbcon/winusb-functions-for-pipe-policy-modification).

## Original dependency installation

Downloaded 2026-11-24 for this laptop; no system package installation or PATH change.

- RTL-SDR: official Osmocom mirror https://github.com/osmocom/rtl-sdr,
  commit `797f8143266d983c56d8f35d2d442527529dd8a5` (2.0.3 source).
  Archive SHA256 `F6BF3FB1468BB296D725532D91D1E8D7EF5D7620102D70B9982AAC12288B21D0`.
  Built locally with bundled MinGW/UCRT GCC 13.1.0, x86_64.
- libusb: official https://github.com/libusb/libusb/releases/tag/v1.0.29,
  `libusb-1.0.29.7z`, SHA256
  `964A38152CA9A104CD00EC8D2F0617B89CD814F9B635E29763C68563D951521D`.
  Use only `MinGW64/dll/libusb-1.0.dll` and the supplied C headers.
  The original release archive and extracted distribution are retained.
- Zadig 2.9: https://zadig.akeo.ie/ links to
  https://github.com/pbatard/libwdi/releases/download/v1.5.1/zadig-2.9.exe.
  PowerShell Authenticode status was `Valid`, signer `Akeo Consulting`.
  Downloading this utility does not install a USB driver.

Upstream source/license notices and original archives are retained. The local
build wrapper uses the real RTL headers/import library. Synthetic headers remain
restricted to test targets. No EEPROM writes, bias-tee changes, or system clock
changes are part of the build.

# Initial hardware check

Windows 11 Pro 10.0.26200 x64; Intel i7-8650U, 4 cores / 8 logical processors.
USB composite device `USB\VID_0BDA&PID_2838\00000001` is present and healthy.
Both `MI_00` and `MI_01` initially have problem code 28, no driver INF/service.
The SDR is physically enumerated; tuner model and actual streaming are unverified.

Install WinUSB only on this device's **Interface 0 / MI_00**, using the verified
Zadig download. Leave Interface 1, composite parent, hubs, card reader, camera and
all unrelated devices unchanged. The operator must handle the driver UI/elevation.

Initial `w32tm /query /status /verbose` reports leap indicator 3, stratum 0,
Local CMOS Clock, and no successful sync. No navigation timing accuracy is
established. Clock service/settings were not changed.

Final binding verification: Interface 0 is healthy, problem code 0, service
`WinUSB`, installed INF `oem134.inf`. Interface 1 still has its original code 28;
the composite parent still uses `usbccgp` / `usb.inf`.

The supplied MinGW64 libusb DLL is native (imports KERNEL32, msvcrt, USER32), but
its export table internally names `msys-usb-1.0.dll`. Direct linking by DLL name
would therefore create a wrong runtime dependency. BUILD_WINDOWS_SDR.ps1 uses
the supplied DEF and bundled dlltool to create an x64 import library explicitly
targeting `libusb-1.0.dll`. No MSYS runtime or renamed fake dependency is used.
Real native hardware acquisition subsequently passed; see WINDOWS_LIVE_SDR.md.
