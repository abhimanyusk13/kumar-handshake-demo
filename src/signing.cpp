// Research time attribution. The five probes are disabled in all other targets.
#define MEASURE_SIGNING
#include "session.hpp"
#include <iomanip>
int main() try {
    lab::Context c;
    auto v=c.ta.issue("v0",lab::Role::vehicle);
    auto r=c.ta.issue("R0",lab::Role::rsu);
    lab::Measurements m;
    auto session=lab::exchange(c,v,r,1,false,m,2);
    std::cout << "trial,device_recovery_ms,hkdf_ms,regenerate_and_check_ms,sign_api_ms,total_ms\n"
              << std::fixed<<std::setprecision(7);
    for (int j=-25;j<1000;++j) {
        lab::Report rep{lab::Bytes(128,0x52),{},uint64_t(j+26)};
        auto data=lab::report_input(session,rep);
        auto sig=identity::sign(v,data,2);
        auto t=identity::probes::marks;
        lab::require(identity::verify(v.public_key,data,sig),"signing validation failed");
        if(j<0) continue;
        std::cout<<j;
        for(int i=0;i<4;++i) std::cout<<','<<t[i+1]-t[i];
        std::cout<<','<<t[4]-t[0]<<'\n';
    }
    return 0;
} catch(const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
