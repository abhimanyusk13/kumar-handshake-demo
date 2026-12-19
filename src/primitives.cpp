// Tables II-III. Time only the five operations used by the proposed cost model.
// Batches reduce the effect of clock granularity. Each batch contains 64 calls.
#include "fig2.hpp"
#include <numeric>
using namespace model;
constexpr int width=64;
volatile unsigned int checksum=0;
template <class Run> double sample(const char* name, Run run) {
    std::vector<double> times;
    for (int batch=-5;batch<100;++batch) {
        const auto start = Clock::now();
        for (int i=0;i<width;++i) checksum ^= static_cast<unsigned int>(run(i));
        const auto end = Clock::now();
        if (batch>=0) times.push_back(milliseconds(end-start)/width);
    }
    std::sort(times.begin(),times.end());
    double mean=std::accumulate(times.begin(),times.end(),0.0)/times.size();
    std::cout<<name<<","<<mean<<","<<times[49]<<","<<times[94]<<",6400\n";
    return mean;
}
int main() try {
    std::vector<NTL::zz_pX> x,y;
    std::vector<Bytes> messages,hints;
    std::vector<Poly> values;
    for (int i=0;i<width;++i) {
        // Same field type and degree for addition and multiplication.
        const auto p = share(public_a(),noise("r/"+std::to_string(i)),noise("f/"+std::to_string(i)));
        values.push_back(p);
        hints.push_back(cha(p));
        messages.push_back(digest(pack(p)));
        x.push_back(native(p));
    }
    y = x;
    std::rotate(y.begin(),y.begin()+1,y.end());
    NTL::zz_pX output;
    const auto& modulus = ring();
    std::cout << std::fixed << std::setprecision(9)
              <<"operation,mean_ms,p50_batch_mean_ms,p95_batch_mean_ms,calls\n";
    double mul=sample("ring_multiply",[&](int i){
        NTL::MulMod(output,x[i],y[i],modulus);
        return NTL::rep(NTL::coeff(output,i));
    });
    double add=sample("ring_add",[&](int i){
        NTL::add(output,x[i],y[i]);
        return NTL::rep(NTL::coeff(output,i));
    });
    double hash=sample("sha3_256_32B",[&](int i){return digest(messages[i])[i%32];});
    double hint=sample("cha",[&](int i){return cha(values[i])[i];});
    double parity=sample("mod2",[&](int i){return mod2(values[i],hints[i])[i];});
    double v=2*mul+add+parity+2*hash;
    std::cout<<"vehicle_formula,"<<v<<",,,0\n"<<"rsu_formula,"<<v+hint<<",,,0\n";
    return 0;
} catch(const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
