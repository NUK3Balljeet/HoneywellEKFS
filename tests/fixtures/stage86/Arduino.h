#pragma once
// HOST-ONLY SYNTHETIC BOARD. Never included in AVR build.
#include <stdint.h>
#include <stdio.h>
#include <deque>
#include <string>
struct __FlashStringHelper {};
#define F(x) reinterpret_cast<const __FlashStringHelper *>(x)
#define pgm_read_byte(x) (*(x))
uint32_t micros();
void delay(uint32_t ms);
inline char *dtostrf(float x,int width,unsigned precision,char *out){sprintf(out,"%*.*f",width,precision,x);return out;}
struct FakeSerial {
  std::deque<char> queue;std::string output;bool blocked=false;
  void begin(uint32_t){}
  int availableForWrite(){return 64-int(queue.size());}
  void write(char c){queue.push_back(c);}
};
extern FakeSerial Serial;
