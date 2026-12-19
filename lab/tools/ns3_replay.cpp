// Transport with optional CPU service profiles. Each trace row starts an independent three-datagram
// exchange. The two aggregate access links carry no authentication secrets.
#include <ns3/internet-stack-helper.h>
#include <ns3/ipv4-address-helper.h>
#include <ns3/point-to-point-helper.h>
#include <ns3/queue-size.h>
#include <ns3/simulator.h>
#include <ns3/string.h>
#include <ns3/traffic-control-helper.h>
#include <ns3/udp-socket-factory.h>
#include <ns3/uinteger.h>
#include <algorithm>
#include <array>
#include <charconv>
#include <cmath>
#include <fstream>
#include <unordered_map>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>
#include <vector>

using namespace ns3;
using std::string;

struct Request {
    uint64_t ms{};
    string vehicle, event;
    unsigned link{};
    unsigned received{};
    std::array<Time,4> service{};
    Time compute, rsu_wait, vehicle_wait, elapsed;
    bool done=false;
};

std::vector<Request> readTrace(const string& path) {
    std::ifstream stream(path);
    string row;
    auto next = [&]() {
        if (!std::getline(stream, row)) return false;
        if (!row.empty() && row.back() == '\r') row.pop_back();
        return true;
    };
    if (!next() || row != "time_ms,vehicle,rsu,event")
        throw std::runtime_error("Expected a mobility CSV with time_ms,vehicle,rsu,event");
    std::vector<Request> requests;
    while (next()) {
        auto invalid = [&]() { throw std::runtime_error("Invalid or unsorted row " +
                                                       std::to_string(requests.size()+2)); };
        const auto a = row.find(','), b = row.find(',',a+1), c = row.find(',',b+1);
        if (a==string::npos || b==string::npos || c==string::npos) invalid();
        Request r;
        auto time = std::from_chars(row.data(), row.data()+a, r.ms);
        if (time.ec!=std::errc{} || time.ptr!=row.data()+a || r.ms>9000000000000ULL ||
            (!requests.empty() && requests.back().ms>r.ms)) invalid();
        r.vehicle = row.substr(a+1,b-a-1);
        auto rsu = row.substr(b+1,c-b-1);
        r.event = row.substr(c+1);
        if (r.vehicle.size()<2 || r.vehicle[0]!='v' ||
            r.vehicle.find_first_not_of("0123456789",1)!=string::npos ||
            (rsu!="R0" && rsu!="R1") || (r.event!="join" && r.event!="handoff")) invalid();
        r.link = rsu=="R1";
        requests.push_back(r);
    }
    if (stream.bad() || requests.empty() || requests.size() >= UINT32_MAX)
        throw std::runtime_error("Trace must contain 1 to 4294967294 events");
    return requests;
}

// Input is the lab's unquoted numeric CSV. Check all event keys before scheduling.
std::vector<string> split(string row) {
    if (!row.empty() && row.back()=='\r') row.pop_back();
    std::vector<string> fields;
    size_t first=0, comma;
    while ((comma=row.find(',',first))!=string::npos) {
        fields.push_back(row.substr(first,comma-first));
        first=comma+1;
    }
    fields.push_back(row.substr(first));
    return fields;
}

void loadProfile(std::vector<Request>& rows, const string& path, const string& mode) {
    std::ifstream input(path);
    string line;
    if (!std::getline(input,line)) throw std::runtime_error("Missing processor profile");
    auto header=split(line);
    auto index=[&](const string& name) -> size_t {
        if (std::count(header.begin(),header.end(),name)!=1)
            throw std::runtime_error("Expected one profile column " + name);
        return std::find(header.begin(),header.end(),name)-header.begin();
    };
    const auto ms=index("time_ms"), car=index("vehicle"), rsu=index("rsu"), event=index("event");
    string prefix=mode=="baseline" ? "base_" : "";
    std::array<size_t,4> fields={index(prefix+"v1_ms"),index(prefix+"r2_ms"),
                                 index(prefix+"v3_ms"),index(prefix+"r4_ms")};
    size_t n=0;
    for (auto& row : rows) {
        ++n;
        if (!std::getline(input,line)) throw std::runtime_error("Missing processor row");
        auto values=split(line);
        if (values.size()!=header.size() || values[ms]!=std::to_string(row.ms) ||
            values[car]!=row.vehicle || values[rsu]!=("R"+std::to_string(row.link)) ||
            values[event]!=row.event)
            throw std::runtime_error("Profile mismatch on row " + std::to_string(n+1));
        for (unsigned i=0; i<4; ++i) {
            const auto& v=values[fields[i]];
            size_t used=0;
            const double duration=std::stod(v,&used);
            if (used!=v.size() || !std::isfinite(duration) || duration<0 || duration>60000)
                throw std::runtime_error("Bad CPU time on row " + std::to_string(n+1));
            row.service[i]=NanoSeconds(std::llround(duration*1e6));
        }
    }
    if (std::getline(input,line) || input.bad()) throw std::runtime_error("Unexpected profile row");
}

