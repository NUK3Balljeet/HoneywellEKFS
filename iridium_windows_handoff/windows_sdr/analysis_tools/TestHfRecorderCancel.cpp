// Real Windows console + real connected SDR integration check. Capture is
// explicitly marked diagnostic (missing reference allowed), not calibration.
#define NOMINMAX
#include <windows.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <thread>
#include <chrono>
#include "small_json.hpp"
namespace fs=std::filesystem;
std::string read(const fs::path& p){std::ifstream in(p);return {std::istreambuf_iterator<char>(in),{}};}
std::wstring quote(const fs::path& p){return L"\""+p.wstring()+L"\"";}
int main(int argc,char** argv){try{
    if(argc!=3)throw std::runtime_error("Expected real recorder executable and NEW diagnostic output folder");
    const fs::path root=fs::absolute(argv[2]),out=root/"cancelled";
    if(fs::exists(root))throw std::runtime_error("Refusing to overwrite integration test output");
    fs::create_directories(root);
    std::wstring command=quote(fs::absolute(argv[1]))+L" --output "+quote(out)+L" --seconds 60 --require-tone 0";
    SECURITY_ATTRIBUTES security{sizeof(SECURITY_ATTRIBUTES),nullptr,TRUE};
    HANDLE log=CreateFileW((root/"child.log").c_str(),GENERIC_WRITE,FILE_SHARE_READ,&security,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,nullptr);
    if(log==INVALID_HANDLE_VALUE)throw std::runtime_error("Cannot create child diagnostic log");
    STARTUPINFOW startup{};startup.cb=sizeof(startup);startup.dwFlags=STARTF_USESHOWWINDOW|STARTF_USESTDHANDLES;startup.wShowWindow=SW_HIDE;
    startup.hStdOutput=log;startup.hStdError=log;
    startup.hStdInput=CreateFileW(L"NUL",GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE,&security,OPEN_EXISTING,0,nullptr);
    PROCESS_INFORMATION child{};const bool created=CreateProcessW(nullptr,command.data(),nullptr,nullptr,TRUE,CREATE_NEW_CONSOLE,nullptr,nullptr,&startup,&child);
    CloseHandle(log);CloseHandle(startup.hStdInput);
    if(!created)throw std::runtime_error("Cannot start real HF recorder");
    CloseHandle(child.hThread);
    auto abort=[&]{TerminateProcess(child.hProcess,99);WaitForSingleObject(child.hProcess,5000);CloseHandle(child.hProcess);};
    bool ready=false;
    for(int i=0;i<150;++i){if(read(out/"capture.blocks.csv").find("\n0,")!=std::string::npos){ready=true;break;}
        if(WaitForSingleObject(child.hProcess,0)==WAIT_OBJECT_0)break;
        std::this_thread::sleep_for(std::chrono::milliseconds(100));}
    if(!ready){abort();throw std::runtime_error("No real SDR block survived: "+read(root/"child.log"));}
    FreeConsole();if(!AttachConsole(child.dwProcessId)){abort();throw std::runtime_error("Cannot attach diagnostic console");}
    SetConsoleCtrlHandler(nullptr,TRUE);const bool sent=GenerateConsoleCtrlEvent(CTRL_C_EVENT,0);
    std::this_thread::sleep_for(std::chrono::milliseconds(100));FreeConsole();
    if(!sent||WaitForSingleObject(child.hProcess,10000)!=WAIT_OBJECT_0){abort();throw std::runtime_error("Ctrl+C did not stop the real HF recorder");}
    DWORD code=0;GetExitCodeProcess(child.hProcess,&code);CloseHandle(child.hProcess);
    const auto meta=smalljson::read((out/"capture.metadata.json").string());
    const auto* recorded=meta.find("recorded_samples");
    if(code!=130||!recorded||!std::stoull(recorded->text)||fs::file_size(out/"capture.cu8")!=2*std::stoull(recorded->text)
       ||meta.find("interrupted")->kind!=smalljson::Value::Boolean||meta.find("interrupted")->text!="true"
       ||meta.find("capture_complete")->text!="false"||meta.find("bias_tee_enabled")->text!="false")
        throw std::runtime_error("Ctrl+C/raw/metadata preservation check failed: "+read(root/"child.log"));
    std::cout<<"PASS real SDR Ctrl+C: exit 130, raw bytes/counts agree, incomplete segment explicitly marked, bias tee OFF\nOutput="<<root.string()<<'\n';
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
