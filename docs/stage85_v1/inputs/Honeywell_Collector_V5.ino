#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_BNO055.h>
#include <Adafruit_DPS310.h>
#include <math.h>

// HONEYWELL V5 | UNO R3 | BNO055 0x28 | DPS310 0x77
// CSV telemetry at a TARGET of 25 Hz (actual rate measured by dashboard).
// All BNO055 vectors are separate I2C reads, not truly simultaneous.
// Gyro from Adafruit getVector() is DEGREES/SECOND.
// Serial: 115200 baud. Python dashboard V5 must match.

Adafruit_BNO055 bno(55, 0x28, &Wire);
Adafruit_DPS310 baro;
const unsigned long SAMPLE_PERIOD_US = 40000UL; // nominal 25 Hz
unsigned long nextSample = 0;
uint32_t sequence = 0;

float pressure = NAN, temperature = NAN, relativeAlt = NAN;
float referencePressure = NAN;
float refSum = 0, refMin = 2000, refMax = 0;
uint8_t refCount = 0;
bool baroNew = false;
uint8_t sysStatus = 0, selfTest = 0, sysError = 0;

void printF(float value) {
  if (isfinite(value)) Serial.print(value, 3);
  else Serial.print(F("nan"));
  Serial.write(',');
}
void printV(imu::Vector<3> v) {
  printF(v.x()); printF(v.y()); printF(v.z());
}

void updatePressure() {
  baroNew = false;
  if (!baro.temperatureAvailable() || !baro.pressureAvailable()) return;
  sensors_event_t te, pe;
  if (!baro.getEvents(&te, &pe)) return;
  float p = pe.pressure, t = te.temperature;
  // Invalid readings should NEVER establish the reference.
  if (!isfinite(p) || !isfinite(t) || p < 300 || p > 1100 ||
      t < -40 || t > 85) {
    pressure = NAN;
    temperature = NAN;
    relativeAlt = NAN;
    refCount = 0;
    refSum = 0;
    return;
  }
  baroNew = true;
  pressure = p;
  temperature = t;
  if (!isfinite(referencePressure)) {
    if (refCount == 0) { refMin = p; refMax = p; refSum = 0; }
    if (p < refMin) refMin = p;
    if (p > refMax) refMax = p;
    refSum += p;
    refCount++;
    if (refMax - refMin > 0.30f) {
      refCount = 0; refSum = 0;
    } else if (refCount >= 20) {
      referencePressure = refSum / refCount;
      Serial.print(F("INFO,BARO_REFERENCE_HPA,"));
      Serial.println(referencePressure, 3);
    }
  }
  if (isfinite(referencePressure)) {
    relativeAlt = 44330.0f * (1.0f - pow(p / referencePressure, 0.1903f));
  } else relativeAlt = NAN;
}

void setup() {
  Serial.begin(115200);
  Wire.begin();
  delay(1000);
  if (!bno.begin()) { Serial.println(F("ERROR,BNO055_NOT_FOUND")); while (1) delay(1000); }
  if (!baro.begin_I2C(0x77)) { Serial.println(F("ERROR,DPS310_NOT_FOUND")); while (1) delay(1000); }
  baro.configurePressure(DPS310_16HZ, DPS310_16SAMPLES);
  baro.configureTemperature(DPS310_16HZ, DPS310_16SAMPLES);
  Serial.println(F("INFO,HONEYWELL_V5_READY"));
  // BNO055 system status is read occasionally; getMode() is library cached mode.
  nextSample = micros();
}

void loop() {
  unsigned long now = micros();
  if ((long)(now - nextSample) < 0) return;
  nextSample = now + SAMPLE_PERIOD_US; // no catch-up bursts
  uint32_t stampUs = micros();
  ++sequence;

  imu::Vector<3> acc = bno.getVector(Adafruit_BNO055::VECTOR_ACCELEROMETER);
  imu::Vector<3> gyro = bno.getVector(Adafruit_BNO055::VECTOR_GYROSCOPE);
  imu::Vector<3> mag = bno.getVector(Adafruit_BNO055::VECTOR_MAGNETOMETER);
  imu::Vector<3> lin = bno.getVector(Adafruit_BNO055::VECTOR_LINEARACCEL);
  imu::Vector<3> gravity = bno.getVector(Adafruit_BNO055::VECTOR_GRAVITY);
  imu::Vector<3> euler = bno.getVector(Adafruit_BNO055::VECTOR_EULER);
  imu::Quaternion quat = bno.getQuat(); // w,x,y,z
  uint8_t cs, cg, ca, cm;
  bno.getCalibration(&cs, &cg, &ca, &cm);
  if (sequence % 25UL == 1UL) bno.getSystemStatus(&sysStatus, &selfTest, &sysError);
  updatePressure();

  // 36 numeric fields after DATA: seq,t_us,acc3,gyro3,mag3,linear3,gravity3,
  // q4,heading,roll,pitch,pressure,temp,relalt,baro_new,
  // cal4,sys_status,self_test,sys_error,ref_pressure.
  Serial.print(F("DATA,"));
  Serial.print(sequence); Serial.write(',');
  Serial.print(stampUs); Serial.write(',');
  printV(acc); printV(gyro); printV(mag); printV(lin); printV(gravity);
  printF(quat.w()); printF(quat.x()); printF(quat.y()); printF(quat.z());
  printF(euler.x()); printF(euler.z()); printF(euler.y());
  printF(pressure); printF(temperature); printF(relativeAlt);
  Serial.print(baroNew ? 1 : 0); Serial.write(',');
  Serial.print(cs); Serial.write(',');
  Serial.print(cg); Serial.write(',');
  Serial.print(ca); Serial.write(',');
  Serial.print(cm); Serial.write(',');
  Serial.print(sysStatus); Serial.write(',');
  Serial.print(selfTest); Serial.write(',');
  Serial.print(sysError); Serial.write(',');
  printF(referencePressure); // trailing comma removed with final EMPTY sentinel below
  Serial.println(F("END"));
}
