
#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_BNO055.h>
#include <Adafruit_DPS310.h>
#include <math.h>

// ============================================
// HONEYWELL SENSOR DATA COLLECTION V1
// Arduino UNO R3
// BNO055 IMU: I2C address 0x28
// DPS310 Barometer: I2C address 0x77
// ============================================

Adafruit_BNO055 bno = Adafruit_BNO055(55, 0x28, &Wire);
Adafruit_DPS310 baro;

bool imuOK = false;
bool baroOK = false;
bool baselineSet = false;

float baselinePressure = 1013.25;

// ============================================
// PRINT 3-AXIS SENSOR DATA
// ============================================

void printVector(
  const __FlashStringHelper* name,
  imu::Vector<3> v,
  const __FlashStringHelper* unit
) {
  Serial.print(name);

  Serial.print(F("  X: "));
  Serial.print(v.x(), 2);

  Serial.print(F("  Y: "));
  Serial.print(v.y(), 2);

  Serial.print(F("  Z: "));
  Serial.print(v.z(), 2);

  Serial.print(F("  "));
  Serial.println(unit);
}

// ============================================
// SETUP
// ============================================

void setup() {

  Serial.begin(115200);
  Wire.begin();

  delay(1500);

  Serial.println();
  Serial.println(F("======================================"));
  Serial.println(F("     HONEYWELL SENSOR SYSTEM V1"));
  Serial.println(F("======================================"));

  // Initialize IMU
  imuOK = bno.begin();

  if (imuOK) {
    bno.setExtCrystalUse(true);
    Serial.println(F("BNO055 IMU: CONNECTED"));
  } else {
    Serial.println(F("BNO055 IMU: NOT DETECTED"));
  }

  // Initialize barometer
  baroOK = baro.begin_I2C(0x77);

  if (baroOK) {

    baro.configurePressure(
      DPS310_64HZ,
      DPS310_64SAMPLES
    );

    baro.configureTemperature(
      DPS310_64HZ,
      DPS310_64SAMPLES
    );

    Serial.println(F("DPS310 BAROMETER: CONNECTED"));

  } else {
    Serial.println(F("DPS310 BAROMETER: NOT DETECTED"));
  }

  Serial.println(F("======================================"));
  Serial.println();
}

// ============================================
// MAIN LOOP
// ============================================

void loop() {

  Serial.println();
  Serial.println(F("======================================"));
  Serial.println(F("       HONEYWELL LIVE READOUT"));
  Serial.println(F("======================================"));

  Serial.print(F("TIME: "));
  Serial.print(millis());
  Serial.println(F(" ms"));

  // ==========================================
  // IMU MEASUREMENTS
  // ==========================================

  if (imuOK) {

    imu::Vector<3> accel =
      bno.getVector(
        Adafruit_BNO055::VECTOR_ACCELEROMETER
      );

    imu::Vector<3> linear =
      bno.getVector(
        Adafruit_BNO055::VECTOR_LINEARACCEL
      );

    imu::Vector<3> gyro =
      bno.getVector(
        Adafruit_BNO055::VECTOR_GYROSCOPE
      );

    imu::Vector<3> mag =
      bno.getVector(
        Adafruit_BNO055::VECTOR_MAGNETOMETER
      );

    imu::Vector<3> orientation =
      bno.getVector(
        Adafruit_BNO055::VECTOR_EULER
      );

    // Acceleration
    Serial.println(F(""));
    Serial.println(F("[ ACCELEROMETER ]"));

    printVector(
      F("Accel"),
      accel,
      F("m/s^2")
    );

    printVector(
      F("Linear"),
      linear,
      F("m/s^2")
    );

    // Gyroscope
    Serial.println(F(""));
    Serial.println(F("[ GYROSCOPE ]"));

    printVector(
      F("Gyro"),
      gyro,
      F("deg/s")
    );

    // Magnetometer
    Serial.println(F(""));
    Serial.println(F("[ MAGNETOMETER ]"));

    printVector(
      F("Mag"),
      mag,
      F("uT")
    );

    // Orientation
    Serial.println(F(""));
    Serial.println(F("[ ORIENTATION ]"));

    Serial.print(F("Heading: "));
    Serial.print(orientation.x(), 2);
    Serial.println(F(" deg"));

    Serial.print(F("Roll:    "));
    Serial.print(orientation.z(), 2);
    Serial.println(F(" deg"));

    Serial.print(F("Pitch:   "));
    Serial.print(orientation.y(), 2);
    Serial.println(F(" deg"));

    // Calibration
    uint8_t sys, gyroCal, accelCal, magCal;

    bno.getCalibration(
      &sys,
      &gyroCal,
      &accelCal,
      &magCal
    );

    Serial.println(F(""));
    Serial.println(F("[ CALIBRATION : 0-3 ]"));

    Serial.print(F("System: "));
    Serial.println(sys);

    Serial.print(F("Gyroscope: "));
    Serial.println(gyroCal);

    Serial.print(F("Accelerometer: "));
    Serial.println(accelCal);

    Serial.print(F("Magnetometer: "));
    Serial.println(magCal);

  } else {
    Serial.println(F("IMU NOT AVAILABLE"));
  }

  // ==========================================
  // BAROMETER MEASUREMENTS
  // ==========================================

  Serial.println(F(""));
  Serial.println(F("[ ENVIRONMENT ]"));

  if (baroOK) {

    sensors_event_t temperatureEvent;
    sensors_event_t pressureEvent;

    if (baro.temperatureAvailable() &&
        baro.pressureAvailable()) {

      if (baro.getEvents(
        &temperatureEvent,
        &pressureEvent
      )) {

        float pressure = pressureEvent.pressure;
        float temperature = temperatureEvent.temperature;

        // Set initial pressure reference
        if (!baselineSet && pressure > 0) {
          baselinePressure = pressure;
          baselineSet = true;
        }

        Serial.print(F("Pressure: "));
        Serial.print(pressure, 2);
        Serial.println(F(" hPa"));

        Serial.print(F("Temperature: "));
        Serial.print(temperature, 2);
        Serial.println(F(" C"));

        if (baselineSet && pressure > 0) {

          float altitude =
            44330.0 *
            (1.0 - pow(
              pressure / baselinePressure,
              0.1903
            ));

          Serial.print(F("Relative Altitude: "));
          Serial.print(altitude, 2);
          Serial.println(F(" m"));
        }

      } else {
        Serial.println(F("BAROMETER READ FAILED"));
      }

    } else {
      Serial.println(F("WAITING FOR BAROMETER DATA"));
    }

  } else {
    Serial.println(F("BAROMETER NOT AVAILABLE"));
  }

  Serial.println(F("======================================"));

  delay(500);
}
