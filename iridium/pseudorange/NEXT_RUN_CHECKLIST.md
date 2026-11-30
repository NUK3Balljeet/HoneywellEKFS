# Next Iridium test run: checklist

## Before recording
1. **Sync the clock** (run as admin):
   - `net start w32time`
   - `w32tm /resync`
   - `w32tm /stripchart /computer:time.nist.gov /samples:5 > clock_before.txt`
2. **Fresh orbits.** Download the Iridium TLE from CelesTrak the same day. Save it in the run folder.
3. **Fix the crystal setting.** In navigation_oscillator_profile.ini, epsilon0 is -5.25 ppm. Pseudorange says the SDR crystal is about -0.57 ppm. Change it, or let the solver estimate it.
4. **Keep the 11-25 settings:**
   - 1625.8 MHz, 2.024 MS/s
   - Sample-clock monitor on
   - Raw capture.cu8 saved
   - Laptop plugged in, sleep off
5. **Warm up the SDR** for 15-20 minutes before recording, so the crystal settles.
6. **Antenna** at the same surveyed spot (44.98737 N, 93.23177 W), with a clear view of the sky. Note the height. Don't move it during the run.

## When to record
If you want, your laptop session can work out the best overlap window for a given night from fresh TLEs.
7. Use a window with overlapping passes, and record for at least 30 minutes. Nils's windows (CST):
   - Thu 11-26: 8:32-9:02 PM, 10:29-10:59 PM
   - Fri 11-27: 8:26-8:56 PM, 10:30-10:59 PM

## After recording
8. Run `w32tm /stripchart /computer:time.nist.gov /samples:5 > clock_after.txt`
9. Check the run log shows zero lost samples.
10. Upload the whole run folder: capture.cu8, both clock logs, the TLE file, and the exact code version that ran.

## Optional
11. Measure the function generator with a frequency counter, or lock it to a reference. Then re-run the bench test to get the SDR's error directly.
12. Record a known stable signal with the same dongle and settings, to measure the tuner's fixed offset (the leftover ~115 Hz).
