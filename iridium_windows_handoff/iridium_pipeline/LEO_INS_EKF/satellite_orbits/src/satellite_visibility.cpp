#include "VisibilityPrediction.h"
#include "OrbitTime.h"
#include <chrono>
#include <iostream>
#include <map>
int main(int argc,char** argv){try{
    std::map<std::string,std::string> args;
    for(int i=1;i<argc;++i){std::string key=argv[i];if(key=="--help"){std::cout<<"satellite_visibility --config SETTINGS --output NEW_RUN_FOLDER [--run-utc ISO_UTC_Z]\nAll orbit propagation, visibility, interval accounting and ranking are C++.\n";return 0;}
        if(key!="--config"&&key!="--output"&&key!="--run-utc")throw std::invalid_argument("Unknown argument: "+key);
        if(++i>=argc||!args.emplace(key,argv[i]).second)throw std::invalid_argument("Missing/duplicate argument");}
    if(!args.count("--config")||!args.count("--output"))throw std::invalid_argument("--config and --output are required; see --help");
    double now=args.count("--run-utc")?leo::orbits::parseUtc(args.at("--run-utc")):std::chrono::duration<double>(std::chrono::system_clock::now().time_since_epoch()).count();
    auto config=leo::visibility::readSettings(args.at("--config"));leo::visibility::predict(config,args.at("--config"),args.at("--output"),now);return 0;
}catch(const std::exception& e){std::cerr<<"Prediction failed: "<<e.what()<<'\n';return 1;}}
