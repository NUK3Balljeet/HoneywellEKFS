// Stage 8.6: HWA2 observation telemetry, NEVER a conversion timestamp/ID for BNO.
// No vendor-library mutation, EEPROM, fusion output or serial receive commands.
#include <Arduino.h>
#include <Wire.h>
#include <math.h>
#include "Config.h"
#include "TimingCore.h"
#include "BuildIdentity.h"
#if !defined(ARDUINO_AVR_UNO)
#error Only arduino:avr:uno is reviewed by this profile.
#endif

ExtendedClock clock86;PollSchedule schedule86;FrameBuffer tx;
uint64_t nowUs(){return clock86.update(micros());}
uint32_t sequence=0,polls=0,ioErrors=0,readFailures=0,timeouts=0,txDrops=0,txOverflows=0,healthDeferrals=0;
bool bnoEnabled=false,dpsEnabled=false,exhausted=false;
uint8_t resetFlags=0;
#ifdef __AVR__
#include <avr/wdt.h>
uint8_t savedResetFlags __attribute__((section(".noinit")));
void captureReset86(void) __attribute__((naked,section(".init3")));
void captureReset86(void){savedResetFlags=MCUSR;MCUSR=0;wdt_disable();}
#endif

bool readReg(uint8_t address,uint8_t reg,uint8_t *out,uint8_t size){
  Wire.clearWireTimeoutFlag();Wire.beginTransmission(address);Wire.write(reg);
  uint8_t code=Wire.endTransmission(false);bool addressTimed=Wire.getWireTimeoutFlag();
  if(code||addressTimed){++ioErrors;if(addressTimed)++timeouts;Wire.clearWireTimeoutFlag();return false;}
  uint8_t got=Wire.requestFrom(address,size);
  bool timed=Wire.getWireTimeoutFlag();
  if(got!=size||timed){while(Wire.available())Wire.read();Wire.clearWireTimeoutFlag();++ioErrors;if(timed)++timeouts;return false;}
  for(uint8_t i=0;i<size;i++)out[i]=Wire.read();return true;
}
bool writeReg(uint8_t address,uint8_t reg,uint8_t value){
  Wire.clearWireTimeoutFlag();Wire.beginTransmission(address);Wire.write(reg);Wire.write(value);
  uint8_t code=Wire.endTransmission();bool timed=Wire.getWireTimeoutFlag();
  if(code||timed){Wire.clearWireTimeoutFlag();++ioErrors;if(timed)++timeouts;return false;}return true;
}
bool checked(uint8_t a,uint8_t r,uint8_t v){uint8_t actual;return writeReg(a,r,v)&&readReg(a,r,&actual,1)&&actual==v;}
void pumpTx(){
  if(!tx.active)return;int room=Serial.availableForWrite();uint8_t budget=32;
  while(room-->0&&budget--&&tx.position<tx.size)Serial.write(tx.bytes[tx.position++]);
  if(tx.position==tx.size)tx.active=false;
}
bool prefix(char kind){
  if(sequence==0xFFFFFFFFUL){exhausted=true;return false;}
  tx.begin();tx.text("HWA2,");tx.put(kind);tx.field(0);tx.field(sequence++);tx.field(nowUs());return true;
}
void flashText(const __FlashStringHelper *p){const char *s=(const char*)p;char c;while((c=pgm_read_byte(s++)))tx.put(c);}
void meta(const __FlashStringHelper *key,const __FlashStringHelper *value){
  if(!prefix('M'))return;tx.put(',');flashText(key);tx.put(',');flashText(value);tx.finish();
  while(tx.active){pumpTx();nowUs();} // SETUP ONLY; sampling has not started.
}
void metaNumber(const char *key,uint32_t value){
  if(!prefix('M'))return;tx.put(',');tx.text(key);tx.field(value);tx.finish();while(tx.active){pumpTx();nowUs();}
}
void floatField(float value){
  tx.put(',');if(!isfinite(value)||fabs(value)>1.0e9f){tx.text("NA");return;}
  char text[32];dtostrf(value,1,4,text);tx.text(text);
}

