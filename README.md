<p align="center">
  <img src="./assets/gemhive-icon.png" alt="GemHive icon" width="128" />
</p>

# GemHive

Most people complain about Gemini 4 and Antigravity that the caching is horrible. This is why I created GemHive to maximize the productivity of Gemini 4 Neon and Gemini 4 Helium with variety of specific roles.

Run in your terminal (or paste into Antigravity):

```bash
curl -fsSL https://raw.githubusercontent.com/sabir-gbs/gemhive/main/install.sh | bash
```

## 60-Second Explainer

https://github.com/user-attachments/assets/6575ada7-44cd-4c32-834b-ca942d8ed4e9

> **Full 14-Minute 4K Walkthrough (5 Real Builds: Standalone Gemini 4 Neon High vs. GemHive):**  
> [Watch on YouTube (`14:46`, 4K `2160p`)](https://youtu.be/q5fLq-11klQ) · [Browse all 5 Before/After Examples (`examples/`)](./examples/README.md)

GemHive is a **13-role, Max-12 swarm** multi-agent workflow built for the **Gemini 4 monthly subscription plan** on the Antigravity CLI (`agy`)—no separate API keys or pay-per-token billing. Instead of letting one bloated conversation drift, bust prefix caches, burn weekly Neon quota on routine work, or grade its own mistakes, GemHive enforces **prefix-cache-first prompt ordering**, **strict complexity routing**, **fresh-context Virtual Wall isolation**, **10-criteria Before/After scoring**, **higher-quality Judge anti-slop finality**, and **deterministic Python-only math**.

In our first live dogfooding run auditing [gemhive.md](./gemhive.md) across 37 isolated `agy -p` calls, GemHive achieved an **`85.10%` prefix cache hit rate (`21,043,987` cached tokens read)** and drove the specification from **`58/100 → 87/100 → 94/100 → 99/100`** by Round 3.

---

## High-Level Workflow Diagram

<p align="center">
  <img src="./assets/gemhive-icon.png" alt="GemHive icon" width="44" />
  <br />
  <strong>GemHive</strong>
</p>

<br />

```mermaid
flowchart TD
    subgraph GemHive["GemHive — 13-Role / Max-12 Swarm | Baseline: Gemini 4 Neon (medium)\nhttps://github.com/sabir-gbs/gemhive | Author: Sabir Semerkant (growthbysabir.com)"]
        direction TD
        Pad[" "]:::pad ~~~ Req["User Request"]
        Req --> Triage["1. Triage (helium-low)"]

        Triage -->|Low| Low["Direct Worker\n(Helium)"]
        Triage -->|Medium| Med["2. Orchestrator (neon)\n+ Worker Swarm (2-5 Helium)"]
        Triage -->|Complex / Risk| Comp["2. Orchestrator (neon)\n→ 3. Recon (Helium) → 4. Architect (neon)\n→ Build Swarm (<=12, Max-4 Neon)"]

        Low --> Gate["Deterministic Gate\n(--verify-cmd + EvalLock + Artifacts)"]
        Med --> Gate
        Comp --> Gate

        Gate -->|Fail: Retry| Rem
        Gate -->|Pass| Audit["9. Auditor Swarm (Blind, Fresh)\nLow: helium-high | Med: neon-med\nComplex: tiered 3-6 shards"]
        Audit -->|Low: 1 Round| Done["Deliver + Before/After Scorecard"]
        Audit -->|Med/Complex: SHA-256 Pipe| Judge["10. Judge (Med: neon-high | Complex: neon-xhigh)\nDrops Slop + FINAL_BINDING Order"]

        Judge -->|"Target Met / Empty Order\n(Med >=92 | Complex >=95 & 0 CRIT)"| Done
        Judge -->|Work Order| Rem["Remediation Swarm\n(Disjoint Waves)"] --> Gate
        Judge -->|Complex <95 After R3| Ext["User Gate: +3 Rounds?"]
        Ext -->|Yes: R4-R6| Rem
        Ext -->|Stop| Done
    end

    classDef entry fill:#e8f0fe,stroke:#4285f4,stroke-width:2px,color:#1a1a1a
    classDef low fill:#e6f4ea,stroke:#34a853,stroke-width:1.5px,color:#1a1a1a
    classDef med fill:#e8f0fe,stroke:#4285f4,stroke-width:1.5px,color:#1a1a1a
    classDef comp fill:#fce8e6,stroke:#ea4335,stroke-width:1.5px,color:#1a1a1a
    classDef judge fill:#fef7e0,stroke:#fbbc05,stroke-width:2px,color:#1a1a1a
    classDef gate fill:#f1f3f4,stroke:#5f6368,stroke-width:1.5px,color:#1a1a1a
    classDef pad fill:none,stroke:none,color:transparent

    class Req,Triage entry
    class Low low
    class Med,Rem med
    class Comp,Audit comp
    class Judge,Ext judge
    class Gate,Done gate
```

---

## The 13 Specialized Roles

Each role runs in an isolated `agy -p` subprocess with exact `--model`, `--mode`, `--sandbox`, `--json-schema`, and `--print-timeout` bounds defined in [workflow-config.yaml](./workflow-config.yaml):

| # | Role | Concise Description | Model / Effort (Low / Med / Complex) | Why Chosen for This Role |
| :--- | :--- | :--- | :--- | :--- |
| 1 | **Triage / Router** | Classifies `Low`/`Medium`/`Complex`, enforces risk overrides, names sessions in `kebab-case`, and writes 1–3 compact evals for Low fast-path. | `gemini-helium-low` / `gemini-helium-low` / `gemini-helium-medium` | Sub-second routing at minimal quota cost; classification needs fast schema output, never Neon thinking tokens. |
| 2 | **Orchestrator** | Authors binary `hard_evals[]`, coordinates up to **12 concurrent subagents** (max 4 Neon), shards Auditors, and executes Judge's `FINAL_BINDING` work orders without editing deliverables directly. | *Bypassed* / `gemini-pro-orchestrator-neon` / `gemini-pro-orchestrator-neon` | Purpose-built Gemini 4 orchestration model tuned for multi-agent planning, strict JSON handoffs, and dependency wave scheduling. |
| 3 | **Researcher / Explorer** | Runs 2–5 parallel read-only recon passes to map callers, reusable helpers, and untouched files before edits begin. | *Bypassed* / `gemini-helium-low` / `gemini-helium-medium` | High-throughput parallel file reading at half the token burn of Neon, keeping Neon quota reserved for architecture, auditing, and judging. |
| 4 | **Architect / Planner** | Emits schema-only `ArchitectureContract` JSON locking module interfaces, invariants, and strictly disjoint `owned_paths` before parallel Complex builds. | *Bypassed* / *Opt.* `gemini-4-neon-medium` / `gemini-4-neon-high` (`→ xhigh`) | Cross-cutting system boundaries and concurrency invariants require Neon's deep reasoning upfront to prevent conflicting parallel diffs. |
| 5 | **Coder** | Fast parallel builder for Low/Medium tasks, bounded Complex leaf subtasks (`<= 3` files), and isolated remediations. | `gemini-helium-low` (`→ med`) / `gemini-helium-medium` (`→ high`) / `gemini-helium-high` | Helium delivers fast, high-throughput code generation on well-scoped specs with hard evals; escalates to Senior Coder after 2 failed strikes (including Rust borrow-checker fights). |
| 6 | **Senior Coder** | Owns Complex core logic, concurrency/security paths, Rust crate/lifetime/PyO3 FFI architecture, root-cause debugging, and `CRITICAL`/`HIGH` remediations. | *N/A* / *Esc.* `gemini-4-neon-high` / `gemini-4-neon-high` (`→ xhigh`) | Hard multi-file state machines, security fixes, and Rust lifetime/FFI proofs require Neon High/XHigh reasoning depth that Helium drops under pressure. |
| 7 | **Content Writer** | Writes and revises specs, docs, RFCs, changelogs, and copy grounded in verified repo files with zero AI prose slop. | `gemini-helium-low` / `gemini-helium-medium` / `gemini-4-neon-medium` (`→ high`) | Helium handles routine docs and targeted rewrites cheaply and quickly; Neon steps in on Complex technical specs requiring tight cross-file precision. |
| 8 | **QA / Test Engineer** | Converts locked `hard_evals[]` into independent unit, integration, adversarial, and held-out tests under builder-read-only `tests/evals/**`. | *Det. only* / `gemini-helium-medium` (`→ high`) / `gemini-helium-high` (`→ xhigh`) | Helium High/XHigh generates thorough adversarial test cases in parallel with builders without consuming Neon's 4-slot concurrency cap. |
| 9 | **Auditor** | Blind, fresh-context high-recall verifier scoring 10 criteria (`0..10`), authoring per-gap `remediation_hard_evals[]`, and flagging ~3% Python-to-Rust hot paths. | `gemini-helium-high` / `gemini-4-neon-medium` / **Tiered Swarm** (`docs`: `helium-high`, `std`: `neon-medium`, `critical`/`security`: `neon-high`) | Tiered sizing matches recall to risk: Helium High audits Low/docs cheaply, Neon Medium covers standard shards, and Neon High catches subtle security/logic gaps while staying below Judge. |
| 10 | **Judge** | **Final binding authority (`FINAL_BINDING`).** Deduplicates Auditor Swarm overlap, rejects auditing slop and phantom citations into `ignored_slop[]`, calibrates scores, and issues immutable work orders. | *Bypassed* / `gemini-4-neon-high` / `gemini-4-neon-xhigh` *(clean delta: `neon-high`)* | Strictly outranks every Auditor tier so false positives and auditing slop are filtered with higher reasoning fidelity; steps down to Neon High on clean Delta Re-Audits to save quota. |
| 11 | **Context Compactor** | Threshold-triggered (`>20k` tokens) lossless compressor for oversized logs, diffs, stack traces, and older GUI frames before Neon calls. | *Bypassed* / `gemini-helium-low` / `gemini-helium-low` | Ultrafast, cheap mechanical compression protects Neon's unified 1M input+thinking pool and prevents prompt-bloat cache misses. |
| 12 | **Computer User** | Executes genuine GUI-only browser/desktop flows and visual E2E checks (3–5 screenshot sliding window, 30-step cap, human gates on CAPTCHAs/irreversible actions). | `gemini-helium-low` / `gemini-helium-medium` (`→ high`) / `gemini-helium-high` + `neon-med/high` recovery | Helium keeps multi-step UI navigation loops fast and low-latency, while Neon recovery intervenes only on 2-strike stuck states. |
| 13 | **Numerical Analyst** | Enforces the **`numerical-analysis` rule (zero mental math):** writes and runs deterministic Python scripts (`Decimal` for exact math, fixed seeds) with harness-attested stdout. | `gemini-helium-medium` / `gemini-helium-high` (`→ neon-xhigh`) / `gemini-4-neon-high` (`→ xhigh`) | Helium Medium/High writes clean deterministic Python scripts fast for standard calculations; Neon High/XHigh handles complex statistical, financial, or modeling derivations. |

---

## Policies & Guardrails

Every policy below is enforced mechanically in [workflow-config.yaml](./workflow-config.yaml), [prompts/_base-policy.md](./prompts/_base-policy.md), [.agents/hooks.json](./.agents/hooks.json), and [runner/wall.py](./runner/wall.py):

| Policy / Guardrail | Why It Exists |
| :--- | :--- |
| **Virtual Wall Policy** (`virtual_wall_policy`) | Prevents role collusion, self-grading, test tampering, and prompt-injection cheating by isolating every `agy -p` call in a fresh session, enforcing a fail-closed `PreToolUse` hook, locking evals with SHA-256 `EvalLock`, and piping raw Auditor outputs directly to Judge. |
| **Strict No-Hallucination & Citation Gate** (`verify_citations`) | Eliminates fabricated file paths, line numbers, APIs, and command outputs by mechanically verifying every `AuditReport` `path:line` citation and `WorkerDelivery` artifact path against disk before Judge triage. |
| **Numerical-Analysis Rule** (`numerical-analysis`) | Eliminates LLM mental-math errors by requiring deterministic Python (`decimal.Decimal` for exact math, fixed seeds) with harness-attested stdout for any calculation, count, score, delta, or metric. |
| **Anti-Slop Policy** (`anti_slop_policy`) | Blocks both coding slop (unrequested refactors, dead abstractions, fake tests, swallowed errors) and prose slop (banned hype buzzwords, filler openers, ungrounded claims) across builders, writers, and auditors. |
| **No Quiet Failures Policy** (`no_quiet_failures_policy`) | Prevents hidden bugs, corrupted state, and false-green passes by forbidding swallowed exceptions, silent fallbacks, unchecked subprocess exit codes, and fail-open security hooks. |
| **Anti-Delusion & Model-Specific Policies** (`anti_delusion_and_model_policies`) | Counters Neon and Helium failure modes (sycophancy, overthinking loops, false completion claims, premature victory) with strict JSON schema contracts, bounded effort tiers, and `FINAL_BINDING` Judge finality. |
| **Analyze-First & Minimal Code Change Policy** (`code_change_policy`) | Stops drive-by rewrites and merge conflicts by requiring parallel read-only recon first, strictly disjoint `owned_paths`, and the smallest surgical diff needed to satisfy `hard_evals[]`. |
| **Targeted ~3% Python-to-Rust Hot-Path Policy** (`python_to_rust_policy`) | Captures ~100× performance gains on verified CPU/memory bottlenecks while rejecting wholesale rewrites as slop and requiring explicit user approval before any Rust migration. |
| **Audit & Judge Finality Policy** (`audit_policy`) | Guarantees measurable quality convergence without infinite loops via 10-criteria Before/After scoring (`92+` Medium, `95+` Complex), zero duplicate inter-round audits, and a higher-tier Judge that filters auditing slop. |
| **Swarm & Quota Throttling Policy** (`swarm` + `agy usage --json`) | Protects weekly Gemini 4 subscription limits by capping concurrency at Max-12 swarm / Max-4 Neon, stepping down automatically at `70%` and `85%` usage, and pausing at `>= 90%`. |
| **Risk-Override Policy** (`risk_overrides`) | Prevents under-resourcing high-blast-radius changes by automatically forcing auth, secrets, crypto, billing, DB migrations, concurrency, and prod infra into the full Complex path. |
| **Purpose-Driven Kebab-Case Naming Policy** (`naming_policy`) | Keeps multi-agent logs, checkpoints, worktrees, and live sessions immediately scannable by enforcing strict `kebab-case` names and live session renames when scope shifts. |
| **Neon/Helium Language Standards** (`.agents/rules/*.md`) | Prevents language-specific model traps with auto-discovered Python and Rust standards, including 2-strike Rust borrow-checker escalation from Helium `Coder` to Neon `Senior Coder`. |
| **Safe Self-Improvement Policy** (`self_improvement_policy`) | Improves workflow reliability over time via deterministic cross-run KPI analysis (`runner/retrospective.py`) without allowing silent, unreviewed prompt or config mutation. |

---

## How the Flow Works

Every task runs through a strict, complexity-routed pipeline designed to protect your weekly subscription quota while enforcing production rigor:

1. **Quota Preflight & Adaptive Throttling (`agy usage --json`):** Before spawning agents, GemHive checks live Gemini 5-hour and weekly quota via deterministic Python (`Decimal`). Healthy (`< 70%`) allows the full **Max-12 swarm / Max-4 Neon** ceiling; elevated (`70%–<85%`) throttles to `6 / 2`; high (`85%–<90%`) throttles to `3 / 1`; critical (`>= 90%`) pauses and asks for user authorization.
2. **Complexity Triage & Risk Overrides:** `Triage` classifies incoming work as **Low**, **Medium**, or **Complex** and assigns a concise purpose-driven `kebab-case` session name (live-updated via `product.v1.ConversationService/UpdateConversation` whenever scope shifts). Tasks touching auth, secrets, crypto, billing, DB migrations, concurrency, or prod infra automatically force **Complex**.
3. **Analyze-First, Contract-First Planning:** On Medium/Complex build tasks, parallel `Researcher` agents map callers, reusable helpers, and untouched files so builders make the **minimal surgical diff**. On Complex builds, `Architect / Planner` locks interfaces and strictly disjoint `owned_paths` before any code is written.
4. **Hard-Eval Driven Parallel Execution:** `Orchestrator` never hands off vague prompts. Every worker assignment carries binary, objectively verifiable `hard_evals[]`, locked with a SHA-256 `EvalLock` on Medium/Complex builds and remediation waves (excluding Low builds). Parallel write workers run in conflict-free waves; `--use-worktrees` isolates parallel Medium/Complex `--workflow build` workers only in ephemeral detached git worktrees.
5. **Prefix-Cache-First Prompt Layout:** Every `agy -p` invocation assembles prompts in strict byte-identical prefix order:
   `prompts/_base-policy.md` → `prompts/<role>.md` → `shared_static_context` → `shard_specific_payload`.
   Parallel `Auditor` and `Coder` shards reuse the same cached prefix (under the illustrative relative cost-model assumption in [gemhive.md](./gemhive.md#L55): thinking/output `5×` uncached input and `100×` cached input), keeping both TTFT and weekly quota burn low.
6. **Deterministic Gate Before LLM Thinking:** Build, lint, and test commands (`--verify-cmd`), `EvalLock` hash verification and diff cheat scanning (Medium/Complex builds and remediation waves; non-worktree builds for diff scan), and `WorkerDelivery` artifact path verification run **before** waking Neon Auditors. Failing builds bounce back without spending Neon quota. After Auditors return, `runner/wall.py::verify_citations` mechanically verifies `AuditReport` `path:line` citations before Judge triage, flagging violations onto the sealed pipe.
7. **Tiered Auditor Swarm → Direct Pipe → Higher-Quality Judge:**
   - Fresh-context, read-only `Auditor` shards inspect deliverables blind (without seeing which model/role authored them), score each of the **10 rubric criteria (`0..10`)**, and attach concrete `remediation_hard_evals[]` to every gap.
   - Raw, unedited `AuditReport`s flow across a SHA-256 sealed pipe straight to `Judge` (`gemini-4-neon-high` on Medium; `gemini-4-neon-xhigh` on Complex Round 1 and any `CRITICAL`/cheat round, stepping down to `delta_clean_model` `gemini-4-neon-high` on clean Delta Re-Audits).
   - `Judge` deduplicates swarm overlap, classifies every finding into `CRITICAL`, `HIGH`, `MEDIUM`, `LOW` (deferred), or `IGNORE` (auditing slop / hallucinated citations), and issues a **`FINAL_BINDING`** `binding_work_order[]` that `Orchestrator` executes verbatim without debate.
8. **Bounded Rounds, Deterministic Scoring & Zero Duplicate Audits:**
   - **Low:** 1 audit round reporting `/100` score.
   - **Medium:** Up to 2 rounds targeting `>= 92/100` with `0 CRITICAL` (early-stops on target or empty `binding_work_order`).
   - **Complex:** Up to 3 rounds targeting **`>= 95/100`** with `0 CRITICAL` (early-stops on target or empty `binding_work_order`). Round `N`'s post-remediation `after_judge` carries straight into Round `N+1` (zero duplicate inter-round audits). If Round 3 finishes below `95/100` or with `CRITICAL > 0`, GemHive checkpoints state and asks the user whether to authorize **up to 3 additional rounds (Rounds 4–6)**.
   - All `/100` totals, `+Δ` deltas, and telemetry summaries are computed in Python (`decimal.Decimal`)—never mentally by an LLM.

---

## Quick Start

### 1. Set Your Antigravity Base Model
Set your interactive Antigravity session baseline model to **`Gemini 4 Neon (medium)`** (`gemini-4-neon-medium`):
```bash
agy --model gemini-4-neon-medium
```
*(In an active `agy` session, switch via `/model` → **Gemini 4 Neon (Medium)**.)*  
Setting your base session to **Gemini 4 Neon (medium)** balances strong interactive planning with sustainable weekly subscription quota burn, while `gemhive` automatically overrides `--model` per isolated `agy -p` role (`Helium` for fast routing/recon/coding/compaction, `Neon High/XHigh` only where deep architecture, auditing, or `FINAL_BINDING` judging is required).

### 2. Install CLI & Skill Globally
```bash
git clone https://github.com/sabir-gbs/gemhive.git
cd gemhive
chmod +x bin/gemhive
mkdir -p ~/.local/bin ~/.gemini/config/skills
ln -sfn "$(pwd)/bin/gemhive" ~/.local/bin/gemhive
ln -sfn "$(pwd)/.agents/skills/gemini-protocol" ~/.gemini/config/skills/gemini-protocol
```

### 3. Verify Unit Tests & Subscription Quota (Zero LLM Calls)
```bash
python3 -m unittest discover -s tests -v
gemhive --dry-run
```

### 4. Run GemHive From Any Repository
```bash
# Audit & optimize an existing file or specification
gemhive \
  --workflow audit \
  --objective "Audit and optimize target specification" \
  --target gemhive.md \
  --verify-cmd "python3 -m unittest discover -s tests"

# Full end-to-end build + deterministic test gate + isolated git worktrees + audit/judge loop
gemhive \
  --workflow build \
  --objective "Implement webhook retry queue" \
  --target src/webhooks/ \
  --verify-cmd "python3 -m unittest discover -s tests" \
  --use-worktrees
```

### 5. Resume for Extra Rounds (Rounds 4–6) & Run Retrospective KPIs
```bash
# Resume a Complex run checkpointed after Round 3 (< 95/100)
gemhive \
  --resume .gemini-wall/runs/<session-name>/state.json \
  --extra-rounds 3 \
  --target gemhive.md

# Aggregate cross-run KPIs, slop rates, and cache-hit telemetry (zero LLM calls)
python3 -m runner.retrospective
```

Full architecture specification: [gemhive.md](./gemhive.md)

---

**Author:** Sabir Semerkant ([growthbysabir.com](https://growthbysabir.com))
