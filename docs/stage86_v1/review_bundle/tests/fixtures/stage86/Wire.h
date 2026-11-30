#pragma once
#include <stdint.h>
#include <deque>
#include <vector>
struct FakeWire {
  uint8_t address=0,page=0;std::vector<uint8_t> command;std::deque<uint8_t> reply;
  uint8_t bno[2][256]={},dps[256]={};
  bool nackBno=false,noDpsReady=false,timeout=false,forceTimeout=false;
  uint64_t readyAt=0;uint8_t readyBit=0;
  FakeWire();
  void begin(){} void setClock(uint32_t){} void setWireTimeout(uint32_t,bool){}
  void clearWireTimeoutFlag(){timeout=false;} bool getWireTimeoutFlag(){return timeout;}
  void beginTransmission(uint8_t a){address=a;command.clear();}
  void write(uint8_t x){command.push_back(x);}
  uint8_t endTransmission(bool stop=true);
  uint8_t requestFrom(uint8_t a,uint8_t n);
  int available(){return int(reply.size());}
  int read(){int v=reply.front();reply.pop_front();return v;}
};
extern FakeWire Wire;
