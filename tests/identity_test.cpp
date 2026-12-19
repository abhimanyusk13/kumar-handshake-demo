#include "../src/identity.hpp"
#include <iostream>

namespace {
void expect(bool success, const char* why) {
    if (!success) throw std::runtime_error(why);
}
template<typename F> void expect_rejection(F operation) {
    try { operation(); }
    catch (const std::runtime_error&) { return; }
    throw std::runtime_error("Expected a rejected operation");
}
}

int main() try {
    using namespace identity;
    const auto v = enroll("vehicle");
    const auto other = enroll("vehicle");
    expect(v.did.size() == 32 && v.public_key.size() == 1312, "Unexpected enrollment size");
    expect(v.did != other.did && v.public_key != other.public_key, "Repeated enrollment");
    const Bytes data{0,42,0,255};
    for (int noise=0; noise<=3; ++noise) {
        auto sig = sign(v, data, noise);
        expect(sig.size()==2420 && verify(v.public_key, data, sig), "Signature failure");
        expect(!verify(other.public_key, data, sig), "Wrong key accepted");
        expect(!verify(v.public_key, {0,42,0,254}, sig), "Modified data accepted");
        expect(!verify({}, data, sig), "Malformed public key accepted");
        sig[0] ^= 1;
        expect(!verify(v.public_key, data, sig), "Modified signature accepted");
        sig.pop_back();
        expect(!verify(v.public_key, data, sig), "Short signature accepted");
    }
    for (int noise : {-1,4,7,8,1792,1793}) expect_rejection([&]{ sign(v,data,noise); });
    auto bad = v;
    bad.helper[0] ^= 0x0f;
    expect_rejection([&]{ sign(bad,data); });
    bad = v;
    bad.did[0] ^= 1;
    expect_rejection([&]{ sign(bad,data); });
    bad = v;
    bad.label = "rsu";
    expect_rejection([&]{ sign(bad,data); });
    bad = v;
    bad.simulated_device = other.simulated_device;
    expect_rejection([&]{ sign(bad,data); });
    // Three bit changes in each of two groups still leave a majority in both.
    auto sparse = v;
    sparse.simulated_device[0] ^= 0x87;
    sparse.simulated_device[1] ^= 0x03;
    expect(verify(v.public_key, data, sign(sparse,data)), "Distributed errors failed");
    expect(verify(v.public_key, {}, sign(v,{})), "Empty message failed");
    std::cout << "Enrollment, noisy reconstruction, ML-DSA-44 and rejection tests passed.\n";
    return 0;
} catch (const std::exception& e) {
    std::cerr << e.what() << '\n';
    return 1;
}
