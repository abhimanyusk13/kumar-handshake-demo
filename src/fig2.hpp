#pragma once
// Kumar et al., Fig. 2 and Section IV.H, DOI 10.1109/TCE.2026.3718168.
// Research prototype. The test driver uses deterministic seeds. The signed
// extension uses fresh independent random inputs. No production credentials.
#ifdef USE_NTL
#include <NTL/lzz_pX.h>
#endif
#include <openssl/evp.h>
#include <openssl/crypto.h>
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

namespace model {
using Byte = unsigned char;
using Bytes = std::vector<Byte>;
using Clock = std::chrono::steady_clock;
constexpr int n = 512, q = 7557773, half = (q - 1) / 2;
constexpr int poly_bytes = 23 * n / 8, bits_bytes = n / 8;
constexpr double beta = 3.192;
using Poly = std::array<int, n>;
void require(bool b, const char* reason) {
    if (!b) throw std::runtime_error(reason);
}
Bytes concat(std::initializer_list<const Bytes*> fields) {
    Bytes out;
    for (auto f : fields) out.insert(out.end(), f->begin(), f->end());
    return out;
}
Bytes slice(const Bytes& b, size_t pos, size_t len) {
    require(pos <= b.size() && len <= b.size()-pos, "short message");
    return {b.begin()+pos, b.begin()+pos+len};
}
Bytes digest(const Bytes& b) {
    Bytes h(32);
    unsigned len = 0;
    require(EVP_Digest(b.data(), b.size(), h.data(), &len, EVP_sha3_256(), nullptr) == 1
            && len == 32, "SHA3-256 failed");
    return h;
}
Bytes pseudonym(const std::string& label) {
    return digest(Bytes(label.begin(), label.end()));
}
Bytes expand(const std::string& label) {
    Bytes b(4096);
    std::unique_ptr<EVP_MD_CTX, decltype(&EVP_MD_CTX_free)> ctx(EVP_MD_CTX_new(), EVP_MD_CTX_free);
    require(ctx && EVP_DigestInit_ex(ctx.get(), EVP_shake256(), nullptr) == 1
            && EVP_DigestUpdate(ctx.get(), label.data(), label.size()) == 1
            && EVP_DigestFinalXOF(ctx.get(), b.data(), b.size()) == 1, "SHAKE256 failed");
    return b;
}
int modq(int64_t x) {
    int r = static_cast<int>(x % q);
    return r < 0 ? r+q : r;
}
int centered(int64_t x) {
    int r = modq(x);
    return r > half ? r-q : r;
}
// Schoolbook negacyclic product. Each accumulator is bounded in magnitude
// by n*(q-1)^2 < 2^55. This is a transparent reference, not an NTL timing run.
Poly reference_product(const Poly& a, const Poly& b) {
    std::array<int64_t, 2*n> t{};
    for (int i=0; i<n; ++i)
        for (int j=0; j<n; ++j)
            t[i+j] += static_cast<int64_t>(a[i]) * b[j];
    Poly out{};
    for (int i=0; i<n; ++i) out[i] = modq(t[i] - t[i+n]);
    return out;
}

#ifdef USE_NTL
// This standalone program owns the thread's NTL modulus context.
NTL::zz_pX native(const Poly& p) {
    static thread_local bool initialized = [] { NTL::zz_p::init(q); return true; }();
    (void)initialized;
    NTL::zz_pX out;
    out.SetLength(n);
    for (int i=0; i<n; ++i) out[i] = NTL::to_zz_p(p[i]);
    out.normalize();
    return out;
}
Poly decoded(const NTL::zz_pX& v) {
    Poly out{};
    for (int i=0; i<n; ++i) out[i] = static_cast<int>(NTL::rep(NTL::coeff(v,i)));
    return out;
}
const NTL::zz_pXModulus& ring() {
    static thread_local const auto modulus = [] {
        NTL::zz_pX f;
        NTL::SetCoeff(f,0,1);
        NTL::SetCoeff(f,n,1);
        return NTL::zz_pXModulus(f);
    }();
    return modulus;
}
#endif
Poly multiply(const Poly& x, const Poly& y) {
#ifdef USE_NTL
    auto a = native(x);
    auto b = native(y);
    NTL::zz_pX product;
    NTL::MulMod(product,a,b,ring());
    return decoded(product);
#else
    return reference_product(x,y);
#endif
}
Poly plus(const Poly& x, const Poly& y) {
#ifdef USE_NTL
    auto a = native(x);
    auto b = native(y);
    return decoded(a+b);
#else
    Poly z{};
    for (int i=0; i<n; ++i) z[i] = modq(x[i]+y[i]);
    return z;
#endif
}
Poly public_a() {
    auto raw = expand("fig2/a");
    Poly a{};
    int j=0;
    for (size_t i=0; i+2<raw.size() && j<n; i+=3) {
        int v = raw[i] | (raw[i+1]<<8) | ((raw[i+2]&127)<<16);
        if (v < q) a[j++] = v;
    }
    require(j == n, "too few uniform samples");
    return a;
}
// Inverse CDF on [-40,40]. Floating-point and data-dependent by design.
// Variable-time research sampler for synthetic experiments only.
Poly noise(const std::string& label) {
    static const auto cdf = [] {
        std::array<double,81> values{};
        double total = 0;
        for (int k=-40; k<=40; ++k) {
            total += std::exp(-(k*k)/(2*beta*beta));
            values[k+40] = total;
        }
        for (double& x : values) x /= total;
        return values;
    }();
    const Bytes raw = expand(label);
    Poly out{};
    for (int i=0; i<n; ++i) {
        uint64_t v = 0;
        for (int j=0; j<8; ++j) v |= uint64_t(raw[8*i+j]) << (8*j);
        const double p = static_cast<double>(v>>11) * 0x1p-53;
        out[i] = int(std::upper_bound(cdf.begin(), cdf.end(), p)-cdf.begin()) - 40;
    }
    return out;
}
Poly share(const Poly& a, const Poly& r, const Poly& f) {
    Poly two_f{};
    for (int i=0; i<n; ++i) two_f[i]=2*f[i];
    return plus(multiply(a,r),two_f);
}
// Canonical little-endian bit stream. n*23 is a whole number of bytes.
Bytes pack(const Poly& p) {
    Bytes out;
    out.reserve(poly_bytes);
    uint32_t acc=0;
    int count=0;
    for (int v : p) {
        require(v>=0 && v<q, "invalid coefficient");
        acc |= static_cast<uint32_t>(v) << count;
        count += 23;
        while (count>=8) {
            out.push_back(static_cast<Byte>(acc));
            count-=8;
            acc>>=8;
        }
    }
    return out;
}
Poly unpack(const Bytes& bytes) {
    require(bytes.size()==poly_bytes, "invalid polynomial length");
    Poly p{};
    size_t offset=0;
    uint32_t acc=0;
    int count=0;
    for (int& c : p) {
        while (count<23) {
            acc |= static_cast<uint32_t>(bytes[offset++]) << count;
            count+=8;
        }
        c = int(acc & ((1u<<23)-1));
        require(c<q, "noncanonical coefficient");
        count-=23;
        acc>>=23;
    }
    return p;
}
Bytes cha(const Poly& k) {
    Bytes b(bits_bytes,0);
    for (int i=0; i<n; ++i)
        if (std::abs(centered(k[i])) > q/4) b[i/8] |= Byte(1u << (i%8));
    return b;
}
Bytes mod2(const Poly& k, const Bytes& hint) {
    require(hint.size()==bits_bytes, "invalid hint");
    Bytes out(bits_bytes,0);
    for (int i=0; i<n; ++i) {
        int bit = (hint[i/8] >> (i%8)) & 1;
        int v = centered(k[i] + bit * half);
        if (v%2 != 0) out[i/8] |= Byte(1u << (i%8));
    }
    return out;
}
bool equal(const Bytes& a, const Bytes& b) {
    return a.size()==b.size() && CRYPTO_memcmp(a.data(),b.data(),a.size())==0;
}
struct Setup {
    const Poly a = public_a();
    const Bytes vehicle = pseudonym("fig2/vehicle"), rsu = pseudonym("fig2/rsu");
};
struct Vehicle {
    Poly ri{};
    Bytes xi, sk;
    Bytes start(const Setup& s, const std::string& label) {
        ri = noise(label+"ri");
        xi = pack(share(s.a, ri, noise(label+"fi")));
        return concat({&xi,&s.vehicle});
    }
    Bytes respond(const Setup& s, const Bytes& m2) {
        require(m2.size()==poly_bytes+bits_bytes+64, "invalid M2 length");
        auto xj = slice(m2,0,poly_bytes);
        auto w = slice(m2,poly_bytes,bits_bytes);
        auto as = slice(m2,poly_bytes+bits_bytes,32);
        auto dj = slice(m2,m2.size()-32,32);
        require(equal(dj,s.rsu), "unexpected RSU pseudonym");
        auto sigma = mod2(multiply(ri,unpack(xj)), w);
        require(equal(as,digest(concat({&xi,&xj,&w,&sigma,&s.vehicle}))), "RSU tag mismatch");
        auto av = digest(concat({&xj,&xi,&w,&sigma,&dj}));
        sk = digest(concat({&s.vehicle,&dj,&xi,&xj,&w,&sigma,&as,&av}));
        return concat({&s.vehicle,&av}); // Fig. 2, step 13
    }
};
struct RoadsideUnit {
    Bytes di, xi, xj, w, sigma, as, sk;
    Bytes reply(const Setup& s, const std::string& label, const Bytes& m1) {
        require(m1.size()==poly_bytes+32, "invalid M1 length");
        xi = slice(m1,0,poly_bytes);
        di = slice(m1,poly_bytes,32);
        require(equal(di,s.vehicle), "unexpected vehicle pseudonym");
        const Poly rj = noise(label+"rj");
        xj = pack(share(s.a,rj,noise(label+"fj")));
        auto ks = multiply(unpack(xi),rj);
        w = cha(ks);
        sigma = mod2(ks,w);
        as = digest(concat({&xi,&xj,&w,&sigma,&di}));
        return concat({&xj,&w,&as,&s.rsu});
    }
    void finish(const Setup& s, const Bytes& m3) {
        require(m3.size()==64 && equal(di,slice(m3,0,32)), "invalid M3");
        auto av = slice(m3,32,32);
        require(equal(av,digest(concat({&xj,&xi,&w,&sigma,&s.rsu}))), "vehicle tag mismatch");
        sk = digest(concat({&di,&s.rsu,&xi,&xj,&w,&sigma,&as,&av}));
    }
};
double milliseconds(Clock::duration d) {
    return std::chrono::duration<double,std::milli>(d).count();
}
} // namespace model
