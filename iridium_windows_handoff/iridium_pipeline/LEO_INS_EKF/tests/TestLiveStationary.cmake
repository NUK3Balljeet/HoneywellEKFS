string(RANDOM LENGTH 12 ALPHABET 0123456789abcdef RUN)
set(ROOT "${OUTPUT}/${RUN}")
file(MAKE_DIRECTORY "${ROOT}")
file(WRITE "${ROOT}/test.ini" "initial_latitude_deg=45\ninitial_longitude_deg=-93\ninitial_ellipsoidal_height_m=250\ninitial_position_std_m=1000\ndoppler_standard_deviation_hz=100\ndoppler_nis_gate=25\nassume_exact_orbits_for_test=true\nassume_zero_transmitter_error_for_test=true\nassume_input_utc_exact_for_test=true\n")
execute_process(COMMAND "${EXE}" --config "${ROOT}/test.ini" --tle-dir "${SOURCE}/satellite_orbits/tle_data"
    --output "${ROOT}/capture" --seconds .05 --save-iq 0 RESULT_VARIABLE RC OUTPUT_VARIABLE OUT ERROR_VARIABLE ERR)
if(NOT RC EQUAL 1 OR NOT ERR MATCHES "No Doppler accepted")
    message(FATAL_ERROR "Synthetic no-packet capture must report no solution: ${RC} ${OUT} ${ERR}")
endif()
foreach(NAME capture.utc_model.json capture.blocks.csv frequency_measurements_utc.csv live_status.csv stationary_position_estimates.csv test_assumptions.txt processing_profile.csv)
    if(NOT EXISTS "${ROOT}/capture/${NAME}")
        message(FATAL_ERROR "Missing live output ${NAME}")
    endif()
endforeach()
file(STRINGS "${ROOT}/capture/processing_profile.csv" PROFILE)
list(LENGTH PROFILE PROFILE_ROWS)
list(GET PROFILE 0 PROFILE_HEADER)
list(GET PROFILE 1 PROFILE_ROW)
if(NOT PROFILE_ROWS EQUAL 2 OR NOT PROFILE_HEADER MATCHES "packet_decode_and_seed_s,frequency_estimation_and_log_s,channel3_orbit_ekf_s"
   OR NOT PROFILE_ROW MATCHES ",OK$")
    message(FATAL_ERROR "Successful mock block must produce one stage-profile row: ${PROFILE}")
endif()
file(STRINGS "${ROOT}/capture/stationary_position_estimates.csv" POSITIONS)
list(LENGTH POSITIONS COUNT)
if(NOT COUNT EQUAL 1)
    message(FATAL_ERROR "No RF observation must leave only the header, never a fake position")
endif()
execute_process(COMMAND "${EXE}" --config "${ROOT}/test.ini" --tle-dir "${SOURCE}/satellite_orbits/tle_data"
    --output "${ROOT}/capture" --seconds .05 RESULT_VARIABLE RC ERROR_VARIABLE ERR)
if(NOT RC EQUAL 1 OR NOT ERR MATCHES "Output already exists")
    message(FATAL_ERROR "Existing outputs must not be overwritten")
endif()
execute_process(COMMAND "${CMAKE_COMMAND}" -E env "MOCK_WORKER_LAG_NS=3000000000" "${EXE}"
    --config "${ROOT}/test.ini" --tle-dir "${SOURCE}/satellite_orbits/tle_data"
    --output "${ROOT}/forced_lag" --seconds .05 --save-iq 0 --max-lag-seconds 2
    RESULT_VARIABLE RC OUTPUT_VARIABLE OUT ERROR_VARIABLE ERR)
if(NOT RC EQUAL 1 OR NOT ERR MATCHES "NOT_REALTIME: processing queue exceeds maximum lag" OR NOT ERR MATCHES "BLOCK PROFILE")
    message(FATAL_ERROR "Lag guard must still stop and print a block profile: ${RC} ${OUT} ${ERR}")
endif()
file(STRINGS "${ROOT}/forced_lag/processing_profile.csv" FAILED_PROFILE)
list(LENGTH FAILED_PROFILE FAILED_ROWS)
if(NOT FAILED_ROWS EQUAL 2 OR NOT FAILED_PROFILE MATCHES "NOT_REALTIME: processing queue exceeds maximum lag")
    message(FATAL_ERROR "Failing block's timing row must survive termination: ${FAILED_PROFILE}")
