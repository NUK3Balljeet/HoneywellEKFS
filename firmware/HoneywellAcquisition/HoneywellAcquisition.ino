// Honeywell acquisition 8.1: checked register transport using bundled sensor
// definitions. High-level getVector/getEvents hide failures; not used here.
// Never flashes itself, computes attitude, or labels BNO polls as conversions.
#include <Arduino.h>
#include <Wire.h>
#include <EEPROM.h>
#include <Adafruit_BNO055.h>
#include <Adafruit_DPS310.h>
#include <math.h>
#include <avr/wdt.h>
#include "Config.h"
#include "SensorMath.h"
#include "BuildIdentity.h"
#if !defined(ARDUINO_AVR_UNO)
#error This build profile is only compiled for arduino:avr:uno; verify any other board separately.
#endif

uint8_t resetFlags __attribute__((section(".noinit")));
void captureReset(void) __attribute__((naked,section(".init3")));
void captureReset(void) { resetFlags=MCUSR; MCUSR=0; wdt_disable(); }
uint32_t bootId=0,sequence=0,ioErrors=0,readFailures=0,timeouts=0,latePolls=0;
uint32_t lastLow=0,highTicks=0;
uint64_t nowUs() { uint32_t n=micros(); if(n<lastLow)++highTicks; lastLow=n; return (uint64_t(highTicks)<<32)|n; }
uint16_t crc;
void ch(char c) { Serial.write(c); crc=crcByte(crc,uint8_t(c)); }
void txt(const char *s) { while(*s)ch(*s++); }
void number(uint64_t n) { char b[21];uint8_t i=0;do { b[i++]=char('0'+n%10);n/=10; }while(n);while(i)ch(b[--i]); }
void integerField(int32_t n) { ch(',');if(n<0){ch('-');number(uint32_t(-(int64_t)n));}else number(n); }
void tickField(uint64_t n) { ch(',');number(n); }
void floatField(float value) { ch(',');if(!isfinite(value)){txt("NA");return;}char b[32];dtostrf(value,1,6,b);txt(b); }
void finish() { Serial.write('*');char b[5];snprintf(b,sizeof(b),"%04X",crc);Serial.print(b);Serial.write('\n');
  if(sequence==0){while(true)delay(1000);} // Never emit a wrapped sequence in one boot.
}
void prefix(char kind) { crc=0xFFFF;txt("HWA1,");ch(kind);tickField(bootId);tickField(sequence++);tickField(nowUs()); }
void meta(const char *key,const char *value) { prefix('M');ch(',');txt(key);ch(',');txt(value);finish(); }
void metaNumber(const char *key,uint32_t n) { prefix('M');ch(',');txt(key);tickField(n);finish(); }
bool readReg(uint8_t address,uint8_t reg,uint8_t *out,uint8_t size) {
  Wire.beginTransmission(address);Wire.write(reg);
  if(Wire.endTransmission(false)!=0){++ioErrors;return false;}
  uint8_t got=Wire.requestFrom(address,size);
  if(got!=size){while(Wire.available())Wire.read();++ioErrors;return false;}
  for(uint8_t k=0;k<size;k++)out[k]=Wire.read();
  if(Wire.getWireTimeoutFlag()){Wire.clearWireTimeoutFlag();++ioErrors;return false;}
  return true;
}
bool writeReg(uint8_t address,uint8_t reg,uint8_t value) {
  Wire.beginTransmission(address);Wire.write(reg);Wire.write(value);
  if(Wire.endTransmission()!=0 || Wire.getWireTimeoutFlag()) {Wire.clearWireTimeoutFlag();++ioErrors;return false;}return true;
}
bool setChecked(uint8_t addr,uint8_t reg,uint8_t value) {
  uint8_t actual;return writeReg(addr,reg,value)&&readReg(addr,reg,&actual,1)&&actual==value;
}
bool waitStatus(uint8_t mask) {
  uint64_t begin=nowUs();uint8_t s;
  while(nowUs()-begin<WAIT_US){if(!readReg(DPS_ADDRESS,DPS310_MEASCFG,&s,1))return false;if((s&mask)==mask)return true;delay(1);}
  ++timeouts;return false;
}
// Two-slot EEPROM boot journal, CRC and commit byte written last. The board
// has no verified unique unit ID; host run UUID + boot + segment identify epochs.
bool bootCounter() {
  const uint16_t base=EEPROM.length()-16; // Reserve LAST 16 bytes, not legacy offsets at address zero.
  uint32_t best=0;int8_t active=-1;
  for(uint8_t slot=0;slot<2;slot++) {
    uint8_t p[7];for(uint8_t k=0;k<7;k++)p[k]=EEPROM.read(base+slot*8+k);
    uint16_t c=0xFFFF;for(uint8_t k=0;k<4;k++)c=crcByte(c,p[k]);
    uint32_t n=uint32_t(p[0])|(uint32_t(p[1])<<8)|(uint32_t(p[2])<<16)|(uint32_t(p[3])<<24);
    if(p[6]==0xA5&&c==(uint16_t(p[4])|(uint16_t(p[5])<<8))&&n>best){best=n;active=slot;}
  }
  if(best==0xFFFFFFFFUL)return false;
  bootId=best+1;uint8_t slot=active==0?1:0,p[6];uint16_t c=0xFFFF;
  for(uint8_t k=0;k<4;k++){p[k]=uint8_t(bootId>>(8*k));c=crcByte(c,p[k]);}
  p[4]=uint8_t(c);p[5]=uint8_t(c>>8);EEPROM.update(base+slot*8+6,0);
  for(uint8_t k=0;k<6;k++)EEPROM.update(base+slot*8+k,p[k]);EEPROM.update(base+slot*8+6,0xA5);
  for(uint8_t k=0;k<6;k++)if(EEPROM.read(base+slot*8+k)!=p[k])return false;
  return EEPROM.read(base+slot*8+6)==0xA5;
}
bool bnoEnabled=false,dpsEnabled=false;
DpsCoefficients coef;
uint8_t dpsState=0,dpsStatus=0,dpsNew=0;
uint32_t dpsId=0;
int32_t rawT=0,rawP=0,pendingT=0;
float tempC=NAN,pressurePa=NAN;
uint64_t tCmd=0,tReady=0,pCmd=0,pReady=0;
bool startDps(uint8_t command) {
  // Read old output to clear ready, then verify LOW before commanding.
  uint8_t discard[3],s;uint8_t reg=command==2?DPS310_TMPB2:DPS310_PRSB2,bit=command==2?0x20:0x10;
  if(!readReg(DPS_ADDRESS,reg,discard,3)||!readReg(DPS_ADDRESS,DPS310_MEASCFG,&s,1)||(s&bit))return false;
  uint64_t timestamp=nowUs();if(!writeReg(DPS_ADDRESS,DPS310_MEASCFG,command))return false;
  if(command==2)tCmd=timestamp;else pCmd=timestamp;return true;
}
void dpsStep() {
  dpsNew=0;if(!dpsEnabled)return;
  if(dpsState==0){if(startDps(2))dpsState=1;else {++readFailures;dpsEnabled=false;}return;}
  if(!readReg(DPS_ADDRESS,DPS310_MEASCFG,&dpsStatus,1)){++readFailures;dpsEnabled=false;return;}
  uint8_t bit=dpsState==1?0x20:0x10;
  uint64_t cmd=dpsState==1?tCmd:pCmd;
  if(!(dpsStatus&bit)){if(nowUs()-cmd>WAIT_US){++timeouts;dpsEnabled=false;}return;}
  uint8_t p[3],after;
  uint64_t ready=nowUs();
  if(!readReg(DPS_ADDRESS,dpsState==1?DPS310_TMPB2:DPS310_PRSB2,p,3)||
     !readReg(DPS_ADDRESS,DPS310_MEASCFG,&after,1)||(after&bit)){++readFailures;dpsEnabled=false;return;}
  int32_t raw=signedBits((uint32_t(p[0])<<16)|(uint16_t(p[1])<<8)|p[2],24);
  if(dpsState==1){pendingT=raw;tReady=ready;if(startDps(1))dpsState=2;else {++readFailures;dpsEnabled=false;}}
  else {rawT=pendingT;rawP=raw;pReady=ready;coef.compensate(rawT,rawP,tempC,pressurePa);
    if(!isfinite(tempC)||!isfinite(pressurePa)||pressurePa<=0){++readFailures;dpsEnabled=false;return;}
    if(dpsId==0xFFFFFFFFUL){++readFailures;dpsEnabled=false;return;}
    ++dpsId;dpsNew=1;dpsState=0;}
}
void setup() {
  Serial.begin(115200);Wire.begin();Wire.setClock(100000);Wire.setWireTimeout(25000,true);
  if(!bootCounter()){while(true){meta("fatal","boot_journal_failure");delay(1000);}}
  delay(800);
  meta("firmware",HWA_VERSION);meta("build",HWA_BUILD_ID);meta("asset",HWA_ASSET);
  meta("board_profile","arduino_avr_uno");meta("time_semantics","MCU_observation_bounds_not_conversion_epochs");
  meta("bno_freshness","unknown_poll_not_conversion");meta("units","acc_counts100_nominal_gyro_counts16_nominal_mag_counts16_pressurePa_temperatureC");
  metaNumber("reset_flags",resetFlags);metaNumber("poll_us",POLL_US);
  uint8_t identity[7];
  bnoEnabled=readReg(BNO_ADDRESS,0,identity,7)&&identity[0]==0xA0;
  if(bnoEnabled){
    for(uint8_t k=0;k<7;k++){char name[12];snprintf(name,sizeof(name),"bno_id_%u",k);metaNumber(name,identity[k]);}
    bnoEnabled=writeReg(BNO_ADDRESS,0x3D,0);delay(25);
    bnoEnabled=bnoEnabled&&setChecked(BNO_ADDRESS,0x07,0)&&setChecked(BNO_ADDRESS,0x3E,0)&&setChecked(BNO_ADDRESS,0x3F,0)&&
      setChecked(BNO_ADDRESS,0x3B,BNO_UNITS)&&setChecked(BNO_ADDRESS,0x41,BNO_MAP)&&setChecked(BNO_ADDRESS,0x42,BNO_SIGN)&&
      setChecked(BNO_ADDRESS,0x07,1)&&setChecked(BNO_ADDRESS,0x08,ACC_CFG)&&setChecked(BNO_ADDRESS,0x09,MAG_CFG)&&
      setChecked(BNO_ADDRESS,0x0A,GYR_CFG0)&&setChecked(BNO_ADDRESS,0x0B,GYR_CFG1)&&setChecked(BNO_ADDRESS,0x07,0);
    uint8_t offsets[22];
    bnoEnabled=bnoEnabled&&readReg(BNO_ADDRESS,0x55,offsets,22);
    if(bnoEnabled)for(uint8_t k=0;k<22;k++){char name[16];snprintf(name,sizeof(name),"bno_offset_%u",k);metaNumber(name,offsets[k]);}
    bnoEnabled=bnoEnabled&&writeReg(BNO_ADDRESS,0x3D,BNO_MODE);delay(25);
    uint8_t actual=0;bnoEnabled=bnoEnabled&&readReg(BNO_ADDRESS,0x3D,&actual,1)&&actual==BNO_MODE;
  }
  metaNumber("acc_cfg",ACC_CFG);metaNumber("mag_cfg",MAG_CFG);metaNumber("gyr_cfg0",GYR_CFG0);metaNumber("gyr_cfg1",GYR_CFG1);
  uint8_t id=0,coeffs[18],source=0;
  dpsEnabled=readReg(DPS_ADDRESS,DPS310_PRODREVID,&id,1)&&id==0x10;
  if(dpsEnabled){
    dpsEnabled=writeReg(DPS_ADDRESS,DPS310_RESET,0x89);delay(15);
    dpsEnabled=dpsEnabled&&waitStatus(0xC0)&&readReg(DPS_ADDRESS,0x10,coeffs,18)&&
      readReg(DPS_ADDRESS,DPS310_TMPCOEFSRCE,&source,1)&&setChecked(DPS_ADDRESS,DPS310_PRSCFG,DPS_OS)&&
      setChecked(DPS_ADDRESS,DPS310_TMPCFG,(source&0x80)|DPS_OS)&&setChecked(DPS_ADDRESS,DPS310_CFGREG,0)&&
      writeReg(DPS_ADDRESS,DPS310_MEASCFG,0);
    if(dpsEnabled){coef.decode(coeffs);for(uint8_t k=0;k<18;k++){char name[14];snprintf(name,sizeof(name),"dps_coef_%u",k);metaNumber(name,coeffs[k]);}}
  }
  metaNumber("dps_id",id);metaNumber("dps_temp_source",source);metaNumber("dps_os",DPS_OS);
  metaNumber("bno_init_ok",bnoEnabled);metaNumber("dps_init_ok",dpsEnabled);meta("metadata_end","1");
}
void loop() {
  static uint64_t deadline=nowUs();uint64_t tick=nowUs();
  if(tick<deadline)return;
  if(tick-deadline>=POLL_US)latePolls+=(tick-deadline)/POLL_US;
  deadline=tick+POLL_US;
  uint8_t raw[18],health[5],conf[10];bool ok=false;uint64_t bStart=nowUs(),bEnd;
  if(bnoEnabled){ok=readReg(BNO_ADDRESS,0x08,raw,18)&&readReg(BNO_ADDRESS,0x34,health,5)&&readReg(BNO_ADDRESS,0x39,conf,10);if(!ok)++readFailures;}
  bEnd=nowUs();dpsStep();
  prefix('D');tickField(bStart);tickField(bEnd);integerField(ok);
  // Original integer counts retained, never NaN-as-zero.
  for(uint8_t k=0;k<9;k++){ch(',');if(ok){int16_t n=int16_t(uint16_t(raw[2*k])|(uint16_t(raw[2*k+1])<<8));if(n<0){ch('-');number(uint32_t(-(int32_t)n));}else number(n);}else txt("NA");}
  // Original BNO register order is ACC, MAG, GYRO; schema maps it explicitly.
  for(uint8_t k=0;k<5;k++){ch(',');if(ok)number(health[k]);else txt("NA");}
  for(uint8_t k=0;k<10;k++){ch(',');if(ok)number(conf[k]);else txt("NA");}
  integerField(-1); // BNO freshness unknown, never a conversion sequence.
  integerField(dpsEnabled);integerField(dpsState);integerField(dpsStatus);integerField(dpsNew);tickField(dpsId);
  if(dpsId){integerField(rawT);integerField(rawP);floatField(tempC);floatField(pressurePa);}
  else {txt(",NA,NA,NA,NA");}
  tickField(tCmd);tickField(tReady);tickField(pCmd);tickField(pReady);
  tickField(ioErrors);tickField(readFailures);tickField(timeouts);tickField(latePolls);finish();
}
