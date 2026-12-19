#include "fig2.hpp"
namespace model {
void print_digest(const Bytes& data) {
    for (auto b : digest(data))
        std::cout << std::hex << std::setfill('0') << std::setw(2) << int(b);
    std::cout << std::dec << '\n';
}
struct Timing { double vehicle, rsu; };
Timing trial(const Setup& s, int index, bool vector_mode=false) {
    Vehicle v;
    RoadsideUnit r;
    const auto prefix = std::string("fig2/")+std::to_string(index)+"/";
    auto t0 = Clock::now();
    auto m1 = v.start(s,prefix);
    auto t1 = Clock::now();
    auto m2 = r.reply(s,prefix,m1);
    auto t2 = Clock::now();
    auto m3 = v.respond(s,m2);
    auto t3 = Clock::now();
    r.finish(s,m3);
    auto t4 = Clock::now();
    require(m1.size()==1504 && m2.size()==1600 && m3.size()==64, "size mismatch");
    require(v.sk.size()==32 && equal(v.sk,r.sk), "key disagreement");
    if (vector_mode) {
        print_digest(m1);
        print_digest(m2);
        print_digest(m3);
        print_digest(v.sk);
    }
    return {milliseconds((t1-t0)+(t3-t2)), milliseconds((t2-t1)+(t4-t3))};
}
template <typename F> void rejects(F action) {
    try { action(); }
    catch (const std::runtime_error&) { return; }
    throw std::runtime_error("invalid test input accepted");
}
void tests(const Setup& s) {
    for (int i=0; i<24; ++i) {
        auto p = noise(std::to_string(i));
        auto b = (i%2 ? s.a : noise("test/"+std::to_string(i)));
        require(multiply(p,b)==reference_product(p,b),"product cross-check");
        auto add = plus(p,b);
        for (int j=0;j<n;++j) require(add[j]==modq(p[j]+b[j]), "addition cross-check");
    }
    Poly x{}, y{};
    x[n-1]=1;
    y[1]=1;
    auto z = multiply(x,y);
    Poly minus_one{};
    minus_one[0]=q-1;
    require(z == minus_one, "X^n reduction");
    require(unpack(pack(s.a))==s.a, "coefficient packing");
    require(centered(q-1)==-1 && centered(half+1)==-half, "residue convention");
    Poly bounds{};
    bounds[0]=q/4;
    bounds[1]=q/4+1;
    bounds[2]=q-q/4;
    bounds[3]=q-q/4-1;
    require(cha(bounds)[0]==10, "Cha boundary");
    rejects([] { unpack(Bytes(poly_bytes,255)); });
    Vehicle v;
    RoadsideUnit r;
    auto m1 = v.start(s,"fig2/0/");
    auto short_m1 = m1;
    short_m1.pop_back();
    rejects([&]{ r.reply(s,"fig2/0/",short_m1); });
    auto m2 = r.reply(s,"fig2/0/",m1);
    auto bad_as=m2;
    bad_as[poly_bytes+bits_bytes] ^= 1;
    rejects([&]{ v.respond(s,bad_as); });
    auto m3 = v.respond(s,m2);
    auto bad_av=m3;
    bad_av[32] ^= 1;
    rejects([&]{ r.finish(s,bad_av); });
    require(r.sk.empty(), "premature RSU completion");
    r.finish(s,m3);
    require(equal(v.sk,r.sk), "session key test");
    std::cout << "Passed arithmetic, encoding, boundary, malformed input, tag and agreement tests.\n";
}
void describe(const char* label, std::vector<double> times) {
    std::sort(times.begin(),times.end());
    auto quantile = [&](size_t p) { return times[(p*times.size()+99)/100-1]; };
    std::cout << label << " elapsed ms   p50 " << quantile(50) << "   p95 "
              << quantile(95) << "   p99 " << quantile(99) << '\n';
}
int number(const std::string& s) {
    require(!s.empty() && s.size()<=7 && s.find_first_not_of("0123456789")==std::string::npos,
            "expected a nonnegative integer up to 1000000");
    int count = std::stoi(s);
    require(count<=1000000, "max 1000000");
    return count;
}
void benchmark(const Setup& s, int count, bool csv) {
    require(count>0, "run at least one trial");
    for (int i=1; i<=25; ++i) trial(s,-i);
    std::vector<double> v,r,total;
    if (csv) std::cout << "trial,vehicle_ms,rsu_ms,sequential_ms,m1_bytes,m2_bytes,m3_bytes\n";
    for (int i=0; i<count; ++i) {
        Timing t;
        try { t=trial(s,i); }
        catch (const std::exception& e) {
            std::cerr << "Stopped at trial " << i << ". ";
            throw;
        }
        v.push_back(t.vehicle);
        r.push_back(t.rsu);
        total.push_back(t.vehicle+t.rsu);
        if (csv) std::cout << i << ',' << v.back() << ',' << r.back() << ','
                           << total.back() << ",1504,1600,64\n";
    }
    if (csv) return;
    std::cout << "Synthetic Figure 2 reconstruction. Public inputs. No security claim.\n"
              << count << "/" << count << " trials passed both tags and key equality.\n"
              << "Payload bytes   1504 + 1600 + 64 = 3168\n";
    describe("Vehicle",v);
    describe("RSU",r);
    describe("Combined",total);
}
} // namespace model

int main(int argc,char** argv) {
    using namespace model;
    try {
        std::cout << std::fixed << std::setprecision(6);
        Setup s;
        std::string arg = argc>1 ? argv[1] : "";
        if (argc==2 && arg=="--test") tests(s);
        else if (argc==3 && arg=="--vector") trial(s,number(argv[2]),true);
        else if (argc==3 && arg=="--csv") benchmark(s,number(argv[2]),true);
        else if (argc==1 || argc==2) benchmark(s,argc==1 ? 1000 : number(arg),false);
        else throw std::runtime_error("usage: fig2 [COUNT | --test | --vector INDEX | --csv COUNT]");
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