class Replay {
    std::vector<Request> events;
    const string mode;
    const bool profiled;
    std::array<Time,2> station_free{};
    std::unordered_map<string,Time> vehicle_free;
    const std::array<uint32_t,3> lengths;
    std::array<std::array<Ptr<Socket>,2>,2> endpoints{};
    uint64_t frames=0, wire_bytes=0;

    void onTransmit(Ptr<const Packet> packet) {
        ++frames;
        wire_bytes += packet->GetSize();
    }
    void send(uint32_t id, unsigned step) {
        // The five-byte simulation marker fits within the specified payload.
        std::vector<uint8_t> data(lengths.at(step));
        for (unsigned k=0; k<4; ++k) data[k] = uint8_t(id >> (8*k));
        data[4] = uint8_t(step);
        auto socket = endpoints[events[id].link][step%2];
        auto queued = socket->Send(Create<Packet>(data.data(), data.size()));
        if (queued!=int(data.size())) throw std::runtime_error("Failed to send UDP payload");
    }
    void dispatch(uint32_t id, unsigned stage) {
        auto& e=events[id];
        if (stage<3) send(id,stage);
        else {
            e.elapsed=Simulator::Now()-MilliSeconds(e.ms);
            e.done=true;
        }
    }
    void submit(uint32_t id, unsigned stage) {
        if (!profiled) {
            dispatch(id,stage);
            return;
        }
        // CPU jobs enter service in arrival order, including final RSU checks.
        auto& e=events[id];
        const bool station=stage%2==1;
        Time& free_at=station ? station_free[e.link] : vehicle_free[e.vehicle];
        const Time now=Simulator::Now(), start=std::max(free_at,now);
        auto& wait=station ? e.rsu_wait : e.vehicle_wait;
        wait+=start-now;
        e.compute+=e.service.at(stage);
        free_at=start+e.service[stage];
        Simulator::Schedule(free_at-now, &Replay::dispatch,this,id,stage);
    }
    void receive(Ptr<Socket> socket) {
        while (auto packet = socket->Recv()) {
            uint8_t marker[5]{};
            if (packet->CopyData(marker,5)!=5) throw std::runtime_error("Truncated marker");
            uint32_t id=0;
            for (unsigned k=0; k<4; ++k) id |= uint32_t(marker[k]) << (8*k);
            auto& event = events.at(id);
            unsigned step = marker[4];
            if (packet->GetSize()!=lengths.at(step) || event.received!=step ||
                socket!=endpoints[event.link][1-step%2])
                throw std::runtime_error("Unexpected datagram");
            ++event.received;
            submit(id,step+1);
        }
    }

