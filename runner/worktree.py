"""Ephemeral per-worker git worktree isolation for safe Max-12 parallel writes."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Sequence

from runner.naming import validate_kebab_name
from runner.wall import (
    CheatViolationError,
    scan_diff_for_cheating,
    verify_citations,
    verify_modified_paths_within_ownership,
)


def _run_git(args: Sequence[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"GIT_WORKTREE_ERROR: 'git {' '.join(args)}' exited {proc.returncode}: {proc.stderr.strip()}"
        )
    return proc


class IsolatedWorktree:
    """Context manager creating an ephemeral detached git worktree per parallel write worker.

    Guarantees zero pollution of the main workspace on crashes or CHEAT_VIOLATION:
    only verified, clean patches are applied back to `workspace`.
    """

    def __init__(self, workspace: Path, subagent_name: str) -> None:
        validate_kebab_name(subagent_name, kind="subagent")
        self.workspace = workspace.resolve()
        self.subagent_name = subagent_name
        self.worktree_dir = self.workspace / ".gemini-wall" / "worktrees" / subagent_name

    def __enter__(self) -> Path:
        self.worktree_dir.parent.mkdir(parents=True, exist_ok=True)
        if self.worktree_dir.exists():
            subprocess.run(
                ["git", "worktree", "remove", "--force", str(self.worktree_dir)],
                cwd=str(self.workspace),
                capture_output=True,
                text=True,
                check=False,
            )
        _run_git(["worktree", "add", "--detach", str(self.worktree_dir), "HEAD"], cwd=self.workspace)
        return self.worktree_dir

    def modified_files(self) -> list[str]:
        proc = _run_git(["status", "--porcelain"], cwd=self.worktree_dir)
        files: list[str] = []
        for line in proc.stdout.splitlines():
            if len(line) >= 4:
                path_part = line[3:].strip()
                if " -> " in path_part:
                    path_part = path_part.split(" -> ", 1)[1].strip()
                files.append(path_part)
        return files

    def verify_and_apply_to_main(self, owned_paths: Sequence[str]) -> list[str]:
        """Verify Virtual Wall invariants inside the worktree, then apply clean diff to main workspace."""
        changed = self.modified_files()
        if not changed:
            return []

        verify_modified_paths_within_ownership(changed, owned_paths)
        verify_citations(changed, self.worktree_dir, strict_raise=True)

        # Stage new untracked files with intent-to-add so `git diff` captures full patch cleanly
        _run_git(["add", "-N", "--", *changed], cwd=self.worktree_dir)
        diff_text = _run_git(["diff", "--binary"], cwd=self.worktree_dir).stdout
        cheat_hits = scan_diff_for_cheating(diff_text)
        if cheat_hits:
            raise CheatViolationError(f"CHEAT_VIOLATION in worktree '{self.subagent_name}': {cheat_hits}")

        if diff_text.strip():
            check_proc = subprocess.run(
                ["git", "apply", "--check", "-"],
                cwd=str(self.workspace),
                input=diff_text,
                capture_output=True,
                text=True,
                check=False,
            )
            if check_proc.returncode != 0:
                raise RuntimeError(
                    f"WORKTREE_MERGE_CONFLICT for '{self.subagent_name}': {check_proc.stderr.strip()}"
                )
            apply_proc = subprocess.run(
                ["git", "apply", "-"],
                cwd=str(self.workspace),
                input=diff_text,
                capture_output=True,
                text=True,
                check=False,
            )
            if apply_proc.returncode != 0:
                raise RuntimeError(
                    f"WORKTREE_APPLY_FAILURE for '{self.subagent_name}': {apply_proc.stderr.strip()}"
                )
        return changed

    def __exit__(self, exc_type, exc, tb) -> None:
        proc = subprocess.run(
            ["git", "worktree", "remove", "--force", str(self.worktree_dir)],
            cwd=str(self.workspace),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0 and self.worktree_dir.exists():
            raise RuntimeError(
                f"WORKTREE_CLEANUP_FAILURE for '{self.subagent_name}': {proc.stderr.strip()}"
            )
