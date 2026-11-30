#pragma once
// Acquisition settings, NOT measured hardware calibration.
#define HWA_VERSION "8.1.0"
#define HWA_ASSET "UNASSIGNED"
const uint8_t BNO_ADDRESS = 0x28, DPS_ADDRESS = 0x77;
const uint32_t POLL_US = 50000UL, WAIT_US = 200000UL;
const uint8_t BNO_MODE = 0x07; // AMG, non-fusion. No fused orientation emitted.
const uint8_t BNO_UNITS = 0x00, BNO_MAP = 0x24, BNO_SIGN = 0x00;
// Explicit page-1 register bytes, archived/read back. Physical rates/scales
// require bench verification, especially gyro resolution in non-fusion mode.
const uint8_t ACC_CFG = 0x0D, MAG_CFG = 0x0D, GYR_CFG0 = 0x00, GYR_CFG1 = 0x00;
const uint8_t DPS_OS = 3; // 8 samples; shift disabled; command mode, not background.
