"""100% Deterministic Python Audit Scoring & Round Gate (`numerical-analysis` rule)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Mapping, Sequence

CRITERIA_KEYS = (
    "hard_eval_compliance",
    "functional_correctness",
    "edge_cases_error_handling",
    "performance_efficiency",
    "security_data_integrity",
    "architecture_maintainability",
    "code_output_quality",
    "verification_test_coverage",
    "observability_ops_readiness",
    "docs_deliverable_clarity",
)


@dataclass(frozen=True)
class RoundScoreRecord:
    round_num: int
    score_before: int
    score_after: int
    delta: int
    remediated_critical: int = 0
    remediated_high: int = 0
    remediated_medium: int = 0
    deferred_low: int = 0
    ignored_slop: int = 0


def compute_total_score(criteria_scores: Mapping[str, int]) -> int:
    """Deterministically sum the 10 rubric criteria (0..10 each) into an exact /100 total."""
    missing = [k for k in CRITERIA_KEYS if k not in criteria_scores]
    if missing:
        raise ValueError(f"Missing required audit criteria scores: {missing}")
    total = Decimal("0")
    for key in CRITERIA_KEYS:
        val = criteria_scores[key]
        if not isinstance(val, int) or isinstance(val, bool) or not (0 <= val <= 10):
            raise ValueError(f"Criterion '{key}' must be an integer 0..10, got {val!r}")
        total += Decimal(val)
    return int(total)


def aggregate_swarm_criteria(reports: Sequence[Mapping[str, Any]], strategy: str = "min") -> dict[str, int]:
    """Aggregate 10-criteria scores across parallel Auditor Swarm reports deterministically.

    Default `min` uses the conservative floor across specialist shards (so a security defect
    flagged by the security shard is never diluted by another shard). `mean` uses Decimal
    ROUND_HALF_UP.
    """
    if not reports:
        raise ValueError("Cannot aggregate scores from an empty Auditor Swarm report list")
    result: dict[str, int] = {}
    for key in CRITERIA_KEYS:
        vals = [int(r["criteria_scores"][key]) for r in reports]
        if strategy == "min":
            result[key] = min(vals)
        elif strategy == "mean":
            avg = sum(Decimal(v) for v in vals) / Decimal(len(vals))
            result[key] = int(avg.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
        else:
            raise ValueError(f"Unsupported aggregation strategy: {strategy}")
    return result


def build_round_record(
    round_num: int,
    criteria_before: Mapping[str, int],
    criteria_after: Mapping[str, int],
    judge_ruling: Mapping[str, Any] | None = None,
) -> RoundScoreRecord:
    """Compute exact Before, After, and Delta scores + Judge ruling counts in Python."""
    before = compute_total_score(criteria_before)
    after = compute_total_score(criteria_after)
    delta = int(Decimal(after) - Decimal(before))

    crit = high = med = low = slop = 0
    if judge_ruling:
        for item in judge_ruling.get("binding_work_order", []):
            sev = item.get("judge_severity")
            if sev == "CRITICAL":
                crit += 1
            elif sev == "HIGH":
                high += 1
            elif sev == "MEDIUM":
                med += 1
        low = len(judge_ruling.get("deferred_low", []))
        slop = len(judge_ruling.get("ignored_slop", []))

    return RoundScoreRecord(
        round_num=round_num,
        score_before=before,
        score_after=after,
        delta=delta,
        remediated_critical=crit,
        remediated_high=high,
        remediated_medium=med,
        deferred_low=low,
        ignored_slop=slop,
    )


def evaluate_round_gate(
    tier: str,
    round_num: int,
    score_after: int,
    *,
    remaining_critical: int = 0,
    authorized_extra_rounds: int = 0,
) -> str:
    """Return the exact next state: DONE_EARLY_STOP | DONE_TARGET_MET | DONE_SIMPLE | NEXT_ROUND | REQUEST_USER_EXTENSION | DONE_MAX_EXTENSION."""
    if tier == "Low":
        return "DONE_SIMPLE"

    if tier == "Medium":
        if score_after >= 92 and remaining_critical == 0:
            return "DONE_EARLY_STOP" if round_num < 2 else "DONE_TARGET_MET"
        return "NEXT_ROUND" if round_num < 2 else "DONE_MAX_EXTENSION"

    if tier == "Complex":
        base_max = 3
        total_max = base_max + min(max(authorized_extra_rounds, 0), 3)
        if score_after >= 95 and remaining_critical == 0:
            return "DONE_EARLY_STOP" if round_num < base_max else "DONE_TARGET_MET"
        if round_num < total_max:
            return "NEXT_ROUND"
        if authorized_extra_rounds == 0:
            return "REQUEST_USER_EXTENSION"
        return "DONE_MAX_EXTENSION"

    raise ValueError(f"Unknown complexity tier: {tier}")


def format_scorecard(
    session_name: str,
    tier: str,
    rounds: Sequence[RoundScoreRecord],
    gate_status: str,
) -> str:
    """Render the mandatory Before/After audit score progression report."""
    target_label = "95+/100" if tier == "Complex" else ("92+/100" if tier == "Medium" else "Single-Round")
    lines = [f"Audit Score Progression — session: {session_name} ({tier} | Target: {target_label})"]
    for r in rounds:
        sign = "+" if r.delta >= 0 else ""
        lines.append(
            f"- Round {r.round_num}: Before {r.score_before}/100 -> After {r.score_after}/100 "
            f"({sign}{r.delta}) | Judge remediated: {r.remediated_critical} CRITICAL, "
            f"{r.remediated_high} HIGH, {r.remediated_medium} MEDIUM "
            f"(deferred {r.deferred_low} LOW, ignored {r.ignored_slop} SLOP)"
        )
    if rounds:
        last = rounds[-1]
        if gate_status == "DONE_EARLY_STOP":
            lines.append(
                f"Status: TARGET ACHIEVED ({last.score_after}/100) — Early-stopped after Round {last.round_num}."
            )
        elif gate_status == "DONE_TARGET_MET":
            lines.append(f"Status: TARGET ACHIEVED ({last.score_after}/100) on Round {last.round_num}.")
        elif gate_status == "DONE_SIMPLE":
            lines.append(f"Status: SIMPLE AUDIT COMPLETE (Before {last.score_before}/100 -> After {last.score_after}/100).")
        elif gate_status == "REQUEST_USER_EXTENSION":
            lines.append(
                f"Status: TARGET 95+/100 NOT REACHED after 3 rounds (current: {last.score_after}/100). "
                "Request user authorization to run up to 3 additional audit rounds (Rounds 4-6)."
            )
        else:
            lines.append(f"Status: {gate_status} (final: {last.score_after}/100).")
    return "\n".join(lines)
