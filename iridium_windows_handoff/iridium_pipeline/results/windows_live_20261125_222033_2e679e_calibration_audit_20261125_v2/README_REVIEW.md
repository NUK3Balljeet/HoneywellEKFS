# Why calibration took 10:07, and which requirements are reasonable

Authoritative source recording: `windows_live_20261125_222033_2e679e`.
This is an offline audit, not a live-setting change. The current three-satellite minimum and 10000 Hz RMS setting remain in both live calibration INIs.

**There is no ten-minute calibration timer.** The run waited for enough recently observed satellite tracks. The first satellite calibrated after about 50 seconds of its own usable observations, then disappeared before the later pair became available. The later pair qualified at 8:38 and 10:07. Most of the delay was acquisition/identity/track availability, not a requirement to spend ten minutes fitting an offset.

[Qualification and threshold comparison graph](calibration_threshold_review.png)

## Exact timeline

| Satellite | First IRA identity candidate available | Identity confirmed | First usable Channel 3 | First calibration qualification | Last usable Channel 3 |
|---|---:|---:|---:|---:|---:|
| 43479 | 1.304 s | 9.985 s | 10.436 s | 60.925 s | 420.117 s |
| 43249 | 467.112 s | 475.731 s | 477.536 s | 518.486 s | 898.464 s |
| 43480 | 477.088 s | 528.373 s | 528.837 s | 606.956 s | 888.566 s |

Qualification times are identical here for 50, 100 and 10000 Hz RMS limits. They are not universal per-satellite calibration durations.

43480 is the limiting track. Its first identity candidate was available at 7:57.088. The second eligible spacecraft-position packet establishing the same identity arrived at 8:48.373, approximately 51 seconds later. The policy needs two consistent positions at least one second apart; it does not deliberately wait 51 seconds. Nine Channel 3 candidates were associated to this track while its NORAD identity remained tentative, including seven after radio continuity confirmation. They were correctly excluded rather than assigned a confirmed identity retrospectively.

Once its identity was confirmed, 43480 needed another 78.119 seconds to accumulate the required calibration evidence. At freeze it had exactly **30 observations**, split by elapsed time into **10 training and 20 holdout points**. Its holdout covered 23.310 seconds. Early observations were sparse: the tenth point did not arrive until 582.746 s. Lowering the minimum total count alone lets the track reach the separate training-count requirement sooner in the code, but that requirement still blocks it until the original transition.

At that transition, 43249 already had 126 points (73 training, 53 holdout). The early satellite 43479 had no new usable observations after 420.117 s: its last evidence was **186.839 seconds old**, and its final rolling window held only 27 points. It could not supply a third recent qualifying track.

The total usable spans of 43479 and either later satellite do not overlap. Thus this recording has three satellite identities over time, but no three-track navigation opportunity supported by these saved usable observations.

## Offline sensitivity results

All observations, sample times, satellite identities/states and the receiver calibration reference were preserved. These are qualification replays, not navigation replays or claims of improved position accuracy. No original candidate was admitted through a weaker upstream gate.

| Change from recorded two-satellite policy | Earliest freeze |
|---|---:|
| Recorded policy: 30 points, 30 s span, 10000 Hz RMS | 606.956 s |
| RMS limit 100 Hz | 606.956 s |
| RMS limit 50 Hz | 606.956 s |
| RMS limit 25 Hz | 656.365 s |
| RMS limit 10 Hz | No freeze |
| Minimum total points 20, other rules unchanged | 606.956 s |
| Minimum total span 10 s, other rules unchanged | 606.956 s |
| Minimum total span 60 s, other rules unchanged | 606.956 s |
| Minimum training points 5 alone | 606.956 s |
| Minimum holdout points 5 alone | 606.956 s |
| Minimum holdout span 2 s alone | 606.956 s |
| Simultaneously 20 total points, 5 training, 5 holdout, 15 s total / 2 s holdout spans | 593.996 s |
| Minimum total points 40 | 624.775 s |
| Minimum total points 60 | 656.365 s |
| Rolling window shortened from 120 s to 60 s | 626.845 s |

The combined aggressive relaxation saves only **12.960 seconds**, while the limiting satellite would have just six training points. It does not recover the preceding eight minutes of missing confirmed tracks. Single-setting recency changes from 10 to 240 seconds and rolling-window changes to 180 or 240 seconds do not advance the two-satellite transition.

**None of the 27 tested three-satellite policies freezes anywhere in this 900-second recording.** This includes the aggressive count/span relaxation. The scenarios vary one setting at a time except that explicitly labeled combined case; they are not an exhaustive search of every possible combination. Relaxing rules until long-disappeared tracks count as a third satellite would not give the navigation filter three current measurement streams.

## Assessment and recommendation

