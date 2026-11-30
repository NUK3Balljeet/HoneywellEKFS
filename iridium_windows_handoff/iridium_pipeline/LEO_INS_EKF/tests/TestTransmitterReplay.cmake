file(READ "${OUTPUT}/last_output.txt" fixture)
string(STRIP "${fixture}" fixture)
execute_process(COMMAND "${REPLAY}" --input "${fixture}/navigation_doppler_observations.csv"
    --config "${fixture}/navigation_settings.ini" --output "${fixture}/replay"
    RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE error)
if(NOT result EQUAL 0)
    message(FATAL_ERROR "Frozen TX calibration replay failed: ${output} ${error}")
endif()
execute_process(COMMAND "${TEST_EXE}" --compare "${fixture}" "${fixture}/replay"
    RESULT_VARIABLE result OUTPUT_VARIABLE output ERROR_VARIABLE error)
if(NOT result EQUAL 0)
    message(FATAL_ERROR "Live/replay mismatch: ${output} ${error}")
endif()
message(STATUS "${output}")
