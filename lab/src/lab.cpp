#include "session.hpp"
#include <sstream>
#include <cctype>
namespace {
using namespace lab;
int rejected=0;
template<class F> void expect_failure(F operation) {
    try { operation(); }
    catch (const std::runtime_error&) { ++rejected; return; }
    throw std::runtime_error("negative test unexpectedly succeeded");
}
void run_tests() {
    Context c;
    auto v=c.ta.issue("v0",Role::vehicle);
    auto w=c.ta.issue("v1",Role::vehicle);
    auto x=c.ta.issue("R0",Role::rsu);
    auto y=c.ta.issue("R1",Role::rsu);
    Measurements t;
    for (auto f:{Fault::vehicle_sig,Fault::rsu_sig,Fault::wrong_vehicle_key,Fault::wrong_rsu_key})
        expect_failure([&]{exchange(c,v,x,1,false,t,0,f);});
    expect_failure([&]{exchange(c,v,x,1,false,t,4);});
    expect_failure([&]{exchange(c,v,w,1,false,t);});
    expect_failure([&]{exchange(c,v,x,1,true,t);});
    auto unknown=identity::enroll("not-registered");
    expect_failure([&]{exchange(c,unknown,x,1,false,t);});
    require(c.ledger.size()==0 && c.active.empty(),"earlier failed transaction had side effects");
    auto initial=exchange(c,v,x,2,false,t,3);
    require(t.bytes==8008,"signed size");
    auto r=sign_report(initial,v,text("first"),1);
    auto changed=r;
    changed.body.front()^=1;
    expect_failure([&]{accept(c,initial,changed,3,t);});
    auto wrong=sign_report(initial,w,r.body,1);
    expect_failure([&]{accept(c,initial,wrong,3,t);});
    auto skipped=sign_report(initial,v,r.body,2);
    expect_failure([&]{accept(c,initial,skipped,3,t);});
    c.ledger.set_online(1,false);
    c.ledger.set_online(2,false);
    expect_failure([&]{accept(c,initial,r,3,t);});
    require(c.ledger.size()==1 && c.current(initial).sequence==0,"failed quorum changed state");
    c.ledger.set_online(1,true);
    accept(c,initial,r,3,t);
    expect_failure([&]{accept(c,initial,r,4,t);});
    c.ledger.set_online(2,true);
    expect_failure([&]{exchange(c,v,x,4,true,t);});
    expect_failure([&]{exchange(c,v,y,4,false,t);});
    auto moved=exchange(c,v,y,5,true,t);
    require(moved.id!=initial.id,"reused transcript");
    expect_failure([&]{accept(c,initial,skipped,6,t);});
    expect_failure([&]{accept(c,moved,r,6,t);});
    accept(c,moved,sign_report(moved,v,text("second"),1),6,t);
    c.revoke(v.did,7);
    expect_failure([&]{accept(c,moved,sign_report(moved,v,text("third"),2),8,t);});
    expect_failure([&]{exchange(c,v,x,8,true,t);});
    c.revoke(x.did,9);
    expect_failure([&]{exchange(c,w,x,10,false,t);});
    require(c.ledger.valid() && c.ledger.size()==6,"ledger invariant");
    std::cout << "Verified join, signed report, handoff, audit continuity and " << rejected
              << " rejection cases.\n";
}
bool digits(const std::string& s) {
    return !s.empty() && s.find_first_not_of("0123456789")==std::string::npos;
}
void replay(const std::string& path) {
    std::ifstream csv(path);
    std::string row;
    auto getrow=[&] {
        if (!std::getline(csv,row)) return false;
        if (!row.empty() && row.back()=='\r') row.pop_back();
        return true;
    };
    require(csv && getrow() && row=="time_ms,vehicle,rsu,event","expected trace CSV");
    Context c;
    auto r0=c.ta.issue("R0",Role::rsu),r1=c.ta.issue("R1",Role::rsu);
    std::map<std::string,Credential> cars;
    // Exclude one-time library setup from the measured sample.
    for (int i=0;i<16;++i) {
        Context warm;
        auto car=warm.ta.issue("warm",Role::vehicle);
        auto unit=warm.ta.issue("unit",Role::rsu);
        Measurements m;
        baseline(warm,car,unit,m);
        auto session=exchange(warm,car,unit,0,false,m,2);
        accept(warm,session,sign_report(session,car,Bytes(128,0x52),1,2),0,m);
    }
    uint64_t last=0;
    size_t count=0;
    std::cout<<std::fixed<<std::setprecision(7)
             <<"time_ms,vehicle,rsu,event,vehicle_ms,rsu_ms,sign_ms,verify_ms,ledger_ms,"
               "auth_log_ms,handshake_bytes,report_bytes,v1_ms,r2_ms,v3_ms,r4_ms,base_v1_ms,base_r2_ms,base_v3_ms,base_r4_ms\n";
    while (getrow()) {
        std::istringstream ss(row);
        std::string tm,car,rsu,event;
        std::getline(ss,tm,','); std::getline(ss,car,',');
        std::getline(ss,rsu,','); std::getline(ss,event);
        require(digits(tm) && tm.size()<=16 && car.size()>=2 && car.size()<=24 &&
                car[0]=='v' && digits(car.substr(1)) && (rsu=="R0"||rsu=="R1") &&
                (event=="join"||event=="handoff"),"malformed trace row");
        uint64_t ms=std::stoull(tm);
        require(ms>=last,"out-of-order input"); last=ms;
        const bool handoff=event=="handoff";
        require(bool(cars.count(car))==handoff,"expected join before handoff, no duplicate joins");
        if (!handoff) cars.emplace(car,c.ta.issue(car,Role::vehicle));
        auto& v=cars.at(car);
        Measurements t;
        auto& unit=(rsu=="R0"?r0:r1);
        if (count%2==0) baseline(c,v,unit,t);
        auto s=exchange(c,v,unit,ms,handoff,t,2);
        if (count%2==1) baseline(c,v,unit,t);
        const Bytes body(128,0x52); // Fixed simulated sensor report
        auto start=cpu_ms();
        auto report=sign_report(s,v,body,1,2);
        t.sign_ms=cpu_ms()-start;
        accept(c,s,report,ms,t);
        std::cout<<row<<','<<t.vehicle_ms<<','<<t.rsu_ms<<','<<t.sign_ms<<','
                 <<t.verify_ms<<','<<t.ledger_ms<<','<<t.auth_log_ms<<','
                 <<t.bytes<<','<<t.report_bytes<<','
                 <<t.signed_stages.v1<<','<<t.signed_stages.r2<<','<<t.signed_stages.v3<<','<<t.signed_stages.r4<<','
                 <<t.baseline.v1<<','<<t.baseline.r2<<','<<t.baseline.v3<<','<<t.baseline.r4<<'\n';
        ++count;
    }
    require(csv.eof() && count && c.ledger.size()==count*2 && c.ledger.valid(),
            "empty, partial or invalid replay");
    std::cerr<<cars.size()<<" vehicles, "<<count<<" signed handshakes, "<<count
             <<" verified reports, "<<c.ledger.size()<<" audit records.\n";
}
} // namespace
int main(int argc,char** argv) try {
    if (argc==2 && std::string(argv[1])=="--test") run_tests();
    else if (argc==3 && std::string(argv[1])=="--trace") replay(argv[2]);
    else throw std::runtime_error("usage: lab --test | --trace TRACE.csv");
    return 0;
} catch (const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