uint8_t healthRaw[3]={0},healthConf[11]={0},pendingHealth[3]={0},healthStage=0;
bool healthValid=false;uint64_t healthTick=0,healthDue=0;
void healthStep(){
  uint64_t now=nowUs();if(!bnoEnabled||now<healthDue)return;
  if(schedule86.next<=now||schedule86.next-now<HEALTH_BUDGET_US){++healthDeferrals;return;}
  bool ok;
  if(healthStage==0){
    // Temp/cal/self-test only. INT_STA 0x37 is CLEAR-ON-READ and is NOT polled.
    ok=readReg(BNO_ADDRESS,0x34,pendingHealth,3);
    if(ok){healthStage=1;return;}
  }else{
    uint8_t config[11];ok=readReg(BNO_ADDRESS,0x38,config,11);
    if(ok){for(uint8_t k=0;k<3;k++)healthRaw[k]=pendingHealth[k];for(uint8_t k=0;k<11;k++)healthConf[k]=config[k];healthTick=nowUs();healthValid=true;}
  }
  if(!ok){++readFailures;healthValid=false;}
  healthStage=0;healthDue=nowUs()+HEALTH_US;
}

DpsCoefficients coefficients;uint8_t dpsState=0,dpsStatus=0;uint32_t dpsId=0,queuedDpsId=0;
int32_t rawT=0,rawP=0,pendingT=0;float tempC=NAN,pressurePa=NAN;
uint64_t pendingTCmd=0,pendingTReady=0,pendingPCmd=0,nextDps=0;
// Committed pair bounds stay paired with cached values during the next conversion.
uint64_t tCmd=0,tReady=0,pCmd=0,pReady=0;
bool startDps(uint8_t command){
  uint8_t old[3],status;uint8_t reg=command==2?DPS_TMP:DPS_PRS,bit=command==2?0x20:0x10;
  if(!readReg(DPS_ADDRESS,reg,old,3)||!readReg(DPS_ADDRESS,DPS_MEAS,&status,1)||(status&bit))return false;
  uint64_t tick=nowUs();if(!writeReg(DPS_ADDRESS,DPS_MEAS,command))return false;
  if(command==2)pendingTCmd=tick;else pendingPCmd=tick;return true;
}
void dpsStep(){
  uint64_t now=nowUs();if(!dpsEnabled||now<nextDps)return;nextDps=now+DPS_SERVICE_US;
  if(!dpsState){
    if(dpsId!=queuedDpsId)return; // one pending pair; retain it through TX backpressure
    if(startDps(2))dpsState=1;else{++readFailures;dpsEnabled=false;}return;
  }
  if(!readReg(DPS_ADDRESS,DPS_MEAS,&dpsStatus,1)){++readFailures;dpsEnabled=false;return;}
  uint8_t bit=dpsState==1?0x20:0x10;uint64_t cmd=dpsState==1?pendingTCmd:pendingPCmd;
  if(!(dpsStatus&bit)){if(nowUs()-cmd>WAIT_US){++timeouts;dpsEnabled=false;}return;}
  uint8_t bytes[3],after;uint64_t ready=nowUs();
  if(!readReg(DPS_ADDRESS,dpsState==1?DPS_TMP:DPS_PRS,bytes,3)||!readReg(DPS_ADDRESS,DPS_MEAS,&after,1)||(after&bit)){++readFailures;dpsEnabled=false;return;}
  int32_t raw=signedBits((uint32_t(bytes[0])<<16)|(uint16_t(bytes[1])<<8)|bytes[2],24);
  if(dpsState==1){pendingT=raw;pendingTReady=ready;if(startDps(1))dpsState=2;else{++readFailures;dpsEnabled=false;}}
  else{
    float candidateT,candidateP;coefficients.compensate(pendingT,raw,candidateT,candidateP);
    if(!isfinite(candidateT)||!isfinite(candidateP)||candidateP<=0||fabs(candidateT)>1.0e9f||fabs(candidateP)>1.0e9f||dpsId==0xFFFFFFFFUL){++readFailures;dpsEnabled=false;return;}
    rawT=pendingT;rawP=raw;tempC=candidateT;pressurePa=candidateP;
    tCmd=pendingTCmd;tReady=pendingTReady;pCmd=pendingPCmd;pReady=ready;++dpsId;dpsState=0;
  }
}

