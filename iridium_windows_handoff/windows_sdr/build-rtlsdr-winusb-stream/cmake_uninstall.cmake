# http://www.vtk.org/Wiki/CMake_FAQ#Can_I_do_.22make_uninstall.22_with_CMake.3F

IF(NOT EXISTS "C:/Users/admiin/Desktop/Iridium_Windows_Handoff_20261124/iridium_windows_handoff/windows_sdr/build-rtlsdr-winusb-stream/install_manifest.txt")
  MESSAGE(FATAL_ERROR "Cannot find install manifest: \"C:/Users/admiin/Desktop/Iridium_Windows_Handoff_20261124/iridium_windows_handoff/windows_sdr/build-rtlsdr-winusb-stream/install_manifest.txt\"")
ENDIF(NOT EXISTS "C:/Users/admiin/Desktop/Iridium_Windows_Handoff_20261124/iridium_windows_handoff/windows_sdr/build-rtlsdr-winusb-stream/install_manifest.txt")

FILE(READ "C:/Users/admiin/Desktop/Iridium_Windows_Handoff_20261124/iridium_windows_handoff/windows_sdr/build-rtlsdr-winusb-stream/install_manifest.txt" files)
STRING(REGEX REPLACE "\n" ";" files "${files}")
FOREACH(file ${files})
  MESSAGE(STATUS "Uninstalling \"$ENV{DESTDIR}${file}\"")
  IF(EXISTS "$ENV{DESTDIR}${file}")
    EXEC_PROGRAM(
      "C:/Users/admiin/Desktop/Iridium_Windows_Handoff_20261124/iridium_windows_handoff/iridium_pipeline/LEO_INS_EKF/deps/cmake-3.31.6-windows-x86_64/bin/cmake.exe" ARGS "-E remove \"$ENV{DESTDIR}${file}\""
      OUTPUT_VARIABLE rm_out
      RETURN_VALUE rm_retval
      )
    IF(NOT "${rm_retval}" STREQUAL 0)
      MESSAGE(FATAL_ERROR "Problem when removing \"$ENV{DESTDIR}${file}\"")
    ENDIF(NOT "${rm_retval}" STREQUAL 0)
  ELSEIF(IS_SYMLINK "$ENV{DESTDIR}${file}")
    EXEC_PROGRAM(
      "C:/Users/admiin/Desktop/Iridium_Windows_Handoff_20261124/iridium_windows_handoff/iridium_pipeline/LEO_INS_EKF/deps/cmake-3.31.6-windows-x86_64/bin/cmake.exe" ARGS "-E remove \"$ENV{DESTDIR}${file}\""
      OUTPUT_VARIABLE rm_out
      RETURN_VALUE rm_retval
      )
    IF(NOT "${rm_retval}" STREQUAL 0)
      MESSAGE(FATAL_ERROR "Problem when removing \"$ENV{DESTDIR}${file}\"")
    ENDIF(NOT "${rm_retval}" STREQUAL 0)
  ELSE(EXISTS "$ENV{DESTDIR}${file}")
    MESSAGE(STATUS "File \"$ENV{DESTDIR}${file}\" does not exist.")
  ENDIF(EXISTS "$ENV{DESTDIR}${file}")
ENDFOREACH(file)
