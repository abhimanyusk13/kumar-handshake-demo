#pragma once
// Signed research variant. All participants run within a single process.
// Trust, persistence and transmission are modeled explicitly in the README.
#include "fig2.hpp"
#include "identity.hpp"
#include <ctime>
#include <map>
#include <set>

namespace lab {
using model::Bytes;
using model::concat;
using model::digest;
using model::require;
using model::slice;
using identity::Credential;
Bytes text(const std::string& s) { return {s.begin(),s.end()}; }
Bytes u64(uint64_t x) {
    Bytes out(8);
    for (int j=7;j>=0;--j) { out[j]=static_cast<unsigned char>(x); x>>=8; }
    return out;
}
std::string private_seed() {
    std::string value(32,'\0');
    require(RAND_priv_bytes(reinterpret_cast<unsigned char*>(value.data()),32)==1,"seed");
    return value;
}
double cpu_ms() {
    timespec ts{};
    require(clock_gettime(CLOCK_THREAD_CPUTIME_ID,&ts)==0,"thread CPU clock unavailable");
    return 1000.0*ts.tv_sec + 0.000001*ts.tv_nsec;
}
// Prefix and fixed-width fields make the role and format of each signature explicit.
Bytes framed(const std::string& role, std::initializer_list<const Bytes*> fields) {
    auto out=text("vehicular-lab/v1/"+role);
    out.push_back(0);
    for (auto b: fields) {
        auto length=u64(b->size());
        out.insert(out.end(),length.begin(),length.end());
        out.insert(out.end(),b->begin(),b->end());
    }
    return out;
}
enum class Role {vehicle,rsu};
struct PublicEntry { Bytes key; Role role; bool revoked=false; };
class Authority {
    std::map<Bytes,PublicEntry> directory;
public:
    Credential issue(const std::string& label, Role role, const identity::Response* measured = nullptr) {
        auto c=identity::enroll(label, measured);
        require(directory.emplace(c.did, PublicEntry{c.public_key,role}).second,"duplicate registration");
        return c;
    }
    const Bytes& lookup(const Bytes& id, Role role) const {
        auto it=directory.find(id);
        require(it!=directory.end() && it->second.role==role && !it->second.revoked,"credential inactive or role mismatch");
        return it->second.key;
    }
    void revoke(const Bytes& id) {
        auto it=directory.find(id);
        require(it!=directory.end() && !it->second.revoked,"unknown or already revoked");
        it->second.revoked=true;
    }
};

// One logical hash-chained ledger, three simulated permissioned replicas.
// A write needs two matching heads. Replicas share a trusted process and memory.
// No online consensus, network synchronization or fault tolerance is measured.
class Ledger {
    struct Block { Bytes record,hash; };
    std::vector<Block> chain;
    std::array<Bytes,3> heads{Bytes(32),Bytes(32),Bytes(32)};
    std::array<bool,3> online{true,true,true};
public:
    size_t size() const { return chain.size(); }
    void set_online(size_t i,bool flag) {
        online.at(i)=flag;
        if (flag) heads.at(i)=chain.empty()?Bytes(32):chain.back().hash; // ideal resync
    }
    void append(const std::string& kind,uint64_t ms,const Bytes& event_digest) {
        require(event_digest.size()==32,"ledger accepts digests only");
        const auto index=u64(chain.size()), stamp=u64(ms);
        auto data=framed("audit/"+kind,{&index,&stamp,&event_digest});
        const auto prev=chain.empty()?Bytes(32):chain.back().hash;
        Bytes h=digest(concat({&prev,&data}));
        int votes=0;
        for (size_t i=0;i<3;++i) if (online[i] && heads[i]==prev) ++votes;
        require(votes>=2,"audit quorum unavailable");
        for (size_t i=0;i<3;++i) if (online[i] && heads[i]==prev) heads[i]=h;
        chain.push_back({std::move(data),std::move(h)});
    }
    bool valid() const {
        Bytes prev(32);
        for (auto& b: chain) {
            if (digest(concat({&prev,&b.record}))!=b.hash) return false;
            prev=b.hash;
        }
        for (size_t i=0;i<3;++i) if (online[i] && heads[i]!=prev) return false;
        return true;
    }
};

// CPU demand in message order. No time is inferred from wall-clock sleeps.
struct Stages { double v1=0, r2=0, v3=0, r4=0; };
struct Measurements {
    Stages baseline,signed_stages;
    double vehicle_ms=0,rsu_ms=0,sign_ms=0,verify_ms=0,ledger_ms=0,auth_log_ms=0;
    size_t bytes=0,report_bytes=0;
};
struct Session { Bytes vehicle,rsu,id; uint64_t started=0,sequence=0; };
struct Report { Bytes body,signature; uint64_t sequence; };
struct Context {
    Authority ta;
    Ledger ledger;
    std::map<Bytes,Session> active;
    const model::Poly a=model::public_a();
    void revoke(const Bytes& id, uint64_t time) {
        ta.revoke(id); // Immediate local denial, even if the audit write fails.
        ledger.append("revoked",time,digest(id));
    }
    const Session& current(const Session& s) const {
        ta.lookup(s.vehicle,Role::vehicle);
        ta.lookup(s.rsu,Role::rsu);
        auto it=active.find(s.vehicle);
        require(it!=active.end() && it->second.id==s.id && it->second.rsu==s.rsu,"inactive session");
        return it->second;
    }
    void commit(const Session& s,bool handoff) {
        ta.lookup(s.vehicle,Role::vehicle);
        ta.lookup(s.rsu,Role::rsu);
        auto old=active.find(s.vehicle);
        require(handoff==(old!=active.end()),"unexpected join/handoff");
        if (handoff)
            require(old->second.rsu!=s.rsu && old->second.started<=s.started,
                    "invalid handoff order or RSU");
        // The session ID is a transcript digest. No session secret enters the log.
        ledger.append(handoff?"handoff":"join",s.started,s.id);
        active[s.vehicle]=s; // one active RSU per vehicle
    }
};
// Same modulus, pseudonyms, secret sampling and NTL product as the signed run.
// Use independent random inputs. This control cannot establish registered identity.
void baseline(const Context& c,const Credential& v_id,const Credential& r_id,Measurements& t) {
    model::Setup setup{c.a,v_id.did,r_id.did};
    model::Vehicle v;
    model::RoadsideUnit r;
    auto t0=cpu_ms();
    auto m1=v.start(setup,private_seed());
    auto t1=cpu_ms();
    auto m2=r.reply(setup,private_seed(),m1);
    auto t2=cpu_ms();
    auto m3=v.respond(setup,m2);
    auto t3=cpu_ms();
    r.finish(setup,m3);
    auto t4=cpu_ms();
    require(m1.size()==1504 && m2.size()==1600 && m3.size()==64 &&
            v.sk.size()==32 && model::equal(v.sk,r.sk),"baseline failed");
    t.baseline={t1-t0,t2-t1,t3-t2,t4-t3};
}

enum class Fault {none,rsu_sig,vehicle_sig,wrong_vehicle_key,wrong_rsu_key};
// Signed M2 = original M2 || ML-DSA-44 signature on role, M1 and original M2.
// Signed M3 = original M3 || signature on role, M1, signed M2 and original M3.
struct PeerKeys {
    Bytes client, server;
    ~PeerKeys() {
        OPENSSL_cleanse(client.data(), client.size());
        OPENSSL_cleanse(server.data(), server.size());
    }
};
Session exchange(Context& c,const Credential& vehicle,const Credential& rsu,
                 uint64_t time,bool handoff,Measurements& timing,int noise=0,
                 Fault fault=Fault::none, PeerKeys* local_keys=nullptr) {
    const model::Setup setup{c.a,vehicle.did,rsu.did};
    model::Vehicle v;
    model::RoadsideUnit r;
    double t0=cpu_ms();
    const auto m1=v.start(setup,private_seed());
    double t1=cpu_ms();
    c.ta.lookup(vehicle.did,Role::vehicle);
    const auto m2=r.reply(setup,private_seed(),m1);
    auto s2=identity::sign(fault==Fault::wrong_rsu_key?vehicle:rsu,
                           framed("rsu",{&m1,&m2}),noise);
    if (fault==Fault::rsu_sig) s2[1]^=1;
    const auto b2=concat({&m2,&s2});
    double t2=cpu_ms();
    const auto received2=slice(b2,0,1600);
    const auto sig2=slice(b2,1600,identity::signature_bytes);
    require(b2.size()==4020 && identity::verify(c.ta.lookup(rsu.did,Role::rsu),
            framed("rsu",{&m1,&received2}),sig2),"RSU identity check failed");
    const auto m3=v.respond(setup,received2);
    auto s3=identity::sign(fault==Fault::wrong_vehicle_key?rsu:vehicle,
                           framed("vehicle",{&m1,&b2,&m3}),noise);
    if (fault==Fault::vehicle_sig) s3[0]^=1;
    const auto b3=concat({&m3,&s3});
    double t3=cpu_ms();
    auto received3=slice(b3,0,64);
    auto sig3=slice(b3,64,identity::signature_bytes);
    require(b3.size()==2484 && identity::verify(c.ta.lookup(vehicle.did,Role::vehicle),
            framed("vehicle",{&m1,&b2,&received3}),sig3),"vehicle identity check failed");
    r.finish(setup,received3);
    Session s{vehicle.did,rsu.did,digest(framed("session",{&m1,&b2,&b3})),time,0};
    double t4=cpu_ms();
    require(v.sk.size()==32 && model::equal(v.sk,r.sk),"different session keys");
    timing.bytes=m1.size()+b2.size()+b3.size();
    require(timing.bytes==8008,"unexpected signed payload size");
    timing.signed_stages={t1-t0,t2-t1,t3-t2,t4-t3};
    timing.vehicle_ms=(t1-t0)+(t3-t2);
    timing.rsu_ms=(t2-t1)+(t4-t3);
    // In-process correctness guard only. No session key travels between actors.
    if (local_keys) { local_keys->client = v.sk; local_keys->server = r.sk; }
    OPENSSL_cleanse(v.sk.data(),v.sk.size());
    OPENSSL_cleanse(r.sk.data(),r.sk.size());
    auto start=cpu_ms();
    c.commit(s,handoff);
    timing.auth_log_ms=cpu_ms()-start;
    return s;
}
Bytes report_input(const Session& s,const Report& r) {
    auto seq=u64(r.sequence);
    return framed("report",{&s.id,&s.vehicle,&s.rsu,&seq,&r.body});
}
Report sign_report(const Session& s,const Credential& sender,const Bytes& body,
                   uint64_t seq, int noise=0) {
    Report r{body,{},seq};
    r.signature=identity::sign(sender,report_input(s,r),noise);
    return r;
}
// Either the local or edge verifier applies exactly this operation. Routing,
// queues and delays are modeled separately by tools/queues.py.
void check_report(const Context& c,const Session& s,const Report& r) {
    auto& state=c.current(s);
    require(r.sequence!=0 && r.sequence==state.sequence+1,"unexpected report sequence");
    require(identity::verify(c.ta.lookup(s.vehicle,Role::vehicle),report_input(s,r),
            r.signature),"report signature failed");
}
void accept(Context& c,const Session& s,const Report& r,uint64_t time,Measurements& t) {
    auto t0=cpu_ms();
    check_report(c,s,r);
    auto t1=cpu_ms();
    auto data=report_input(s,r);
    c.ledger.append("report",time,digest(concat({&data,&r.signature})));
    c.active.at(s.vehicle).sequence=r.sequence;
    t.verify_ms=t1-t0;
    t.ledger_ms=cpu_ms()-t1;
    // Wire model: public session ID, sequence, body and signature. IDs looked up locally.
    t.report_bytes=s.id.size()+8+r.body.size()+r.signature.size();
}
} // namespace lab
