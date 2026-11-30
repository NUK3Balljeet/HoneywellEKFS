#pragma once
#define HWA_VERSION "8.6.0-draft"
// New explicit protocol, NO persistent identity and NO EEPROM use.
const uint8_t BNO_ADDRESS=0x28,DPS_ADDRESS=0x77;
const uint8_t BNO_MODE=7,ACC_CFG=0x0D,MAG_CFG=0x0D,GYR_CFG0=0,GYR_CFG1=0,DPS_OS=3;
#ifndef HWA_POLL_US
#define HWA_POLL_US 50000UL
#endif
const uint32_t POLL_US=HWA_POLL_US,HEALTH_US=1000000UL,HEALTH_BUDGET_US=12000UL;
const uint32_t WIRE_TIMEOUT_US=5000UL,WAIT_US=200000UL,DPS_SERVICE_US=1000UL;
const uint32_t SERIAL_BAUD=115200UL;
// Register definitions cross-checked against bundled Adafruit_DPS310.h.
const uint8_t DPS_PRS=0x00,DPS_TMP=0x03,DPS_PCFG=0x06,DPS_TCFG=0x07,DPS_MEAS=0x08;
const uint8_t DPS_CFG=0x09,DPS_RESET=0x0C,DPS_ID=0x0D,DPS_SOURCE=0x28;
