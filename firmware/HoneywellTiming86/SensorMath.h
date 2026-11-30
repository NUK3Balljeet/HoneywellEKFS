#pragma once
#include <stdint.h>
// DPS310 coefficient layout and compensation equation: Infineon datasheet,
// also cross-checked against bundled Adafruit DPS310 1.1.6. No fitted constants.
inline int32_t signedBits(uint32_t x, uint8_t bits) {
  return (x & (1UL << (bits-1))) ? int32_t(x) - int32_t(1UL << bits) : int32_t(x);
}
struct DpsCoefficients {
  int32_t c0,c1,c00,c10,c01,c11,c20,c21,c30;
  void decode(const uint8_t *p) {
    c0=signedBits((uint16_t(p[0])<<4)|(p[1]>>4),12);
    c1=signedBits(((p[1]&15)<<8)|p[2],12);
    c00=signedBits((uint32_t(p[3])<<12)|(uint16_t(p[4])<<4)|(p[5]>>4),20);
    c10=signedBits((uint32_t(p[5]&15)<<16)|(uint16_t(p[6])<<8)|p[7],20);
    int32_t *v[]={&c01,&c11,&c20,&c21,&c30};
    for(uint8_t i=0;i<5;i++) *v[i]=signedBits((uint16_t(p[8+2*i])<<8)|p[9+2*i],16);
  }
  void compensate(int32_t tr,int32_t pr,float &temp,float &pressure) const {
    const float t=tr/7864320.0f,p=pr/7864320.0f; // OS=8 only
    temp=c0/2.0f+c1*t;
    pressure=c00+p*(c10+p*(c20+p*c30))+t*(c01+p*(c11+p*c21));
  }
};
inline uint16_t crcByte(uint16_t crc,uint8_t b) {
  crc^=uint16_t(b)<<8;
  for(uint8_t k=0;k<8;k++) crc=(crc&0x8000)?(crc<<1)^0x1021:crc<<1;
  return crc;
}