  public:
    Replay(const string& trace, const string& variant, const string& profile)
        : events(readTrace(trace)), mode(variant), profiled(!profile.empty()),
          lengths(variant=="signed" ? std::array<uint32_t,3>{1504,4020,2484}
                                     : std::array<uint32_t,3>{1504,1600,64}) {
        if (profiled) loadProfile(events,profile,mode);
    }
    void run() {
        InternetStackHelper ip;
        ip.SetIpv6StackInstall(false);
        PointToPointHelper channel;
        channel.SetDeviceAttribute("DataRate",StringValue("100Mbps"));
        channel.SetDeviceAttribute("Mtu",UintegerValue(1500));
        channel.SetChannelAttribute("Delay",StringValue("1ms"));
        channel.SetQueue("ns3::DropTailQueue<Packet>", "MaxSize",QueueSizeValue(QueueSize("100p")));
        for (unsigned link=0; link<2; ++link) {
            NodeContainer pair;
            pair.Create(2);
            ip.Install(pair);
            auto devices=channel.Install(pair);
            Ipv4AddressHelper assign;
            assign.SetBase(link ? "10.2.0.0" : "10.1.0.0","255.255.255.0");
            auto addresses = assign.Assign(devices);
            // Leave only the DropTail device queues. No hidden queue discipline.
            TrafficControlHelper traffic;
            traffic.Uninstall(devices);
            for (unsigned i=0; i<2; ++i) {
                if (!devices.Get(i)->TraceConnectWithoutContext("PhyTxBegin",
                        MakeCallback(&Replay::onTransmit,this)))
                    throw std::runtime_error("Missing point-to-point transmission trace");
                auto& socket = endpoints[link][i];
                socket=Socket::CreateSocket(pair.Get(i),UdpSocketFactory::GetTypeId());
                if (socket->Bind(InetSocketAddress(addresses.GetAddress(i),9000))<0 ||
                    socket->Connect(InetSocketAddress(addresses.GetAddress(1-i),9000))<0)
                    throw std::runtime_error("UDP socket setup failed");
                socket->SetRecvCallback(MakeCallback(&Replay::receive,this));
            }
        }
        for (uint32_t id=0; id<events.size(); ++id)
            Simulator::Schedule(MilliSeconds(events[id].ms), &Replay::submit,this,id,0u);
        Simulator::Run(); // Drain the queues, including all reassembly timers.
        for (auto& pair : endpoints) for (auto& socket : pair) socket->Close();
    }
    void report() const {
        std::vector<double> elapsed;
        auto ms=[](Time t){ return t.GetNanoSeconds()/1e6; };
        std::cout << "time_ms,vehicle,rsu,event,mode,received_messages,delivered,transport_ms";
        if (profiled) std::cout << ",compute_ms,rsu_queue_ms,vehicle_queue_ms,completion_ms";
        std::cout << '\n' << std::fixed << std::setprecision(6);
        for (const auto& e : events) {
            std::cout << e.ms << ',' << e.vehicle << ",R" << e.link << ',' << e.event << ','
                      << mode << ',' << e.received << ',' << int(e.done) << ',';
            if (e.done) {
                std::cout << ms(e.elapsed-e.compute-e.rsu_wait-e.vehicle_wait);
                if (profiled) std::cout << ',' << ms(e.compute) << ',' << ms(e.rsu_wait)
                                        << ',' << ms(e.vehicle_wait) << ',' << ms(e.elapsed);
                elapsed.push_back(ms(e.elapsed));
            } else if (profiled) std::cout << ",,,,";
            std::cout << '\n';
        }
        std::sort(elapsed.begin(),elapsed.end());
        std::cerr << std::fixed << std::setprecision(6) << "mode=" << mode << " attempts="
                  << events.size() << " delivered=" << elapsed.size() << " tx_frames=" << frames
                  << " tx_bytes=" << wire_bytes;
        if (!elapsed.empty()) {
            auto q = [&](unsigned p){return elapsed[(elapsed.size()*p+99)/100-1];};
            for (auto p : {50,95,99})
                std::cerr << " p" << p << (profiled ? "_completion_ms=" : "_ms=") << q(p);
        }
        std::cerr << '\n';
    }
};

int main(int argc, char** argv) {
    if ((argc!=3 && argc!=4) || (argc==4 && !argv[3][0]) || (string(argv[2])!="signed" && string(argv[2])!="baseline")) {
        std::cerr << "usage: ns3-replay TRACE.csv signed|baseline [PROFILE.csv]\n";
        return 2;
    }
    try {
        Replay replay(argv[1], argv[2], argc==4 ? argv[3] : "");
        replay.run();
        replay.report();
        Simulator::Destroy();
        return 0;
    } catch (const std::exception& e) {
        Simulator::Destroy();
        std::cerr << e.what() << '\n';
        return 1;
    }
}
