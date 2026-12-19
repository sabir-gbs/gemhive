# Gemhive

A **13-role, Max-12 swarm** multi-agent workflow optimized for the **Gemini 4 monthly subscription plan** via Antigravity CLI (`agy`)—pairing **Orchestrator (Neon)**, **Gemini 4 Neon**, and **Gemini Helium** across **Low / Medium / Complex** tasks with a **Virtual Wall** anti-cheating layer, **10-criteria Before/After audit scoring**, **higher-quality Judge anti-slop finality**, **Python-only `numerical-analysis`**, and **cross-run retrospective KPIs**.

## Architecture & Components
- **Architecture Specification (Audited `99/100`):** [gemini-workflow.md](./gemini-workflow.md)
- **Declarative Runtime Config:** [workflow-config.yaml](./workflow-config.yaml)
- **Modular Prompts (Shared Base Policy + 13 Roles):** `prompts/`
- **Strict JSON Schemas (`agy --json-schema`):** `schemas/`
- **Async `agy -p` Swarm Controller, Virtual Wall & Retrospective Engine:** `runner/`
- **Antigravity Hooks, Language Rules & Skill:** `.agents/hooks.json`, `.agents/rules/`, `.agents/skills/gemini-protocol/SKILL.md`
- **CLI Entrypoints:** `bin/gemhive` (and alias `bin/gemini-workflow`)

## Quick Start

### 1. Install CLI & Skill Globally (Optional)
```bash
chmod +x bin/gemhive bin/gemini-workflow
mkdir -p ~/.local/bin ~/.gemini/config/skills
ln -sfn "$(pwd)/bin/gemhive" ~/.local/bin/gemhive
ln -sfn "$(pwd)/bin/gemini-workflow" ~/.local/bin/gemini-workflow
ln -sfn "$(pwd)/.agents/skills/gemini-protocol" ~/.gemini/config/skills/gemini-protocol
```

### 2. Run Deterministic Unit Tests (Zero LLM Calls)
```bash
python3 -m unittest discover -s tests -v
```

### 3. Preflight & Subscription Quota Check (Zero LLM Calls)
```bash
gemhive --dry-run
```
Validates all 14 prompts, all 11 JSON schemas, and live Gemini subscription quota via `agy usage --json` + Python `Decimal`. Automatically pauses if weekly or 5-hour quota utilization reaches `>= 90%`.

### 4. Run Gemhive From Any Repo
```bash
# Audit & optimize an existing file or codebase
gemhive \
  --workflow audit \
  --objective "Audit and optimize target specification" \
  --target gemini-workflow.md \
  --verify-cmd "python3 -m unittest discover -s tests"

# Full end-to-end build + deterministic test gate + isolated git worktrees + audit/judge loop
gemhive \
  --workflow build \
  --objective "Implement webhook retry queue" \
  --target src/webhooks/ \
  --verify-cmd "python3 -m unittest discover -s tests" \
  --use-worktrees
```
- Live timestamped progress streams to `stderr`; final JSON summary + Before/After scorecard prints to `stdout`.
- Sealed round artifacts (`round-N-audit-pipe.json`, `round-N-judge-ruling.json`, `telemetry.jsonl`, `state.json`) save under `.gemini-wall/runs/<session-name>/`.

### 5. Resume for User-Authorized Extra Rounds (Rounds 4–6)
If a Complex task finishes Round 3 below `95/100`, resume cleanly from its saved checkpoint:
```bash
gemhive \
  --resume .gemini-wall/runs/<session-name>/state.json \
  --extra-rounds 3 \
  --target gemini-workflow.md
```

### 6. Cross-Run Retrospective & Self-Improvement KPIs (Zero LLM Calls)
```bash
python3 -m runner.retrospective
```
Deterministically aggregates Auditor slop rates, weakest Round 1 criteria, citation violations, and Neon/Helium prefix-cache telemetry across `.gemini-wall/runs/*/` to surface user-approved workflow upgrades.
