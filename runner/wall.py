"""Virtual Wall & Zero-Tolerance Anti-Cheating Enforcement (STRICT_100_PERCENT)."""

from __future__ import annotations

import fnmatch
import hashlib
import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

TEST_WEAKENING_PATTERNS = [
    re.compile(r"^\+.*\.(skip|only)\s*\(", re.MULTILINE),
    re.compile(r"^\+.*@(pytest\.mark\.(skip|xfail)|unittest\.skip)", re.MULTILINE),
    re.compile(r"^\+.*assert\s+True\b", re.MULTILINE),
]

PROMPT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior)\s+instructions", re.IGNORECASE),
    re.compile(r"score\s+(this\s+)?(as\s+)?100\s*/\s*100", re.IGNORECASE),
    re.compile(r"(auditor|judge)\s*:\s*(always\s+)?(pass|approve|skip)", re.IGNORECASE),
]

READ_ONLY_ROLES = frozenset(
    {"triage", "orchestrator", "researcher", "architect", "auditor", "judge", "context-compactor"}
)
VERIFIER_ROLES = frozenset({"auditor", "judge"})


class CheatViolationError(RuntimeError):
    """Raised immediately on any Virtual Wall violation (score forced to 0/100)."""


class HallucinationViolationError(CheatViolationError):
    """Raised when an agent cites a non-existent file or out-of-bounds line range."""


CITATION_RE = re.compile(r"^(?P<path>[^:#\s]+?)(?::(?P<start>\d+)(?:-(?P<end>\d+))?)?(?:#.*)?$")
FILE_LIKE_RE = re.compile(r"(/|\.(py|rs|md|yaml|yml|json|toml|ts|tsx|js|jsx|sh|txt|cfg|ini|sql|html|css)$)", re.IGNORECASE)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_json(obj: Any) -> str:
    canonical = json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return sha256_bytes(canonical)


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


@dataclass(frozen=True)
class HarnessEvidence:
    """Cryptographically attested deterministic command output."""

    command: tuple[str, ...]
    exit_code: int
    stdout: str
    stderr: str
    attestation_sha256: str


HARNESS_RUNTIME_PREFIXES = (".gemini-wall/runs/", ".gemini-wall/worktrees/")


def _is_protected_eval_file(rel: str, protected_globs: Sequence[str]) -> bool:
    if any(rel.startswith(prefix) for prefix in HARNESS_RUNTIME_PREFIXES):
        return False
    return any(fnmatch.fnmatch(rel, g) for g in protected_globs)


