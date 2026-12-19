//! PulseVault Rust NDK / JNI Hot-Path Kalman Filter
//!
//! 2D GPS (Latitude/Longitude) + 1D Heart-Rate Kalman Filter
//! Designed for zero-allocation batch processing over Android NDK JNI
//! and standalone compilation with `rustc -O kalman_jni.rs -o kalman_hotpath`.

use std::time::Instant;

/// 1D Scalar Kalman Filter (used independently for Lat, Lon, and Heart Rate)
#[derive(Clone, Copy)]
pub struct ScalarKalman {
    pub x: f64, // Estimated state
    pub p: f64, // Estimation error covariance
    pub q: f64, // Process noise covariance
    pub r: f64, // Measurement noise covariance
}

impl ScalarKalman {
    #[inline(always)]
    pub const fn new(initial_x: f64, initial_p: f64, q: f64, r: f64) -> Self {
        Self {
            x: initial_x,
            p: initial_p,
            q,
            r,
        }
    }

    #[inline(always)]
    pub fn update(&mut self, measurement: f64) -> f64 {
        // Predict
        self.p += self.q;
        // Update
        let k = self.p / (self.p + self.r);
        self.x += k * (measurement - self.x);
        self.p *= 1.0 - k;
        self.x
    }
}

/// Fused 2D GPS + 1D Heart-Rate Kalman Filter for PulseVault telemetry streams
pub struct PulseVaultKalman {
    lat: ScalarKalman,
    lon: ScalarKalman,
    hr: ScalarKalman,
}

impl PulseVaultKalman {
    pub fn new(init_lat: f64, init_lon: f64, init_hr: f64) -> Self {
        Self {
            lat: ScalarKalman::new(init_lat, 1.0, 1e-8, 2.5e-7),
            lon: ScalarKalman::new(init_lon, 1.0, 1e-8, 2.5e-7),
            hr: ScalarKalman::new(init_hr, 4.0, 0.15, 6.25),
        }
    }

    #[inline(always)]
    pub fn step(&mut self, raw_lat: f64, raw_lon: f64, raw_hr: f64) -> (f64, f64, f64) {
        (
            self.lat.update(raw_lat),
            self.lon.update(raw_lon),
            self.hr.update(raw_hr),
        )
    }
}

/// C-ABI / Android NDK JNI-compatible batch processor (no external crate required)
/// In Android Studio NDK, bind via `external fun filterBatch(inBuf: DoubleArray, outBuf: DoubleArray, n: Int)`
#[no_mangle]
pub unsafe extern "C" fn pulsevault_kalman_filter_batch(
    in_ptr: *const f64,
    out_ptr: *mut f64,
    num_samples: usize,
) {
    if in_ptr.is_null() || out_ptr.is_null() || num_samples == 0 {
        return;
    }
    let input = std::slice::from_raw_parts(in_ptr, num_samples * 3);
    let output = std::slice::from_raw_parts_mut(out_ptr, num_samples * 3);

    let mut kf = PulseVaultKalman::new(input[0], input[1], input[2]);
    for i in 0..num_samples {
        let base = i * 3;
        let (f_lat, f_lon, f_hr) = kf.step(input[base], input[base + 1], input[base + 2]);
        output[base] = f_lat;
        output[base + 1] = f_lon;
        output[base + 2] = f_hr;
    }
}

/// Deterministic xorshift64* PRNG matching Python benchmark generator
struct Rng(u64);
impl Rng {
    fn next_f64(&mut self) -> f64 {
        let mut x = self.0;
        x ^= x >> 12;
        x ^= x << 25;
        x ^= x >> 27;
        self.0 = x;
        let v = x.wrapping_mul(0x2545_F491_4F6C_DD1D);
        ((v >> 11) as f64) * (1.0 / ((1u64 << 53) as f64))
    }

    /// Approximate normal noise via Box-Muller
    fn next_gauss(&mut self) -> f64 {
        let u1 = self.next_f64().max(1e-12);
        let u2 = self.next_f64();
        (-2.0 * u1.ln()).sqrt() * (2.0 * std::f64::consts::PI * u2).cos()
    }
}

fn main() {
    const N: usize = 500_000;
    let mut rng = Rng(0x5055_4C53_4556_4155); // "PULSEVAU"

    let mut raw_data = Vec::with_capacity(N * 3);
    let mut truth_lat = Vec::with_capacity(N);
    let mut truth_lon = Vec::with_capacity(N);
    let mut truth_hr = Vec::with_capacity(N);

    for i in 0..N {
        let t = (i as f64) * 0.01;
        let t_lat = 37.7749 + 0.0020 * (t * 0.05).sin() + 0.0005 * (t * 0.13).cos();
        let t_lon = -122.4194 + 0.0025 * (t * 0.04).cos() + 0.0004 * (t * 0.11).sin();
        let t_hr = 148.0 + 12.0 * (t * 0.08).sin() + 3.0 * (t * 0.21).cos();

        truth_lat.push(t_lat);
        truth_lon.push(t_lon);
        truth_hr.push(t_hr);

        raw_data.push(t_lat + rng.next_gauss() * 0.0005);
        raw_data.push(t_lon + rng.next_gauss() * 0.0005);
        raw_data.push(t_hr + rng.next_gauss() * 2.5);
    }

    let mut out_data = vec![0.0_f64; N * 3];

    let start = Instant::now();
    unsafe {
        pulsevault_kalman_filter_batch(raw_data.as_ptr(), out_data.as_mut_ptr(), N);
    }
    let elapsed = start.elapsed();
    let elapsed_ms = elapsed.as_secs_f64() * 1000.0;

    let mut raw_hr_sq_err = 0.0;
    let mut flt_hr_sq_err = 0.0;
    for i in 0..N {
        let r_err = raw_data[i * 3 + 2] - truth_hr[i];
        let f_err = out_data[i * 3 + 2] - truth_hr[i];
        raw_hr_sq_err += r_err * r_err;
        flt_hr_sq_err += f_err * f_err;
    }

    println!(
        "RUST_BENCHMARK|samples={}|elapsed_ms={:.3}|samples_per_sec={:.0}|raw_hr_rmse={:.4}|flt_hr_rmse={:.4}",
        N,
        elapsed_ms,
        (N as f64) / elapsed.as_secs_f64(),
        (raw_hr_sq_err / N as f64).sqrt(),
        (flt_hr_sq_err / N as f64).sqrt()
    );
}
