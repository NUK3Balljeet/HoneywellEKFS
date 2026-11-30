# Source and dependency provenance

The precise-frequency implementation was adapted from this workspace's validated
`precise_frequency_restart/precise_frequency.cpp` and `tone_estimator.hpp`.

The packet-field decoder was adapted from the user's
`Iridium_IRA_Messaging_CPP.zip` (original SHA-256
`c4e085041268fd0068bd435dd2b9b823666a6aae21a047ffa90fc40a65baa754`).
It retains the decoded coordinate integers and toolkit altitude for comparison;
this package uses WGS-84 height for the explicitly heuristic position label.


Port corrections: actual-input-rate anti-alias FIR design; integer decimation plus
fractional resampling to exactly 300 kS/s for CFO/synchronization/timing; recording-relative correlated unique-word
timestamps; safe buffer capacity for fractional Gardner symbol timing; explicit IQ
formats and checked output; parity-failure reporting. Counts can differ from the
older adapter because filters and floating-point kernels differ. This is not an
assertion of complete packet recall or calibrated RF accuracy.

Protocol reference: https://github.com/muccc/iridium-toolkit
at commit `7938ae032e2a4e0da554a611ebc7f12a23101e0f`.
That Python parser is not bundled or executed by this package.

FFTW DLLs and header come from the existing FFTW 3.3.5 Windows distribution.
Their provenance and official source/license links are recorded in
`deps/fftw/FFTW_PROVENANCE.txt`. MinGW runtime DLLs are
included beside the executables. Python, pandas, NumPy and Matplotlib are only
used by `plots/plot_results.py` to render graphs from already computed CSVs.
