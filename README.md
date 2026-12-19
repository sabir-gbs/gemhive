# Gemhive

Most people complain about Gemini 4 and Antigravity that the caching is horrible. This is why I created Gemhive to maximize the productivity of Gemini 4 Neon and Gemini 4 Helium with variety of specific roles.

Gemhive is a **13-role, Max-12 swarm** multi-agent workflow built for the **Gemini 4 monthly subscription plan** on the Antigravity CLI (`agy`)—no separate API keys or pay-per-token billing. Instead of letting one bloated conversation drift, bust prefix caches, burn weekly Neon quota on routine work, or grade its own mistakes, Gemhive enforces **prefix-cache-first prompt ordering**, **strict complexity routing**, **fresh-context Virtual Wall isolation**, **10-criteria Before/After scoring**, **higher-quality Judge anti-slop finality**, and **deterministic Python-only math**.

In our first live dogfooding run auditing [gemini-workflow.md](./gemini-workflow.md) across 37 isolated `agy -p` calls, Gemhive achieved an **`85.10%` prefix cache hit rate (`21,043,987` cached tokens read)** and drove the specification from **`58/100 → 87/100 → 94/100 → 99/100`** by Round 3.

---

## High-Level Workflow Diagram

```mermaid
flowchart TD
    User["User Request"] --> Triage["1. Triage / Router\n(gemini-helium-low)"]

    %% Low Fast-Path
    Triage -->|Low| LowWork["Direct Worker\n(Coder / Writer / Computer User / Numerical Analyst)"]
    LowWork --> LowDet{"Deterministic Gate\n(Build / Lint / Tests)"}
    LowDet -->|Pass| LowAudit["9. Single-Round Auditor\n(gemini-helium-high)"]
    LowAudit --> Done["Deliver Output +\nBefore/After Scorecard"]

    %% Medium Standard Path
    Triage -->|Medium| MedOrch["2. Orchestrator\n(gemini-pro-orchestrator-neon)\nHard-Eval Checklists + 2-5 Swarm"]
    MedOrch --> MedWork["Parallel Worker Swarm\n(Helium med-high)"]
    MedWork --> MedDet{"Deterministic Gate"}
    MedDet -->|Fail| MedWork
    MedDet -->|Pass| MedAudit["9. Auditor Swarm\n(1-2x neon-medium | <=2 Rounds)"]
    MedAudit --> MedJudge["10. Judge (gemini-4-neon-high)\nAnti-Slop Triage & Final Binding Ruling"]
    MedJudge -->|Score >= 92 & 0 CRITICAL| Done
    MedJudge -->|Binding Work Order| MedRem["Signal-Only Remediation Swarm"]
    MedRem --> MedDet

    %% Complex Full-Rigor Path
    Triage -->|Complex / Risk Override| CompOrch["2. Orchestrator\n(gemini-pro-orchestrator-neon)\nMax-12 Swarm / Max-4 Neon"]
    CompOrch --> Recon["3. Recon Swarm\n(3-5x helium-medium)"]
    Recon --> Arch["4. Architect / Planner\n(neon-high/xhigh)\nLocks Interfaces & Disjoint Paths"]
    Arch --> Build["Parallel Build Swarm (Up to 12)\nSenior Coder (Neon) + Leaf Coders (Helium)\n+ QA + Writer + Computer User + Numerical Analyst"]
    Build --> CompDet{"Deterministic Gate\n(--verify-cmd + EvalLock + Citation Check)"}
    CompDet -->|Fail| Build
    CompDet -->|Pass| AuditSwarm["9. Tiered Auditor Swarm (3-6 Shards)\ndocs: helium-high | std: neon-medium\ncritical & security: neon-high"]
    AuditSwarm -->|Direct Unedited SHA-256 Pipe| Judge["10. Judge (gemini-4-neon-xhigh;\nclean delta: neon-high)\nDrops Slop & Issues FINAL_BINDING Order"]
    Judge -->|Score >= 95 & 0 CRITICAL in R1-R3| Done
    Judge -->|Score < 95 or CRITICAL > 0, R < 3| Rem["Signal-Only Remediation Swarm\n(Disjoint Waves / Worktrees)"]
    Rem --> CompDet
    Judge -->|Score < 95 After R3| Ext{"Ask User:\nAuthorize up to +3 Rounds?"}
    Ext -->|Authorized: R4-R6| Rem
    Ext -->|Accept / Stop| Done
```

