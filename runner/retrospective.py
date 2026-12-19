#!/usr/bin/env python3
"""100% Deterministic Cross-Run Retrospective & Self-Improvement KPI Aggregator.

Scans `.gemini-wall/runs/*/` artifacts (`state.json`, `round-*-judge-ruling.json`,
`round-*-audit-pipe.json`, `telemetry.jsonl`) using `decimal.Decimal` (zero mental math)
to surface actionable workflow improvements without silent self-modification.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Sequence

from runner.audit_loop import CRITERIA_KEYS
from runner.swarm_runner import REPO_ROOT, summarize_telemetry


def _pct(num: int, denom: int) -> str:
    if denom <= 0:
        return "0.00"
    val = (Decimal(num) * Decimal("100") / Decimal(denom)).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return str(val)


def _avg(total: Decimal, count: int) -> str:
    if count <= 0:
        return "0.00"
    return str((total / Decimal(count)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def compute_retrospective(runs_dir: Path) -> dict[str, Any]:
    """Deterministically aggregate cross-run KPIs from `.gemini-wall/runs/*/`."""
    if not runs_dir.exists():
        return {
            "runs_analyzed": 0,
            "message": f"No runs directory found at '{runs_dir}'. Run the workflow first.",
            "deterministic_recommendations": [],
        }

    session_dirs = sorted(p for p in runs_dir.iterdir() if p.is_dir())
    runs_analyzed = 0
    early_stops = 0
    total_rounds = 0

    remediated_total = 0
    deferred_low_total = 0
    ignored_slop_total = 0
    citation_violations_total = 0

    r1_criteria_sums: dict[str, Decimal] = {k: Decimal("0") for k in CRITERIA_KEYS}
    r1_criteria_counts: dict[str, int] = {k: 0 for k in CRITERIA_KEYS}

    all_telemetry: list[dict[str, Any]] = []
    by_role_telemetry: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for sdir in session_dirs:
        state_file = sdir / "state.json"
        if not state_file.is_file():
            continue
        state = json.loads(state_file.read_text(encoding="utf-8"))
        runs_analyzed += 1
        rounds = state.get("rounds", [])
        total_rounds += len(rounds)
        if state.get("gate_status") == "DONE_EARLY_STOP":
            early_stops += 1

        for pipe_file in sorted(sdir.glob("round-*-audit-pipe.json")):
            pipe = json.loads(pipe_file.read_text(encoding="utf-8"))
            citation_violations_total += len(pipe.get("harness_citation_violations", []))

        for judge_file in sorted(sdir.glob("round-*-judge-ruling.json")):
            locked = json.loads(judge_file.read_text(encoding="utf-8"))
            ruling = locked.get("ruling", locked)
            remediated_total += len(ruling.get("binding_work_order", []))
            deferred_low_total += len(ruling.get("deferred_low", []))
            ignored_slop_total += len(ruling.get("ignored_slop", []))
            if ruling.get("audit_round") == 1:
                scores = ruling.get("calibrated_criteria_scores", {})
                for k in CRITERIA_KEYS:
                    if k in scores:
                        r1_criteria_sums[k] += Decimal(int(scores[k]))
                        r1_criteria_counts[k] += 1

        tel_file = sdir / "telemetry.jsonl"
        if tel_file.is_file():
            for line in tel_file.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                rec = json.loads(line)
                all_telemetry.append(rec)
                by_role_telemetry[str(rec.get("role", "unknown"))].append(rec)

    total_findings = remediated_total + deferred_low_total + ignored_slop_total
    slop_rate_pct = _pct(ignored_slop_total, total_findings)

    criteria_avgs = [
        {"criterion": k, "round1_avg_out_of_10": _avg(r1_criteria_sums[k], r1_criteria_counts[k])}
        for k in CRITERIA_KEYS
        if r1_criteria_counts[k] > 0
    ]
    criteria_avgs.sort(key=lambda item: Decimal(item["round1_avg_out_of_10"]))

    tel_summary = summarize_telemetry(all_telemetry)
    per_role_summary = {
        role: summarize_telemetry(recs) for role, recs in sorted(by_role_telemetry.items())
    }

    recommendations: list[str] = []
    if total_findings > 0 and Decimal(slop_rate_pct) > Decimal("25.00"):
        recommendations.append(
            f"Auditor slop rate is {slop_rate_pct}% (>25%): tighten prompts/auditor.md blast-radius rules (requires user approval)."
        )
    if citation_violations_total > 0:
        recommendations.append(
            f"Detected {citation_violations_total} hallucinated file:line citation(s): reinforce Quote-Before-Critique in affected role prompts."
        )
    for item in criteria_avgs[:3]:
        if Decimal(item["round1_avg_out_of_10"]) < Decimal("8.00"):
            recommendations.append(
                f"Round 1 criterion '{item['criterion']}' averages {item['round1_avg_out_of_10']}/10 (<8.00): strengthen upfront Orchestrator hard_evals[] for this dimension."
            )
    if all_telemetry and Decimal(tel_summary["cache_hit_pct"]) < Decimal("50.00"):
        recommendations.append(
            f"Prefix cache hit rate is {tel_summary['cache_hit_pct']}% (<50%): inspect shared_context ordering to maximize 95% cached input discount."
        )

    return {
        "runs_analyzed": runs_analyzed,
        "avg_rounds_to_finish": _avg(Decimal(total_rounds), runs_analyzed),
        "early_stop_count": early_stops,
        "early_stop_rate_pct": _pct(early_stops, runs_analyzed),
        "judge_triage_totals": {
            "total_findings": total_findings,
            "remediated": remediated_total,
            "deferred_low": deferred_low_total,
            "ignored_slop": ignored_slop_total,
            "slop_rate_pct": slop_rate_pct,
        },
        "citation_violations_total": citation_violations_total,
        "weakest_round1_criteria": criteria_avgs,
        "telemetry_summary": tel_summary,
        "per_role_telemetry": per_role_summary,
        "deterministic_recommendations": recommendations,
        "auto_apply_forbidden": True,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic cross-run retrospective KPI analyzer")
    parser.add_argument("--runs-dir", default=str(REPO_ROOT / ".gemini-wall" / "runs"))
    args = parser.parse_args(argv)
    report = compute_retrospective(Path(args.runs_dir))
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
