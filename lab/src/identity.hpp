#pragma once
// Experimental enrollment and signing extension. No physical device is involved.
// Only the DID and encoded public key belong in the verifier's registry.
#include <openssl/core_names.h>
#include <openssl/crypto.h>
#include <openssl/evp.h>
#include <openssl/kdf.h>
#include <openssl/params.h>
#include <openssl/rand.h>
#include <array>
#include <memory>
#include <stdexcept>
#include <string>
#include <vector>

#if OPENSSL_VERSION_NUMBER < 0x30500000L
#error "This experiment requires OpenSSL 3.5+ with ML-DSA-44"
#endif

#ifdef MEASURE_SIGNING
#include <ctime>
#endif
namespace identity {
#ifdef MEASURE_SIGNING
// Optional thread-CPU probes used ONLY in bin/signing-costs.
namespace probes {
inline thread_local std::array<double,5> marks{};
inline void mark(int i) {
    timespec ts{};
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID,&ts)!=0) throw std::runtime_error("CPU time unavailable");
    marks.at(i)=double(ts.tv_sec)*1000+double(ts.tv_nsec)*1e-6;
}
}
#define LAB_SIGNING_MARK(i) ::identity::probes::mark(i)
#else
#define LAB_SIGNING_MARK(i) ((void)0)
#endif
using Bytes = std::vector<unsigned char>;
inline constexpr std::size_t did_bytes = 32, public_key_bytes = 1312, signature_bytes = 2420;
inline constexpr int repetitions = 7, material_bits = 256;
using Response = std::array<unsigned char, material_bits * repetitions / 8>;

struct Credential {
    Bytes did, public_key;
    std::string label;
    Response helper{};
    // Local secret synthetic device state. Never serialize it or send it to a peer.
    Response simulated_device{};
    ~Credential() { OPENSSL_cleanse(simulated_device.data(), simulated_device.size()); }
};

namespace detail {
inline void check(bool ok, const char* why) {
    if (!ok) throw std::runtime_error(why);
}
struct Material {
    std::array<unsigned char, material_bits / 8> bytes{};
    ~Material() { OPENSSL_cleanse(bytes.data(), bytes.size()); }
};
using Key = std::unique_ptr<EVP_PKEY, decltype(&EVP_PKEY_free)>;
using Ctx = std::unique_ptr<EVP_PKEY_CTX, decltype(&EVP_PKEY_CTX_free)>;
using Sig = std::unique_ptr<EVP_SIGNATURE, decltype(&EVP_SIGNATURE_free)>;

inline void derive_seed(Material& input, const Credential& c, Material& seed) {
    check(c.did.size() == did_bytes && !c.label.empty() && c.label.size() <= 256,
          "Invalid credential metadata");
    std::unique_ptr<EVP_KDF, decltype(&EVP_KDF_free)> kdf(
        EVP_KDF_fetch(nullptr, "HKDF", nullptr), EVP_KDF_free);
    check(bool(kdf), "HKDF unavailable");
    std::unique_ptr<EVP_KDF_CTX, decltype(&EVP_KDF_CTX_free)> ctx(
        EVP_KDF_CTX_new(kdf.get()), EVP_KDF_CTX_free);
    auto salt = c.did;
    std::string info = "kumar-lab/v1/ML-DSA-44/" + c.label;
    char md[] = "SHA256";
    OSSL_PARAM params[] = {
        OSSL_PARAM_construct_utf8_string(OSSL_KDF_PARAM_DIGEST, md, 0),
        OSSL_PARAM_construct_octet_string(OSSL_KDF_PARAM_KEY, input.bytes.data(), input.bytes.size()),
        OSSL_PARAM_construct_octet_string(OSSL_KDF_PARAM_SALT, salt.data(), salt.size()),
        OSSL_PARAM_construct_octet_string(OSSL_KDF_PARAM_INFO, info.data(), info.size()),
        OSSL_PARAM_construct_end()
    };
    check(ctx && EVP_KDF_derive(ctx.get(), seed.bytes.data(), seed.bytes.size(), params) == 1,
          "HKDF derivation failed");
}

inline Key keypair(Material& input, const Credential& c) {
    Material seed;
    derive_seed(input, c, seed);
    LAB_SIGNING_MARK(2);
    Ctx ctx(EVP_PKEY_CTX_new_from_name(nullptr, "ML-DSA-44", nullptr), EVP_PKEY_CTX_free);
    OSSL_PARAM params[] = {
        OSSL_PARAM_construct_octet_string(OSSL_PKEY_PARAM_ML_DSA_SEED,
                                          seed.bytes.data(), seed.bytes.size()),
        OSSL_PARAM_construct_end()
    };
    check(ctx && EVP_PKEY_keygen_init(ctx.get()) > 0 &&
          EVP_PKEY_CTX_set_params(ctx.get(), params) > 0, "ML-DSA-44 seed setup failed");
    EVP_PKEY* raw = nullptr;
    int ok = EVP_PKEY_keygen(ctx.get(), &raw);
    Key key(raw, EVP_PKEY_free);
    check(ok > 0 && key, "ML-DSA-44 key generation failed");
    return key;
}
inline Bytes public_bytes(EVP_PKEY* key) {
    Bytes pk(public_key_bytes);
    std::size_t length = 0;
    check(EVP_PKEY_get_octet_string_param(key, OSSL_PKEY_PARAM_PUB_KEY, pk.data(),
                                          pk.size(), &length) == 1 && length == pk.size(),
          "ML-DSA-44 public key export failed");
    return pk;
}

// Recover a uniform 256-bit value via a code-offset helper and majority vote.
// Synthetic bit errors occupy positions [0, noise), a controlled burst.
inline Key recover(const Credential& c, int noise) {
    check(noise >= 0 && noise <= material_bits * repetitions, "Invalid synthetic noise count");
    Material input;
    for (int i = 0; i < material_bits; ++i) {
        int votes = 0;
        for (int j = 0; j < repetitions; ++j) {
            const int pos = repetitions * i + j;
            int recovered = ((c.simulated_device[pos/8] ^ c.helper[pos/8]) >> (pos%8)) & 1;
            votes += recovered ^ int(pos < noise);
        }
        if (votes > repetitions/2)
            input.bytes[i/8] |= static_cast<unsigned char>(1u << (i%8));
    }
    LAB_SIGNING_MARK(1);
    auto key = keypair(input, c);
    check(public_bytes(key.get()) == c.public_key, "Reconstructed credential differs from enrollment");
    return key;
}
} // namespace detail

