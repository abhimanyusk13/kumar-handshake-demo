#include "handoff_tls.hpp"
#include <sstream>

namespace {
using namespace lab;

std::string hex(const Bytes& value) {
    std::ostringstream out;
    out << std::hex << std::setfill('0');
    for (unsigned char b : value) out << std::setw(2) << unsigned(b);
    return out.str();
}
identity::Response reading(const std::string& value) {
    identity::Response result{};
    require(value.size()==result.size()*2 && value.find_first_not_of("0123456789abcdef")==std::string::npos,
            "expected lowercase hex device reading");
    for (size_t i=0;i<result.size();++i)
        result[i]=static_cast<unsigned char>(std::stoul(value.substr(2*i,2),nullptr,16));
    return result;
}
class Worker {
    Context context;
    handoff::Context tls=handoff::configuration();
    std::map<std::string,Credential> credentials;
    std::map<std::string,PeerKeys> keys;
public:
    std::string enroll(const std::string& label,const std::string& raw) {
        require(!credentials.count(label),"duplicate enrollment");
        auto response=reading(raw);
        auto role=(label=="R0" || label=="R1") ? Role::rsu : Role::vehicle;
        auto credential=context.ta.issue(label,role,&response);
        OPENSSL_cleanse(response.data(),response.size());
        credentials.emplace(label,credential);
        return hex(credential.did);
    }
    bool recover(const std::string& label,const std::string& raw) {
        auto credential=credentials.at(label);
        credential.simulated_device=reading(raw);
        try { identity::detail::recover(credential,0); }
        catch (const std::runtime_error& e) {
            if (std::string(e.what())=="Reconstructed credential differs from enrollment") return false;
            throw;
        }
        return true;
    }
    std::string contact(const std::string& mode,const std::string& car,const std::string& unit,
                        uint64_t time,const std::string& parent,const std::string& car_read,
                        const std::string& unit_read) {
        auto vehicle=credentials.at(car), rsu=credentials.at(unit);
        vehicle.simulated_device=reading(car_read);
        rsu.simulated_device=reading(unit_read);
        auto current=context.active.find(vehicle.did);
        bool joining=(current==context.active.end());
        require(joining ? parent=="-" : parent==hex(current->second.id),"context reference mismatch");
        PeerKeys next;
        size_t bytes=0;
        double start=cpu_ms();
        Session s;
        if (mode=="FULL") {
            Measurements m;
            s=exchange(context,vehicle,rsu,time,!joining,m,0,Fault::none,&next);
            bytes=m.bytes;
        } else {
            require(mode=="RESUME" && !joining,"expected existing context");
            // Both endpoints recover their enrolled local credentials before access.
            identity::detail::recover(vehicle,0);
            identity::detail::recover(rsu,0);
            const auto& prior=current->second;
            auto binding=digest(framed("tls-handoff",{&vehicle.did,&prior.id,&prior.rsu,&rsu.did}));
            bytes=handoff::resume(tls.get(),keys.at(car),binding,next);
            // Public audit handle, independent from the traffic secret.
            Bytes handle(32);
            require(RAND_bytes(handle.data(),int(handle.size()))==1,"session handle allocation");
            s={vehicle.did,rsu.did,handle,time,0};
            context.commit(s,true);
        }
        double elapsed=cpu_ms()-start;
        keys.erase(car);
        keys.emplace(car,next);
        std::ostringstream out;
        out << hex(s.id) << ' ' << std::fixed << std::setprecision(7) << elapsed << ' ' << bytes;
        return out.str();
    }
};
}
int main(int argc, char** argv) try {
    if (argc==2 && std::string(argv[1])=="--version") {
        std::cout << OpenSSL_version(OPENSSL_VERSION) << "\n"; return 0;
    }
    Worker worker;
    std::string line;
    while (std::getline(std::cin,line)) {
        std::istringstream in(line);
        std::string op,car,unit,raw,rsu_raw,parent;
        uint64_t ms=0;
        in>>op;
        std::string output;
        if (op=="ENROLL" || op=="CHECK") {
            require(bool(in>>car>>raw),"missing device fields");
            output=op=="ENROLL" ? worker.enroll(car,raw) : (worker.recover(car,raw)?"match":"different");
        } else if (op=="FULL" || op=="RESUME") {
            require(bool(in>>car>>unit>>ms>>parent>>raw>>rsu_raw),"missing contact fields");
            output=worker.contact(op,car,unit,ms,parent,raw,rsu_raw);
        } else throw std::runtime_error("unknown worker command");
        std::cout<<output<<std::endl;
    }
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n'; return 1;
}
