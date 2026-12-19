#pragma once
#include <openssl/ssl.h>
#include <openssl/kdf.h>
#include "session.hpp"

namespace handoff {
using lab::Bytes;
using model::require;
using Context = std::unique_ptr<SSL_CTX, decltype(&SSL_CTX_free)>;
using Peer = std::unique_ptr<SSL, decltype(&SSL_free)>;

// OpenSSL TLS 1.3 external PSK, with one trusted RSU cluster. The runner
// models private context transfer in memory. No secret is passed to SQLite.
struct Binding {
    Bytes identity, key;
    ~Binding() { OPENSSL_cleanse(key.data(), key.size()); }
    Binding(const Bytes& secret, const Bytes& id) : identity(id), key(32) {
        identity::detail::Ctx ctx(EVP_PKEY_CTX_new_id(EVP_PKEY_HKDF, nullptr), EVP_PKEY_CTX_free);
        const auto info=lab::text("kumar-lab/handoff-external-psk/v1");
        size_t n=key.size();
        require(ctx && EVP_PKEY_derive_init(ctx.get())>0 &&
                EVP_PKEY_CTX_set_hkdf_md(ctx.get(), EVP_sha256())>0 &&
                EVP_PKEY_CTX_set1_hkdf_salt(ctx.get(), id.data(), int(id.size()))>0 &&
                EVP_PKEY_CTX_set1_hkdf_key(ctx.get(), secret.data(), int(secret.size()))>0 &&
                EVP_PKEY_CTX_add1_hkdf_info(ctx.get(), info.data(), int(info.size()))>0 &&
                EVP_PKEY_derive(ctx.get(), key.data(), &n)>0 && n==32, "handoff key derivation failed");
    }
};
inline SSL_SESSION* psk_session(SSL* ssl, const Binding& binding) {
    unsigned char cipher_id[]={0x13,0x01};
    const SSL_CIPHER* cipher=SSL_CIPHER_find(ssl,cipher_id);
    SSL_SESSION* s=SSL_SESSION_new();
    if (s && cipher && SSL_SESSION_set_protocol_version(s,TLS1_3_VERSION) &&
        SSL_SESSION_set_cipher(s,cipher) &&
        SSL_SESSION_set1_master_key(s,binding.key.data(),binding.key.size())) return s;
    SSL_SESSION_free(s);
    return nullptr;
}
inline int client_psk(SSL* ssl,const EVP_MD* md,const unsigned char** id,size_t* n,SSL_SESSION** s) {
    *s=nullptr;
    if (md && !EVP_MD_is_a(md,"SHA256")) return 1;
    auto& b=*static_cast<Binding*>(SSL_get_app_data(ssl));
    *id=b.identity.data(); *n=b.identity.size(); *s=psk_session(ssl,b);
    return *s!=nullptr;
}
inline int server_psk(SSL* ssl,const unsigned char* id,size_t n,SSL_SESSION** s) {
    auto& b=*static_cast<Binding*>(SSL_get_app_data(ssl));
    *s=nullptr;
    if (n!=b.identity.size() || CRYPTO_memcmp(b.identity.data(),id,n)!=0) return 1;
    *s=psk_session(ssl,b);
    return *s!=nullptr;
}
inline Context configuration() {
    Context ctx(SSL_CTX_new(TLS_method()),SSL_CTX_free);
    require(ctx && SSL_CTX_set_min_proto_version(ctx.get(),TLS1_3_VERSION) &&
            SSL_CTX_set_max_proto_version(ctx.get(),TLS1_3_VERSION) &&
            SSL_CTX_set_ciphersuites(ctx.get(),"TLS_AES_128_GCM_SHA256") &&
            SSL_CTX_set1_groups_list(ctx.get(),"X25519MLKEM768") &&
            SSL_CTX_set_num_tickets(ctx.get(),0), "TLS configuration unavailable");
    return ctx;
}
inline void advance(SSL* peer) {
    if (SSL_is_init_finished(peer)) return;
    int rc=SSL_do_handshake(peer);
    if (rc==1) return;
    int e=SSL_get_error(peer,rc);
    require(e==SSL_ERROR_WANT_READ || e==SSL_ERROR_WANT_WRITE,"TLS handoff failed");
}
inline Bytes export_key(SSL* peer) {
    Bytes key(32);
    const std::string label="EXPORTER-kumar-lab-next-handoff";
    require(SSL_export_keying_material(peer,key.data(),key.size(),label.c_str(),label.size(),
                                       nullptr,0,0)==1,"TLS key export failed");
    return key;
}
inline size_t resume(SSL_CTX* ctx,const lab::PeerKeys& previous,const Bytes& binding,
                     lab::PeerKeys& next) {
    Binding cb(previous.client,binding), sb(previous.server,binding);
    Peer client(SSL_new(ctx),SSL_free), server(SSL_new(ctx),SSL_free);
    require(client && server,"TLS allocation");
    SSL_set_app_data(client.get(),&cb); SSL_set_app_data(server.get(),&sb);
    SSL_set_psk_use_session_callback(client.get(),client_psk);
    SSL_set_psk_find_session_callback(server.get(),server_psk);
    BIO *left=nullptr,*right=nullptr;
    require(BIO_new_bio_pair(&left,0,&right,0)==1,"TLS transport allocation");
    SSL_set_bio(client.get(),left,left); SSL_set_bio(server.get(),right,right);
    SSL_set_connect_state(client.get()); SSL_set_accept_state(server.get());
    for (int i=0;i<32 && !(SSL_is_init_finished(client.get()) && SSL_is_init_finished(server.get()));++i) {
        advance(client.get()); advance(server.get());
    }
    require(SSL_is_init_finished(client.get()) && SSL_is_init_finished(server.get()) &&
            SSL_session_reused(client.get()) && SSL_session_reused(server.get()) &&
            SSL_get_negotiated_group(client.get())>0,"external PSK handshake incomplete");
    next.client=export_key(client.get()); next.server=export_key(server.get());
    require(model::equal(next.client,next.server),"handoff key confirmation failed");
    return BIO_number_written(left)+BIO_number_written(right);
}
} // namespace handoff
