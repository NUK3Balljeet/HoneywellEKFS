
#include <Wire.h>

void setup() {
  Serial.begin(115200);
  Wire.begin();

  delay(1000);
  Serial.println("Honeywell Sensor Test");
}

void loop() {
  byte count = 0;

  Serial.println("Scanning I2C devices...");

  for (byte address = 1; address < 127; address++) {
    Wire.beginTransmission(address);
    byte error = Wire.endTransmission();

    if (error == 0) {
      Serial.print("Device found at 0x");
      if (address < 16) Serial.print("0");
      Serial.println(address, HEX);
      count++;
    }
  }

  Serial.print("Total devices found: ");
  Serial.println(count);
  Serial.println();

  delay(3000);
}
