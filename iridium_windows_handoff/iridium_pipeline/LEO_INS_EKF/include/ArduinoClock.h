// Actual elapsed Arduino micros() time, with explicit uint32 rollover handling.
// Missing sequence IDs count as gaps; they never create replacement samples.
#pragma once
#include <cstdint>
#include <stdexcept>
namespace leo {
struct ArduinoMicrosecondClock {
    bool started=false;
    std::uint64_t previous_seq=0,first_unwrapped=0,unwrapped=0,wraps=0,missing=0;
    std::uint32_t previous=0;
    double push(std::uint64_t seq,std::uint32_t raw) {
        if(!started){started=true;previous_seq=seq;previous=raw;unwrapped=raw;first_unwrapped=raw;return 0;}
        if(seq<=previous_seq)throw std::invalid_argument("Non-increasing sequence: reset/duplicate unsupported");
        std::uint64_t delta=0;
        if(raw>=previous)delta=static_cast<std::uint64_t>(raw)-previous;
        else {
            delta=(std::uint64_t{1}<<32)-previous+raw;
            if(previous<0xf0000000u||raw>0x0fffffffu||delta>1000000)
                throw std::invalid_argument("Ambiguous negative device-clock delta; not a supported rollover");
            ++wraps;
        }
        if(delta==0)throw std::invalid_argument("Repeated device tick");
        missing+=seq-previous_seq-1;unwrapped+=delta;previous=raw;previous_seq=seq;
        return (unwrapped-first_unwrapped)/1e6;
    }
};
}
