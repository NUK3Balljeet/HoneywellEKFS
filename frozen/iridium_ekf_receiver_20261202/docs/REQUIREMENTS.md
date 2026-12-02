# Project requirements that apply to this challenge

Copied 2026-12-02 from the team's Requirement Verification Test Matrix (RVTM, Google Sheet, fall 2026) and
the PDR deck ("Pre Instructor - PDR 2"). Wording is theirs; spelling fixed.

| ID | Requirement | What it means here |
|---|---|---|
| **C4** | Navigation Console must achieve horizontal position accuracy of **less than 500 meters**. | The pass line. |
| **C5** | Navigation Console must update position every **1 second** using a combination of barometric pressure sensors and RF signals. | Output at 1 Hz, between measurements too. Height is pinned at 336 m (barometer's role). |
| **C3** | The filtration system must process signals **within 200 ms** of receiving the decoded data. | Per-update compute must be bounded and fast. A growing batch fit fails this. |
| C1 / D1 | Acquire signals from 8 Iridium satellites / acquire and simultaneously track 2 or more. | Our antenna rarely hears 2 at once. The filter must cope with one at a time. |
| D7 | Maintain a navigation solution through an RF outage of up to 90 seconds. | Gaps between passes: keep outputting, keep the covariance honest. |
| D8 | IMU horizontal drift must not exceed 250 m over a 90 s RF outage. | Not tested here (stationary antenna). |

PDR objective (same thing in "shall" form): "The system shall achieve horizontal position accuracy of less
than 500 m." PDR risk R3: "Position drift exceeds 500 m → the navigation solution would be arbitrary."

**Not stated anywhere:** how fast the filter has to converge, and whether 500 m is per fix or an average.
This challenge uses "every 1 Hz output in the last 10 minutes of the run" and asks for time-to-converge to be
reported. 200 m is the team lead's stretch goal, not a requirement.
