// PROPOSED Stage 8.4 derivative; compile-only, NEVER UPLOADED.

#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_BNO055.h>
#include <Adafruit_DPS310.h>
#include <math.h>
#include "PressureReference.h"
#if !defined(ARDUINO_AVR_UNO)
#error "Reviewed build target is arduino:avr:uno"
#endif

// ============================================
// HONEYWELL SENSOR DATA COLLECTOR V3
// Arduino UNO R3
// BNO055 IMU: 0x28
// DPS310 Barometer: 0x77
// Baud Rate: 115200
//
// Includes:
// - Accelerometer
// - Linear acceleration
// - Gyroscope (degrees/second)
// - Magnetometer
// - Heading, Roll, Pitch
// - Pressure, Temperature, Altitude
// - Calibration status
// - BNO055 fusion mode diagnostics
//
// CSV format is compatible with
// honeywell_logger.py
// ============================================

Adafruit_BNO055 bno(55, 0x28, &Wire);
Adafruit_DPS310 baro;

// Barometer variables
float pressure = NAN;
float temperature = NAN;
float altitude = NAN;
PressureReference pressureReference; // RAM only; not a calibrated reference covariance

// Diagnostic counter
unsigned int sampleCount = 0;

// ============================================
// CSV FLOAT OUTPUT
// ============================================

void field(float value) {
  Serial.print(value, 4);
  Serial.print(',');
}

// ============================================
// INITIALIZATION
// ============================================

void setup() {

  Serial.begin(115200);
  Wire.begin();

  delay(1000);

  Serial.println(F("HONEYWELL SENSOR SYSTEM V3-REFGUARD-0.1"));
  Serial.println(F("Initializing sensors..."));

  // Initialize BNO055
  if (!bno.begin()) {
    Serial.println(F("ERROR: BNO055 NOT FOUND"));
    while (1) {
      delay(1000);
    }
  }

  Serial.println(F("BNO055 CONNECTED"));

  // Initialize DPS310
  if (!baro.begin_I2C(0x77)) {
    Serial.println(F("ERROR: DPS310 NOT FOUND"));
    while (1) {
      delay(1000);
    }
  }

  baro.configurePressure(
    DPS310_16HZ,
    DPS310_16SAMPLES
  );

  baro.configureTemperature(
    DPS310_16HZ,
    DPS310_16SAMPLES
  );

  Serial.println(F("DPS310 CONNECTED"));

  // Display initial sensor operating mode
  uint8_t initialMode = bno.getMode();

  Serial.print(F("INITIAL_BNO_MODE,"));
  Serial.println(initialMode);

  Serial.println(F("HONEYWELL READY"));
}

// ============================================
// MAIN DATA COLLECTION LOOP
// ============================================

void loop() {

  unsigned long timestamp = millis();

  // ------------------------------------------
  // ACCELEROMETER
  // ------------------------------------------

  imu::Vector<3> acc = bno.getVector(
    Adafruit_BNO055::VECTOR_ACCELEROMETER
  );

  // ------------------------------------------
  // LINEAR ACCELERATION
  // ------------------------------------------

  imu::Vector<3> lin = bno.getVector(
    Adafruit_BNO055::VECTOR_LINEARACCEL
  );

  // ------------------------------------------
  // GYROSCOPE
  // ------------------------------------------

  imu::Vector<3> gyro = bno.getVector(
    Adafruit_BNO055::VECTOR_GYROSCOPE
  );

  // ------------------------------------------
  // MAGNETOMETER
  // ------------------------------------------

  imu::Vector<3> mag = bno.getVector(
    Adafruit_BNO055::VECTOR_MAGNETOMETER
  );

  // ------------------------------------------
  // ORIENTATION
  // ------------------------------------------

  imu::Vector<3> angles = bno.getVector(
    Adafruit_BNO055::VECTOR_EULER
  );

  float heading = angles.x();
  float roll = angles.z();
  float pitch = angles.y();

  // ------------------------------------------
  // CALIBRATION STATUS
  // ------------------------------------------

  uint8_t sys, gc, ac, mc;

  bno.getCalibration(
    &sys,
    &gc,
    &ac,
    &mc
  );

  // ------------------------------------------
  // BAROMETER
  // ------------------------------------------

  if (
    baro.temperatureAvailable() &&
    baro.pressureAvailable()
  ) {

    sensors_event_t tEvent;
    sensors_event_t pEvent;

    if (baro.getEvents(&tEvent, &pEvent)) {

      temperature = tEvent.temperature;
      pressure = pEvent.pressure;

      // Preserve current reported pressure/temperature even if implausible.
      // The baseline guard does not certify new conversions or change SI values.
      pressureReference.observe(pressure, temperature, timestamp, true);
      altitude = pressureReference.altitude(pressure, temperature);

    }
  }

  // ==========================================
  // CSV DATA OUTPUT
  // ==========================================

  Serial.print(F("DATA,"));

  // Timestamp
  Serial.print(timestamp);
  Serial.print(',');

  // Acceleration: m/s^2
  field(acc.x());
  field(acc.y());
  field(acc.z());

  // Linear acceleration: m/s^2
  field(lin.x());
  field(lin.y());
  field(lin.z());

  // Gyroscope: degrees/second
  field(gyro.x());
  field(gyro.y());
  field(gyro.z());

  // Magnetometer: microtesla
  field(mag.x());
  field(mag.y());
  field(mag.z());

  // Orientation: degrees
  field(heading);
  field(roll);
  field(pitch);

  // Environmental measurements
  field(pressure);
  field(temperature);
  field(altitude);

  // Calibration status
  Serial.print(sys);
  Serial.print(',');

  Serial.print(gc);
  Serial.print(',');

  Serial.print(ac);
  Serial.print(',');

  Serial.println(mc);

  // ==========================================
  // DIAGNOSTICS
  // Every 10 samples (~1 second)
  // ==========================================

  sampleCount++;

  if (sampleCount % 10 == 0) {

    uint8_t mode = bno.getMode();

    Serial.print(F("DIAG_MODE,"));
    Serial.println(mode);

    Serial.print(F("DIAG_PRESSURE_REF,"));
    Serial.print(pressureReference.ready() ? 1 : 0);
    Serial.print(','); Serial.print(pressureReference.reference, 4);
    Serial.print(','); Serial.print(pressureReference.windowVariance, 6);
    Serial.print(','); Serial.println(pressureReference.rejected);

    // Detect sustained zero heading
    // This is a warning, not proof of failure.
    if (
      heading == 0.0 &&
      sys == 0 &&
      mc == 0
    ) {

      Serial.println(
        F("DIAG_WARNING,HEADING_ZERO_UNCALIBRATED")
      );
    }
  }

  delay(100);
}
