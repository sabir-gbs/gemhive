#!/usr/bin/env python3
"""Async `agy -p` Swarm Controller for the Gemini 4 Multi-Agent Workflow.

Runs 100% on the Gemini 4 monthly subscription plan via Antigravity CLI (`agy`).
Enforces Virtual Wall (`STRICT_100_PERCENT`), Max-12 swarm / Max-4 Neon semaphores,
`agy usage --json` quota-adaptive throttling, 10-criteria deterministic Python scoring,
Judge finality, state checkpointing/resume, disjoint parallel remediation, automatic
rollback on cheat violations, and purpose-driven kebab-case live session renaming.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shlex
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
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
    attest_command,
    lock_judge_ruling,
    scan_diff_for_cheating,
    seal_direct_audit_pipe,
    verify_citations,
    verify_requester_actor_wall,
)
from runner.worktree import IsolatedWorktree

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


def _log_progress(msg: str) -> None:
    ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
    print(f"[{ts}Z] {msg}", file=sys.stderr, flush=True)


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
    shard_tier: str | None = None,
    delta_clean: bool = False,
) -> str:
    if security_shard or shard_tier == "security":
        if role_cfg.get("security_shard_model"):
            return str(role_cfg["security_shard_model"])
    if shard_tier == "critical" and role_cfg.get("critical_shard_model"):
        return str(role_cfg["critical_shard_model"])
    if shard_tier == "docs" and role_cfg.get("docs_shard_model"):
        return str(role_cfg["docs_shard_model"])
    if delta_clean and tier == "Complex" and role_cfg.get("delta_clean_model"):
        return str(role_cfg["delta_clean_model"])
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
    *,
    shared_context: dict[str, Any] | None = None,
) -> str:
    """Assemble prompt in strict prefix-cache-first order for Neon/Helium `cache_read_tokens`.

    Order: `_base-policy.md` -> `<role>.md` -> `shared_static_context` -> `shard_specific_payload`.
    """
    base_text = (repo_root / "prompts" / "_base-policy.md").read_text(encoding="utf-8")
    role_prompt_path = repo_root / config["roles"][role_name]["prompt"]
    role_text = role_prompt_path.read_text(encoding="utf-8")
    sections = [base_text, role_text]
    if shared_context:
        shared_json = json.dumps(shared_context, indent=2, sort_keys=True)
        sections.append(f"## Shared Static Context (Cached Prefix)\n```json\n{shared_json}\n```")
    payload_json = json.dumps(payload, indent=2, sort_keys=True)
    sections.append(f"## Input Handoff Payload (SCHEMA_ONLY)\n```json\n{payload_json}\n```\n")
    return "\n\n---\n\n".join(sections)


def build_agy_command(
    role_name: str,
    tier: str,
    prompt_text: str,
    config: dict[str, Any],
    *,
    repo_root: Path = REPO_ROOT,
    escalated: bool = False,
    security_shard: bool = False,
    shard_tier: str | None = None,
    delta_clean: bool = False,
) -> tuple[list[str], str]:
    role_cfg = config["roles"][role_name]
    model_id = resolve_role_model(
        role_cfg,
        tier,
        escalated=escalated,
        security_shard=security_shard,
        shard_tier=shard_tier,
        delta_clean=delta_clean,
    )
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
    if config["runtime"].get("headless_auto_approve_with_hook_wall", True):
        cmd.append("--dangerously-skip-permissions")
    if config["runtime"].get("disable_slash_commands", False):
        cmd.append("--disable-slash-commands")
    return cmd, model_id


def parse_agy_json_output(raw_stdout: str) -> dict[str, Any]:
    """Extract and parse the schema-validated JSON payload from `agy --output-format json`.

    Prefers `envelope["structured_output"]` (populated directly by `agy --json-schema`
    after native validation/retries), falling back cleanly to the last JSON object in
    `envelope["response"]`.
    """
    envelope = json.loads(raw_stdout)
    if isinstance(envelope, dict):
        if isinstance(envelope.get("structured_output"), dict):
            return envelope["structured_output"]
        if envelope.get("denied_actions") and not envelope.get("response"):
            raise RuntimeError(f"agy headless call blocked by denied_actions={envelope['denied_actions']}")
        if "response" in envelope:
            resp = envelope["response"]
            if isinstance(resp, dict):
                return resp
            if isinstance(resp, str):
                text = resp.strip()
                if text.startswith("```"):
                    lines = text.splitlines()
                    text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
                decoder = json.JSONDecoder()
                idx = 0
                last_obj: dict[str, Any] | None = None
                while idx < len(text):
                    next_brace = text.find("{", idx)
                    if next_brace == -1:
                        break
                    try:
                        obj, end = decoder.raw_decode(text, next_brace)
                        if isinstance(obj, dict):
                            last_obj = obj
                        idx = end
                    except json.JSONDecodeError:
                        idx = next_brace + 1
                if last_obj is not None:
                    return last_obj
        return envelope
    raise ValueError(f"Unexpected agy JSON output structure: {type(envelope)}")


def parse_agy_json_envelope(raw_stdout: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return `(parsed_contract_payload, telemetry_metrics)` from `agy --output-format json`."""
    envelope = json.loads(raw_stdout)
    telemetry: dict[str, Any] = {}
    if isinstance(envelope, dict):
        usage = envelope.get("usage") if isinstance(envelope.get("usage"), dict) else {}
        telemetry = {
            "conversation_id": envelope.get("conversation_id", ""),
            "duration_seconds": envelope.get("duration_seconds", 0),
            "num_turns": envelope.get("num_turns", 0),
            "input_tokens": int(usage.get("input_tokens", 0)),
            "output_tokens": int(usage.get("output_tokens", 0)),
            "thinking_tokens": int(usage.get("thinking_tokens", 0)),
            "cache_read_tokens": int(usage.get("cache_read_tokens", 0)),
            "total_tokens": int(usage.get("total_tokens", 0)),
        }
    return parse_agy_json_output(raw_stdout), telemetry


