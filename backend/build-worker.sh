#!/usr/bin/env bash
# bash backend/build-worker.sh /path/to/kumar-lab-extended /path/to/live-worker
set -eu
if [[ $# != 2 || ! -f "$1/src/session.hpp" ]]; then
    echo 'Usage: bash build-worker.sh LAB_DIR OUTPUT_BINARY (requires src/session.hpp)' >&2
    exit 2
fi
here="$(cd "$(dirname "$0")" && pwd)"
flags=(-O3 -std=c++17 -Wall -Wextra -Wpedantic -DUSE_NTL -I"$1/src")
if [[ "$(uname -s)" == Darwin ]]; then
    : "${OPENSSL_PREFIX:=$(brew --prefix openssl@3)}"
    : "${NTL_PREFIX:=$(brew --prefix ntl)}"
    : "${GMP_PREFIX:=$(brew --prefix gmp)}"
fi
for prefix in "${OPENSSL_PREFIX:-}" "${NTL_PREFIX:-}" "${GMP_PREFIX:-}"; do
    if [[ -n "$prefix" ]]; then
        flags+=(-isystem "$prefix/include" -L"$prefix/lib")
    fi
done
if [[ -n "${NTL_LIB:-}" ]]; then
    flags+=(-L"$NTL_LIB" "-Wl,-rpath,$NTL_LIB")
    if [[ "$(uname -s)" == Linux ]]; then
        flags+=(-Wl,--disable-new-dtags)
    fi
fi
mkdir -p "$(dirname "$2")"
"${CXX:-c++}" "${flags[@]}" "$here/live_worker.cpp" -lntl -lgmp -lcrypto -o "$2"
