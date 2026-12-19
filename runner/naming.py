"""Purpose-driven kebab-case naming validation & live Antigravity session renaming."""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from typing import Iterable

KEBAB_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
FORBIDDEN_PATTERNS = [
    re.compile(r"^(session|task|worker|coder|auditor|judge|agent|chat|sub|phase|todo)-[0-9a-z]+$"),
    re.compile(r"^(new-session|new-chat|temp-agent|main-agent|fix-bug|work)$"),
]


class NamingViolationError(ValueError):
    """Raised when an entity name violates the purpose-driven kebab-case standard."""


def validate_kebab_name(
    name: str,
    *,
    kind: str = "entity",
    max_len: int | None = None,
    extra_forbidden: Iterable[str] = (),
) -> str:
    """Validate that `name` is concise, lowercase kebab-case and purpose-driven."""
    limit = max_len if max_len is not None else (32 if kind in {"agent", "subagent"} else 48)
    if not isinstance(name, str) or not name:
        raise NamingViolationError(f"{kind} name must be a non-empty string")
    if len(name) > limit:
        raise NamingViolationError(f"{kind} name '{name}' exceeds max length {limit}")
    if not KEBAB_RE.match(name):
        raise NamingViolationError(
            f"{kind} name '{name}' must match lowercase kebab-case '^[a-z0-9]+(-[a-z0-9]+)*$'"
        )
    for pat in FORBIDDEN_PATTERNS:
        if pat.match(name):
            raise NamingViolationError(
                f"{kind} name '{name}' is too generic; use a concise purpose-driven kebab-case name"
            )
    for raw_pat in extra_forbidden:
        if re.match(raw_pat, name):
            raise NamingViolationError(f"{kind} name '{name}' matches forbidden pattern '{raw_pat}'")
    return name


def rename_live_session(new_title: str, conversation_id: str | None = None) -> bool:
    """Live-rename the active Antigravity conversation via ConversationService/UpdateConversation.

    Returns True if renamed, False if Antigravity local server env vars are unavailable.
    """
    validate_kebab_name(new_title, kind="session")
    ls_addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS")
    csrf = os.environ.get("ANTIGRAVITY_CSRF_TOKEN")
    conv_id = conversation_id or os.environ.get("ANTIGRAVITY_CONVERSATION_ID")
    if not (ls_addr and csrf and conv_id):
        return False

    url = f"http://{ls_addr}/product.v1.ConversationService/UpdateConversation"
    payload = json.dumps(
        {"conversationId": conv_id, "annotations": {"title": new_title}}
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": csrf,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            if not (200 <= resp.status < 300):
                print(
                    f"[WARN] rename_live_session('{new_title}') HTTP {resp.status}",
                    file=sys.stderr,
                )
                return False
            return True
    except urllib.error.URLError as exc:
        print(
            f"[WARN] rename_live_session('{new_title}') failed: {exc}",
            file=sys.stderr,
        )
        return False