void sample(){
  ++polls;
  uint64_t begin=nowUs();uint32_t aDuration=0,mOffset=0,mDuration=0,gOffset=0,gDuration=0;
  uint8_t values[18],mask=0;
  if(bnoEnabled){
    bool a=readReg(BNO_ADDRESS,0x08,values,6);aDuration=uint32_t(nowUs()-begin);if(a)mask|=1;else ++readFailures;
    mOffset=uint32_t(nowUs()-begin);bool m=readReg(BNO_ADDRESS,0x0E,values+6,6);mDuration=uint32_t(nowUs()-begin)-mOffset;if(m)mask|=2;else ++readFailures;
    gOffset=uint32_t(nowUs()-begin);bool g=readReg(BNO_ADDRESS,0x14,values+12,6);gDuration=uint32_t(nowUs()-begin)-gOffset;if(g)mask|=4;else ++readFailures;
  }
  if(tx.active){++txDrops;if(sequence!=0xFFFFFFFFUL)++sequence;else exhausted=true;return;}
  if(!prefix('D'))return;
  tx.field(polls);tx.field(begin);tx.field(aDuration);tx.field(mOffset);tx.field(mDuration);tx.field(gOffset);tx.field(gDuration);tx.field(mask);
  for(uint8_t k=0;k<9;k++){
    if(mask&(1<<(k/3)))tx.signedField(int16_t(uint16_t(values[2*k])|(uint16_t(values[2*k+1])<<8)));
    else tx.text(",NA");
  }
  tx.field(healthTick);tx.field(healthValid);
  // Calibration/temp and configuration readbacks are cached, with explicit age.
  const uint8_t h[13]={healthRaw[0],healthRaw[1],healthRaw[2],healthConf[0],healthConf[1],healthConf[2],healthConf[3],healthConf[5],healthConf[6],healthConf[7],healthConf[8],healthConf[9],healthConf[10]};
  for(uint8_t k=0;k<13;k++){if(healthValid)tx.field(h[k]);else tx.text(",NA");}
  bool fresh=dpsEnabled&&dpsId&&dpsId!=queuedDpsId;
  tx.field(dpsEnabled);tx.field(dpsState);tx.field(dpsStatus);tx.field(fresh);tx.field(dpsId);
  if(dpsId){tx.signedField(rawT);tx.signedField(rawP);floatField(tempC);floatField(pressurePa);}else tx.text(",NA,NA,NA,NA");
  tx.field(tCmd);tx.field(tReady);tx.field(pCmd);tx.field(pReady);
  tx.field(ioErrors);tx.field(readFailures);tx.field(timeouts);tx.field(schedule86.missed);tx.field(txDrops);tx.field(txOverflows);tx.field(healthDeferrals);
  if(tx.finish()){if(fresh)queuedDpsId=dpsId;}else ++txOverflows;
}