def summarize_telemetry(records: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Deterministically summarize Neon/Helium token, thinking & cache telemetry via Decimal."""
    neon_calls = sum(1 for r in records if is_neon_model(str(r.get("model", ""))))
    helium_calls = len(records) - neon_calls
    in_tok = sum(int(r.get("input_tokens", 0)) for r in records)
    out_tok = sum(int(r.get("output_tokens", 0)) for r in records)
    think_tok = sum(int(r.get("thinking_tokens", 0)) for r in records)
    cache_tok = sum(int(r.get("cache_read_tokens", 0)) for r in records)
    dur_s = sum(
        (Decimal(str(r.get("duration_seconds", 0))) for r in records),
        Decimal("0"),
    ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    denom = Decimal(in_tok + cache_tok)
    cache_hit_pct = (
        (Decimal(cache_tok) * Decimal("100") / denom).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if denom > 0
        else Decimal("0.00")
    )
    return {
        "total_calls": len(records),
        "neon_calls": neon_calls,
        "helium_calls": helium_calls,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "thinking_tokens": think_tok,
        "cache_read_tokens": cache_tok,
        "cache_hit_pct": str(cache_hit_pct),
        "total_duration_seconds": str(dur_s),
    }


def _extract_item_target_file(item: dict[str, Any], default_paths: Sequence[str]) -> str:
    """Resolve the primary target file path from a work-order item's `location`."""
    loc = str(item.get("location", "")).strip()
    if loc:
        candidate = loc.split(":", 1)[0].split("#", 1)[0].strip()
        if candidate and not candidate.startswith("Section"):
            return Path(candidate).as_posix()
    return Path(default_paths[0]).as_posix() if default_paths else "workspace"


def partition_conflict_free_batches(
    work_order: Sequence[dict[str, Any]],
    default_paths: Sequence[str],
) -> list[list[tuple[dict[str, Any], list[str]]]]:
    """Group work-order items into parallel waves with strictly disjoint target files.

    Items touching different files execute concurrently in the same wave; items touching
    the same file are placed in sequential waves to prevent merge collisions.
    """
    batches: list[list[tuple[dict[str, Any], list[str]]]] = []
    for item in work_order:
        target = _extract_item_target_file(item, default_paths)
        placed = False
        for batch in batches:
            batch_files = {f for _, paths in batch for f in paths}
            if target not in batch_files:
                batch.append((item, [target]))
                placed = True
                break
        if not placed:
            batches.append([(item, [target])])
    return batches


def make_unique_subagent_name(role_name: str, task_name: str, used_names: set[str]) -> str:
    """Build a unique <=32-char purpose-driven kebab-case subagent name without truncation collisions."""
    base = f"{role_name}-{task_name}"[:32].rstrip("-")
    candidate = base
    counter = 2
    while candidate in used_names:
        suffix = f"-{counter}"
        candidate = f"{base[: 32 - len(suffix)].rstrip('-')}{suffix}"
        counter += 1
    used_names.add(candidate)
    return validate_kebab_name(candidate, kind="subagent")


def run_deterministic_verify_gate(
    verify_cmds: Sequence[str],
    workspace: Path,
) -> tuple[bool, list[dict[str, Any]]]:
    """Run deterministic build/lint/test commands via harness attestation BEFORE waking LLM Auditors."""
    if not verify_cmds:
        return True, []
    evidence_list: list[dict[str, Any]] = []
    all_passed = True
    for raw_cmd in verify_cmds:
        argv = shlex.split(raw_cmd)
        if not argv:
            continue
        ev = attest_command(argv, workspace)
        record = {
            "command": raw_cmd,
            "exit_code": ev.exit_code,
            "stdout": ev.stdout[-4000:],
            "stderr": ev.stderr[-4000:],
            "attestation_sha256": ev.attestation_sha256,
        }
        evidence_list.append(record)
        if ev.exit_code != 0:
            all_passed = False
            _log_progress(f"DETERMINISTIC GATE FAILED: '{raw_cmd}' exited {ev.exit_code}")
        else:
            _log_progress(f"deterministic gate PASS: '{raw_cmd}' (sha256={ev.attestation_sha256[:12]})")
    return all_passed, evidence_list


def rollback_workspace_paths(workspace: Path, paths: Sequence[str]) -> None:
    """Rollback tainted diffs on CheatViolationError (`rollback_tainted_diff: true`).

    Fails loudly if git checkout fails (no quiet rollback failures).
    """
    if not paths:
        return
    proc = subprocess.run(
        ["git", "checkout", "--", *[str(p) for p in paths]],
        cwd=str(workspace),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"ROLLBACK_FAILURE: git checkout exited {proc.returncode}: {proc.stderr.strip()}"
        )


def save_run_checkpoint(
    state_dir: Path,
    session_name: str,
    state: dict[str, Any],
) -> Path:
    run_dir = state_dir / session_name
    run_dir.mkdir(parents=True, exist_ok=True)
    state_path = run_dir / "state.json"
    state_path.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    return state_path


def load_run_checkpoint(state_path: Path) -> dict[str, Any]:
    return json.loads(state_path.read_text(encoding="utf-8"))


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
        self.telemetry_records: list[dict[str, Any]] = []
        self.telemetry_path: Path | None = None

    async def invoke_role(
        self,
        *,
        requester_id: str,
        actor_name: str,
        role_name: str,
        tier: str,
        payload: dict[str, Any],
        shared_context: dict[str, Any] | None = None,
        owned_paths: Sequence[str] = (),
        escalated: bool = False,
        security_shard: bool = False,
        shard_tier: str | None = None,
        delta_clean: bool = False,
        cwd_override: Path | None = None,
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

        prompt_text = compose_role_prompt(
            role_name, payload, self.config, self.repo_root, shared_context=shared_context
        )
        cmd, model_id = build_agy_command(
            role_name,
            tier,
            prompt_text,
            self.config,
            repo_root=self.repo_root,
            escalated=escalated,
            security_shard=security_shard,
            shard_tier=shard_tier,
            delta_clean=delta_clean,
        )

        env = dict(os.environ)
        env["GEMINI_WALL_ROLE"] = role_name
        env["GEMINI_WALL_OWNED_PATHS"] = ",".join(owned_paths)
        env["GEMINI_WALL_PROTECTED_GLOBS"] = ",".join(
            self.config["virtual_wall_policy"]["eval_and_test_integrity"]["protected_eval_globs"]
        )

        max_retries = int(self.config["roles"][role_name].get("max_retries", 1))
        backoff_schedule = [5, 15]
        run_cwd = str((cwd_override or self.workspace).resolve())

        async def _run_once() -> dict[str, Any]:
            _log_progress(f"spawn role={role_name} actor={actor_name} model={model_id}")
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                cwd=run_cwd,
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
            parsed, telemetry = parse_agy_json_envelope(stdout_b.decode("utf-8"))
            rec = {
                "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                "role": role_name,
                "actor": actor_name,
                "model": model_id,
                "tier": tier,
                **telemetry,
            }
            self.telemetry_records.append(rec)
            if self.telemetry_path is not None:
                self.telemetry_path.parent.mkdir(parents=True, exist_ok=True)
                with self.telemetry_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec, sort_keys=True) + "\n")
            return parsed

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
                _log_progress(f"retry {attempt + 1}/{max_retries} role={role_name} actor={actor_name}: {exc}")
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
    if proc.returncode != 0:
        raise RuntimeError(f"GIT_DIFF_FAILURE: git diff exited {proc.returncode}: {proc.stderr.strip()}")
    return proc.stdout


