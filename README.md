# synapse-resume

Cross-agent session resume for the terminal. Discovers your recent **Codex**,
**Claude Code**, **Gemini CLI**, and **Devin** sessions, and lets you jump back
into one — either by re-invoking the agent's own `--resume` or by surfacing
enough context to continue manually.

Pure Python standard library. **Zero runtime dependencies.**

## Install

```bash
pip install -e .
# or, without installing:
PYTHONPATH=src python -m synapse_resume.cli --help
```

## Usage

```bash
synapse-resume                 # interactive picker (TTY): browse + resume
synapse-resume --all           # don't limit to the current directory
synapse-resume --json          # machine-readable discovery report
synapse-resume --agent claude  # filter to one agent
synapse-resume <session-id>    # resume a specific session directly
```

Flags:

| Flag | Default | Meaning |
| --- | --- | --- |
| `session_id` | — | Resume the session whose id/prefix matches, non-interactively. |
| `--agent` | `all` | One of `all`, `codex`, `claude`, `gemini`, `devin`. |
| `--limit` | `10` | Max candidates to surface. |
| `--cwd PATH` | current dir | Only sessions started in this directory. |
| `--all` | off | Do not filter to cwd (show every directory). |
| `--json` | off | Emit the discovery report as JSON instead of the picker/list. |

### Interactive picker

On a TTY with no `session_id`/`--json`, you get a full-screen picker:

- `↑`/`↓` browse · `enter` resume · `esc` start new · `ctrl+c` quit
- type to fuzzy-search · `tab` move focus to the Filter/Sort toggles · `←`/`→` change toggle
- `ctrl+o` comfortable view · `ctrl+t` transcript preview · `ctrl+e` expand summary

## How it works

Each agent CLI stores transcripts on disk in a known layout. `synapse-resume`
reads those (read-only), extracts the session id, working directory, last user
prompt, and recency, then merges duplicates and ranks active sessions first.

| Agent | Source | Resume |
| --- | --- | --- |
| Codex | `~/.codex/sessions/**/*.jsonl` (`CODEX_HOME`) | `codex resume <id>` |
| Claude | `~/.claude/projects/**/*.jsonl` (`CLAUDE_HOME`) | `claude --resume <id>` |
| Gemini | `~/.gemini/tmp/*/chats/session-*.jsonl` (`GEMINI_HOME`) | `gemini --session-file <path>` |
| Devin | `~/.local/share/devin/cli/transcripts/*.json` (`DEVIN_HOME`) | `devin -r <id>` |

Nothing is written to the agent stores; the tool only reads and re-launches.

## Provenance

This is a standalone vendor of the `resume` feature from
[Synapse](https://github.com/) (where it also ships with extra providers tied
to that ecosystem). The canonical source is `src/synapse/resume.py` there;
`src/synapse_resume/resume.py` here is **generated** — re-sync with:

```bash
python vendor.py            # autodetects ../synapse
python vendor.py /path/to/synapse/src/synapse/resume.py
```

`vendor.py` trims the upstream module to the native providers only via an AST
transform (see its docstring). Edit the trim rules there, not the generated file.

## Development

```bash
PYTHONPATH=src python -m pytest -q
PYTHONPATH=src python -m ruff check src tests
PYTHONPATH=src python -m mypy src/synapse_resume tests
```

## License

MIT — see [LICENSE](LICENSE).
