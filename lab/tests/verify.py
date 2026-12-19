#!/usr/bin/env python3
"""Independent, deterministic reference for the Figure 2 research reconstruction.

Run python3 verify.py ./fig2 to check three synthetic handshakes. The deterministic
inputs and encoding conventions belong to this reproduction, not the authors.
"""
import argparse
from bisect import bisect_right
from hashlib import sha3_256, shake_256
from itertools import accumulate
from math import exp
from pathlib import Path
from struct import iter_unpack
import subprocess
import sys


N, Q, BETA = 512, 7_557_773, 3.192
HALF = (Q - 1) // 2
WEIGHTS = [exp(-k * k / (2 * BETA**2)) for k in range(-40, 41)]
CUMULATIVE = list(accumulate(WEIGHTS))
CDF = [x / CUMULATIVE[-1] for x in CUMULATIVE]


def digest(*fields):
    return sha3_256(b"".join(fields)).digest()


def public_polynomial():
    stream = shake_256(b"fig2/a").digest(4096)
    result = []
    for start in range(0, len(stream) - 2, 3):
        x = int.from_bytes(stream[start:start + 3], "little") & 0x7FFFFF
        if x < Q:
            result.append(x)
            if len(result) == N:
                return result
    raise ValueError("not enough samples for the public polynomial")


def sample(trial, label):
    seed = f"fig2/{trial}/{label}".encode("ascii")
    words = iter_unpack("<Q", shake_256(seed).digest(8 * N))
    return [bisect_right(CDF, (word >> 11) / 2**53) - 40 for word, in words]


def multiply(a, b):
    # Compute the coefficient of each degree directly by a signed dot product.
    # Terms whose degrees wrap past N contribute with a minus sign.
    return [(sum(a[i] * b[k-i] for i in range(k+1))
             - sum(a[i] * b[N+k-i] for i in range(k+1, N))) % Q
            for k in range(N)]


def pack(values, width=1):
    if len(values) != N or not all(0 <= x < (1 << width) for x in values):
        raise ValueError("invalid coefficient vector")
    number = sum(x << (i * width) for i, x in enumerate(values))
    return number.to_bytes(N * width // 8, "little")


def centered(x):
    return (x + HALF) % Q - HALF


def reconcile(values, hint):
    return pack([centered(x + bit * HALF) % 2 for x, bit in zip(values, hint)])


def reference(trial):
    a = public_polynomial()
    vi, rj_id = digest(b"fig2/vehicle"), digest(b"fig2/rsu")
    ri, fi, rj, fj = [sample(trial, label) for label in ("ri", "fi", "rj", "fj")]
    vehicle = [(x + 2 * e) % Q for x, e in zip(multiply(a, ri), fi)]
    rsu = [(x + 2 * e) % Q for x, e in zip(multiply(a, rj), fj)]
    xi, xj = pack(vehicle, 23), pack(rsu, 23)

    ks = multiply(vehicle, rj)
    hint = [int(4 * abs(centered(x)) > Q) for x in ks]
    omega = pack(hint)
    sigma_s = reconcile(ks, hint)
    sigma_v = reconcile(multiply(rsu, ri), hint)
    if sigma_s != sigma_v:
        raise ValueError(f"reconciliation failed for trial {trial}")

    alpha_s = digest(xi, xj, omega, sigma_s, vi)
    alpha_v = digest(xj, xi, omega, sigma_v, rj_id)
    key = digest(vi, rj_id, xi, xj, omega, sigma_v, alpha_s, alpha_v)
    messages = (xi + vi, xj + omega + alpha_s + rj_id, vi + alpha_v)
    if tuple(map(len, messages)) != (1504, 1600, 64):
        raise ValueError("unexpected Figure 2 payload sizes")
    return [digest(value).hex() for value in (*messages, key)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path, help="compiled Figure 2 executable")
    args = parser.parse_args()
    binary = args.binary.resolve()
    for trial in range(3):
        expected = reference(trial)
        result = subprocess.run([str(binary), "--vector", str(trial)],
                                capture_output=True, text=True, timeout=30)
        if result.returncode:
            sys.exit(f"trial {trial} failed with status {result.returncode}: {result.stderr.strip()}")
        actual = result.stdout.splitlines()
        if len(actual) != len(expected):
            sys.exit(f"trial {trial}: expected 4 digests, received {len(actual)}")
        for name, observed, predicted in zip(("M1", "M2", "M3", "SK"), actual, expected):
            if observed != predicted:
                sys.exit(f"trial {trial}, {name}: expected {predicted}, got {observed}")
        print(f"Trial {trial} passed. All four digests match.")


if __name__ == "__main__":
    main()
