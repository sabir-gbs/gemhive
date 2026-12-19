---
name: gemini-protocol
description: >-
  Run the Gemini 4 Multi-Agent Workflow (`agy` CLI, 13 roles, Max-12 swarm,
  Virtual Wall, 10-criteria Before/After audit scoring, higher-quality Judge
  anti-slop finality, and Python-only `numerical-analysis` rule). Use when the
  user asks to run the gemini-workflow on a task, codebase, or specification.
---

# Gemini 4 Multi-Agent Workflow (`agy` CLI)

Execute the 13-role Gemini 4 Neon + Helium multi-agent workflow strictly under
the Gemini 4 monthly subscription plan (`agy` CLI) with 100% Virtual Wall
enforcement.

## Authoritative Specification & Config
- Architecture Spec: [gemini-workflow.md](../../../gemini-workflow.md)
- Declarative Config: [workflow-config.yaml](../../../workflow-config.yaml)
- Swarm Runner: [swarm_runner.py](../../../runner/swarm_runner.py)
- Pre-Tool Virtual Wall Hook: [hooks.json](../../hooks.json)

## Procedure

1. **Preflight & Quota Check (Zero LLM Calls):**
   ```bash
   python3 -m runner.swarm_runner --dry-run
   ```
   - Inspect the `quota` block computed deterministically via `agy usage --json` + Python.
   - If `paused: true` (`>= 90%` used), stop and ask the user whether to authorize a throttled run (`--authorize-critical-quota`) or wait/schedule after `reset_time`.
2. **Run the Full Virtual Wall Workflow:**
   ```bash
   python3 -m runner.swarm_runner \
     --objective "<clear objective>" \
     --target "<file-or-dir>"
   ```
   - `Triage` classifies `Low` / `Medium` / `Complex` and live-renames the session in concise purpose-driven `kebab-case`.
   - `Orchestrator` (`gemini-pro-orchestrator-neon`) authors binary `hard_evals[]` and dispatches up to 12 concurrent `agy -p` subagents (soft cap 4 Neon).
   - `Auditor Swarm` scores all 10 criteria (`0..10` each) and authors per-gap `remediation_hard_evals[]`.
   - Higher-quality `Judge` (`gemini-4-neon-high` on Medium, `gemini-4-neon-xhigh` on Complex) receives raw unedited `AuditReport`s via `seal_direct_audit_pipe`, strips `IGNORE / SLOP`, and issues a `FINAL_BINDING` `binding_work_order[]`.
   - Deterministic Python (`runner/audit_loop.py`) calculates all `/100` Before/After scores and `+Δ` deltas (zero mental math).
3. **User Extension Gate (Complex Tasks Only):**
   - If `gate_status == "REQUEST_USER_EXTENSION"` (`< 95/100` after Round 3), present the Round 1–3 Before/After scorecard and ask the user whether to authorize up to 3 additional rounds (`--extra-rounds 3`).
