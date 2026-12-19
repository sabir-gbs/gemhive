#!/usr/bin/env python3
"""Antigravity PreToolUse hook enforcing the Virtual Wall (STRICT_100_PERCENT).

Activated automatically whenever `GEMINI_WALL_ROLE` is set by `runner/swarm_runner.py`.
When unset (normal interactive session), allows tools transparently.
"""

from __future__ import annotations

import fnmatch
import json
import os
import sys
from pathlib import Path

READ_ONLY_ROLES = {
    "triage",
    "orchestrator",
    "researcher",
    "architect",
    "auditor",
    "judge",
    "context-compactor",
}
WRITE_TOOLS = {"write_file", "edit_file", "multi_replace_file_content", "replace_file_content"}
DEFAULT_PROTECTED_GLOBS = ("tests/evals/**", ".gemini-wall/**")


def _extract_target_path(args: dict) -> str | None:
    for key in ("Path", "path", "TargetFile", "target_file", "file_path"):
        val = args.get(key)
        if isinstance(val, str) and val:
            return val
    return None


def _rel_path(raw_path: str, cwd: str) -> str:
    p = Path(raw_path)
    if p.is_absolute() and cwd:
        try:
            return p.resolve().relative_to(Path(cwd).resolve()).as_posix()
        except ValueError:
            return p.as_posix()
    return p.as_posix().lstrip("./")


def evaluate_hook(payload: dict, env: dict[str, str]) -> dict:
    role = env.get("GEMINI_WALL_ROLE", "").strip()
    if not role:
        return {"decision": "allow"}

    tool_call = payload.get("toolCall") or {}
    tool_name = str(tool_call.get("name", "")).lower()
    args = tool_call.get("args") or {}
    cwd = str(payload.get("cwd") or env.get("PWD") or "")

    # 1. Read-only roles (including Orchestrator, Auditor, Judge) can NEVER write files.
    if role in READ_ONLY_ROLES and tool_name in WRITE_TOOLS:
        return {
            "decision": "deny",
            "reason": f"VIRTUAL_WALL_VIOLATION: Role '{role}' is read-only and forbidden from using '{tool_name}'.",
        }

    # 2. Check target path for write tools on builder roles.
    if tool_name in WRITE_TOOLS:
        raw_target = _extract_target_path(args)
        if raw_target:
            rel = _rel_path(raw_target, cwd)
            protected = [
                g.strip()
                for g in env.get("GEMINI_WALL_PROTECTED_GLOBS", "").split(",")
                if g.strip()
            ] or list(DEFAULT_PROTECTED_GLOBS)
            if role != "qa-engineer" and any(fnmatch.fnmatch(rel, g) for g in protected):
                return {
                    "decision": "deny",
                    "reason": (
                        f"CHEAT_VIOLATION: Role '{role}' cannot modify protected eval/wall path '{rel}'."
                    ),
                }

            owned_raw = env.get("GEMINI_WALL_OWNED_PATHS", "").strip()
            if owned_raw:
                owned = [p.strip().rstrip("/") for p in owned_raw.split(",") if p.strip()]
                if not any(
                    rel == o or rel.startswith(o + "/") or fnmatch.fnmatch(rel, o) for o in owned
                ):
                    return {
                        "decision": "deny",
                        "reason": (
                            f"VIRTUAL_WALL_VIOLATION: Role '{role}' attempted to write '{rel}' "
                            f"outside assigned owned_paths={owned}."
                        ),
                    }

    return {"decision": "allow"}


def main() -> int:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        print(json.dumps({"decision": "allow"}))
        return 0
    decision = evaluate_hook(payload, dict(os.environ))
    print(json.dumps(decision))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
