#!/usr/bin/env python3
"""
PulseVault — 2D GPS + 1D Heart-Rate Kalman Filter Benchmark
===========================================================
Benchmarks 500,000 telemetry samples (lat, lon, heart_rate) in pure Python,
and automatically compiles & benchmarks `kalman_jni.rs` with `rustc -O`
if `rustc` is available on the host. Zero fabricated numbers.
"""

from __future__ import annotations

import math
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

NUM_SAMPLES = 500_000


class ScalarKalman:
    __slots__ = ("x", "p", "q", "r")

    def __init__(self, initial_x: float, initial_p: float, q: float, r: float) -> None:
        self.x = initial_x
        self.p = initial_p
        self.q = q
        self.r = r

    def update(self, measurement: float) -> float:
        p = self.p + self.q
        k = p / (p + self.r)
        x = self.x + k * (measurement - self.x)
        self.x = x
        self.p = p * (1.0 - k)
        return x


def generate_telemetry(n: int) -> tuple[list[float], list[float], list[float], list[float], list[float], list[float]]:
    rng = random.Random(20261219)
    truth_lat = [0.0] * n
    truth_lon = [0.0] * n
    truth_hr = [0.0] * n
    raw_lat = [0.0] * n
    raw_lon = [0.0] * n
    raw_hr = [0.0] * n

    sin = math.sin
    cos = math.cos
    gauss = rng.gauss

    for i in range(n):
        t = i * 0.01
        t_lat = 37.7749 + 0.0020 * sin(t * 0.05) + 0.0005 * cos(t * 0.13)
        t_lon = -122.4194 + 0.0025 * cos(t * 0.04) + 0.0004 * sin(t * 0.11)
        t_hr = 148.0 + 12.0 * sin(t * 0.08) + 3.0 * cos(t * 0.21)

        truth_lat[i] = t_lat
        truth_lon[i] = t_lon
        truth_hr[i] = t_hr

        raw_lat[i] = t_lat + gauss(0.0, 0.0005)
        raw_lon[i] = t_lon + gauss(0.0, 0.0005)
        raw_hr[i] = t_hr + gauss(0.0, 2.5)

    return truth_lat, truth_lon, truth_hr, raw_lat, raw_lon, raw_hr


def run_python_kalman(
    raw_lat: list[float],
    raw_lon: list[float],
    raw_hr: list[float],
) -> tuple[list[float], list[float], list[float], float]:
    n = len(raw_lat)
    kf_lat = ScalarKalman(raw_lat[0], 1.0, 1e-8, 2.5e-7)
    kf_lon = ScalarKalman(raw_lon[0], 1.0, 1e-8, 2.5e-7)
    kf_hr = ScalarKalman(raw_hr[0], 4.0, 0.15, 6.25)

    out_lat = [0.0] * n
    out_lon = [0.0] * n
    out_hr = [0.0] * n

    t0 = time.perf_counter()
    for i in range(n):
        out_lat[i] = kf_lat.update(raw_lat[i])
        out_lon[i] = kf_lon.update(raw_lon[i])
        out_hr[i] = kf_hr.update(raw_hr[i])
    elapsed_s = time.perf_counter() - t0
    return out_lat, out_lon, out_hr, elapsed_s


def rmse(est: list[float], truth: list[float]) -> float:
    acc = 0.0
    for a, b in zip(est, truth):
        d = a - b
        acc += d * d
    return math.sqrt(acc / len(truth))


def main() -> None:
    here = Path(__file__).resolve().parent
    rust_src = here / "kalman_jni.rs"
    rust_bin = here / "kalman_hotpath"

    print(f"PulseVault Kalman Filter Benchmark ({NUM_SAMPLES:,} samples: 2D GPS + 1D HR)")
    print("=" * 72)

    t_gen0 = time.perf_counter()
    truth_lat, truth_lon, truth_hr, raw_lat, raw_lon, raw_hr = generate_telemetry(NUM_SAMPLES)
    t_gen = time.perf_counter() - t_gen0
    print(f"Generated {NUM_SAMPLES:,} synthetic noisy telemetry frames in {t_gen * 1000:.1f} ms")

    out_lat, out_lon, out_hr, py_elapsed_s = run_python_kalman(raw_lat, raw_lon, raw_hr)
    py_ms = py_elapsed_s * 1000.0
    py_sps = NUM_SAMPLES / py_elapsed_s
    py_us_per_sample = (py_elapsed_s * 1e6) / NUM_SAMPLES

    # Approximate meters at SF latitude (~111,132 m/deg lat, ~87,800 m/deg lon)
    raw_gps_rmse_m = math.hypot(
        rmse(raw_lat, truth_lat) * 111_132.0,
        rmse(raw_lon, truth_lon) * 87_800.0,
    )
    flt_gps_rmse_m = math.hypot(
        rmse(out_lat, truth_lat) * 111_132.0,
        rmse(out_lon, truth_lon) * 87_800.0,
    )
    raw_hr_rmse = rmse(raw_hr, truth_hr)
    flt_hr_rmse = rmse(out_hr, truth_hr)

    print("\n[Python 3 Implementation]")
    print(f"  Elapsed time     : {py_ms:.2f} ms")
    print(f"  Throughput       : {py_sps:,.0f} samples/sec")
    print(f"  Latency/sample   : {py_us_per_sample:.3f} us")
    print(f"  GPS RMSE (m)     : {raw_gps_rmse_m:.2f} m (raw) -> {flt_gps_rmse_m:.2f} m (Kalman) "
          f"[{100.0 * (1.0 - flt_gps_rmse_m / raw_gps_rmse_m):.1f}% noise reduction]")
    print(f"  HR RMSE (BPM)    : {raw_hr_rmse:.3f} BPM (raw) -> {flt_hr_rmse:.3f} BPM (Kalman) "
          f"[{100.0 * (1.0 - flt_hr_rmse / raw_hr_rmse):.1f}% noise reduction]")

    rustc = shutil.which("rustc")
    print("\n[Rust NDK/JNI Implementation]")
    if rustc and rust_src.exists():
        print(f"  Found rustc      : {rustc}")
        subprocess.run([rustc, "-O", str(rust_src), "-o", str(rust_bin)], check=True)
        res = subprocess.run([str(rust_bin)], check=True, capture_output=True, text=True)
        line = res.stdout.strip()
        print(f"  Rust output      : {line}")
        kv = dict(part.split("=", 1) for part in line.split("|")[1:])
        rust_ms = float(kv["elapsed_ms"])
        speedup = py_ms / rust_ms
        print(f"  Rust elapsed     : {rust_ms:.3f} ms ({float(kv['samples_per_sec']):,.0f} samples/sec)")
        print(f"  Measured speedup : {speedup:.1f}x (Python vs Rust -O)")
    else:
        print("  rustc status     : NOT INSTALLED on this host (checked PATH).")
        print(f"  Rust source      : {rust_src} (ready for `rustc -O kalman_jni.rs -o kalman_hotpath`)")
        print("  Measured speedup : N/A (not fabricated — run on a host with rustc to measure)")


if __name__ == "__main__":
    main()
