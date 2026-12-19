---
description: Python coding standards optimized for Gemini 4 Neon and Gemini 4 Helium roles, numerical-analysis determinism, and minimal-diff discipline.
---

# Python Coding Standards (Neon & Helium Optimized)

1. **Stdlib First, Zero Unnecessary Dependencies:** Prefer Python 3.12+ standard library (`pathlib`, `dataclasses`, `asyncio`, `decimal`, `json`, `subprocess`, `unittest`) over third-party packages. Never introduce a dependency without explicit justification.
2. **Strict Type Hints & Frozen Contracts:** Include `from __future__ import annotations`, explicit parameter and return annotations on all functions, and `@dataclass(frozen=True)` for structured records and handoff contracts.
3. **Exact Deterministic Math (`numerical-analysis`):** Use `decimal.Decimal` with explicit rounding for money, quotas, percentages, and exact totals; use `math.isclose` for floats; pin random seeds for simulations; never hardcode mentally computed numbers.
4. **Explicit Resources & Narrow Error Handling:** Always use context managers (`with`), `encoding="utf-8"`, and explicit `timeout=` on subprocess/network calls. Catch specific exception types only—never bare `except:` or `except Exception: pass`.
5. **Analyze-First, Minimal-Diff & Zero Coding Slop:** Read callers, existing helpers, and tests before editing. Reuse local utilities; forbid speculative single-use wrappers, tautological comments, `TODO` stubs, and drive-by reformatting.
6. **Deterministic Gate Before Audit:** Run linting/typecheck/tests (`ruff` / `mypy` when installed, plus `python3 -m unittest` or `pytest`) after the final edit and before handing off to `Auditor`.
7. **Neon vs. Helium Division of Labor:**
   - **Helium (`Coder` / `QA` / `Numerical Analyst` Low–Med):** Typed leaf functions (`≤ 3` files per task), CLI/JSON plumbing, unit tests, and deterministic analytics scripts.
   - **Neon (`Senior Coder` / `Architect` / `Numerical Analyst` Complex):** Async concurrency/semaphores, state machines, Virtual Wall boundaries, profiling, and ~3% Python-to-Rust hot-path boundary design.
