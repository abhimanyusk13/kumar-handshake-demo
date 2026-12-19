// This private stdin/stdout channel carries synthetic contact labels and timings only.
#include "session.hpp"
#include <charconv>
#include <sstream>

namespace {
using namespace lab;
constexpr auto columns =
    "time_ms,vehicle,rsu,event,vehicle_ms,rsu_ms,sign_ms,verify_ms,ledger_ms,"
    "auth_log_ms,handshake_bytes,report_bytes,v1_ms,r2_ms,v3_ms,r4_ms,"
    "base_v1_ms,base_r2_ms,base_v3_ms,base_r4_ms,audit_count";

struct Run {
    Context ctx;
    Credential first = ctx.ta.issue("R0", Role::rsu);
    Credential second = ctx.ta.issue("R1", Role::rsu);
    std::map<std::string, Credential> vehicles;
    uint64_t previous = 0;
    size_t contacts = 0;

    Measurements process(const std::string& record) {
        std::istringstream input(record);
        std::string stamp, id, rsu, event;
        require(record.size() <= 64 &&
                std::getline(input, stamp, ',') && std::getline(input, id, ',') &&
                std::getline(input, rsu, ',') && std::getline(input, event), "format");
        uint64_t ms{};
        auto parsed = std::from_chars(stamp.data(), stamp.data()+stamp.size(), ms);
        require(parsed.ec == std::errc{} && parsed.ptr == stamp.data()+stamp.size() &&
                ms >= previous, "timestamp");
        require(id.size() >= 2 && id.size() <= 12 && id.front() == 'v' &&
                id.find_first_not_of("0123456789", 1) == std::string::npos, "vehicle");
        const bool moved = event == "handoff";
        require((moved && rsu == "R1") || (event == "join" && rsu == "R0"), "route");
        require(vehicles.count(id) == size_t(moved), "contact order");
        if (!moved) vehicles.emplace(id, ctx.ta.issue(id, Role::vehicle));
        const auto& car = vehicles.at(id);
        const auto& unit = moved ? second : first;

        // Alternate order and use the same two-bit recovery noise as the lab.
        Measurements m;
        if (contacts % 2 == 0) baseline(ctx, car, unit, m);
        auto session = exchange(ctx, car, unit, ms, moved, m, 2);
        if (contacts % 2 == 1) baseline(ctx, car, unit, m);
        const Bytes body(128, 0x52);
        auto start = cpu_ms();
        auto report = sign_report(session, car, body, 1, 2);
        m.sign_ms = cpu_ms() - start;
        accept(ctx, session, report, ms, m);
        previous = ms;
        ++contacts;
        require(ctx.ledger.size() == 2 * contacts, "audit count");
        return m;
    }
};

void output(const Stages& s) {
    std::cout << ',' << s.v1 << ',' << s.r2 << ',' << s.v3 << ',' << s.r4;
}
} // namespace

int main() try {
    // Keep all warmup state, including synthetic credentials, out of the run.
    for (int i=0; i<16; ++i) Run{}.process("0,v0,R0,join");
    Run run;
    std::cout << std::fixed << std::setprecision(7) << columns << std::endl;
    std::string line;
    while (std::getline(std::cin, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        const auto m = run.process(line);
        std::cout << line << ',' << m.vehicle_ms << ',' << m.rsu_ms << ',' << m.sign_ms
                  << ',' << m.verify_ms << ',' << m.ledger_ms << ',' << m.auth_log_ms
                  << ',' << m.bytes << ',' << m.report_bytes;
        output(m.signed_stages);
        output(m.baseline);
        std::cout << ',' << run.ctx.ledger.size() << std::endl;
        if (!std::cout) return 2;
    }
    if (!std::cin.eof() || !run.ctx.ledger.valid()) {
        std::cerr << "Stream or final ledger validation failed.\n";
        return 2;
    }
    return 0;
} catch (...) {
    std::cerr << "Contact validation or native measurement failed.\n";
    return 1;
}
