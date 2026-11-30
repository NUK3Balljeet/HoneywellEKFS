// Read-only RTL2832 GPIO status. Does NOT call rtlsdr_open(), initialize the
// tuner, change GPIO direction/value, set bias tee, or write EEPROM/registers.
// GPIO0 is the upstream driver's normal bias-tee control. Register state does
// not prove that an arbitrary board has a bias tee or measure coax DC voltage.
#include <libusb.h>
#include <iostream>
#include <stdexcept>
#include <iomanip>
#include <string>
int main(){
    libusb_context* context=nullptr;libusb_device** list=nullptr;
    libusb_device_handle* handle=nullptr;bool claimed=false;int result=1;
    try{
        if(libusb_init(&context))throw std::runtime_error("libusb initialization failed");
        const auto count=libusb_get_device_list(context,&list);
        if(count<0)throw std::runtime_error("Device enumeration failed");
        libusb_device* selected=nullptr;unsigned matches=0;
        for(ssize_t i=0;i<count;++i){libusb_device_descriptor d{};
            if(!libusb_get_device_descriptor(list[i],&d)&&d.idVendor==0x0bda&&d.idProduct==0x2838){selected=list[i];++matches;}}
        if(matches!=1)throw std::runtime_error("Expected exactly one 0BDA:2838 device");
        int r=libusb_open(selected,&handle);if(r)throw std::runtime_error(libusb_error_name(r));
        libusb_device_descriptor descriptor{};
        if(libusb_get_device_descriptor(selected,&descriptor))throw std::runtime_error("Cannot read descriptor");
        auto text=[&](uint8_t index){unsigned char buffer[256]{};const int n=libusb_get_string_descriptor_ascii(handle,index,buffer,sizeof(buffer));
            return n>0?std::string(reinterpret_cast<char*>(buffer),n):std::string("unavailable");};
        std::cout<<"manufacturer="<<text(descriptor.iManufacturer)<<"\nproduct="<<text(descriptor.iProduct)<<"\nserial="<<text(descriptor.iSerialNumber)<<'\n';
        r=libusb_claim_interface(handle,0);if(r)throw std::runtime_error(libusb_error_name(r));claimed=true;
        auto read=[&](uint16_t address){unsigned char value=0;
            const int bytes=libusb_control_transfer(handle,0xc0,0,address,0x0200,&value,1,1000);
            if(bytes!=1)throw std::runtime_error("GPIO register read failed: "+std::to_string(bytes));
            return value;};
        const auto output=read(0x3001),input=read(0x3002),enable=read(0x3003),powerdown=read(0x3004);
        std::cout<<std::hex<<std::showbase<<"GPO="<<unsigned(output)<<" GPI="<<unsigned(input)<<" GPOE="<<unsigned(enable)<<" GPD="<<unsigned(powerdown)<<std::dec<<'\n';
        const bool driven=(enable&1)&&!(powerdown&1),high=output&1;
        std::cout<<"GPIO0_output_enabled="<<driven<<" GPIO0_output_high="<<high<<" GPIO0_input_high="<<bool(input&1)
            <<"\nstandard_GPIO0_bias_tee_control="<<(driven&&high?"ENABLED":"NOT_ENABLED")
            <<"\nRead-only register evidence; physical bias-tee presence and DC voltage not measured.\n";result=0;
    }catch(const std::exception& e){std::cerr<<e.what()<<'\n';}
    if(claimed)libusb_release_interface(handle,0);
    if(handle)libusb_close(handle);
    if(list)libusb_free_device_list(list,1);
    if(context)libusb_exit(context);
    return result;
}
