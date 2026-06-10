"""Vendored helpers so ``resume.py`` stays a pure-stdlib standalone module.

These were small cross-module helpers in Synapse (``synapse.agents`` and
``synapse.models``). Copied verbatim here to drop the intra-package imports.
Kept in sync by ``vendor.py``, which rewrites ``resume.py``'s imports to point
at this module.
"""

from __future__ import annotations

from datetime import UTC, datetime

# Maps a normalized (lowercased, whitespace-collapsed) agent spelling to its
# canonical slug. Both ``_``- and ``-``-separated forms are listed so callers
# that do not rewrite underscores still resolve correctly.
AGENT_PROFILE_ALIASES: dict[str, str] = {
    "claude code": "claude",
    "claude-code": "claude",
    "claude_code": "claude",
    "cursor agent": "cursor",
    "cursor-agent": "cursor",
    "devin ai": "devin",
    "gemini cli": "gemini",
    "gemini-cli": "gemini",
    "windsurf cascade": "windsurf",
}


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")
