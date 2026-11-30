# Windows SDR project snapshot

This directory adds the full Windows SDR/Iridium Doppler/EKF handoff alongside
the repository's existing Allan characterization and Iridium pseudorange work.
Existing repository history and files are preserved.

Start with `START_HERE.txt`, `WINDOWS_LIVE_SDR.md` and
`CODEX_HANDOFF_CONTEXT.md`. Build/run scripts are in this directory, rather than
at the GitHub repository root. The offline satellite prediction operation is in
`iridium_pipeline/LEO_INS_EKF/satellite_orbits/satellite_prediction/README.md`.

The operator requested the entire supplied project except files over 100 MB.
This import conservatively omits files at or above **100,000,000 bytes**.
`GITHUB_EXCLUDED_FILES.csv` records the omitted paths and sizes. Large raw IQ
recordings remain on the original computer; their small metadata, logs and
analyses are included. Replaying those recordings requires their omitted IQ.
Temporary browser profiles containing cookies, login state and caches are also
omitted. The local `.vscode` directory is workspace-specific, outside this
project directory and not part of the import.

All other supplied project files below the limit are included, including
vendored dependencies, Windows tools/build outputs, configurations, dated TLE
files, recording sidecars, analyses, figures and offline visualizations.
Existing global/vendor ignore patterns are intentionally overridden for this
one full snapshot so that small scientific logs and support files are retained.
The project `.gitignore` protects the existing excluded paths; Git cannot ignore
new files by size, so repeat the byte-size check for future commits.

The snapshot preserves shared C++ DSP/orbit/EKF algorithms and Linux/Pi sources.
Publishing it does not establish live USB continuity, RF reception, calibrated
time or position convergence. Bundled build caches retain original absolute
paths and may require rebuilding after cloning. Dependencies retain their
supplied licenses. No receiver gain or other live settings were changed for
this upload.
