#include <Wire.h>
#include <Adafruit_BNO055.h>

constexpr uint8_t BNO_ADDRESS = 0x28;
constexpr uint32_t PERIOD_US = 40000;
constexpr uint8_t PAGE_ID = 0x07;
constexpr uint8_t ACC_CONFIG = 0x08;  // Page 1
constexpr uint8_t GYR_CONFIG_0 = 0x0A;  // Page 1
constexpr uint8_t ACC_SETTINGS = 0x05;  // Normal, 15.63 Hz BW, +/-4 g
constexpr uint8_t GYR_SETTINGS = 0x28;  // 12 Hz BW, +/-2000 deg/s
constexpr uint8_t TEMP = 0x34;  // Page 0, immediately followed by CALIB_STAT
constexpr uint8_t UNIT_SEL = 0x3B;
constexpr uint8_t OPR_MODE = 0x3D;
constexpr uint8_t TEMP_SOURCE = 0x40;
Adafruit_BNO055 bno(55, BNO_ADDRESS, &Wire);
uint32_t nextSample;
uint32_t slot;
bool recording = false;
bool ready = false;
bool announced = false;

bool readRegisters(uint8_t address, uint8_t *data, uint8_t count) {
  Wire.beginTransmission(BNO_ADDRESS);
  Wire.write(address);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(BNO_ADDRESS, count) != count) return false;
  for (uint8_t i = 0; i < count; ++i) data[i] = Wire.read();
  return true;
}

int16_t signedCount(const uint8_t *data) {
  return static_cast<int16_t>(uint16_t(data[0]) | (uint16_t(data[1]) << 8));
}

uint8_t crc8(const char *data, size_t length) {
  uint8_t crc = 0;
  for (size_t i = 0; i < length; ++i) {
    crc ^= static_cast<uint8_t>(data[i]);
    for (uint8_t bit = 0; bit < 8; ++bit) {
      crc = (crc & 0x80) ? (crc << 1) ^ 0x07 : crc << 1;
    }
  }
  return crc;
}

bool writeRegister(uint8_t address, uint8_t value) {
  Wire.beginTransmission(BNO_ADDRESS);
  Wire.write(address);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

bool registerMatches(uint8_t address, uint8_t expected, uint8_t mask = 0xFF) {
  uint8_t actual;
  return readRegisters(address, &actual, 1) && (actual & mask) == expected;
}

bool configureSensor() {
  // Configure and verify the filters in CONFIG mode before enabling AMG.
  if (!bno.begin(OPERATION_MODE_CONFIG) ||
      !registerMatches(OPR_MODE, OPERATION_MODE_CONFIG, 0x0F) ||
      !writeRegister(PAGE_ID, 1) ||
      !writeRegister(ACC_CONFIG, ACC_SETTINGS) ||
      !writeRegister(GYR_CONFIG_0, GYR_SETTINGS) ||
      !registerMatches(ACC_CONFIG, ACC_SETTINGS) ||
      !registerMatches(GYR_CONFIG_0, GYR_SETTINGS, 0x3F) ||
      !writeRegister(PAGE_ID, 0) ||
      !registerMatches(UNIT_SEL, 0, 0x13) ||  // m/s^2, deg/s, Celsius
      !writeRegister(TEMP_SOURCE, 1) ||
      !registerMatches(TEMP_SOURCE, 1, 0x03) ||
      !writeRegister(OPR_MODE, OPERATION_MODE_AMG)) return false;
  delay(30);  // Operating-mode transition, before acquisition only.
  return registerMatches(OPR_MODE, OPERATION_MODE_AMG, 0x0F);
}

void setup() {
  Serial.begin(115200);
  Serial.println(F("BOOT,ALLAN3"));
  Wire.begin();
#if defined(WIRE_HAS_TIMEOUT)
  Wire.setWireTimeout(3000, true);
#endif
  ready = configureSensor();
}

void loop() {
  if (Serial.available()) {
    const int command = Serial.read();
    // Respond once per idle session, even if multiple queries arrived during boot.
    if (command == '?' && !recording && !announced) {
      announced = true;
      if (ready) Serial.println(F("READY,ALLAN3"));
      else Serial.println(F("ERROR,BNO_INIT_OR_CONFIG"));
    }
    if (command == 'S' && ready && !recording) {
      slot = 0;
      nextSample = micros();
      recording = true;
    }
    if (command == 'X' && recording) {
      recording = false;
      announced = false;
    }
  }
  if (!recording) return;
  const uint32_t now = micros();
  if (static_cast<int32_t>(now - nextSample) < 0) return;
  const uint32_t slots = (now - nextSample) / PERIOD_US + 1;
  slot += slots;
  nextSample += slots * PERIOD_US;
  // One burst spans accelerometer, magnetometer and gyro output registers.
  uint8_t registers[18];
  uint8_t health[2];
  if (!readRegisters(0x08, registers, sizeof(registers)) ||
      !readRegisters(TEMP, health, sizeof(health))) return;

  char payload[80];  // Maximum payload is 76 ASCII bytes plus NUL.
  const int length = snprintf_P(payload, sizeof(payload),
      PSTR("IMU,%lu,%lu,%d,%d,%d,%d,%d,%d,%u,%d"),
      static_cast<unsigned long>(slot), static_cast<unsigned long>(now),
      signedCount(registers), signedCount(registers + 2), signedCount(registers + 4),
      signedCount(registers + 12), signedCount(registers + 14), signedCount(registers + 16),
      static_cast<unsigned int>(health[1]),
      static_cast<int>(static_cast<int8_t>(health[0])));
  if (length < 0 || static_cast<size_t>(length) >= sizeof(payload)) return;
  Serial.write(reinterpret_cast<const uint8_t *>(payload), length);
  Serial.write(',');
  Serial.print(crc8(payload, length));
  Serial.println(F(",END"));
}