endif()
execute_process(COMMAND "${CMAKE_COMMAND}" -E env "MOCK_ODD_BYTES=1" "${EXE}"
    --config "${ROOT}/test.ini" --tle-dir "${SOURCE}/satellite_orbits/tle_data"
    --output "${ROOT}/odd_iq" --seconds .05 RESULT_VARIABLE RC OUTPUT_VARIABLE OUT ERROR_VARIABLE ERR)
if(NOT RC EQUAL 1 OR NOT ERR MATCHES "Odd IQ byte count")
    message(FATAL_ERROR "Odd callback byte count must fail: ${RC} ${OUT} ${ERR}")
endif()
if(NOT EXISTS "${ROOT}/odd_iq/capture.metadata.json" OR NOT EXISTS "${ROOT}/odd_iq/capture.cu8")
    message(FATAL_ERROR "Acquisition failure must retain metadata/raw output")
endif()
execute_process(COMMAND "${EXE}" --config "${ROOT}/test.ini" --tle-dir "${SOURCE}/satellite_orbits/tle_data"
    --output "${ROOT}/overflow" --seconds 3 --queue-blocks 1 --save-iq 1
    RESULT_VARIABLE RC OUTPUT_VARIABLE OUT ERROR_VARIABLE ERR)
if(NOT RC EQUAL 1 OR NOT ERR MATCHES "PROCESSING_QUEUE_OVERRUN")
    message(FATAL_ERROR "Bounded synthetic burst must fail on queue overflow: ${RC} ${OUT} ${ERR}")
endif()
if(NOT EXISTS "${ROOT}/overflow/capture.metadata.json" OR NOT EXISTS "${ROOT}/overflow/capture.cu8")
    message(FATAL_ERROR "Queue overflow must preserve recording files")
endif()
execute_process(COMMAND "${CMAKE_COMMAND}" -E env "MOCK_STARTUP_EARLY=1" "${EXE}"
    --config "${ROOT}/test.ini" --tle-dir "${SOURCE}/satellite_orbits/tle_data"
    --output "${ROOT}/bad_startup" --seconds .05 --save-iq 1
    RESULT_VARIABLE RC OUTPUT_VARIABLE OUT ERROR_VARIABLE ERR)
if(NOT RC EQUAL 1 OR NOT ERR MATCHES "Startup midpoint assumptions inconsistent")
    message(FATAL_ERROR "Inconsistent startup must still refuse UTC: ${RC} ${OUT} ${ERR}")
endif()
file(SIZE "${ROOT}/bad_startup/capture.cu8" RAW_BYTES)
if(NOT RAW_BYTES EQUAL 204800 OR EXISTS "${ROOT}/bad_startup/capture.utc_model.json")
    message(FATAL_ERROR "Invalid startup must preserve first raw block without inventing UTC")
endif()
execute_process(COMMAND "${CMAKE_COMMAND}" -E env "MOCK_STREAM_CLOCK_SLIP_NS=10000000" "${EXE}"
    --config "${ROOT}/test.ini" --tle-dir "${SOURCE}/satellite_orbits/tle_data"
    --output "${ROOT}/clock_disagreement" --seconds 12 --sample-rate 1000000 --queue-blocks 1024 --max-lag-seconds 30 --save-iq 1
    RESULT_VARIABLE RC OUTPUT_VARIABLE OUT ERROR_VARIABLE ERR)
if(NOT RC EQUAL 1 OR NOT ERR MATCHES "SAMPLE_CLOCK_DISAGREEMENT")
    message(FATAL_ERROR "Persistent sample-clock disagreement must stop navigation: ${RC} ${OUT} ${ERR}")
endif()
file(READ "${ROOT}/clock_disagreement/capture.metadata.json" CLOCK_METADATA)
file(READ "${ROOT}/clock_disagreement/capture.sample_clock.csv" CLOCK_EVIDENCE)
file(SIZE "${ROOT}/clock_disagreement/capture.cu8" CLOCK_RAW)
if(CLOCK_RAW LESS 262144 OR NOT CLOCK_METADATA MATCHES "\"sample_clock_monitor_consistent\":false"
   OR NOT CLOCK_EVIDENCE MATCHES "SAMPLE_CLOCK_DISAGREEMENT")
    message(FATAL_ERROR "Clock disagreement must preserve raw, metadata and the failing delivery observation")
endif()
message(STATUS "Mock live capture no-solution/lag/overflow/discontinuity/startup/sample-clock/output guards passed; NOT a hardware or throughput test")