| Requirement | Assessment |
|---|---|
| Three recent qualifying satellites | Keep the operator-selected requirement for the next three-track experiment. It is a geometry/data-availability prerequisite, not an accuracy guarantee. This dataset cannot satisfy it. Choose a field interval that actually yields three usable tracks. |
| Two consistent spacecraft positions, at least 1 s apart | Keep. It protects decoded-ID-to-NORAD association. The observed 51 s wait was the interval between eligible packets, not this minimum. |
| Three associated Channel 3 points spanning at least 0.5 s | Keep. It confirms radio continuity. It does not require a new IRA packet every 0.5 s. Existing track-gap allowance is 120 s. |
| At least 30 calibration points spanning 30 s | Keep for now. These are engineering screens rather than validated uncertainty bounds. Lowering either alone saves no time here. |
| At least 10 training and 10 later holdout points, holdout span at least 5 s | Keep. Weakening these together offers very little startup benefit on this recording. |
| First 70% of elapsed window for training | Keep for now, but expose counts clearly in status: bursty arrivals make training and holdout counts unequal. This does not promise a 70/30 point split. |
| 120 s rolling window | Keep. A 60 s window actually delays this recording by discarding useful early training points. Constant-offset validity across this window remains conditional. |
| Last observation within 30 s | Keep. Increasing this to count an old satellite would not add current navigation geometry. |
| Training AND holdout RMS at most 10000 Hz | **Recommend restoring 100 Hz**, without changing the existing 100 Hz Doppler measurement sigma. Both final tracks pass even 50 Hz at the same transition, so the relaxed 10000 Hz setting offers no startup benefit here. 100 Hz is an engineering consistency screen, not a certified physical error bound. |
| 10 ms / disjoint original IQ guard | Keep. It prevents reuse/leakage across training, holdout and navigation. |
| 600 s frozen correction validity | Still provisional. It does not delay calibration startup; it limits later reuse. No accuracy/stability bound justifies extending it from this recording alone. |

The RMS threshold limits variation around the fitted offset, **not the magnitude of the fitted offset**. A stable +9332 Hz effective correction can pass a 100 Hz RMS limit. Raising RMS to 10000 Hz was not needed to admit that mean correction. The early 43479 track's inconsistent branch reached kilohertz-scale scatter, which the relaxed threshold could admit; this branch was not used in the actual frozen navigation table.

The key improvement for operators is clearer progress reporting: per-satellite age, total/train/holdout counts, elapsed spans and the actual blocking reason. This audit adds those offline outputs but does not implement a new live interface. Calibration currently writes zeros for train/holdout counts until the total-count/span screen passes; those zeros should not be read as an absence of acquired points.

The effective offsets also contain receiver-reference, orbit, identity and timing errors. Short holdout RMS is not proof of independent transmitter calibration or stability over the following navigation arc. Retaining chronological validation and ultimately modeling/validating persistent correction uncertainty matters more than making the startup transition early.

## Validation and reproducibility

A new standalone C++ audit checks its parameterized qualification calculation against the existing production calibrator for **30,673 pre-freeze comparisons** across compatible scenarios. Qualification sets and freeze decisions match, and the original freeze time **606.95564920948618 s** is reproduced exactly. The audit processes all **1,053** original exported usable observations; later observations are used only for offline counterfactual qualification. The 54 scenarios include 27 two-satellite and 27 three-satellite cases. Custom training/holdout-count/span cases are separately labeled analysis-only and do not modify production rules.

Numeric evidence: [track_summary.csv](track_summary.csv), [first_qualification.csv](first_qualification.csv), [scenario_summary.csv](scenario_summary.csv), [freeze_entries.csv](freeze_entries.csv), [qualification_timeline.csv](qualification_timeline.csv), [updated_track_reasons.csv](updated_track_reasons.csv), [validation.txt](validation.txt).

Build from the handoff root using `powershell -NoProfile -ExecutionPolicy Bypass -File .\BUILD_WINDOWS_CALIBRATION_AUDIT.ps1`. Run `windows_sdr\rtlsdr\bin\audit_calibration_thresholds.exe RECORDING NEW_OUTPUT`. Plot with `windows_sdr\analysis_tools\plot_calibration_thresholds.py NEW_OUTPUT RECORDING` using the installed Python executable. Numerical processing and CSV generation are C++; Python renders figures only.

Live settings, shared processing/EKF mathematics and original recordings were not changed. No RF capture or new Linux/Pi build was performed. A tighter suggested threshold was not deployed automatically.
All 37 shared math source hashes match the existing baseline: [shared_math_integrity.csv](shared_math_integrity.csv). Input, tool and active configuration hashes are in [input_tools_and_active_configs_sha256.csv](input_tools_and_active_configs_sha256.csv).