---

## How the Flow Works

Every task runs through a strict, complexity-routed pipeline designed to protect your weekly subscription quota while enforcing production rigor:

1. **Quota Preflight & Adaptive Throttling (`agy usage --json`):** Before spawning agents, Gemhive checks live Gemini 5-hour and weekly quota via deterministic Python (`Decimal`). Healthy (`< 70%`) unlocks the full **Max-12 swarm / Max-4 Neon** ceiling; elevated (`70%–<85%`) throttles to `6 / 2`; high (`85%–<90%`) throttles to `3 / 1`; critical (`>= 90%`) pauses and asks for user authorization.
2. **Complexity Triage & Risk Overrides:** `Triage` classifies incoming work as **Low**, **Medium**, or **Complex** and assigns a concise purpose-driven `kebab-case` session name (live-updated via `product.v1.ConversationService/UpdateConversation` whenever scope shifts). Tasks touching auth, secrets, crypto, billing, DB migrations, concurrency, or prod infra automatically force **Complex**.
3. **Analyze-First, Contract-First Planning:** On Medium/Complex build tasks, parallel `Researcher` agents map callers, reusable helpers, and untouched files so builders make the **minimal surgical diff**. On Complex builds, `Architect / Planner` locks interfaces and strictly disjoint `owned_paths` before any code is written.
4. **Hard-Eval Driven Parallel Execution:** `Orchestrator` never hands off vague prompts. Every worker assignment carries binary, objectively verifiable `hard_evals[]` locked with a SHA-256 `EvalLock`. Parallel write workers run in conflict-free waves (or isolated ephemeral git worktrees via `--use-worktrees`).
5. **Prefix-Cache-First Prompt Layout:** Every `agy -p` invocation assembles prompts in strict byte-identical prefix order:
   `prompts/_base-policy.md` → `prompts/<role>.md` → `shared_static_context` → `shard_specific_payload`.
   Parallel `Auditor` and `Coder` shards reuse the same cached prefix (`95%` cached-input discount on Neon), keeping both TTFT and weekly quota burn low.
6. **Deterministic Gate Before LLM Thinking:** Build, lint, and test commands (`--verify-cmd`), `EvalLock` hash verification, diff cheat/prompt-injection scanning, and mechanical file:line citation verification (`runner/wall.py::verify_citations`) all run **before** waking Neon Auditors or Judge. Failing builds bounce back without spending Neon quota.
7. **Tiered Auditor Swarm → Direct Pipe → Higher-Quality Judge:**
   - Fresh-context, read-only `Auditor` shards inspect deliverables blind (without seeing which model/role authored them), score each of the **10 rubric criteria (`0..10`)**, and attach concrete `remediation_hard_evals[]` to every gap.
   - Raw, unedited `AuditReport`s flow across a SHA-256 sealed pipe straight to `Judge` (`gemini-4-neon-high` on Medium, `gemini-4-neon-xhigh` on Complex Round 1).
   - `Judge` deduplicates swarm overlap, classifies every finding into `CRITICAL`, `HIGH`, `MEDIUM`, `LOW` (deferred), or `IGNORE` (auditing slop / hallucinated citations), and issues a **`FINAL_BINDING`** `binding_work_order[]` that `Orchestrator` executes verbatim without debate.
8. **Bounded Rounds, Deterministic Scoring & Zero Duplicate Audits:**
   - **Low:** 1 audit round reporting `/100` score.
   - **Medium:** Up to 2 rounds targeting `>= 92/100` with `0 CRITICAL` (early-stops on target).
   - **Complex:** Up to 3 rounds targeting **`>= 95/100`** with `0 CRITICAL`. Round `N`'s post-remediation `after_judge` carries straight into Round `N+1` (zero duplicate inter-round audits). If Round 3 finishes below `95/100`, Gemhive checkpoints state and asks the user whether to authorize **up to 3 additional rounds (Rounds 4–6)**.
   - All `/100` totals, `+Δ` deltas, and telemetry summaries are computed in Python (`decimal.Decimal`)—never mentally by an LLM.

---

## The 13 Specialized Roles