async def run_audit_workflow(
    *,
    objective: str,
    target_paths: Sequence[str],
    workspace: Path,
    config: dict[str, Any],
    workflow_mode: str = "audit",
    verify_cmds: Sequence[str] = (),
    use_worktrees: bool = False,
    authorize_critical_quota: bool = False,
    authorized_extra_rounds: int = 0,
    resume_state_path: Path | None = None,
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
    _log_progress(
        f"quota band={quota.band} used={quota.used_pct}% (swarm={eff_swarm}, neon={eff_neon})"
    )
    controller = SwarmController(config, workspace, max_swarm=eff_swarm, max_neon=eff_neon)
    state_root = workspace / config["runtime"].get("state_dir", ".gemini-wall/runs")

    pending_judge_ruling: dict[str, Any] | None = None
    used_worker_names: set[str] = set()
    deterministic_evidence: list[dict[str, Any]] = []
    if resume_state_path is not None:
        prior = load_run_checkpoint(resume_state_path)
        session_name = prior["session_name"]
        tier = prior["tier"]
        hard_evals = prior["hard_evals"]
        shards = prior["shards"]
        rounds = [RoundScoreRecord(**r) for r in prior["rounds"]]
        pending_judge_ruling = prior.get("pending_judge_ruling")
        round_num = len(rounds) + 1
        _log_progress(
            f"resumed session={session_name} tier={tier} at Round {round_num} "
            f"(carry_over_ruling={pending_judge_ruling is not None})"
        )
    else:
        # 1. Triage
        triage = await controller.invoke_role(
            requester_id="harness-entry",
            actor_name="triage-request-router",
            role_name="triage",
            tier="Low",
            payload={"objective": objective, "target_paths": list(target_paths), "workflow_mode": workflow_mode},
        )
        session_name = validate_kebab_name(triage["session_name"], kind="session")
        tier = triage["complexity"]
        rename_live_session(session_name)
        _log_progress(f"triage complete session={session_name} complexity={tier} mode={workflow_mode}")

        recon_briefs: list[dict[str, Any]] = []
        arch_contract: dict[str, Any] | None = None

        # Optional Build-mode Recon Swarm & Architect / Planner
        if workflow_mode == "build" and tier in {"Medium", "Complex"}:
            recon_targets = list(target_paths) or ["."]
            if tier == "Complex" or len(recon_targets) > 3:
                _log_progress(f"launching Recon Swarm ({len(recon_targets)} target(s))")
                async def _run_recon(idx: int, path_item: str) -> dict[str, Any]:
                    actor = make_unique_subagent_name("researcher", f"recon-scope-{idx}", used_worker_names)
                    return await controller.invoke_role(
                        requester_id="triage-request-router",
                        actor_name=actor,
                        role_name="researcher",
                        tier=tier,
                        payload={"objective": objective, "scope_path": path_item},
                    )
                recon_briefs = await asyncio.gather(
                    *[_run_recon(i + 1, p) for i, p in enumerate(recon_targets[:5])]
                )

            if tier == "Complex":
                _log_progress("launching Architect / Planner for interface contracts & disjoint ownership")
                arch_contract = await controller.invoke_role(
                    requester_id="triage-request-router",
                    actor_name="architect-contract-spec",
                    role_name="architect",
                    tier="Complex",
                    payload={
                        "session_name": session_name,
                        "objective": objective,
                        "target_paths": list(target_paths),
                        "recon_briefs": recon_briefs,
                    },
                )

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
                    "workflow_mode": workflow_mode,
                    "triage": triage,
                    "recon_briefs": recon_briefs,
                    "architecture_contract": arch_contract,
                },
            )
            hard_evals = [ev for t in plan["tasks"] for ev in t["hard_evals"]]
            shards = plan["auditor_shards"] or [
                {
                    "subagent_name": "auditor-spec-correctness",
                    "lens": "correctness-and-evals",
                    "scope_paths": list(target_paths),
                    "security_shard": False,
                }
            ]
            # Full Build Swarm execution before Audit loop when workflow_mode == "build"
            if workflow_mode == "build" and plan["tasks"]:
                eval_lock = EvalLock.create(hard_evals, workspace)
                build_tasks = plan["tasks"]
                build_batches = partition_conflict_free_batches(
                    [
                        {**t, "location": t["owned_paths"][0] if t.get("owned_paths") else (target_paths[0] if target_paths else ".")}
                        for t in build_tasks
                    ],
                    target_paths,
                )
                _log_progress(f"[BUILD] executing {len(build_tasks)} task(s) across {len(build_batches)} parallel wave(s)")
                try:
                    for w_idx, batch in enumerate(build_batches, start=1):
                        async def _run_build_task(task_item: dict[str, Any], fallback_owned: list[str]) -> dict[str, Any]:
                            owned = task_item.get("owned_paths") or fallback_owned
                            actor = make_unique_subagent_name(
                                task_item["assigned_role"], task_item["task_name"], used_worker_names
                            )
                            if use_worktrees:
                                with IsolatedWorktree(workspace, actor) as wt_dir:
                                    delivery = await controller.invoke_role(
                                        requester_id="orchestrator-eval-planner",
                                        actor_name=actor,
                                        role_name=task_item["assigned_role"],
                                        tier=task_item["complexity"],
                                        owned_paths=owned,
                                        cwd_override=wt_dir,
                                        payload={"session_name": session_name, "task_assignment": task_item},
                                    )
                                    # Verify & apply clean diff from ephemeral worktree to main workspace
                                    wt = IsolatedWorktree(workspace, actor)
                                    wt.worktree_dir = wt_dir
                                    wt.verify_and_apply_to_main(owned)
                                    return delivery
                            return await controller.invoke_role(
                                requester_id="orchestrator-eval-planner",
                                actor_name=actor,
                                role_name=task_item["assigned_role"],
                                tier=task_item["complexity"],
                                owned_paths=owned,
                                payload={"session_name": session_name, "task_assignment": task_item},
                            )
                        _log_progress(f"[BUILD] wave {w_idx}/{len(build_batches)} ({len(batch)} concurrent worker(s))")
                        deliveries = await asyncio.gather(*[_run_build_task(t, own) for t, own in batch])
                        for d in deliveries:
                            verify_citations(d.get("artifacts", []), workspace, strict_raise=True)

                    eval_lock.verify(hard_evals, workspace)
                    if not use_worktrees:
                        cheat_hits = scan_diff_for_cheating(_git_diff(workspace))
                        if cheat_hits:
                            raise CheatViolationError(f"CHEAT_VIOLATION in build diff: {cheat_hits}")
                except CheatViolationError:
                    if not use_worktrees:
                        rollback_workspace_paths(workspace, target_paths)
                    raise
        else:
            hard_evals = triage["compact_hard_evals"]
            if workflow_mode == "build":
                role_low = triage.get("primary_worker_role") or "coder"
                actor_low = make_unique_subagent_name(role_low, triage["task_name"], used_worker_names)
                await controller.invoke_role(
                    requester_id="triage-request-router",
                    actor_name=actor_low,
                    role_name=role_low,
                    tier="Low",
                    owned_paths=target_paths,
                    payload={"session_name": session_name, "objective": objective, "hard_evals": hard_evals},
                )
            shards = [
                {
                    "subagent_name": "auditor-simple-check",
                    "lens": "compact-eval-verification",
                    "scope_paths": list(target_paths),
                    "security_shard": False,
                }
            ]

        # Deterministic Verification Gate BEFORE waking Auditor Swarm
        if verify_cmds:
            gate_ok, deterministic_evidence = run_deterministic_verify_gate(verify_cmds, workspace)
            if not gate_ok:
                raise RuntimeError(
                    "DETERMINISTIC_GATE_FAILED: Build/lint/test verification failed before Audit; "
                    "refusing to burn Neon Auditor/Judge quota on broken artifacts."
                )

        rounds = []
        round_num = 1

    gate_status = "NEXT_ROUND"
    state_path: Path | None = None
    rust_proposals_by_name: dict[str, dict[str, Any]] = {}

    while gate_status == "NEXT_ROUND":
        run_dir = state_root / session_name
        run_dir.mkdir(parents=True, exist_ok=True)
        controller.telemetry_path = run_dir / "telemetry.jsonl"
        shared_audit_ctx = {
            "session_name": session_name,
            "objective": objective,
            "hard_evals": hard_evals,
            "target_paths": list(target_paths),
            "deterministic_verification": deterministic_evidence,
        }

        async def _run_auditor(shard: dict[str, Any]) -> dict[str, Any]:
            inferred_tier: str | None = None
            if tier == "Complex":
                lens_lower = str(shard.get("lens", "")).lower()
                inferred_tier = shard.get("shard_tier")
                if not inferred_tier:
                    if shard.get("security_shard"):
                        inferred_tier = "security"
                    elif any(k in lens_lower for k in ("security", "concurrency", "correctness", "eval")):
                        inferred_tier = "critical"
                    elif any(k in lens_lower for k in ("doc", "format", "copy", "ux")):
                        inferred_tier = "docs"
                    else:
                        inferred_tier = "standard"
            return await controller.invoke_role(
                requester_id="orchestrator-eval-planner",
                actor_name=shard["subagent_name"],
                role_name="auditor",
                tier=tier,
                security_shard=bool(shard.get("security_shard", False)) if tier == "Complex" else False,
                shard_tier=inferred_tier,
                shared_context=shared_audit_ctx,
                payload={
                    "audit_round": round_num,
                    "auditor_lens": shard["lens"],
                    "scope_paths": shard["scope_paths"],
                },
            )

        if pending_judge_ruling is not None and tier != "Low":
            # Carry forward previous round's post-remediation Judge ruling to avoid duplicate audits
            _log_progress(f"[R{round_num}] reusing previous round's post-remediation Judge ruling (zero duplicate audit)")
            judge_ruling = pending_judge_ruling
            pending_judge_ruling = None
            locked_ruling = lock_judge_ruling(judge_ruling)
        else:
            _log_progress(f"[R{round_num}] launching Auditor Swarm ({len(shards)} shards)")
            audit_reports = await asyncio.gather(*[_run_auditor(s) for s in shards])
            # Mechanically verify all Auditor file:line citations (non-destructive annotation on pipe for Judge)
            citation_flags = verify_citations(
                [f.get("location", "") for r in audit_reports for f in r.get("findings", [])],
                workspace,
                strict_raise=False,
            )
            sealed_pipe = seal_direct_audit_pipe(audit_reports)
            if citation_flags:
                sealed_pipe["harness_citation_violations"] = citation_flags
                _log_progress(f"[R{round_num}] WARNING: {len(citation_flags)} hallucinated citation(s) flagged for Judge")
            raw_before_criteria = aggregate_swarm_criteria(audit_reports, strategy="min")
            (run_dir / f"round-{round_num}-audit-pipe.json").write_text(
                json.dumps(sealed_pipe, indent=2, sort_keys=True), encoding="utf-8"
            )

            if tier == "Low":
                record = build_round_record(round_num, raw_before_criteria, raw_before_criteria)
                rounds.append(record)
                gate_status = evaluate_round_gate("Low", round_num, record.score_after)
                state_path = save_run_checkpoint(
                    state_root,
                    session_name,
                    {
                        "session_name": session_name,
                        "tier": tier,
                        "hard_evals": hard_evals,
                        "shards": shards,
                        "gate_status": gate_status,
                        "pending_judge_ruling": None,
                        "rounds": [r.__dict__ for r in rounds],
                    },
                )
                break

            # Direct Audit -> Higher-Quality Judge (FINAL_BINDING anti-slop triage)
            _log_progress(
                f"[R{round_num}] invoking Judge anti-slop triage (pipe={sealed_pipe['bundle_sha256'][:12]})"
            )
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
            (run_dir / f"round-{round_num}-judge-ruling.json").write_text(
                json.dumps(locked_ruling, indent=2, sort_keys=True), encoding="utf-8"
            )

        calibrated_before = judge_ruling["calibrated_criteria_scores"]
        for prop in judge_ruling.get("python_to_rust_proposals", []):
            rust_proposals_by_name[prop["proposal_name"]] = prop
        before_score = compute_total_score(calibrated_before)
        work_order = judge_ruling["binding_work_order"]
        crit_count = sum(1 for item in work_order if item["judge_severity"] == "CRITICAL")
        _log_progress(
            f"[R{round_num}] Judge calibrated Before={before_score}/100 | "
            f"work_order={len(work_order)} deferred_low={len(judge_ruling['deferred_low'])} "
            f"ignored_slop={len(judge_ruling['ignored_slop'])}"
        )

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
            state_path = save_run_checkpoint(
                state_root,
                session_name,
                {
                    "session_name": session_name,
                    "tier": tier,
                    "hard_evals": hard_evals,
                    "shards": shards,
                    "gate_status": gate_status,
                    "pending_judge_ruling": None,
                    "rounds": [r.__dict__ for r in rounds],
                },
            )
            break

        # Execute Judge's FINAL_BINDING work order in conflict-free parallel batches under EvalLock
        eval_lock = EvalLock.create(hard_evals, workspace)
        batches = partition_conflict_free_batches(work_order, target_paths)
        _log_progress(f"[R{round_num}] executing {len(work_order)} binding remediations across {len(batches)} parallel wave(s)")

        try:
            for wave_idx, batch in enumerate(batches, start=1):
                async def _run_remediation(item: dict[str, Any], owned: list[str]) -> dict[str, Any]:
                    worker_role = item["assigned_role"]
                    worker_name = make_unique_subagent_name(worker_role, item["task_name"], used_worker_names)
                    return await controller.invoke_role(
                        requester_id="judge-binding-order",
                        actor_name=worker_name,
                        role_name=worker_role,
                        tier=item["assigned_complexity"],
                        owned_paths=owned,
                        payload={
                            "session_name": session_name,
                            "ruling_sha256": locked_ruling["ruling_sha256"],
                            "work_order_item": item,
                            "owned_paths": owned,
                        },
                    )

                _log_progress(f"[R{round_num}] remediation wave {wave_idx}/{len(batches)} ({len(batch)} concurrent worker(s))")
                deliveries = await asyncio.gather(*[_run_remediation(item, owned) for item, owned in batch])
                for delivery in deliveries:
                    verify_citations(delivery.get("artifacts", []), workspace, strict_raise=True)

            # Virtual Wall post-write verification + deterministic gate BEFORE Delta Re-Audit
            eval_lock.verify(hard_evals, workspace)
            cheat_hits = scan_diff_for_cheating(_git_diff(workspace))
            if cheat_hits:
                raise CheatViolationError(f"CHEAT_VIOLATION detected in diff: {cheat_hits}")
            if verify_cmds:
                gate_ok, deterministic_evidence = run_deterministic_verify_gate(verify_cmds, workspace)
                if not gate_ok:
                    raise RuntimeError(
                        f"DETERMINISTIC_GATE_FAILED after Round {round_num} remediation; "
                        "refusing to wake Delta Re-Audit on broken artifacts."
                    )
        except CheatViolationError:
            _log_progress(f"[R{round_num}] CHEAT_VIOLATION — rolling back tainted diff on {list(target_paths)}")
            rollback_workspace_paths(workspace, target_paths)
            raise

        # Delta Re-Audit to measure exact After score (and produce next round's work order if needed)
        _log_progress(f"[R{round_num}] launching Delta Re-Audit ({len(shards)} shards)")
        re_audit_reports = await asyncio.gather(*[_run_auditor(s) for s in shards])
        after_pipe = seal_direct_audit_pipe(re_audit_reports)
        has_critical_or_cheat = any(
            r.get("verdict") == "CHEAT_VIOLATION"
            or bool(r.get("cheat_signals_detected"))
            or any(f.get("auditor_proposed_severity") == "critical" for f in r.get("findings", []))
            for r in re_audit_reports
        )
        after_judge = await controller.invoke_role(
            requester_id="auditor-delta-pipe",
            actor_name=f"judge-after-r{round_num}",
            role_name="judge",
            tier=tier,
            delta_clean=not has_critical_or_cheat,
            payload={
                "session_name": session_name,
                "audit_round": round_num,
                "mode": "DELTA_POST_REMEDIATION_SCORING",
                "previous_work_order_sha256": locked_ruling["work_order_sha256"],
                "sealed_audit_pipe": after_pipe,
            },
        )
        locked_after = lock_judge_ruling(after_judge)
        (run_dir / f"round-{round_num}-after-judge.json").write_text(
            json.dumps(locked_after, indent=2, sort_keys=True), encoding="utf-8"
        )

        calibrated_after = after_judge["calibrated_criteria_scores"]
        for prop in after_judge.get("python_to_rust_proposals", []):
            rust_proposals_by_name[prop["proposal_name"]] = prop
        record = build_round_record(round_num, calibrated_before, calibrated_after, judge_ruling)
        rounds.append(record)
        sign = "+" if record.delta >= 0 else ""
        _log_progress(
            f"[R{round_num}] Round Complete: Before {record.score_before}/100 -> "
            f"After {record.score_after}/100 ({sign}{record.delta})"
        )

        rem_crit = sum(1 for i in after_judge["binding_work_order"] if i["judge_severity"] == "CRITICAL")
        gate_status = evaluate_round_gate(
            tier,
            round_num,
            record.score_after,
            remaining_critical=rem_crit,
            authorized_extra_rounds=authorized_extra_rounds,
        )
        pending_judge_ruling = after_judge if gate_status in {"NEXT_ROUND", "REQUEST_USER_EXTENSION"} else None
        state_path = save_run_checkpoint(
            state_root,
            session_name,
            {
                "session_name": session_name,
                "tier": tier,
                "hard_evals": hard_evals,
                "shards": shards,
                "gate_status": gate_status,
                "pending_judge_ruling": pending_judge_ruling,
                "rounds": [r.__dict__ for r in rounds],
            },
        )
        round_num += 1

    scorecard = format_scorecard(session_name, tier, rounds, gate_status)
    return {
        "session_name": session_name,
        "tier": tier,
        "gate_status": gate_status,
        "checkpoint_path": str(state_path) if state_path else None,
        "scorecard": scorecard,
        "rounds": [r.__dict__ for r in rounds],
        "python_to_rust_proposals_awaiting_user_approval": list(rust_proposals_by_name.values()),
        "telemetry_summary": summarize_telemetry(controller.telemetry_records),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Gemini 4 Multi-Agent Workflow (`agy` CLI) Runner")
    parser.add_argument("--workflow", choices=["audit", "build"], default="audit", help="Run audit-only or full build+audit workflow")
    parser.add_argument("--objective", default="Audit and optimize target specification")
    parser.add_argument("--target", action="append", default=["gemini-workflow.md"])
    parser.add_argument("--verify-cmd", action="append", default=[], help="Deterministic build/lint/test command run before Audit (repeatable)")
    parser.add_argument("--use-worktrees", action="store_true", help="Isolate parallel write workers in ephemeral git worktrees")
    parser.add_argument("--workspace", default=str(REPO_ROOT))
    parser.add_argument("--dry-run", action="store_true", help="Validate config, schemas, prompts & quota only")
    parser.add_argument("--authorize-critical-quota", action="store_true")
    parser.add_argument("--extra-rounds", type=int, default=0, help="User-authorized extra rounds (0..3)")
    parser.add_argument("--resume", default=None, help="Path to checkpoint state.json to resume (e.g., Rounds 4-6)")
    args = parser.parse_args(argv)

    config = load_config()
    result = asyncio.run(
        run_audit_workflow(
            objective=args.objective,
            target_paths=args.target,
            workspace=Path(args.workspace),
            config=config,
            workflow_mode=args.workflow,
            verify_cmds=args.verify_cmd,
            use_worktrees=args.use_worktrees,
            authorize_critical_quota=args.authorize_critical_quota,
            authorized_extra_rounds=args.extra_rounds,
            resume_state_path=Path(args.resume) if args.resume else None,
            dry_run=args.dry_run,
        )
    )
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