inline Credential enroll(const std::string& label, const Response* measured = nullptr) {
    Credential c;
    c.label = label;
    c.did.resize(did_bytes);
    detail::Material input;
    detail::check(RAND_bytes(c.did.data(), int(c.did.size())) == 1 &&
                  RAND_priv_bytes(input.bytes.data(), int(input.bytes.size())) == 1 &&
                  RAND_priv_bytes(c.simulated_device.data(), int(c.simulated_device.size())) == 1,
                  "Enrollment randomness unavailable");
    if (measured) c.simulated_device = *measured;
    c.helper = c.simulated_device;
    for (int pos = 0; pos < material_bits * repetitions; ++pos) {
        const int i = pos / repetitions;
        const unsigned bit = (input.bytes[i/8] >> (i%8)) & 1u;
        c.helper[pos/8] ^= static_cast<unsigned char>(bit << (pos%8));
    }
    c.public_key = detail::public_bytes(detail::keypair(input, c).get());
    return c;
}

inline Bytes sign(const Credential& c, const Bytes& data, int noise = 0) {
    LAB_SIGNING_MARK(0);
    auto key = detail::recover(c, noise);
    LAB_SIGNING_MARK(3);
    detail::Sig algorithm(EVP_SIGNATURE_fetch(nullptr, "ML-DSA-44", nullptr), EVP_SIGNATURE_free);
    detail::Ctx ctx(EVP_PKEY_CTX_new_from_pkey(nullptr, key.get(), nullptr), EVP_PKEY_CTX_free);
    Bytes sig(signature_bytes);
    std::size_t len = sig.size();
    detail::check(ctx && algorithm &&
                  EVP_PKEY_sign_message_init(ctx.get(), algorithm.get(), nullptr) == 1 &&
                  EVP_PKEY_sign(ctx.get(), sig.data(), &len, data.data(), data.size()) == 1 &&
                  len == sig.size(), "ML-DSA-44 signing failed");
    LAB_SIGNING_MARK(4);
    return sig;
}

inline bool verify(const Bytes& public_key, const Bytes& data, const Bytes& signature) {
    if (public_key.size() != public_key_bytes || signature.size() != signature_bytes) return false;
    detail::Key key(EVP_PKEY_new_raw_public_key_ex(nullptr, "ML-DSA-44", nullptr,
                                                  public_key.data(), public_key.size()),
                    EVP_PKEY_free);
    if (!key) return false;
    detail::Sig algorithm(EVP_SIGNATURE_fetch(nullptr, "ML-DSA-44", nullptr), EVP_SIGNATURE_free);
    detail::Ctx ctx(EVP_PKEY_CTX_new_from_pkey(nullptr, key.get(), nullptr), EVP_PKEY_CTX_free);
    return ctx && algorithm &&
           EVP_PKEY_verify_message_init(ctx.get(), algorithm.get(), nullptr) == 1 &&
           EVP_PKEY_verify(ctx.get(), signature.data(), signature.size(),
                           data.data(), data.size()) == 1;
}
} // namespace identity
#undef LAB_SIGNING_MARK
