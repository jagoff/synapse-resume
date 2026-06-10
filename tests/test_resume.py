from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from synapse_resume.resume import (
    _ANSI_RE,
    ClaudeNativeProvider,
    CodexNativeProvider,
    GeminiNativeProvider,
    ResumeAgent,
    ResumeCandidate,
    _candidate_created_at,
    _colorize_resume_interactive_line,
    _filter_resume_candidates,
    _format_relative_time,
    _read_resume_key_from_fd,
    _read_rich_key_from_fd,
    _resume_key_from_sequence,
    _resume_none_line,
    _resume_tui_dispatch,
    _resume_tui_visible,
    _ResumeTuiState,
    _rich_key_from_sequence,
    _sort_resume_candidates,
    discover_resume_candidates,
    execute_resume_candidate,
    format_resume_candidates,
)


def _write_jsonl(path: Path, rows: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")


def test_codex_provider_discovers_native_sessions_for_cwd(tmp_path: Path) -> None:
    cwd = tmp_path / "repo"
    other = tmp_path / "other"
    cwd.mkdir()
    other.mkdir()
    codex_home = tmp_path / "codex"
    _write_jsonl(
        codex_home / "sessions" / "2026" / "05" / "23" / "session-a.jsonl",
        [
            {
                "type": "session_meta",
                "payload": {
                    "id": "codex-a",
                    "timestamp": "2026-05-23T10:00:00Z",
                    "cwd": str(cwd),
                    "originator": "codex-tui",
                },
            },
            {
                "type": "event_msg",
                "payload": {"type": "user_message", "message": "resume the synapse work"},
            },
        ],
    )
    _write_jsonl(
        codex_home / "sessions" / "2026" / "05" / "23" / "session-b.jsonl",
        [
            {
                "type": "session_meta",
                "payload": {
                    "id": "codex-b",
                    "timestamp": "2026-05-23T10:05:00Z",
                    "cwd": str(other),
                },
            }
        ],
    )

    rows = CodexNativeProvider(codex_home=codex_home).discover(
        agent="all",
        cwd=str(cwd),
        include_all_cwd=False,
        limit=10,
    )

    assert [row.session_id for row in rows] == ["codex-a"]
    assert rows[0].uri == "codex://session/codex-a"
    assert rows[0].resume_command == ["codex", "resume", "codex-a"]
    assert rows[0].resume_mode == "native_resume"


def test_codex_provider_extracts_goal_from_bootstrap_prompts(tmp_path: Path) -> None:
    cwd = tmp_path / "repo"
    cwd.mkdir()
    codex_home = tmp_path / "codex"
    _write_jsonl(
        codex_home / "sessions" / "2026" / "05" / "23" / "session-subagent.jsonl",
        [
            {
                "type": "session_meta",
                "payload": {
                    "id": "codex-subagent",
                    "timestamp": "2026-05-23T10:00:00Z",
                    "cwd": str(cwd),
                    "thread_source": "subagent",
                },
            },
            {
                "type": "event_msg",
                "payload": {
                    "type": "user_message",
                    "message": "# AGENTS.md instructions for /tmp/repo <INSTRUCTIONS>noise",
                },
            },
            {
                "type": "event_msg",
                "payload": {
                    "type": "user_message",
                    "message": (
                        f"Repo: {cwd}. Read AGENTS.md and CLAUDE.md first. "
                        "You are Developer 1. Ownership: runtime files. "
                        "Goal: finish and harden `synapse runtime loop`: bounded loop mode, "
                        "signed runtime history snapshots, retention pruning, latest status compatibility, and tests. "
                        "Preserve Synapse invariants."
                    ),
                },
            },
        ],
    )

    rows = CodexNativeProvider(codex_home=codex_home).discover(
        agent="codex",
        cwd=str(cwd),
        include_all_cwd=False,
        limit=10,
    )

    assert rows[0].summary.startswith("finish and harden `synapse runtime loop`")
    assert not rows[0].summary.startswith("Repo:")


def test_claude_provider_discovers_native_sessions_for_cwd(tmp_path: Path) -> None:
    cwd = tmp_path / "repo"
    cwd.mkdir()
    claude_home = tmp_path / "claude"
    _write_jsonl(
        claude_home / "projects" / "-tmp-repo" / "claude-a.jsonl",
        [
            {"type": "last-prompt", "sessionId": "claude-a"},
            {
                "type": "attachment",
                "sessionId": "claude-a",
                "cwd": str(cwd),
                "version": "2.0.0",
            },
            {
                "type": "user",
                "message": {
                    "content": [{"type": "text", "text": "continue the Claude task"}]
                },
            },
        ],
    )

    rows = ClaudeNativeProvider(claude_home=claude_home).discover(
        agent="claude",
        cwd=str(cwd),
        include_all_cwd=False,
        limit=10,
    )

    assert len(rows) == 1
    assert rows[0].uri == "claude://session/claude-a"
    assert rows[0].resume_command == ["claude", "--resume", "claude-a"]
    assert rows[0].summary == "continue the Claude task"


def test_claude_provider_excludes_subagent_transcripts(tmp_path: Path) -> None:
    cwd = tmp_path / "repo"
    cwd.mkdir()
    claude_home = tmp_path / "claude"
    project = claude_home / "projects" / "-tmp-repo"
    _write_jsonl(
        project / "parent.jsonl",
        [
            {"type": "attachment", "sessionId": "parent", "cwd": str(cwd)},
            {"type": "user", "message": {"content": [{"type": "text", "text": "real session"}]}},
        ],
    )
    # Subagent sidechains carry the parent's sessionId; both naming/placement variants are dropped.
    _write_jsonl(
        project / "subagents" / "agent-deadbeef.jsonl",
        [
            {"type": "attachment", "sessionId": "parent", "cwd": str(cwd)},
            {"type": "user", "message": {"content": [{"type": "text", "text": "subagent prompt"}]}},
        ],
    )
    _write_jsonl(
        project / "agent-cafef00d.jsonl",
        [
            {"type": "attachment", "sessionId": "parent", "cwd": str(cwd)},
            {"type": "user", "message": {"content": [{"type": "text", "text": "another subagent"}]}},
        ],
    )

    rows = ClaudeNativeProvider(claude_home=claude_home).discover(
        agent="claude",
        cwd=str(cwd),
        include_all_cwd=False,
        limit=10,
    )

    assert [row.session_id for row in rows] == ["parent"]
    assert rows[0].summary == "real session"


def test_gemini_provider_discovers_native_sessions_for_cwd(tmp_path: Path) -> None:
    cwd = tmp_path / "repo"
    other = tmp_path / "other"
    cwd.mkdir()
    other.mkdir()
    gemini_home = tmp_path / "gemini"

    def _write_gemini(
        project: str, project_root: Path, session: str, rows: list[dict[str, object]]
    ) -> Path:
        proj_dir = gemini_home / "tmp" / project
        (proj_dir / ".project_root").parent.mkdir(parents=True, exist_ok=True)
        (proj_dir / ".project_root").write_text(str(project_root), encoding="utf-8")
        path = proj_dir / "chats" / f"session-{session}.jsonl"
        _write_jsonl(path, rows)
        return path

    _write_gemini(
        "repo",
        cwd,
        "2026-06-09T18-00-aaaa1111",
        [
            {
                "sessionId": "gemini-a",
                "startTime": "2026-06-09T18:00:00.000Z",
                "lastUpdated": "2026-06-09T18:05:00.000Z",
                "kind": "main",
            },
            {"type": "user", "content": [{"text": "<session_context>\nThis is the Gemini CLI."}]},
            {"type": "gemini", "content": [{"text": "ack"}]},
            {"type": "user", "content": [{"text": "wire up the synapse resume picker"}]},
        ],
    )
    _write_gemini(
        "other",
        other,
        "2026-06-09T18-10-bbbb2222",
        [
            {
                "sessionId": "gemini-b",
                "startTime": "2026-06-09T18:10:00.000Z",
                "lastUpdated": "2026-06-09T18:11:00.000Z",
                "kind": "main",
            },
            {"type": "user", "content": [{"text": "different repo work"}]},
        ],
    )

    rows = GeminiNativeProvider(gemini_home=gemini_home).discover(
        agent="all",
        cwd=str(cwd),
        include_all_cwd=False,
        limit=10,
    )

    assert [row.session_id for row in rows] == ["gemini-a"]
    assert rows[0].uri == "gemini://session/gemini-a"
    assert rows[0].resume_mode == "native_resume"
    assert rows[0].resume_command[:2] == ["gemini", "--session-file"]
    assert rows[0].cwd == str(cwd.resolve())
    # The latest real prompt wins; the <session_context> bootstrap is filtered as noise.
    assert rows[0].summary == "wire up the synapse resume picker"


class _StaticProvider:
    def __init__(self, name: str, rows: list[ResumeCandidate]) -> None:
        self.name = name
        self._rows = rows

    def discover(
        self,
        *,
        agent: ResumeAgent,
        cwd: str,
        include_all_cwd: bool,
        limit: int,
    ) -> list[ResumeCandidate]:
        return self._rows


def test_discovery_merges_duplicate_sessions_by_agent_and_session_id() -> None:
    native = ResumeCandidate(
        agent="claude",
        provider="claude-native",
        uri="claude://session/same",
        session_id="same",
        title="native",
        updated_at="2026-05-23T10:00:00Z",
        resume_mode="native_resume",
        resume_command=["claude", "--resume", "same"],
        provenance=["claude://session/same"],
    )
    # A second provider surfaces the same session with a richer summary.
    richer = ResumeCandidate(
        agent="claude",
        provider="memo",
        uri="memo://session/same",
        session_id="same",
        title="memo",
        updated_at="2026-05-23T10:05:00Z",
        summary="richer summary",
        resume_mode="native_resume",
        resume_command=["claude", "--resume", "same"],
        provenance=["memo://session/same"],
    )

    report = discover_resume_candidates(
        providers=[_StaticProvider("claude-native", [native]), _StaticProvider("memo", [richer])],
        include_all_cwd=True,
        limit=10,
    )

    assert len(report.candidates) == 1
    assert report.candidates[0].provider == "claude-native"
    assert report.candidates[0].summary == "richer summary"
    assert report.candidates[0].provenance == ["claude://session/same", "memo://session/same"]


def test_format_resume_candidates_uses_terminal_width(monkeypatch: pytest.MonkeyPatch) -> None:
    title = "finish and harden synapse runtime loop with signed history snapshots"
    candidate = ResumeCandidate(
        agent="codex",
        provider="codex-native",
        uri="codex://session/abc",
        session_id="abc",
        title=title,
        summary=title,
        updated_at="2026-05-23T10:00:00Z",
    )
    report = discover_resume_candidates(
        providers=[_StaticProvider("codex-native", [candidate])],
        include_all_cwd=True,
        limit=10,
    )

    monkeypatch.setattr(
        "synapse_resume.resume.shutil.get_terminal_size",
        lambda fallback: os.terminal_size((160, 24)),
    )
    wide = format_resume_candidates(report)
    monkeypatch.setattr(
        "synapse_resume.resume.shutil.get_terminal_size",
        lambda fallback: os.terminal_size((58, 24)),
    )
    narrow = format_resume_candidates(report)

    assert title in wide
    assert "..." not in wide.splitlines()[1]
    assert "..." in narrow.splitlines()[1]


@pytest.mark.parametrize(
    ("sequence", "expected"),
    [
        ("\x1b[A", "up"),
        ("\x1b[B", "down"),
        ("\x1bOA", "up"),
        ("\x1bOB", "down"),
        ("\x1b[1;5A", "up"),
        ("\x1b[1;5B", "down"),
        ("\x1b", "quit"),
        ("\x1b[", ""),
        ("q", "quit"),
        ("Q", "quit"),
        ("\n", "enter"),
        ("\r", "enter"),
        ("j", "down"),
        ("k", "up"),
    ],
)
def test_resume_key_from_sequence(sequence: str, expected: str) -> None:
    assert _resume_key_from_sequence(sequence) == expected


def test_resume_none_line_is_first_interactive_choice() -> None:
    assert _resume_none_line(width=80, selected=True) == "> 0. [Ninguna/q/ESC]"
    assert _resume_none_line(width=80, selected=False) == "  0. [Ninguna/q/ESC]"


def test_resume_interactive_colors_arrow_and_agent_tags() -> None:
    plain = "> 1. [codex] native finish task"
    colored = _colorize_resume_interactive_line(plain, agent="codex")

    assert colored.startswith("\x1b[36m>\x1b[0m")
    assert "\x1b[36m[codex]\x1b[0m" in colored  # codex is cyan (36m)
    assert _ANSI_RE.sub("", colored) == plain


def test_resume_interactive_agent_colors_are_distinct() -> None:
    colored_tags = {
        agent: _colorize_resume_interactive_line(f"  1. [{agent}] native title", agent=agent)
        for agent in ("codex", "claude", "devin")
    }

    assert "\x1b[36m[codex]\x1b[0m" in colored_tags["codex"]  # cyan
    assert "\x1b[32m[claude]\x1b[0m" in colored_tags["claude"]  # green
    assert "\x1b[35m[devin]\x1b[0m" in colored_tags["devin"]  # magenta
    assert len(set(colored_tags.values())) == 3


def test_read_resume_key_from_fd_reads_each_arrow_once() -> None:
    read_fd, write_fd = os.pipe()
    try:
        os.write(write_fd, b"\x1b[B\x1b[A")

        assert _read_resume_key_from_fd(read_fd, escape_timeout=0) == "down"
        assert _read_resume_key_from_fd(read_fd, escape_timeout=0) == "up"
    finally:
        os.close(read_fd)
        os.close(write_fd)


def test_read_resume_key_from_fd_treats_raw_escape_as_quit() -> None:
    read_fd, write_fd = os.pipe()
    try:
        os.write(write_fd, b"\x1b")

        assert _read_resume_key_from_fd(read_fd, escape_timeout=0) == "quit"
    finally:
        os.close(read_fd)
        os.close(write_fd)


def test_format_relative_time_buckets_minutes_hours_days() -> None:
    from datetime import UTC, datetime, timedelta

    now = datetime(2026, 5, 25, 18, 0, 0, tzinfo=UTC)
    cases = [
        (now - timedelta(seconds=15), "now"),
        (now - timedelta(minutes=5), "5m ago"),
        (now - timedelta(hours=4), "4h ago"),
        (now - timedelta(days=2), "2d ago"),
        (now - timedelta(days=45), "1mo ago"),
        (now - timedelta(days=400), "1y ago"),
    ]
    for ts, expected in cases:
        assert _format_relative_time(ts.isoformat().replace("+00:00", "Z"), now=now) == expected


def test_format_relative_time_handles_invalid_input() -> None:
    assert _format_relative_time("") == ""
    assert _format_relative_time("not-a-date") == ""


def test_candidate_created_at_falls_back_to_updated() -> None:
    candidate = ResumeCandidate(
        agent="codex",
        provider="codex-native",
        uri="codex://session/abc",
        session_id="abc",
        title="t",
        updated_at="2026-05-23T10:00:00Z",
        metadata={"created_at": "2026-05-20T09:00:00Z"},
    )
    bare = ResumeCandidate(
        agent="codex",
        provider="codex-native",
        uri="codex://session/def",
        session_id="def",
        title="t",
        updated_at="2026-05-22T10:00:00Z",
    )
    assert _candidate_created_at(candidate) == "2026-05-20T09:00:00Z"
    assert _candidate_created_at(bare) == "2026-05-22T10:00:00Z"


def _make_candidate(
    session_id: str,
    *,
    cwd: str = "",
    updated_at: str = "2026-05-23T10:00:00Z",
    created_at: str | None = None,
    title: str = "",
    summary: str = "",
    agent: str = "claude",
) -> ResumeCandidate:
    metadata: dict[str, object] = {}
    if created_at is not None:
        metadata["created_at"] = created_at
    return ResumeCandidate(
        agent=agent,
        provider=f"{agent}-native",
        uri=f"{agent}://session/{session_id}",
        session_id=session_id,
        title=title or session_id,
        summary=summary,
        updated_at=updated_at,
        cwd=cwd,
        metadata=metadata,
    )


def test_filter_resume_candidates_by_cwd_and_query(tmp_path: Path) -> None:
    inside = _make_candidate("a", cwd=str(tmp_path), summary="bug fix login")
    outside = _make_candidate("b", cwd=str(tmp_path.parent), summary="payment refactor")
    matched_query = _make_candidate("c", cwd=str(tmp_path), summary="another login flow")

    cwd_filtered = _filter_resume_candidates(
        [inside, outside, matched_query],
        query="",
        filter_mode="cwd",
        current_cwd=str(tmp_path),
    )
    assert {item.session_id for item in cwd_filtered} == {"a", "c"}

    all_filtered = _filter_resume_candidates(
        [inside, outside, matched_query],
        query="payment",
        filter_mode="all",
        current_cwd=str(tmp_path),
    )
    assert [item.session_id for item in all_filtered] == ["b"]


def test_sort_resume_candidates_switches_keys() -> None:
    older_update = _make_candidate(
        "older",
        updated_at="2026-05-20T10:00:00Z",
        created_at="2026-05-25T09:00:00Z",
    )
    newer_update = _make_candidate(
        "newer",
        updated_at="2026-05-25T10:00:00Z",
        created_at="2026-05-20T09:00:00Z",
    )

    by_updated = _sort_resume_candidates([older_update, newer_update], sort_mode="updated")
    by_created = _sort_resume_candidates([older_update, newer_update], sort_mode="created")
    assert [item.session_id for item in by_updated] == ["newer", "older"]
    assert [item.session_id for item in by_created] == ["older", "newer"]


@pytest.mark.parametrize(
    ("sequence", "expected"),
    [
        ("\t", "tab"),
        ("\x7f", "backspace"),
        ("\x08", "backspace"),
        ("\x03", "ctrl_c"),
        ("\x05", "ctrl_e"),
        ("\x0f", "ctrl_o"),
        ("\x14", "ctrl_t"),
        ("\x1b", "esc"),
        ("\x1b[C", "right"),
        ("\x1b[D", "left"),
        ("a", "a"),
        ("Z", "Z"),
        ("\n", "enter"),
    ],
)
def test_rich_key_from_sequence(sequence: str, expected: str) -> None:
    assert _rich_key_from_sequence(sequence) == expected


def test_read_rich_key_from_fd_handles_printable_and_ctrl() -> None:
    read_fd, write_fd = os.pipe()
    try:
        os.write(write_fd, b"a\t\x03\x1b[C")
        assert _read_rich_key_from_fd(read_fd, escape_timeout=0) == "a"
        assert _read_rich_key_from_fd(read_fd, escape_timeout=0) == "tab"
        assert _read_rich_key_from_fd(read_fd, escape_timeout=0) == "ctrl_c"
        assert _read_rich_key_from_fd(read_fd, escape_timeout=0) == "right"
    finally:
        os.close(read_fd)
        os.close(write_fd)


def test_resume_tui_dispatch_typing_filters_visible_list(tmp_path: Path) -> None:
    items = [
        _make_candidate("a", cwd=str(tmp_path), summary="login crash"),
        _make_candidate("b", cwd=str(tmp_path), summary="payment refactor"),
        _make_candidate("c", cwd=str(tmp_path), summary="another login flow"),
    ]
    state = _ResumeTuiState(candidates=items, current_cwd=str(tmp_path))
    visible = _resume_tui_visible(state)
    assert len(visible) == 3

    for char in "login":
        _resume_tui_dispatch(char, state, _resume_tui_visible(state))
    visible = _resume_tui_visible(state)
    assert {c.session_id for c in visible} == {"a", "c"}

    _resume_tui_dispatch("backspace", state, visible)
    _resume_tui_dispatch("backspace", state, _resume_tui_visible(state))
    assert state.query == "log"


def test_resume_tui_dispatch_toggles_filter_and_sort(tmp_path: Path) -> None:
    items = [_make_candidate("a", cwd=str(tmp_path))]
    state = _ResumeTuiState(candidates=items, current_cwd=str(tmp_path))

    _resume_tui_dispatch("tab", state, _resume_tui_visible(state))
    assert state.focus == "filter"
    _resume_tui_dispatch("right", state, _resume_tui_visible(state))
    assert state.filter_mode == "all"
    _resume_tui_dispatch("tab", state, _resume_tui_visible(state))
    assert state.focus == "sort"
    _resume_tui_dispatch("left", state, _resume_tui_visible(state))
    assert state.sort_mode == "created"
    _resume_tui_dispatch("tab", state, _resume_tui_visible(state))
    assert state.focus == "list"


def test_resume_tui_dispatch_returns_quit_and_select() -> None:
    items = [_make_candidate("a")]
    state = _ResumeTuiState(
        candidates=items, current_cwd="", filter_mode="all", index=1
    )
    visible = _resume_tui_visible(state)
    assert _resume_tui_dispatch("esc", state, visible) == "quit"
    assert _resume_tui_dispatch("ctrl_c", state, visible) == "quit"
    assert _resume_tui_dispatch("enter", state, visible) == "select"


def test_resume_tui_start_new_row_at_top_quits_on_enter() -> None:
    items = [_make_candidate("a")]
    state = _ResumeTuiState(
        candidates=items, current_cwd="", filter_mode="all", index=0
    )
    visible = _resume_tui_visible(state)
    assert _resume_tui_dispatch("enter", state, visible) == "quit"


def test_resume_tui_dispatch_q_quits_when_query_empty() -> None:
    items = [_make_candidate("a")]
    state = _ResumeTuiState(
        candidates=items, current_cwd="", filter_mode="all", index=1
    )
    visible = _resume_tui_visible(state)
    assert _resume_tui_dispatch("q", state, visible) == "quit"


def test_resume_tui_dispatch_q_typed_when_query_active() -> None:
    items = [_make_candidate("a", summary="quick login")]
    state = _ResumeTuiState(
        candidates=items, current_cwd="", filter_mode="all", index=1, query="q"
    )
    visible = _resume_tui_visible(state)
    assert _resume_tui_dispatch("u", state, visible) == ""
    assert state.query == "qu"


def test_resume_tui_dispatch_ctrl_keys_toggle_view_modes() -> None:
    items = [_make_candidate("a", summary="long summary body")]
    state = _ResumeTuiState(candidates=items, current_cwd="", filter_mode="all")
    visible = _resume_tui_visible(state)

    _resume_tui_dispatch("ctrl_o", state, visible)
    assert state.comfortable is True
    _resume_tui_dispatch("ctrl_e", state, visible)
    assert state.expanded is True
    _resume_tui_dispatch("ctrl_t", state, visible)
    assert state.view == "transcript"
    _resume_tui_dispatch("enter", state, visible)
    assert state.view == "list"


def test_execute_native_resume_uses_runtime_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    candidate = ResumeCandidate(
        agent="codex",
        provider="codex-native",
        uri="codex://session/abc",
        session_id="abc",
        title="codex",
        updated_at="2026-05-23T10:00:00Z",
        resume_mode="native_resume",
        resume_command=["codex", "resume", "abc"],
    )
    captured: dict[str, Any] = {}

    class ExecCalled(RuntimeError):
        pass

    def fake_which(name: str) -> str:
        assert name == "codex"
        return "/bin/codex"

    def fake_execvp(file: str, args: list[str]) -> None:
        captured["file"] = file
        captured["args"] = args
        raise ExecCalled

    monkeypatch.setattr("synapse_resume.resume.shutil.which", fake_which)
    monkeypatch.setattr("synapse_resume.resume.os.execvp", fake_execvp)

    with pytest.raises(ExecCalled):
        execute_resume_candidate(candidate)

    assert captured == {"file": "/bin/codex", "args": ["/bin/codex", "resume", "abc"]}
