# Iridium Pass Planner — Windows Desktop App (Electron)

Offline-capable SGP4 desktop app for planning upcoming 2-satellite and 3+-satellite working Iridium windows from a fixed receiver site.

## Features
- **Live CelesTrak Download + Offline Fallback**: Downloads `iridium-NEXT` elements directly from CelesTrak (TLE with GP CSV fallback, no browser CORS issues) or loads any local `.tle`, `.txt`, `.csv`, or `.json` file, plus a bundled `tle11_29_26` snapshot.
- **Exact Vallado WGS72 SGP4 (1 s × 48 h)**: Cross-validated against the C++ `iridium_pass_planner` binary (`0 s` max window boundary difference across all 210 3+ windows and 347 2+ windows over 48 h).
- **Parked Spare Filter**: Excludes non-transmitting parked spares outside `100.40 ± 0.10 min` orbital period (configurable).
- **Co-located Slot Merge**: Merges satellites flying within a configurable distance (`100 km` default) over the full forecast span (e.g. Iridium 105 / NORAD `41921` merged into Iridium 166 / NORAD `43570`) while never merging brief polar crossings.
- **Interactive Timeline, Polar Sky Plot & CSV Export**: `America/Chicago` (CST/CDT) local-time tables for 3+ and 2+ windows, interactive 48 h visibility bar chart, polar sky plot with blocked azimuth wedges and animated satellite tracks, and native CSV export.

## Build & Install on Windows (One Command)

Requires Node.js 18+ on Windows (`https://nodejs.org/`):

```powershell
cd C:\Code\HoneywellEKFS\iridium_windows_handoff\iridium_pipeline\LEO_INS_EKF\satellite_orbits\pass_planner_desktop
powershell -ExecutionPolicy Bypass -File .\scripts\install_windows.ps1 -Launch
```

This builds `dist\IridiumPassPlanner.exe`, copies it to `C:\IridiumPassPlanner\IridiumPassPlanner.exe`, creates a **Iridium Pass Planner** shortcut on your Desktop, and launches the app.

## Run in Development or Test

```bash
npm test      # Run pure-JS SGP4 unit tests (and C++ cross-validation if built)
npm start     # Launch Electron window directly
npm run dist:win  # Package portable Windows executable
```
