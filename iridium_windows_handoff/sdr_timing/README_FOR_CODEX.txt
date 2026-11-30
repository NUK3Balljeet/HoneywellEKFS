Honeywell SDR code and timing sidecars from uploaded Raspberry Pi archive.

The capture source is rtl_sdr_timed_capture.cpp.
The 10s/30s raw I/Q .cu8 files are omitted due to size; they remain on the Pi.
The *.utc_model.json files were created AFTER this archive was uploaded, so they are NOT included.
Copy them from Raspberry Pi /home/seniordesign/sdr_timing/ or regenerate from the existing estimate_sdr_utc tool on the Pi.
Capture-specific anchors observed in project conversation:
timed_10s: 1795243673038563569 ns
timed_30s: 1795243729486285403 ns
iridium_30s: 1795243781657417068 ns
These are provisional software-estimated anchors, not hardware-calibrated UTC.
