---
description: Rust coding standards optimized for Gemini 4 Neon and Gemini 4 Helium roles and targeted ~3% Python-to-Rust hot-path migrations.
---

# Rust Coding Standards (Neon & Helium Optimized)

1. **Compiler-First Deterministic Gate:** Always run `cargo fmt --check && cargo clippy --all-targets -- -D warnings && cargo test` after the final edit and before waking `Auditor`.
2. **Zero-Panic Production Code:** Forbid `.unwrap()` and `.expect()` outside `#[cfg(test)]`. Propagate failures with `Result<T, E>` and `?` (`thiserror` for library error enums; `anyhow` only at top-level CLI binary boundaries).
3. **Zero `unsafe` by Default:** Include `#![forbid(unsafe_code)]` at crate root. If FFI or SIMD genuinely requires `unsafe`, it triggers a **Complex Risk Override** (`Senior Coder` on `gemini-4-neon-high`/`xhigh` + Security `Auditor` shard + explicit `// SAFETY:` proof comment).
4. **Zero-Copy Hot-Path Allocation Discipline:** Accept slices (`&[T]`, `&str`) instead of owned `Vec`/`String`, pre-allocate buffers (`Vec::with_capacity`), avoid gratuitous `.clone()` inside hot loops, and prove speedup/memory gains against the Python baseline with deterministic benchmarks (`criterion`/`hyperfine` + `Numerical Analyst`).
5. **Batch the Python ↔ Rust FFI Boundary (~3% Hot-Path Rule):** When migrating a Python hot path to Rust via PyO3/`maturin` or a standalone Rust binary, batch arrays/bytes across the boundary once and release the GIL (`py.allow_threads`) during CPU work—never call across FFI per-element inside a Python loop.
6. **Analyze-First, Minimal-Diff & Zero Coding Slop:** Keep crate structure lean, avoid unnecessary trait hierarchies or unused dependencies, and ban tautological comments or placeholder `todo!()`/`unimplemented!()`.
7. **Neon vs. Helium Division of Labor (2-Strike Borrow-Checker Escalation):**
   - **Neon (`Architect` / `Senior Coder` `high–xhigh`):** Owns crate layout, trait/lifetime design, `Send`/`Sync`/concurrency, and PyO3 FFI boundaries.
   - **Helium (`Coder` / `QA` `medium–high`):** Owns pure slice/owned leaf functions against locked signatures (`≤ 3` files), `serde` models, `#[cfg(test)]` tests, and benchmark harnesses—**immediately escalating to `Senior Coder` after 2 borrow-checker or lifetime errors** instead of looping.