bool startupReady(){uint64_t start=nowUs();uint8_t s;while(nowUs()-start<WAIT_US){if(!readReg(DPS_ADDRESS,DPS_MEAS,&s,1))return false;if((s&0xC0)==0xC0)return true;delay(1);}++timeouts;return false;}
void setup(){
  Serial.begin(SERIAL_BAUD);Wire.begin();Wire.setClock(100000);Wire.setWireTimeout(WIRE_TIMEOUT_US,true);
#ifdef __AVR__
  resetFlags=savedResetFlags;
#endif
  delay(800);meta(F("firmware"),F(HWA_VERSION));meta(F("build"),F(HWA_BUILD_ID));
  meta(F("boot_identity"),F("nonpersistent_RAM_host_session_required"));meta(F("time_semantics"),F("MCU_read_observation_bounds_NOT_conversion_epochs"));
  meta(F("bno_freshness"),F("UNKNOWN_no_DRDY_verified"));meta(F("units"),F("integer_counts_nominal_acc100_gyro16_mag16_pressurePa_tempC"));
  metaNumber("poll_us",POLL_US);metaNumber("health_us",HEALTH_US);metaNumber("wire_timeout_us",WIRE_TIMEOUT_US);metaNumber("baud",SERIAL_BAUD);metaNumber("reset_flags",resetFlags);
  uint8_t id[7];bnoEnabled=readReg(BNO_ADDRESS,0,id,7)&&id[0]==0xA0;
  if(bnoEnabled){
    for(uint8_t k=0;k<7;k++){char key[16];snprintf(key,sizeof(key),"bno_id_%u",k);metaNumber(key,id[k]);}
    bnoEnabled=writeReg(BNO_ADDRESS,0x3D,0);delay(25);
    bnoEnabled=bnoEnabled&&checked(BNO_ADDRESS,7,0)&&checked(BNO_ADDRESS,0x3E,0)&&checked(BNO_ADDRESS,0x3F,0)&&checked(BNO_ADDRESS,0x3B,0)&&checked(BNO_ADDRESS,0x41,0x24)&&checked(BNO_ADDRESS,0x42,0)&&
      checked(BNO_ADDRESS,7,1)&&checked(BNO_ADDRESS,8,ACC_CFG)&&checked(BNO_ADDRESS,9,MAG_CFG)&&checked(BNO_ADDRESS,10,GYR_CFG0)&&checked(BNO_ADDRESS,11,GYR_CFG1)&&checked(BNO_ADDRESS,7,0);
    uint8_t offsets[22];bnoEnabled=bnoEnabled&&readReg(BNO_ADDRESS,0x55,offsets,22);
    if(bnoEnabled)for(uint8_t k=0;k<22;k++){char key[16];snprintf(key,sizeof(key),"bno_offset_%u",k);metaNumber(key,offsets[k]);}
    bnoEnabled=bnoEnabled&&writeReg(BNO_ADDRESS,0x3D,BNO_MODE);delay(25);uint8_t actual;bnoEnabled=bnoEnabled&&readReg(BNO_ADDRESS,0x3D,&actual,1)&&actual==BNO_MODE;
  }
  metaNumber("acc_cfg",ACC_CFG);metaNumber("mag_cfg",MAG_CFG);metaNumber("gyro_cfg0",GYR_CFG0);metaNumber("gyro_cfg1",GYR_CFG1);metaNumber("requested_bno_mode",BNO_MODE);
  uint8_t ident=0,raw[18],source=0;dpsEnabled=readReg(DPS_ADDRESS,DPS_ID,&ident,1)&&ident==0x10;
  if(dpsEnabled){
    dpsEnabled=writeReg(DPS_ADDRESS,DPS_RESET,0x89);delay(15);
    dpsEnabled=dpsEnabled&&startupReady()&&readReg(DPS_ADDRESS,0x10,raw,18)&&readReg(DPS_ADDRESS,DPS_SOURCE,&source,1)&&checked(DPS_ADDRESS,DPS_PCFG,DPS_OS)&&checked(DPS_ADDRESS,DPS_TCFG,(source&0x80)|DPS_OS)&&checked(DPS_ADDRESS,DPS_CFG,0)&&writeReg(DPS_ADDRESS,DPS_MEAS,0);
    if(dpsEnabled){coefficients.decode(raw);for(uint8_t k=0;k<18;k++){char key[16];snprintf(key,sizeof(key),"dps_coef_%u",k);metaNumber(key,raw[k]);}}
  }
  metaNumber("dps_id",ident);metaNumber("dps_temp_source",source);metaNumber("dps_os",DPS_OS);
  metaNumber("bno_init_ok",bnoEnabled);metaNumber("dps_init_ok",dpsEnabled);meta(F("metadata_end"),F("1"));
  schedule86.next=nowUs();healthDue=0;
}
void loop(){
  nowUs();pumpTx();if(exhausted)return;
  if(schedule86.due(nowUs(),POLL_US))sample();
  dpsStep();healthStep();pumpTx();
}
