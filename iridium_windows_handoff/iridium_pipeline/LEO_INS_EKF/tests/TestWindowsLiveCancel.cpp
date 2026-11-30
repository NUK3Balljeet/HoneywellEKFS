// Actual Windows console cancellation + real clocks; IQ remains SYNTHETIC.
#define NOMINMAX
#include <windows.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <chrono>
#include <thread>
namespace fs=std::filesystem;
std::wstring quote(const fs::path& p){return L"\""+p.wstring()+L"\"";}
std::string read(const fs::path& p){std::ifstream in(p);return {std::istreambuf_iterator<char>(in),{}};}
int main(int argc,char** argv){try{
    if(argc!=4)throw std::runtime_error("Expected synthetic launcher, source and output paths");
    const fs::path source=argv[2],root=fs::path(argv[3])/std::to_string(GetTickCount64()),out=root/"capture";
    fs::create_directories(root);
    const auto ini=root/"synthetic.ini";
    std::ofstream(ini)<<"initial_latitude_deg=45\ninitial_longitude_deg=-93\ninitial_ellipsoidal_height_m=250\n"
        "initial_position_std_m=1000\ndoppler_standard_deviation_hz=100\ndoppler_nis_gate=25\n"
        "assume_exact_orbits_for_test=true\nassume_zero_transmitter_error_for_test=true\nassume_input_utc_exact_for_test=true\n";
    SetEnvironmentVariableW(L"MOCK_REALTIME",L"1");SetEnvironmentVariableW(L"MOCK_STALL_AFTER_FIRST",L"1");
    std::wstring cmd=quote(argv[1])+L" --config "+quote(ini)+L" --tle-dir "+quote(source/"satellite_orbits/tle_data")+
        L" --output "+quote(out)+L" --seconds 30 --save-iq 1 --allow-unverified-host-utc 1";
    SECURITY_ATTRIBUTES security{sizeof(SECURITY_ATTRIBUTES),nullptr,TRUE};
    HANDLE log=CreateFileW((root/"child.log").c_str(),GENERIC_WRITE,FILE_SHARE_READ,&security,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,nullptr);
    if(log==INVALID_HANDLE_VALUE)throw std::runtime_error("Cannot create child log");
    STARTUPINFOW start{};start.cb=sizeof(start);start.dwFlags=STARTF_USESHOWWINDOW|STARTF_USESTDHANDLES;
    start.wShowWindow=SW_HIDE;start.hStdOutput=log;start.hStdError=log;
    start.hStdInput=CreateFileW(L"NUL",GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE,&security,OPEN_EXISTING,0,nullptr);
    PROCESS_INFORMATION child{};
    const bool created=CreateProcessW(nullptr,cmd.data(),nullptr,nullptr,TRUE,CREATE_NEW_CONSOLE,nullptr,nullptr,&start,&child);
    CloseHandle(log);CloseHandle(start.hStdInput);
    if(!created)throw std::runtime_error("Cannot create synthetic native-clock launcher");
    CloseHandle(child.hThread);
    auto stopChild=[&]{TerminateProcess(child.hProcess,99);WaitForSingleObject(child.hProcess,5000);CloseHandle(child.hProcess);};
    bool ready=false;
    for(int i=0;i<300;++i){
        if(read(out/"capture.blocks.csv").find("\n0,")!=std::string::npos){ready=true;break;}
        if(WaitForSingleObject(child.hProcess,0)==WAIT_OBJECT_0)break;
        std::this_thread::sleep_for(std::chrono::milliseconds(100));
    }
    if(!ready){stopChild();throw std::runtime_error("Synthetic first block did not survive: "+read(root/"child.log"));}
    // Only this test child owns the new console. A stalled callback stream must
    // still be cancelled by the launcher's independent cancellation thread.
    FreeConsole();
    if(!AttachConsole(child.dwProcessId)){stopChild();throw std::runtime_error("Cannot attach test child console");}
    SetConsoleCtrlHandler(nullptr,TRUE);
    const bool sent=GenerateConsoleCtrlEvent(CTRL_C_EVENT,0);
    std::this_thread::sleep_for(std::chrono::milliseconds(100));FreeConsole();
    if(!sent||WaitForSingleObject(child.hProcess,10000)!=WAIT_OBJECT_0){stopChild();throw std::runtime_error("Ctrl+C did not cancel stalled acquisition");}
    DWORD code=0;GetExitCodeProcess(child.hProcess,&code);CloseHandle(child.hProcess);
    const auto metadata=read(out/"capture.metadata.json"),capture=read(out/"capture.log"),model=read(out/"capture.utc_model.json");
    if(code!=1||capture.find("interrupted=1")==std::string::npos||capture.find("async_result=0")==std::string::npos||
       fs::file_size(out/"capture.cu8")!=262144||metadata.find("\"recorded_samples\":131072")==std::string::npos||
       model.find("HOST_UTC_ERROR_BOUND_UNKNOWN")==std::string::npos||read(root/"child.log").find("No Doppler accepted")==std::string::npos)
        throw std::runtime_error("Cancel output/no-position/provenance check failed: "+read(root/"child.log"));
    std::cout<<"PASS native Windows Ctrl+C cancels stalled synthetic RTL acquisition and preserves files; no USB claim\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
