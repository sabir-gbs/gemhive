#!/usr/bin/env python3
"""Async `agy -p` Swarm Controller for the Gemini 4 Multi-Agent Workflow.

Runs 100% on the Gemini 4 monthly subscription plan via Antigravity CLI (`agy`).
Enforces Virtual Wall (`STRICT_100_PERCENT`), Max-12 swarm / Max-4 Neon semaphores,
`agy usage --json` quota-adaptive throttling, 10-criteria deterministic Python scoring,
Judge finality, and purpose-driven kebab-case live session renaming.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Sequence

import yaml

from runner.audit_loop import (
    RoundScoreRecord,
    aggregate_swarm_criteria,
    build_round_record,
    compute_total_score,
    evaluate_round_gate,
    format_scorecard,
)
from runner.naming import rename_live_session, validate_kebab_name
from runner.wall import (
    CheatViolationError,
    EvalLock,
    lock_judge_ruling,
    scan_diff_for_cheating,
    seal_direct_audit_pipe,
    verify_disjoint_ownership,
    verify_requester_actor_wall,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class QuotaStatus:
    band: str
    worst_bucket: str
    used_pct: Decimal
    remaining_pct: Decimal
    reset_time: str
    max_swarm: int
    max_neon: int
    paused: bool


def load_config(config_path: Path = REPO_ROOT / "workflow-config.yaml") -> dict[str, Any]:
    with config_path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def parse_quota_status(usage_json_text: str, config: dict[str, Any]) -> QuotaStatus:
    """Deterministically compute worst Gemini quota utilization via Decimal (zero mental math)."""
    data = json.loads(usage_json_text)
    groups = data.get("command", {}).get("data", {}).get("groups", [])
    gemini_buckets = []
    for g in groups:
        if g.get("name") == "Gemini Models":
            gemini_buckets = g.get("buckets", [])
            break
    if not gemini_buckets:
        return QuotaStatus("healthy", "unknown", Decimal("0.00"), Decimal("100.00"), "", 12, 4, False)

    worst_used = Decimal("-1")
    worst_rem = Decimal("100")
    worst_id = ""
    worst_reset = ""
    for b in gemini_buckets:
        rem_frac = Decimal(str(b.get("remaining_fraction", 1)))
        used = ((Decimal("1") - rem_frac) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        rem = (rem_frac * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if used > worst_used:
            worst_used = used
            worst_rem = rem
            worst_id = str(b.get("id", "gemini"))
            worst_reset = str(b.get("reset_time", ""))

    bands = config["swarm"]["quota_throttle_bands"]
    if worst_used >= Decimal(str(bands["critical"]["min_used_pct"])):
        return QuotaStatus("critical", worst_id, worst_used, worst_rem, worst_reset, 0, 0, True)
    if worst_used >= Decimal(str(bands["high"]["min_used_pct"])):
        b_cfg = bands["high"]
        return QuotaStatus("high", worst_id, worst_used, worst_rem, worst_reset, b_cfg["max_swarm"], b_cfg["max_neon"], False)
    if worst_used >= Decimal(str(bands["elevated"]["min_used_pct"])):
        b_cfg = bands["elevated"]
        return QuotaStatus("elevated", worst_id, worst_used, worst_rem, worst_reset, b_cfg["max_swarm"], b_cfg["max_neon"], False)
    b_cfg = bands["healthy"]
    return QuotaStatus("healthy", worst_id, worst_used, worst_rem, worst_reset, b_cfg["max_swarm"], b_cfg["max_neon"], False)


def check_live_quota(config: dict[str, Any]) -> QuotaStatus:
    cmd = config["runtime"]["quota_check_cmd"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15, check=True)
    return parse_quota_status(proc.stdout, config)


def resolve_role_model(
    role_cfg: dict[str, Any],
    tier: str,
    *,
    escalated: bool = False,
    security_shard: bool = False,
) -> str:
    if security_shard and role_cfg.get("security_shard_model"):
        return str(role_cfg["security_shard_model"])
    if escalated and role_cfg.get("escalation_model"):
        return str(role_cfg["escalation_model"])
    model = role_cfg["models"].get(tier)
    if not model:
        raise ValueError(f"Role is not active for tier '{tier}' (models={role_cfg['models']})")
    return str(model)


def is_neon_model(model_id: str) -> bool:
    return "neon" in model_id.lower()


def compose_role_prompt(
    role_name: str,
    payload: dict[str, Any],
    config: dict[str, Any],
    repo_root: Path = REPO_ROOT,
) -> str:
    base_text = (repo_root / "prompts" / "_base-policy.md").read_text(encoding="utf-8")
    role_prompt_path = repo_root / config["roles"][role_name]["prompt"]
    role_text = role_prompt_path.read_text(encoding="utf-8")
    payload_json = json.dumps(payload, indent=2, sort_keys=True)
    return f"{base_text}\n\n---\n\n{role_text}\n\n---\n\n## Input Handoff Payload (SCHEMA_ONLY)\n```json\n{payload_json}\n```\n"


def build_agy_command(
    role_name: str,
    tier: str,
    prompt_text: str,
    config: dict[str, Any],
    *,
    repo_root: Path = REPO_ROOT,
    escalated: bool = False,
    security_shard: bool = False,
) -> tuple[list[str], str]:
    role_cfg = config["roles"][role_name]
    model_id = resolve_role_model(role_cfg, tier, escalated=escalated, security_shard=security_shard)
    schema_path = str((repo_root / role_cfg["schema"]).resolve())
    timeout = (
        role_cfg.get("complex_timeout", role_cfg["timeout"])
        if tier == "Complex"
        else role_cfg["timeout"]
    )
    if escalated and role_cfg.get("escalation_timeout"):
        timeout = role_cfg["escalation_timeout"]

    cmd = [
        config["runtime"]["cli"],
        "-p",
        prompt_text,
        "--model",
        model_id,
        "--mode",
        str(role_cfg["mode"]),
        "--output-format",
        str(config["runtime"]["output_format"]),
        "--json-schema",
        schema_path,
        "--print-timeout",
        str(timeout),
    ]
    if role_cfg.get("sandbox", True):
        cmd.append("--sandbox")
    if config["runtime"].get("disable_slash_commands", True):
        cmd.append("--disable-slash-commands")
    return cmd, model_id


def parse_agy_json_output(raw_stdout: str) -> dict[str, Any]:
    """Extract and parse the schema-validated JSON payload from `agy --output-format json`."""
    envelope = json.loads(raw_stdout)
    if isinstance(envelope, dict) and "response" in envelope:
        resp = envelope["response"]
        if isinstance(resp, dict):
            return resp
        if isinstance(resp, str):
            text = resp.strip()
            if text.startswith("```"):
                lines = text.splitlines()
                text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
            return json.loads(text)
    if isinstance(envelope, dict):
        return envelope
    raise ValueError(f"Unexpected agy JSON output structure: {type(envelope)}")


class SwarmController:
    """Orchestrates parallel `agy -p` subagents under Max-12 / Max-4 Neon & Virtual Wall caps."""

    def __init__(
        self,
        config: dict[str, Any],
        workspace: Path,
        *,
        max_swarm: int = 12,
        max_neon: int = 4,
        repo_root: Path = REPO_ROOT,
    ) -> None:
        self.config = config
        self.workspace = workspace.resolve()
        self.repo_root = repo_root.resolve()
        hard_max = int(config["swarm"]["max_concurrent_subagents"])
        self.max_swarm = min(max_swarm, hard_max)
        self.max_neon = min(max_neon, int(config["swarm"]["max_concurrent_neon"]))
        self._global_sem = asyncio.Semaphore(self.max_swarm)
        self._neon_sem = asyncio.Semaphore(self.max_neon)
        self.builder_agent_ids: set[str] = set()

    async def invoke_role(
        self,
        *,
        requester_id: str,
        actor_name: str,
        role_name: str,
        tier: str,
        payload: dict[str, Any],
        owned_paths: Sequence[str] = (),
        escalated: bool = False,
        security_shard: bool = False,
    ) -> dict[str, Any]:
        validate_kebab_name(actor_name, kind="subagent")
        verify_requester_actor_wall(
            requester_agent_id=requester_id,
            actor_agent_id=actor_name,
            actor_role=role_name,
            builder_agent_ids=self.builder_agent_ids,
        )
        if role_name in {"coder", "senior-coder", "content-writer", "computer-user", "numerical-analyst"}:
            self.builder_agent_ids.add(actor_name)

        prompt_text = compose_role_prompt(role_name, payload, self.config, self.repo_root)
        cmd, model_id = build_agy_command(
            role_name,
            tier,
            prompt_text,
            self.config,
            repo_root=self.repo_root,
            escalated=escalated,
            security_shard=security_shard,
        )

        env = dict(os.environ)
        env["GEMINI_WALL_ROLE"] = role_name
        env["GEMINI_WALL_OWNED_PATHS"] = ",".join(owned_paths)
        env["GEMINI_WALL_PROTECTED_GLOBS"] = ",".join(
            self.config["virtual_wall_policy"]["eval_and_test_integrity"]["protected_eval_globs"]
        )

        max_retries = int(self.config["roles"][role_name].get("max_retries", 1))
        backoff_schedule = [5, 15]

        async def _run_once() -> dict[str, Any]:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=str(self.workspace),
                env=env,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout_b, stderr_b = await proc.communicate()
            if proc.returncode != 0:
                raise RuntimeError(
                    f"agy role '{role_name}' ({actor_name}) exited {proc.returncode}: "
                    f"{stderr_b.decode('utf-8', errors='replace')[:500]}"
                )
            return parse_agy_json_output(stdout_b.decode("utf-8"))

        async def _guarded() -> dict[str, Any]:
            async with self._global_sem:
                if is_neon_model(model_id):
                    async with self._neon_sem:
                        return await _run_once()
                return await _run_once()

        last_err: Exception | None = None
        for attempt in range(max_retries + 1):
            try:
                return await _guarded()
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                if attempt < max_retries:
                    await asyncio.sleep(backoff_schedule[min(attempt, len(backoff_schedule) - 1)])
        assert last_err is not None
        raise last_err


def validate_repo_assets(config: dict[str, Any], repo_root: Path = REPO_ROOT) -> list[str]:
    """Verify every prompt & JSON schema referenced in workflow-config.yaml exists and parses."""
    errors: list[str] = []
    base = repo_root / "prompts" / "_base-policy.md"
    if not base.is_file():
        errors.append(f"Missing shared base policy: {base}")
    for role_name, role_cfg in config["roles"].items():
        p = repo_root / role_cfg["prompt"]
        s = repo_root / role_cfg["schema"]
        if not p.is_file():
            errors.append(f"Missing prompt for '{role_name}': {p}")
        if not s.is_file():
            errors.append(f"Missing schema for '{role_name}': {s}")
        else:
            try:
                json.loads(s.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                errors.append(f"Invalid JSON schema '{s}': {exc}")
    return errors


def _git_diff(workspace: Path) -> str:
    proc = subprocess.run(
        ["git", "diff"],
        cwd=str(workspace),
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout


async def run_audit_workflow(
    *,
    objective: str,
    target_paths: Sequence[str],
    workspace: Path,
    config: dict[str, Any],
    authorize_critical_quota: bool = False,
    authorized_extra_rounds: int = 0,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Execute the end-to-end Gemini 4 multi-agent workflow with Virtual Wall & Python scoring."""
    asset_errors = validate_repo_assets(config)
    if asset_errors:
        raise RuntimeError("Asset validation failed:\n" + "\n".join(asset_errors))

    quota = check_live_quota(config)
    if dry_run:
        return {
            "mode": "DRY_RUN",
            "assets_valid": True,
            "role_count": len(config["roles"]),
            "quota": {
                "band": quota.band,
                "worst_bucket": quota.worst_bucket,
                "used_pct": str(quota.used_pct),
                "remaining_pct": str(quota.remaining_pct),
                "reset_time": quota.reset_time,
                "max_swarm": quota.max_swarm,
                "max_neon": quota.max_neon,
                "paused": quota.paused,
            },
        }

    if quota.paused and not authorize_critical_quota:
        return {
            "status": "PAUSED_CRITICAL_QUOTA",
            "quota_bucket": quota.worst_bucket,
            "used_pct": str(quota.used_pct),
            "remaining_pct": str(quota.remaining_pct),
            "reset_time": quota.reset_time,
            "message": (
                f"Quota {quota.used_pct}% used (>90% CRITICAL). Pass --authorize-critical-quota "
                f"or wait until {quota.reset_time}."
            ),
        }

    eff_swarm = quota.max_swarm if not quota.paused else 3
    eff_neon = quota.max_neon if not quota.paused else 1
    controller = SwarmController(config, workspace, max_swarm=eff_swarm, max_neon=eff_neon)

    # 1. Triage
    triage = await controller.invoke_role(
        requester_id="harness-entry",
        actor_name="triage-request-router",
        role_name="triage",
        tier="Low",
        payload={"objective": objective, "target_paths": list(target_paths)},
    )
    session_name = validate_kebab_name(triage["session_name"], kind="session")
    tier = triage["complexity"]
    rename_live_session(session_name)

    # 2. Orchestrator hard-eval checklist & auditor shard plan (Medium / Complex)
    if tier in {"Medium", "Complex"}:
        plan = await controller.invoke_role(
            requester_id="triage-request-router",
            actor_name="orchestrator-eval-planner",
            role_name="orchestrator",
            tier=tier,
            payload={
                "session_name": session_name,
                "objective": objective,
                "target_paths": list(target_paths),
                "triage": triage,
            },
        )
        hard_evals = [ev for t in plan["tasks"] for ev in t["hard_evals"]]
        shards = plan["auditor_shards"] or [
            {"subagent_name": "auditor-spec-correctness", "lens": "correctness-and-evals", "scope_paths": list(target_paths), "security_shard": False}
        ]
    else:
        hard_evals = triage["compact_hard_evals"]
        shards = [
            {"subagent_name": "auditor-simple-check", "lens": "compact-eval-verification", "scope_paths": list(target_paths), "security_shard": False}
        ]

    # 3. Audit -> Judge -> Remediation rounds (1 Low, up to 2 Med, up to 3 Complex + optional 3)
    rounds: list[RoundScoreRecord] = []
    round_num = 1
    gate_status = "NEXT_ROUND"

    while gate_status == "NEXT_ROUND":
        # Parallel Auditor Swarm (fresh context, blind scoring, read-only)
        async def _run_auditor(shard: dict[str, Any]) -> dict[str, Any]:
            return await controller.invoke_role(
                requester_id="orchestrator-eval-planner",
                actor_name=shard["subagent_name"],
                role_name="auditor",
                tier=tier,
                security_shard=bool(shard.get("security_shard", False)),
                payload={
                    "session_name": session_name,
                    "audit_round": round_num,
                    "auditor_lens": shard["lens"],
                    "scope_paths": shard["scope_paths"],
                    "hard_evals": hard_evals,
                    "objective": objective,
                },
            )

        audit_reports = await asyncio.gather(*[_run_auditor(s) for s in shards])
        sealed_pipe = seal_direct_audit_pipe(audit_reports)
        raw_before_criteria = aggregate_swarm_criteria(audit_reports, strategy="min")

        if tier == "Low":
            record = build_round_record(round_num, raw_before_criteria, raw_before_criteria)
            rounds.append(record)
            gate_status = evaluate_round_gate("Low", round_num, record.score_after)
            break

        # Direct Audit -> Higher-Quality Judge (FINAL_BINDING anti-slop triage)
        judge_ruling = await controller.invoke_role(
            requester_id="auditor-swarm-pipe",
            actor_name=f"judge-{session_name[:20]}-r{round_num}".rstrip("-"),
            role_name="judge",
            tier=tier,
            payload={
                "session_name": session_name,
                "audit_round": round_num,
                "objective": objective,
                "hard_evals": hard_evals,
                "sealed_audit_pipe": sealed_pipe,
            },
        )
        locked_ruling = lock_judge_ruling(judge_ruling)
        calibrated_before = judge_ruling["calibrated_criteria_scores"]
        before_score = compute_total_score(calibrated_before)
        work_order = judge_ruling["binding_work_order"]
        crit_count = sum(1 for item in work_order if item["judge_severity"] == "CRITICAL")

        # Early-stop if Judge-calibrated score already achieves target with 0 CRITICAL
        pre_gate = evaluate_round_gate(
            tier,
            round_num,
            before_score,
            remaining_critical=crit_count,
            authorized_extra_rounds=authorized_extra_rounds,
        )
        if pre_gate in {"DONE_EARLY_STOP", "DONE_TARGET_MET"} or not work_order:
            record = build_round_record(round_num, calibrated_before, calibrated_before, judge_ruling)
            rounds.append(record)
            gate_status = pre_gate if pre_gate != "NEXT_ROUND" else "DONE_EARLY_STOP"
            break

        # Execute Judge's FINAL_BINDING work order via Worker Swarm under EvalLock
        eval_lock = EvalLock.create(hard_evals, workspace)
        verify_disjoint_ownership({item["task_name"]: target_paths for item in work_order[:1]})

        # Note: if multiple items target the same file (e.g., gemini-workflow.md), serialize writes cleanly
        # to avoid merge conflict while keeping disjoint files parallel!
        for item in work_order:
            worker_role = item["assigned_role"]
            raw_slug = f"{worker_role}-{item['task_name']}"
            worker_name = raw_slug[:32].rstrip("-")
            await controller.invoke_role(
                requester_id="judge-binding-order",
                actor_name=worker_name[:32].rstrip("-"),
                role_name=worker_role,
                tier=item["assigned_complexity"],
                owned_paths=target_paths,
                payload={
                    "session_name": session_name,
                    "ruling_sha256": locked_ruling["ruling_sha256"],
                    "work_order_item": item,
                    "owned_paths": list(target_paths),
                },
            )

        # Virtual Wall post-write verification
        eval_lock.verify(hard_evals, workspace)
        cheat_hits = scan_diff_for_cheating(_git_diff(workspace))
        if cheat_hits:
            raise CheatViolationError(f"CHEAT_VIOLATION detected in diff: {cheat_hits}")

        # Delta Re-Audit to measure exact After score
        re_audit_reports = await asyncio.gather(*[_run_auditor(s) for s in shards])
        after_pipe = seal_direct_audit_pipe(re_audit_reports)
        after_judge = await controller.invoke_role(
            requester_id="auditor-delta-pipe",
            actor_name=f"judge-after-r{round_num}",
            role_name="judge",
            tier=tier,
            payload={
                "session_name": session_name,
                "audit_round": round_num,
                "mode": "DELTA_POST_REMEDIATION_SCORING",
                "previous_work_order_sha256": locked_ruling["work_order_sha256"],
                "sealed_audit_pipe": after_pipe,
            },
        )
        lock_judge_ruling(after_judge)
        calibrated_after = after_judge["calibrated_criteria_scores"]
        record = build_round_record(round_num, calibrated_before, calibrated_after, judge_ruling)
        rounds.append(record)

        rem_crit = sum(1 for i in after_judge["binding_work_order"] if i["judge_severity"] == "CRITICAL")
        gate_status = evaluate_round_gate(
            tier,
            round_num,
            record.score_after,
            remaining_critical=rem_crit,
            authorized_extra_rounds=authorized_extra_rounds,
        )
        round_num += 1

    scorecard = format_scorecard(session_name, tier, rounds, gate_status)
    return {
        "session_name": session_name,
        "tier": tier,
        "gate_status": gate_status,
        "scorecard": scorecard,
        "rounds": [r.__dict__ for r in rounds],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gemini 4 Multi-Agent Workflow (`agy` CLI) Runner")
    parser.add_argument("--objective", default="Audit and optimize target specification")
    parser.add_argument("--target", action="append", default=["gemini-workflow.md"])
    parser.add_argument("--workspace", default=str(REPO_ROOT))
    parser.add_argument("--dry-run", action="store_true", help="Validate config, schemas, prompts & quota only")
    parser.add_argument("--authorize-critical-quota", action="store_true")
    parser.add_argument("--extra-rounds", type=int, default=0, help="User-authorized extra rounds (0..3)")
    args = parser.parse_args(argv)

    config = load_config()
    result = asyncio.run(
        run_audit_workflow(
            objective=args.objective,
            target_paths=args.target,
            workspace=Path(args.workspace),
            config=config,
            authorize_critical_quota=args.authorize_critical_quota,
            authorized_extra_rounds=args.extra_rounds,
            dry_run=args.dry_run,
        )
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
