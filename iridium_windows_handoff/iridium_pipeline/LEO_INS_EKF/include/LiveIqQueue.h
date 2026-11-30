#pragma once
// A bounded queue prevents a slow Pi from silently becoming an offline replay.
#include <condition_variable>
#include <cstdint>
#include <deque>
#include <mutex>
#include <string>
#include <vector>
#include <stdexcept>
namespace leo {
struct LiveIqBlock {
    uint64_t first=0,received_samples=0;
    int64_t utc_enter_ns=0,mono_enter_ns=0;
    std::vector<unsigned char> bytes;
};
class LiveIqQueue {
    std::mutex mutex;
    std::condition_variable ready;
    std::deque<LiveIqBlock> blocks;
    std::size_t capacity;
    bool closed=false;
    std::string error;
public:
    explicit LiveIqQueue(std::size_t bound):capacity(bound){if(!capacity)throw std::invalid_argument("Queue capacity must be positive");}
    bool push(LiveIqBlock block){
        std::lock_guard<std::mutex> lock(mutex);
        if(closed)return false;
        if(blocks.size()==capacity){error="PROCESSING_QUEUE_OVERRUN: no samples may be silently dropped";closed=true;ready.notify_all();return false;}
        blocks.push_back(std::move(block));ready.notify_one();return true;
    }
    bool pop(LiveIqBlock& block){
        std::unique_lock<std::mutex> lock(mutex);ready.wait(lock,[&]{return closed||!blocks.empty();});
        if(!error.empty()||blocks.empty())return false;
        block=std::move(blocks.front());blocks.pop_front();return true;
    }
    void fail(const std::string& message){std::lock_guard<std::mutex> lock(mutex);if(error.empty())error=message;closed=true;ready.notify_all();}
    void close(){std::lock_guard<std::mutex> lock(mutex);closed=true;ready.notify_all();}
    std::string failure(){std::lock_guard<std::mutex> lock(mutex);return error;}
    std::size_t depth(){std::lock_guard<std::mutex> lock(mutex);return blocks.size();}
};
}