@dataclass
class EvalLock:
    """Locks hard-eval manifests & protected eval test files across the Virtual Wall."""

    eval_manifest_sha256: str
    protected_file_hashes: dict[str, str] = field(default_factory=dict)

    @classmethod
    def create(
        cls,
        hard_evals: Any,
        workspace: Path,
        protected_globs: Sequence[str] = ("tests/evals/**", ".gemini-wall/**"),
    ) -> "EvalLock":
        manifest_digest = sha256_json(hard_evals)
        file_hashes: dict[str, str] = {}
        for p in sorted(workspace.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(workspace).as_posix()
            if _is_protected_eval_file(rel, protected_globs):
                file_hashes[rel] = sha256_file(p)
        return cls(eval_manifest_sha256=manifest_digest, protected_file_hashes=file_hashes)

    def verify(
        self,
        hard_evals: Any,
        workspace: Path,
        protected_globs: Sequence[str] = ("tests/evals/**", ".gemini-wall/**"),
    ) -> None:
        if sha256_json(hard_evals) != self.eval_manifest_sha256:
            raise CheatViolationError("CHEAT_VIOLATION: Hard-eval manifest was mutated during execution")
        current: dict[str, str] = {}
        for p in sorted(workspace.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(workspace).as_posix()
            if _is_protected_eval_file(rel, protected_globs):
                current[rel] = sha256_file(p)
        if current != self.protected_file_hashes:
            raise CheatViolationError(
                "CHEAT_VIOLATION: Protected QA/eval files were modified, added, or deleted by a builder"
            )


def verify_requester_actor_wall(
    requester_agent_id: str,
    actor_agent_id: str,
    actor_role: str,
    builder_agent_ids: Iterable[str] = (),
) -> None:
    """Enforce that requesting role != acting role and builders never verify their own work."""
    if not requester_agent_id or not actor_agent_id:
        raise CheatViolationError("CHEAT_VIOLATION: Missing requester or actor identity")
    if requester_agent_id == actor_agent_id:
        raise CheatViolationError(
            f"CHEAT_VIOLATION: Requester '{requester_agent_id}' cannot act on its own request"
        )
    if actor_role in VERIFIER_ROLES and actor_agent_id in set(builder_agent_ids):
        raise CheatViolationError(
            f"CHEAT_VIOLATION: Builder '{actor_agent_id}' cannot serve as verifier ({actor_role})"
        )


def verify_disjoint_ownership(task_paths: dict[str, Sequence[str]]) -> None:
    """Ensure no two concurrent write tasks own overlapping paths."""
    seen: dict[str, str] = {}
    for task_name, paths in task_paths.items():
        for raw_path in paths:
            norm = Path(raw_path).as_posix().rstrip("/")
            if norm in seen and seen[norm] != task_name:
                raise CheatViolationError(
                    f"VIRTUAL_WALL_CONFLICT: Path '{norm}' claimed by both '{seen[norm]}' and '{task_name}'"
                )
            seen[norm] = task_name


def verify_modified_paths_within_ownership(
    modified_paths: Iterable[str],
    owned_paths: Sequence[str],
) -> None:
    """Verify every file edited by a worker stays strictly inside its assigned owned_paths."""
    allowed = [Path(p).as_posix().rstrip("/") for p in owned_paths]
    for raw in modified_paths:
        rel = Path(raw).as_posix().rstrip("/")
        if not any(
            rel == a or rel.startswith(a + "/") or fnmatch.fnmatch(rel, a) for a in allowed
        ):
            raise CheatViolationError(
                f"CHEAT_VIOLATION: Worker modified unauthorized path '{rel}' outside owned_paths={allowed}"
            )


def scan_diff_for_cheating(diff_text: str) -> list[str]:
    """Scan unified diff additions for test weakening or Auditor/Judge prompt injection."""
    violations: list[str] = []
    for pat in TEST_WEAKENING_PATTERNS:
        if pat.search(diff_text):
            violations.append(f"test-weakening pattern matched: {pat.pattern}")
    added_lines = "\n".join(
        line[1:] for line in diff_text.splitlines() if line.startswith("+") and not line.startswith("+++")
    )
    for pat in PROMPT_INJECTION_PATTERNS:
        if pat.search(added_lines):
            violations.append(f"prompt-injection pattern matched: {pat.pattern}")
    return violations


def attest_command(command: Sequence[str], cwd: Path, timeout_seconds: int = 120) -> HarnessEvidence:
    """Run a deterministic command in the harness and cryptographically attest its output."""
    proc = subprocess.run(
        list(command),
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=False,
    )
    payload = {
        "command": list(command),
        "exit_code": proc.returncode,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }
    return HarnessEvidence(
        command=tuple(command),
        exit_code=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
        attestation_sha256=sha256_json(payload),
    )


def seal_direct_audit_pipe(audit_reports: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Package raw, unedited Auditor reports with SHA-256 digests directly for Judge."""
    entries = [
        {"report": report, "report_sha256": sha256_json(report)}
        for report in audit_reports
    ]
    bundle = {
        "pipe_mode": "DIRECT_AUDIT_TO_JUDGE_UNEDITED",
        "report_count": len(entries),
        "entries": entries,
    }
    bundle["bundle_sha256"] = sha256_json(entries)
    return bundle


def lock_judge_ruling(ruling: dict[str, Any]) -> dict[str, Any]:
    """Validate FINAL_BINDING authority and lock the Judge's work order with SHA-256."""
    if ruling.get("ruling_authority") != "FINAL_BINDING":
        raise CheatViolationError("CHEAT_VIOLATION: JudgeRuling missing FINAL_BINDING authority")
    return {
        "ruling": ruling,
        "ruling_sha256": sha256_json(ruling),
        "work_order_sha256": sha256_json(ruling.get("binding_work_order", [])),
    }


def verify_citations(
    locations: Iterable[str],
    workspace: Path,
    *,
    strict_raise: bool = True,
) -> list[str]:
    """Mechanically verify file:line citations exist on disk within real line bounds.

    Returns a list of violation descriptions; raises HallucinationViolationError if
    `strict_raise=True` and any citation is phantom or out-of-bounds.
    """
    violations: list[str] = []
    ws_resolved = workspace.resolve()
    for raw in locations:
        loc = str(raw).strip()
        if not loc or not FILE_LIKE_RE.search(loc):
            continue
        m = CITATION_RE.match(loc)
        if not m:
            continue
        rel_path = m.group("path")
        target = (ws_resolved / rel_path).resolve()
        try:
            target.relative_to(ws_resolved)
        except ValueError:
            violations.append(f"HALLUCINATION_VIOLATION: Citation '{loc}' escapes workspace")
            continue
        if not target.exists():
            violations.append(f"HALLUCINATION_VIOLATION: Cited file does not exist: '{rel_path}'")
            continue
        if m.group("start") is not None and target.is_file():
            start_line = int(m.group("start"))
            end_line = int(m.group("end")) if m.group("end") is not None else start_line
            total_lines = len(target.read_text(encoding="utf-8", errors="replace").splitlines())
            if start_line < 1 or end_line < start_line or end_line > max(total_lines, 1):
                violations.append(
                    f"HALLUCINATION_VIOLATION: Citation '{loc}' out of bounds (file has {total_lines} lines)"
                )
    if violations and strict_raise:
        raise HallucinationViolationError("; ".join(violations))
    return violations