Each role runs in an isolated `agy -p` subprocess with exact `--model`, `--mode`, `--sandbox`, `--json-schema`, and `--print-timeout` bounds defined in [workflow-config.yaml](./workflow-config.yaml):

| # | Role | `agy --model` (Low / Med / Complex) | Access Mode | Responsibility |
| :--- | :--- | :--- | :--- | :--- |
| 1 | **Triage / Router** | `gemini-helium-low` / `gemini-helium-low` / `gemini-helium-medium` | Read-only (`plan`) | Classifies `Low`/`Medium`/`Complex`, checks risk overrides, sets initial kebab-case session/task names, and authors 1–3 compact evals for Low fast-path. |
| 2 | **Orchestrator** | *Bypassed* / `gemini-pro-orchestrator-neon` / `gemini-pro-orchestrator-neon` | Read-only (`plan`) | Authors binary `hard_evals[]`, controls up to **12 concurrent subagents** (hard cap 4 Neon), shards Auditors, live-renames entities on scope shift, and executes Judge's `FINAL_BINDING` work orders. Never edits deliverables directly. |
| 3 | **Researcher / Explorer** | *Bypassed* / `gemini-helium-low` / `gemini-helium-medium` | Read-only (`plan`) | Runs 2–5 parallel read-only recon passes to map call graphs, reusable helpers, and untouched files so Neon never burns quota on raw search and builders make minimal diffs. |
| 4 | **Architect / Planner** | *Bypassed* / *Opt.* `gemini-4-neon-medium` / `gemini-4-neon-high` (`→ xhigh`) | Read-only (`plan`) | Emits schema-only `ArchitectureContract` JSON locking module interfaces, invariants, and strictly disjoint `owned_paths` before parallel Complex builds start. |
| 5 | **Coder** | `gemini-helium-low` / `gemini-helium-medium` (`→ high`) / `gemini-helium-high` | Scoped Write (`accept-edits`) | Fast parallel builder for Low/Medium tasks, bounded Complex leaf subtasks (`<= 3` files), and isolated remediations. Escalates on ambiguity or 2 failed strikes (including Rust borrow-checker fights). |
| 6 | **Senior Coder** | *N/A* / *Esc.* `gemini-4-neon-high` / `gemini-4-neon-high` (`→ xhigh`) | Scoped Write (`accept-edits`) | Owns Complex core logic, concurrency/security paths, Rust crate/lifetime/PyO3 FFI architecture, root-cause debugging, and `CRITICAL`/`HIGH` remediations. |
| 7 | **Content Writer** | `gemini-helium-low` / `gemini-helium-medium` / `gemini-4-neon-medium` (`→ high`) | Scoped Write (`accept-edits`) | Writes and revises specs, docs, RFCs, changelogs, and copy grounded in verified repo files—strictly banning AI prose slop and ungrounded claims. |
| 8 | **QA / Test Engineer** | *Det. only* / `gemini-helium-medium` (`→ high`) / `gemini-helium-high` (`→ xhigh`) | Test Write (`accept-edits`) | Converts locked `hard_evals[]` into independent unit, integration, adversarial, and held-out tests under builder-read-only `tests/evals/**` in parallel with builders. |
| 9 | **Auditor** | `gemini-helium-high` / `gemini-4-neon-medium` / **Tiered Swarm** (`docs`: `helium-high`, `std`: `neon-medium`, `critical`/`security`: `neon-high`) | Read-only (`plan`) | Blind, fresh-context high-recall verifier. Scores 10 criteria (`0..10`), detects gaps/perf/quality/edge-case/slop/cheat defects, writes per-gap `remediation_hard_evals[]`, and flags ~3% Python-to-Rust hot-path bottlenecks. |
| 10 | **Judge** | *Bypassed* / `gemini-4-neon-high` / `gemini-4-neon-xhigh` *(clean delta: `neon-high`)* | Read-only (`plan`) | **Final binding authority (`FINAL_BINDING`).** Deduplicates Auditor Swarm findings, rejects auditing slop and phantom citations into `ignored_slop[]`, calibrates scores, vets Python-to-Rust proposals, and issues the immutable `binding_work_order[]`. |
| 11 | **Context Compactor** | *Bypassed* / `gemini-helium-low` / `gemini-helium-low` | Read-only (`plan`) | Threshold-triggered (`>20k` tokens) lossless compressor for oversized logs, diffs, stack traces, and older GUI screenshot frames before Neon calls—protecting Neon's unified 1M input+thinking pool. |
| 12 | **Computer User** | `gemini-helium-low` / `gemini-helium-medium` (`→ high`) / `gemini-helium-high` + `neon-med/high` recovery | GUI (`auto`) | Executes genuine GUI-only browser/desktop flows and visual E2E checks (3–5 screenshot sliding window, 30-step cap, 2-strike stuck recovery, human gates on CAPTCHAs and irreversible actions). |
| 13 | **Numerical Analyst** | `gemini-helium-medium` / `gemini-helium-high` / `gemini-4-neon-high` (`→ xhigh`) | Python Sandbox (`accept-edits`) | Enforces the **`numerical-analysis` rule (zero mental math):** writes and runs deterministic Python scripts (`Decimal` for exact math, fixed seeds) with harness-attested stdout quoted verbatim. |

