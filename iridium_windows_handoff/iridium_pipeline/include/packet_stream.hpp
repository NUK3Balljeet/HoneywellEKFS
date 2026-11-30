#pragma once
// Implementation stays in one translation unit: the existing message decoder
// header contains definitions and shared pager-reassembly storage.
#include "csv.hpp"
#include <cstdint>
#include <filesystem>
#include <functional>
#include <memory>
class PacketStream {
    struct Implementation;
    std::unique_ptr<Implementation> p;
public:
    PacketStream(const std::filesystem::path& out,double fs,double center,
                 std::function<void(const csv::Row&)> callback,double threshold=16);
    ~PacketStream();
    void push(uint64_t first,const unsigned char* iq,std::size_t count);
    void flush();
    void finish();
    uint64_t iraCount()const;
};
