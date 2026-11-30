#pragma once
#include <stdint.h>
#include "SensorMath.h"

struct ExtendedClock {
  uint32_t previous=0, wraps=0;
  uint64_t update(uint32_t low) {
    if(low<previous) ++wraps;
    previous=low; return (uint64_t(wraps)<<32)|low;
  }
};
struct PollSchedule {
  uint64_t next=0;
  uint32_t missed=0;
  bool due(uint64_t now,uint32_t period) {
    if(now<next)return false;
    missed+=uint32_t((now-next)/period);
    next=now+period; return true; // no burst catch-up
  }
};
struct FrameBuffer {
  static const uint16_t CAP=512;
  char bytes[CAP]; uint16_t size=0,position=0,crc=0xFFFF;
  bool active=false,overflow=false;
  void begin(){size=position=0;crc=0xFFFF;overflow=false;active=false;}
  void put(char c) {
    if(size>=CAP-6){overflow=true;return;}
    bytes[size++]=c;crc=crcByte(crc,uint8_t(c));
  }
  void text(const char *s){while(*s)put(*s++);}
  void number(uint64_t x){char digits[21];uint8_t n=0;do{digits[n++]=char('0'+x%10);x/=10;}while(x);while(n)put(digits[--n]);}
  void field(uint64_t x){put(',');number(x);}
  void signedField(int32_t x){put(',');if(x<0){put('-');number(uint32_t(-int64_t(x)));}else number(x);}
  bool finish(){
    if(overflow){size=0;return false;}
    const char hex[]="0123456789ABCDEF";
    bytes[size++]='*';for(int8_t shift=12;shift>=0;shift-=4)bytes[size++]=hex[(crc>>shift)&15];
    bytes[size++]='\n';active=true;return true;
  }
};
