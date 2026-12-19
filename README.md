# Gemini Protocol (`agy` CLI Multi-Agent Workflow)

A 13-role, Max-12 swarm multi-agent workflow optimized for the **Gemini 4 monthly subscription plan** via Antigravity CLI (`agy`)—pairing **Orchestrator (Neon)**, **Gemini 4 Neon**, and **Gemini Helium** across **Low / Medium / Complex** tasks with **100% Virtual Wall anti-cheating enforcement**, **10-criteria Before/After audit scoring**, **higher-quality Judge anti-slop finality**, and **Python-only `numerical-analysis`**.

## Key Documents & Components
- **Architecture Specification:** [gemini-workflow.md](./gemini-workflow.md)
- **Declarative Runtime Config:** [workflow-config.yaml](./workflow-config.yaml)
- **Modular Prompts (Base Policy + 13 Roles):** `prompts/`
- **Strict JSON Schemas (`agy --json-schema`):** `schemas/`
- **Async `agy -p` Swarm Controller & Virtual Wall:** `runner/`
- **Antigravity Hooks & Skill:** `.agents/hooks.json`, `.agents/skills/gemini-protocol/SKILL.md`

## Quick Start

### 1. Run Deterministic Unit Tests (Zero LLM Calls)
```bash
python3 -m unittest discover -s tests -v
```

### 2. Preflight & Subscription Quota Check (Zero LLM Calls)
```bash
python3 -m runner.swarm_runner --dry-run
```
Checks all 14 prompts, all 11 JSON schemas, and live Gemini subscription quota via `agy usage --json` + Python `Decimal` (`numerical-analysis` rule). Automatically pauses if weekly or 5-hour quota utilization is `>= 90%`.

### 3. Run the Workflow From Any Repo (`gemini-workflow` Global CLI)
Installed globally at `~/.local/bin/gemini-workflow` (with skill linked at `~/.gemini/config/skills/gemini-protocol`):

```bash
# Audit & optimize an existing file or codebase
gemini-workflow \
  --workflow audit \
  --objective "Audit and optimize gemini-workflow.md" \
  --target gemini-workflow.md

# Full end-to-end build + deterministic test gate + isolated git worktrees + audit/judge loop
gemini-workflow \
  --workflow build \
  --objective "Implement webhook retry queue" \
  --target src/webhooks/ \
  --verify-cmd "python3 -m unittest discover -s tests" \
  --use-worktrees
```
- Live progress streams to `stderr`; final JSON summary + Before/After scorecard prints to `stdout`.
- Sealed round artifacts (`round-N-audit-pipe.json`, `round-N-judge-ruling.json`, `telemetry.jsonl`, `state.json`) save under `.gemini-wall/runs/<session-name>/`.

### 4. Resume for User-Authorized Extra Rounds (Rounds 4–6)
If a Complex task finishes Round 3 below `95/100`, resume cleanly from the saved checkpoint:
```bash
python3 -m runner.swarm_runner \
  --resume .gemini-wall/runs/<session-name>/state.json \
  --extra-rounds 3 \
  --target gemini-workflow.md
```

### 5. Cross-Run Retrospective & Self-Improvement KPIs (Zero LLM Calls)
```bash
python3 -m runner.retrospective
```
Deterministically aggregates Auditor slop rates, weakest Round 1 criteria, citation violations, and Neon/Helium cache-hit telemetry across `.gemini-wall/runs/*/` to surface user-approved workflow upgrades.