---

## Core Guardrails Built In

- **Virtual Wall (`.agents/hooks.json` + `runner/wall.py`):** Every `agy -p` call runs in a fresh zero-history session (`--json-schema` enforced). A fail-closed `PreToolUse` hook blocks all file-write tools and `run_command` for read-only roles, locks `tests/evals/**` and `.gemini-wall/**` from builders, and restricts `WRITE_TOOLS` to disjoint `owned_paths`.
- **Mechanical No-Hallucination (`verify_citations`):** Every `path:line` citation in `AuditReport`s and every artifact path in `WorkerDelivery` is verified against real disk files and line counts. Phantom citations are flagged onto the sealed pipe for immediate `Judge` rejection.
- **Zero AI Slop & No Quiet Failures:** Explicit banned checklists for both coding slop and content slop in [prompts/_base-policy.md](./prompts/_base-policy.md); zero swallowed exceptions, zero unchecked subprocess exit codes, and loud rollback errors.
- **Targeted ~3% Python-to-Rust Hot-Path Gate:** During Python audits, `Auditor` may flag ~3% CPU/memory bottleneck hot paths with ~100× speedup potential; `Judge` rejects wholesale rewrites as slop and surfaces only genuine proposals for **explicit user approval** (never auto-migrated).
- **Neon/Helium Language Standards:** Auto-discovered rules in [.agents/rules/python-standards.md](./.agents/rules/python-standards.md) and [.agents/rules/rust-standards.md](./.agents/rules/rust-standards.md) (including 2-strike Rust borrow-checker escalation from Helium `Coder` to Neon `Senior Coder`).
- **Safe Self-Improvement (`runner/retrospective.py`):** Deterministically aggregates cross-run slop rates, weakest Round 1 criteria, citation violations, and Neon/Helium cache-hit ratios without silent prompt/config mutation.

---

## Quick Start

### 1. Install CLI & Skill Globally
```bash
git clone https://github.com/sabir-gbs/gemhive.git
cd gemhive
chmod +x bin/gemhive bin/gemini-workflow
mkdir -p ~/.local/bin ~/.gemini/config/skills
ln -sfn "$(pwd)/bin/gemhive" ~/.local/bin/gemhive
ln -sfn "$(pwd)/bin/gemini-workflow" ~/.local/bin/gemini-workflow
ln -sfn "$(pwd)/.agents/skills/gemini-protocol" ~/.gemini/config/skills/gemini-protocol
```

### 2. Verify Unit Tests & Subscription Quota (Zero LLM Calls)
```bash
python3 -m unittest discover -s tests -v
gemhive --dry-run
```

### 3. Run Gemhive From Any Repository
```bash
# Audit & optimize an existing file or specification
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

### 4. Resume for Extra Rounds (Rounds 4–6) & Run Retrospective KPIs
```bash
# Resume a Complex run checkpointed after Round 3 (< 95/100)
gemhive \
  --resume .gemini-wall/runs/<session-name>/state.json \
  --extra-rounds 3 \
  --target gemini-workflow.md

# Aggregate cross-run KPIs, slop rates, and cache-hit telemetry (zero LLM calls)
python3 -m runner.retrospective
```

Full architecture specification: [gemini-workflow.md](./gemini-workflow.md)
