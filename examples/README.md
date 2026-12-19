# GemHive Before vs. After Showcase Examples

Five progressive builds (Basic → Mid-Tier → Complex) comparing **BEFORE** (completely walled, standalone `agy -p --model gemini-4-neon-high` run in an isolated `/tmp` workspace with zero GemHive hooks, rules, or prompts) against **AFTER** (built and verified with **GemHive**'s 13-role workflow, deterministic gates, Virtual Wall, `numerical-analysis` rule, and high-fidelity visual polish).

| # | Tier | Example | BEFORE (`before/`) — Standalone `Gemini 4 Neon (high)` | AFTER (`after/`) — **GemHive** |
| :-: | :--- | :--- | :--- | :--- |
| 1 | **Basic** | **Browser OS** | [before/index.html](./01-browser-os/before/index.html) (`309.4s`, `25.5 KB`, raw single-shot) | [after/index.html](./01-browser-os/after/index.html) (Glassmorphic OS, Terminal, File Explorer, live System Monitor) |
| 2 | **Mid-Tier** | **Space Shooter Game** | [before/index.html](./02-space-shooter/before/index.html) (`~235s`, `98.8 KB` monolith, zero evals) | [after/index.html](./02-space-shooter/after/index.html) (`38.6 KB` 60fps neon arcade, Dreadnought Boss, clean HUD) |
| 3 | **Mid-Tier** | **Billiards Game** | [before/index.html](./03-billiards/before/index.html) (`212.3s`, `18.7 KB`, unverified JS float physics) | [after/index.html](./03-billiards/after/index.html) + [verify_physics.py](./03-billiards/after/verify_physics.py) (50-digit `Decimal` `ΔE = 0.000000`) |
| 4 | **Mid-Tier** | **eCommerce DTC PDP** | [before/index.html](./04-dtc-pdp/before/index.html) (`282.7s`, `31.2 KB`, `2x $78 = $156` `"SAVE 12%"` = `$137` mental-math drift) | [after/index.html](./04-dtc-pdp/after/index.html) (Editorial AERO-1 Titanium Flask, exact integer-cent ledger: `2x $48 - 10% = $86.40`) |
| 5 | **Complex** | **PulseVault Android App** | [before/index.html](./05-pulsevault-android/before/index.html) (`321.7s`, `23.9 KB`, zero Kalman proof / Rust hot-path) | [after/index.html](./05-pulsevault-android/after/index.html) + [kalman_benchmark.py](./05-pulsevault-android/after/kalman_benchmark.py) + [kalman_jni.rs](./05-pulsevault-android/after/kalman_jni.rs) (500k-sample GPS RMSE `70.95m → 22.33m`, HR RMSE `2.50 → 0.69 BPM`) |

## Verify the Deterministic Physics & Kalman Scripts
```bash
python3 examples/03-billiards/after/verify_physics.py
python3 examples/05-pulsevault-android/after/kalman_benchmark.py
```

Open any `before/index.html` and `after/index.html` side-by-side in your browser to compare directly.
