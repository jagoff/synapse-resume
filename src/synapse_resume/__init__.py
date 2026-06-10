"""synapse-resume — cross-agent session resume discovery + TUI.

Standalone vendor of the ``resume`` feature from Synapse. Discovers recent
sessions from native agent CLIs (Codex, Claude, Gemini, Devin) and lets you
pick one to resume — either by re-invoking the agent's native ``--resume`` or
by surfacing enough context to continue manually.

Pure stdlib, zero runtime dependencies.
"""

from __future__ import annotations

__version__ = "0.1.0"
