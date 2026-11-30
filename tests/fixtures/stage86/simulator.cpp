// Executes the ACTUAL sketch on an explicit synthetic 100kHz bus/115200 UART.
#define ARDUINO_AVR_UNO 1
#include "Arduino.h"
#include "Wire.h"
#include <fstream>
#include <chrono>
#include <iostream>
uint64_t fakeUs=(uint64_t(1)<<32)-3000000,uartCredit=0;
FakeSerial Serial;
void advance(uint32_t us){
  fakeUs+=us;uartCredit+=uint64_t(us)*115200;
  while(uartCredit>=10000000){uartCredit-=10000000;if(!Serial.blocked&&!Serial.queue.empty()){Serial.output+=Serial.queue.front();Serial.queue.pop_front();}}
}
uint32_t micros(){advance(1);return uint32_t(fakeUs);}
void delay(uint32_t ms){advance(ms*1000);}
FakeWire::FakeWire(){
  bno[0][0]=0xA0;bno[0][4]=0x14;bno[0][5]=3;
  int16_t values[]={0,0,980,100,200,-500,0,0,0};
  for(int k=0;k<9;k++){bno[0][8+2*k]=uint8_t(values[k]);bno[0][9+2*k]=uint8_t(values[k]>>8);}
  bno[0][0x34]=23;bno[0][0x35]=0;bno[0][0x36]=15;bno[0][0x39]=6;
  bno[0][0x41]=0x24;dps[0x0D]=0x10;dps[8]=0xC0;
  // SYNTHETIC coefficients produce 20 C and 100000 Pa, NOT hardware calibration.
  dps[0x10]=2;dps[0x11]=0x80;int c00=100000;
  dps[0x13]=uint8_t(c00>>12);dps[0x14]=uint8_t(c00>>4);dps[0x15]=uint8_t(c00<<4);
  dps[0]=1;dps[1]=2;dps[2]=3;dps[3]=4;dps[4]=5;dps[5]=6;
}
uint8_t FakeWire::endTransmission(bool){
  advance(uint32_t(command.size()+1)*90);
  if(forceTimeout){advance(5000);timeout=true;return 5;}
  if(address==0x28&&nackBno)return 2;
  if(command.size()==2){uint8_t r=command[0],v=command[1];
    if(address==0x28){if(r==7)page=v;else bno[page][r]=v;}
    else{dps[r]=v;if(r==0x0C)dps[8]=0xC0;if(r==8&&(v==1||v==2)){dps[8]=0xC0;readyAt=fakeUs+13000;readyBit=v==2?0x20:0x10;}}
  }return 0;
}
uint8_t FakeWire::requestFrom(uint8_t a,uint8_t n){
  advance(uint32_t(n+1)*90);reply.clear();if(a==0x28&&nackBno)return 0;
  uint8_t r=command[0];if(a==0x77&&readyAt&&fakeUs>=readyAt&&!noDpsReady)dps[8]|=readyBit;
  for(uint8_t k=0;k<n;k++)reply.push_back(a==0x28?(r+k==7?page:bno[page][r+k]):dps[r+k]);
  if(a==0x77&&r==3&&n==3){dps[8]&=~0x20;readyAt=0;}
  if(a==0x77&&r==0&&n==3){dps[8]&=~0x10;readyAt=0;}
  return n;
}
FakeWire Wire;
#include "../../../firmware/HoneywellTiming86/HoneywellTiming86.ino"
int main(int argc,char** argv){
  if(argc!=3)return 2;bool faults=std::string(argv[2])=="faults";
  std::string mode=argv[2];
  if(mode=="core_clock"){ExtendedClock c;auto x=c.update(0xFFFFFFF0UL);auto y=c.update(20);return y-x!=36;}
  if(mode=="core_scheduler"){PollSchedule s;s.next=100;s.due(100,50);if(s.due(120,50))return 3;if(!s.due(330,50)||s.missed!=3||s.next!=380)return 4;return 0;}
  if(mode=="core_buffer"){FrameBuffer b;b.begin();for(int i=0;i<600;i++)b.put('x');if(b.finish()||b.active||!b.overflow)return 5;b.begin();for(int i=0;i<506;i++)b.put('x');return !b.finish()||b.size!=512;}
  auto beginCpu=std::chrono::steady_clock::now();setup();uint64_t start=fakeUs;uint32_t iterations=0;
  bool postponed=false,stalled=false,badInjected=false;
  while(fakeUs-start<30000000UL){
    uint64_t elapsed=fakeUs-start;
    if(mode=="badpressure"&&elapsed>=5000000&&!badInjected){coefficients.c00=-1;badInjected=true;}
    Wire.nackBno=faults&&elapsed>=5000000&&elapsed<5200000;
    Wire.forceTimeout=faults&&elapsed>=7000000&&elapsed<7050000;
    Serial.blocked=faults&&elapsed>=10000000&&elapsed<11000000;
    Wire.noDpsReady=(faults&&elapsed>=15000000)||(mode=="noready"&&elapsed>=5000000);
    if(faults&&elapsed>=20000000&&!postponed){healthDue=nowUs()+3000000;postponed=true;}
    if(faults&&elapsed>=25000000&&!stalled){advance(180000);stalled=true;}
    loop();advance((faults&&iterations%97==0)?1700:100);++iterations;
  }
  Serial.blocked=false;while(tx.active||!Serial.queue.empty()){pumpTx();advance(100);}
  std::ofstream file(argv[1],std::ios::binary);file<<Serial.output;file.close();
  auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-beginCpu).count();
  std::cout<<"{\"simulated_span_us\":"<<fakeUs-start<<",\"native_runtime_ns\":"<<ns<<",\"polls\":"<<polls
    <<",\"iterations\":"<<iterations<<",\"missed_polls\":"<<schedule86.missed<<",\"tx_drops\":"<<txDrops
    <<",\"tx_overflows\":"<<txOverflows<<",\"io_errors\":"<<ioErrors<<",\"timeouts\":"<<timeouts<<",\"dps_enabled\":"<<(dpsEnabled?1:0)<<"}\n";
}
